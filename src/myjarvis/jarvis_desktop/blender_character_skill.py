"""3DE-02/03/04: Modular rigged character .glb, rig validator, LOD/collider, and reference bridge."""

from __future__ import annotations

import json
import struct
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from myjarvis.core.registry import ToolRegistry
from myjarvis.core.types import ToolResult
from myjarvis.jarvis_desktop.blender_glb_skill import GLB_MAGIC, JSON_CHUNK_TYPE, inspect_glb
from myjarvis.jarvis_desktop.blender_skill import resolve_safe_output_dir
from myjarvis.jarvis_desktop.config import assert_not_forbidden_drive, load_config, resolve_path
from myjarvis.jarvis_desktop.constraints import detect_blender
from myjarvis.tools._stubs import BaseTool, ToolSpec

CHARACTER_RUNNER_SCRIPT = Path(__file__).resolve().with_name("blender_character_runner.py")
LOD_RUNNER_SCRIPT = Path(__file__).resolve().with_name("blender_lod_runner.py")


class CharacterSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    character_name: str = Field(default="hero_01", pattern=r"^[a-z0-9][a-z0-9_-]{0,47}$")
    archetype: Literal[
        "humanoid_hero", "stylized_guardian", "cyber_scout", "npc_villager"
    ] = "humanoid_hero"
    rig_standard: Literal["humanoid", "mixamo_humanoid"] = "humanoid"
    pose: Literal["t_pose", "a_pose"] = "a_pose"
    height_m: float = Field(default=1.75, ge=0.8, le=3.2)
    animations: list[Literal["idle", "walk", "run", "jump"]] = Field(
        default_factory=lambda: ["idle", "walk"]
    )
    draco: bool = False
    render_preview: bool = False
    save_blend: bool = False
    backend: Literal["auto", "rust", "blender"] = "auto"
    output_dir: Optional[str] = None


class LodBakeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_path: str = Field(min_length=1)
    collider_type: Literal["box", "capsule"] = "box"
    backend: Literal["auto", "rust", "blender"] = "auto"
    output_dir: Optional[str] = None


class CharacterSheetSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    character_name: str = Field(default="char_sheet_01", pattern=r"^[a-z0-9][a-z0-9_-]{0,47}$")
    height_m: float = Field(default=1.75, ge=0.8, le=3.2)
    front_image: Optional[str] = None
    side_image: Optional[str] = None
    back_image: Optional[str] = None
    generate_sheet: bool = False
    prompt: str = "orthographic character turnaround sheet, front side back, T-pose, clean white background"
    output_dir: Optional[str] = None


def validate_character_rig_glb(
    glb_path: str | Path,
    *,
    max_bones: int = 128,
    max_triangles: int = 65_000,
    require_animations: bool = False,
) -> dict[str, Any]:
    """Validate a rigged character .glb (skins, humanoid bones, weights, animations)."""
    base_qa = inspect_glb(glb_path, max_triangles=max_triangles, require_uvs=False)
    if not base_qa.get("ok"):
        return {**base_qa, "passed": False}

    raw = Path(glb_path).expanduser().read_bytes()
    chunk_len, chunk_type = struct.unpack_from("<II", raw, 12)
    if chunk_type != JSON_CHUNK_TYPE:
        return {"ok": False, "passed": False, "error_code": "invalid_glb", "error": "缺少 JSON chunk"}
    gltf = json.loads(raw[20 : 20 + chunk_len].decode("utf-8"))

    nodes = gltf.get("nodes", [])
    skins = gltf.get("skins", [])
    meshes = gltf.get("meshes", [])
    animations = gltf.get("animations", [])

    joint_names: list[str] = []
    for skin in skins:
        for j_idx in skin.get("joints", []):
            if isinstance(j_idx, int) and 0 <= j_idx < len(nodes):
                joint_names.append(str(nodes[j_idx].get("name") or ""))

    normalized_joints = {
        n.lower().replace("mixamorig:", "") for n in joint_names
    }
    required_core = ("hips", "spine", "head", "leftupperarm", "rightupperarm", "leftupperleg", "rightupperleg")
    missing_core = [b for b in required_core if b not in normalized_joints]

    has_skin_attrs = False
    for mesh in meshes:
        for prim in mesh.get("primitives", []):
            attrs = prim.get("attributes", {})
            if "JOINTS_0" in attrs and "WEIGHTS_0" in attrs:
                has_skin_attrs = True

    anim_names = [str(a.get("name") or f"anim_{i}") for i, a in enumerate(animations)]
    violations = list(base_qa.get("budget_violations", []))
    if not skins:
        violations.append("GLB 缺少 skin 骨骼蒙皮資料")
    if not has_skin_attrs:
        violations.append("網格缺少 JOINTS_0 / WEIGHTS_0 蒙皮權重")
    if len(joint_names) > max_bones:
        violations.append(f"骨骼數量 {len(joint_names)} 超過上限 {max_bones}")
    if missing_core:
        violations.append(f"缺少核心人形骨骼：{', '.join(missing_core)}")
    if require_animations and not anim_names:
        violations.append("缺少動畫片段")

    return {
        "ok": True,
        "passed": len(violations) == 0,
        "path": str(glb_path),
        "bone_count": len(joint_names),
        "joint_names": joint_names,
        "animation_count": len(anim_names),
        "animation_names": anim_names,
        "has_skin_weights": has_skin_attrs,
        "triangle_count": base_qa["triangle_count"],
        "bounding_box_m": base_qa["bounding_box_m"],
        "violations": violations,
    }


def _run_blender_script(
    script_path: Path,
    spec_path: Path,
    *,
    cfg: dict[str, Any],
    timeout_seconds: float,
    cancel_event: threading.Event | None,
) -> tuple[bool, str, str]:
    blender = detect_blender(cfg)
    if not blender.get("installed"):
        return False, "blender_missing", blender.get("error") or "未偵測到 Blender"
    cmd = [
        str(blender["executable"]),
        "--background",
        "--factory-startup",
        "--python",
        str(script_path),
        "--",
        "--spec",
        str(spec_path),
    ]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=flags,
    )
    deadline = time.monotonic() + max(10.0, float(timeout_seconds))
    while proc.poll() is None:
        if cancel_event is not None and cancel_event.is_set():
            proc.terminate()
            return False, "cancelled", "Blender 任務已取消"
        if time.monotonic() >= deadline:
            proc.terminate()
            return False, "timeout", f"Blender 逾時（>{timeout_seconds:.0f}s）"
        time.sleep(0.1)

    stdout_txt, stderr_txt = proc.communicate()
    if proc.returncode != 0:
        return False, "blender_failed", (stderr_txt or stdout_txt or "Blender 執行失敗").strip()[-500:]
    return True, "", stdout_txt


def create_character_glb(
    spec_dict: dict[str, Any],
    *,
    cfg: dict[str, Any] | None = None,
    timeout_seconds: float = 120.0,
    cancel_event: threading.Event | None = None,
    managed_root: Path | None = None,
) -> dict[str, Any]:
    t0 = time.monotonic()
    t0 = time.monotonic()
    cfg = cfg or load_config()
    try:
        spec = CharacterSpec.model_validate(spec_dict)
    except Exception as exc:
        return {"ok": False, "error_code": "invalid_spec", "error": f"角色規格驗證失敗：{exc}"}

    try:
        out_dir = resolve_safe_output_dir(
            spec.output_dir, spec.character_name, cfg, managed_root=managed_root
        )
    except Exception as exc:
        return {"ok": False, "error_code": "unsafe_output_dir", "error": str(exc)}

    blend_path = out_dir / f"{spec.character_name}.blend"
    glb_path = out_dir / f"{spec.character_name}.glb"
    preview_path = out_dir / f"{spec.character_name}_preview.png" if spec.render_preview else None
    spec_path = out_dir / "character_spec.json"

    payload = spec.model_dump()
    payload["blend_path"] = str(blend_path)
    payload["glb_path"] = str(glb_path)
    payload["preview_path"] = str(preview_path) if preview_path else None
    spec_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    from myjarvis.jarvis_desktop.rust_3d_backend import detect_rust_3d, run_rust_3d

    use_rust = spec.backend == "rust" or (
        spec.backend == "auto"
        and not spec.save_blend
        and not spec.render_preview
        and not spec.draco
        and detect_rust_3d(cfg).get("installed")
    )
    if use_rust:
        ok, err_code, detail_obj = run_rust_3d(
            "character-glb",
            spec_path,
            cfg=cfg,
            timeout_seconds=min(30.0, float(timeout_seconds)),
            cancel_event=cancel_event,
        )
        if not ok:
            return {"ok": False, "error_code": err_code, "error": detail_obj.get("error", "Rust 角色生成失敗")}
        if not glb_path.is_file():
            return {"ok": False, "error_code": "missing_output", "error": "未產生 .glb 檔案"}
        rig_qa = validate_character_rig_glb(glb_path, require_animations=bool(spec.animations))
        return {
            "ok": bool(rig_qa.get("ok") and rig_qa.get("passed")),
            "engine": "rust",
            "character_name": spec.character_name,
            "blend_path": None,
            "glb_path": str(glb_path),
            "preview_path": None,
            "rig_qa": rig_qa,
            "round_trip_ok": True,
            "elapsed_ms": round((time.monotonic() - t0) * 1000),
        }

    ok, err_code, detail = _run_blender_script(
        CHARACTER_RUNNER_SCRIPT, spec_path, cfg=cfg, timeout_seconds=timeout_seconds, cancel_event=cancel_event
    )
    if not ok:
        return {"ok": False, "error_code": err_code, "error": detail}
    if not glb_path.is_file() or not blend_path.is_file():
        return {"ok": False, "error_code": "missing_output", "error": "未產生 .blend 或 .glb 檔案"}

    rig_qa = validate_character_rig_glb(glb_path, require_animations=bool(spec.animations))
    round_trip_ok = '"round_trip_ok": true' in detail.lower()
    return {
        "ok": bool(rig_qa.get("ok") and rig_qa.get("passed")),
        "engine": "blender",
        "character_name": spec.character_name,
        "blend_path": str(blend_path),
        "glb_path": str(glb_path),
        "preview_path": str(preview_path) if preview_path and preview_path.is_file() else None,
        "rig_qa": rig_qa,
        "round_trip_ok": round_trip_ok,
        "elapsed_ms": round((time.monotonic() - t0) * 1000),
    }


def bake_glb_lods_and_collider(
    spec_dict: dict[str, Any],
    *,
    cfg: dict[str, Any] | None = None,
    timeout_seconds: float = 120.0,
    cancel_event: threading.Event | None = None,
    managed_root: Path | None = None,
) -> dict[str, Any]:
    t0 = time.monotonic()
    cfg = cfg or load_config()
    try:
        spec = LodBakeSpec.model_validate(spec_dict)
    except Exception as exc:
        return {"ok": False, "error_code": "invalid_spec", "error": f"LOD 規格驗證失敗：{exc}"}

    src = resolve_path(spec.source_path)
    if not src.is_file():
        return {"ok": False, "error_code": "file_not_found", "error": f"找不到來源模型：{src}"}

    stem = src.stem
    try:
        out_dir = resolve_safe_output_dir(
            spec.output_dir, f"{stem}_lod", cfg, managed_root=managed_root
        )
    except Exception as exc:
        return {"ok": False, "error_code": "unsafe_output_dir", "error": str(exc)}

    spec_path = out_dir / "lod_spec.json"
    spec_path.write_text(
        json.dumps(
            {
                "mode": "lod_bake",
                "source_path": str(src),
                "output_dir": str(out_dir),
                "stem": stem,
                "collider_type": spec.collider_type,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    from myjarvis.jarvis_desktop.rust_3d_backend import detect_rust_3d, run_rust_3d

    use_rust = src.suffix.lower() == ".glb" and (
        spec.backend == "rust"
        or (spec.backend == "auto" and detect_rust_3d(cfg).get("installed"))
    )
    engine_used = "rust" if use_rust else "blender"
    if use_rust:
        ok, err_code, detail_obj = run_rust_3d(
            "lod-collider",
            spec_path,
            cfg=cfg,
            timeout_seconds=min(30.0, float(timeout_seconds)),
            cancel_event=cancel_event,
        )
        if not ok:
            return {"ok": False, "error_code": err_code, "error": detail_obj.get("error", "Rust LOD 生成失敗")}
    else:
        ok, err_code, detail = _run_blender_script(
            LOD_RUNNER_SCRIPT, spec_path, cfg=cfg, timeout_seconds=timeout_seconds, cancel_event=cancel_event
        )
        if not ok:
            return {"ok": False, "error_code": err_code, "error": detail}

    lods_qa: list[dict[str, Any]] = []
    for idx in range(3):
        lp = out_dir / f"{stem}_LOD{idx}.glb"
        if lp.is_file():
            qa = inspect_glb(lp, require_uvs=False)
            lods_qa.append({"lod": f"LOD{idx}", "path": str(lp), "triangles": qa.get("triangle_count", 0)})
    collider_path = out_dir / f"{stem}_collider.glb"
    return {
        "ok": len(lods_qa) == 3 and collider_path.is_file(),
        "engine": engine_used,
        "source_path": str(src),
        "output_dir": str(out_dir),
        "lods": lods_qa,
        "collider_path": str(collider_path),
        "elapsed_ms": round((time.monotonic() - t0) * 1000),
    }


def setup_character_reference_blend(
    spec_dict: dict[str, Any],
    *,
    cfg: dict[str, Any] | None = None,
    timeout_seconds: float = 90.0,
    cancel_event: threading.Event | None = None,
    managed_root: Path | None = None,
) -> dict[str, Any]:
    t0 = time.monotonic()
    cfg = cfg or load_config()
    try:
        spec = CharacterSheetSpec.model_validate(spec_dict)
    except Exception as exc:
        return {"ok": False, "error_code": "invalid_spec", "error": f"參考圖規格驗證失敗：{exc}"}

    try:
        out_dir = resolve_safe_output_dir(
            spec.output_dir, f"{spec.character_name}_ref", cfg, managed_root=managed_root
        )
    except Exception as exc:
        return {"ok": False, "error_code": "unsafe_output_dir", "error": str(exc)}

    front_img = spec.front_image
    if spec.generate_sheet and not front_img:
        from myjarvis.jarvis_desktop.local_media_skill import generate_local_image

        gen = generate_local_image(
            spec.prompt,
            preset="character_turnaround",
            output_dir=str(out_dir),
            cfg=cfg,
        )
        if gen.get("ok"):
            front_img = gen["image_path"]

    blend_path = out_dir / f"{spec.character_name}_ref.blend"
    spec_path = out_dir / "sheet_spec.json"
    spec_path.write_text(
        json.dumps(
            {
                "mode": "sheet_setup",
                "blend_path": str(blend_path),
                "height_m": spec.height_m,
                "front_image": front_img,
                "side_image": spec.side_image,
                "back_image": spec.back_image,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    ok, err_code, detail = _run_blender_script(
        LOD_RUNNER_SCRIPT, spec_path, cfg=cfg, timeout_seconds=timeout_seconds, cancel_event=cancel_event
    )
    if not ok:
        return {"ok": False, "error_code": err_code, "error": detail}
    return {"ok": blend_path.is_file(), "blend_path": str(blend_path), "front_image": front_img}


def _register_character_tools() -> None:
    if not ToolRegistry.contains("character_glb_create"):

        @ToolRegistry.register("character_glb_create")
        class CharacterGlbCreateTool(BaseTool):
            tool_id = "character_glb_create"
            is_local = True
            supports_cancellation = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="character_glb_create",
                    description="Create a rigged, animation-ready modular character .glb asset via Blender 5.3.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "character_name": {"type": "string"},
                            "archetype": {
                                "type": "string",
                                "enum": ["humanoid_hero", "stylized_guardian", "cyber_scout", "npc_villager"],
                            },
                            "rig_standard": {"type": "string", "enum": ["humanoid", "mixamo_humanoid"]},
                            "pose": {"type": "string", "enum": ["t_pose", "a_pose"]},
                            "height_m": {"type": "number", "minimum": 0.8, "maximum": 3.2},
                            "animations": {"type": "array"},
                            "render_preview": {"type": "boolean"},
                            "backend": {"type": "string", "enum": ["auto", "rust", "blender"]},
                        },
                    },
                    category="3d",
                    safety_level="reversible",
                    timeout_seconds=120.0,
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                ev = params.pop("_cancel_event", None)
                res = create_character_glb(params, cancel_event=ev)
                return ToolResult(
                    tool_name="character_glb_create",
                    content=(
                        f"已建立角色 GLB：{res['glb_path']}（骨骼 {res['rig_qa']['bone_count']}）"
                        if res.get("ok")
                        else str(res.get("error", "角色 GLB 建立失敗"))
                    ),
                    success=bool(res.get("ok")),
                    metadata={"structured": res, "error_code": res.get("error_code", "")},
                )

    if not ToolRegistry.contains("character_rig_validate"):

        @ToolRegistry.register("character_rig_validate")
        class CharacterRigValidateTool(BaseTool):
            tool_id = "character_rig_validate"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="character_rig_validate",
                    description="Validate a character .glb rig (skins, humanoid bones, weights, animations).",
                    parameters={
                        "type": "object",
                        "properties": {
                            "path": {"type": "string", "minLength": 1},
                            "require_animations": {"type": "boolean"},
                        },
                        "required": ["path"],
                    },
                    category="3d",
                    safety_level="read_only",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                res = validate_character_rig_glb(
                    params["path"],
                    require_animations=bool(params.get("require_animations", False)),
                )
                ok = bool(res.get("ok") and res.get("passed"))
                msg = (
                    f"角色骨骼驗證通過｜骨骼：{res.get('bone_count', 0)}｜動畫：{res.get('animation_count', 0)}"
                    if ok
                    else f"角色骨骼驗證未通過：{res.get('violations') or res.get('error')}"
                )
                return ToolResult(
                    tool_name="character_rig_validate",
                    content=msg,
                    success=ok,
                    metadata={"structured": res},
                )

    if not ToolRegistry.contains("glb_lod_bake"):

        @ToolRegistry.register("glb_lod_bake")
        class GlbLodBakeTool(BaseTool):
            tool_id = "glb_lod_bake"
            is_local = True
            supports_cancellation = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="glb_lod_bake",
                    description="Generate LOD0/LOD1/LOD2 decimation tiers and collision proxy .glb from a source .glb/.blend.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "source_path": {"type": "string", "minLength": 1},
                            "collider_type": {"type": "string", "enum": ["box", "capsule"]},
                            "backend": {"type": "string", "enum": ["auto", "rust", "blender"]},
                        },
                        "required": ["source_path"],
                    },
                    category="3d",
                    safety_level="reversible",
                    timeout_seconds=120.0,
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                ev = params.pop("_cancel_event", None)
                res = bake_glb_lods_and_collider(params, cancel_event=ev)
                return ToolResult(
                    tool_name="glb_lod_bake",
                    content=(
                        f"已生成 3 級 LOD 及碰撞代理：{res.get('collider_path')}"
                        if res.get("ok")
                        else str(res.get("error", "LOD 生成失敗"))
                    ),
                    success=bool(res.get("ok")),
                    metadata={"structured": res, "error_code": res.get("error_code", "")},
                )

    if not ToolRegistry.contains("character_sheet_to_blender"):

        @ToolRegistry.register("character_sheet_to_blender")
        class CharacterSheetToBlenderTool(BaseTool):
            tool_id = "character_sheet_to_blender"
            is_local = True
            supports_cancellation = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="character_sheet_to_blender",
                    description="Set up a calibrated Blender .blend starter file with orthographic character reference sheets.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "character_name": {"type": "string"},
                            "height_m": {"type": "number", "minimum": 0.8, "maximum": 3.2},
                            "front_image": {"type": "string"},
                            "generate_sheet": {"type": "boolean"},
                        },
                    },
                    category="3d",
                    safety_level="reversible",
                    timeout_seconds=90.0,
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                ev = params.pop("_cancel_event", None)
                res = setup_character_reference_blend(params, cancel_event=ev)
                return ToolResult(
                    tool_name="character_sheet_to_blender",
                    content=(
                        f"已建立參考圖標準化 .blend：{res.get('blend_path')}"
                        if res.get("ok")
                        else str(res.get("error", "參考圖設定失敗"))
                    ),
                    success=bool(res.get("ok")),
                    metadata={"structured": res, "error_code": res.get("error_code", "")},
                )


_register_character_tools()

__all__ = [
    "CharacterSheetSpec",
    "CharacterSpec",
    "LodBakeSpec",
    "bake_glb_lods_and_collider",
    "create_character_glb",
    "setup_character_reference_blend",
    "validate_character_rig_glb",
]
