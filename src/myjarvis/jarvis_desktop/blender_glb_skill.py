"""3DE-01: GLB export, inspection, and budget gate skills for MyJarvis."""

from __future__ import annotations

import json
import struct
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from myjarvis.core.registry import ToolRegistry
from myjarvis.core.types import ToolResult
from myjarvis.jarvis_desktop.blender_skill import resolve_safe_output_dir
from myjarvis.jarvis_desktop.config import load_config
from myjarvis.jarvis_desktop.constraints import detect_blender
from myjarvis.tools._stubs import BaseTool, ToolSpec

GLB_RUNNER_SCRIPT = Path(__file__).resolve().with_name("blender_glb_runner.py")
GLB_MAGIC = b"glTF"
JSON_CHUNK_TYPE = 0x4E4F534A


def inspect_glb(
    glb_path: str | Path,
    *,
    max_triangles: int = 100_000,
    max_materials: int = 16,
    max_file_mb: float = 50.0,
    require_uvs: bool = True,
) -> dict[str, Any]:
    """Inspect a glTF 2.0 binary (.glb) file and evaluate engineering budgets."""
    p = Path(glb_path).expanduser()
    if not p.exists() or not p.is_file():
        return {"ok": False, "error_code": "file_not_found", "error": f"找不到檔案：{p}"}

    raw = p.read_bytes()
    if len(raw) < 20 or raw[:4] != GLB_MAGIC:
        return {"ok": False, "error_code": "invalid_glb", "error": "無效的 GLB 檔案標頭"}

    version, total_len = struct.unpack_from("<II", raw, 4)
    if version != 2 or total_len > len(raw):
        return {"ok": False, "error_code": "invalid_glb", "error": f"不支援的 GLB 版本：{version}"}

    chunk_len, chunk_type = struct.unpack_from("<II", raw, 12)
    if chunk_type != JSON_CHUNK_TYPE or 20 + chunk_len > len(raw):
        return {"ok": False, "error_code": "invalid_glb", "error": "GLB 缺少有效的 JSON chunk"}

    gltf = json.loads(raw[20 : 20 + chunk_len].decode("utf-8"))
    accessors = gltf.get("accessors", [])
    meshes = gltf.get("meshes", [])
    materials = gltf.get("materials", [])
    textures = gltf.get("textures", [])
    nodes = gltf.get("nodes", [])
    skins = gltf.get("skins", [])
    animations = gltf.get("animations", [])

    triangle_count = 0
    vertex_count = 0
    missing_uv_meshes: list[str] = []
    bb_min = [float("inf"), float("inf"), float("inf")]
    bb_max = [float("-inf"), float("-inf"), float("-inf")]

    for m_idx, mesh in enumerate(meshes):
        mesh_name = str(mesh.get("name") or f"mesh_{m_idx}")
        mesh_has_uv = False
        for prim in mesh.get("primitives", []):
            attrs = prim.get("attributes", {})
            if "TEXCOORD_0" in attrs:
                mesh_has_uv = True
            pos_idx = attrs.get("POSITION")
            if isinstance(pos_idx, int) and 0 <= pos_idx < len(accessors):
                acc = accessors[pos_idx]
                vertex_count += int(acc.get("count", 0))
                mn = acc.get("min")
                mx = acc.get("max")
                if isinstance(mn, list) and len(mn) == 3:
                    for i in range(3):
                        bb_min[i] = min(bb_min[i], float(mn[i]))
                if isinstance(mx, list) and len(mx) == 3:
                    for i in range(3):
                        bb_max[i] = max(bb_max[i], float(mx[i]))

            idx_acc = prim.get("indices")
            if isinstance(idx_acc, int) and 0 <= idx_acc < len(accessors):
                triangle_count += int(accessors[idx_acc].get("count", 0)) // 3
            elif isinstance(pos_idx, int) and 0 <= pos_idx < len(accessors):
                triangle_count += int(accessors[pos_idx].get("count", 0)) // 3

        if not mesh_has_uv and mesh.get("primitives"):
            missing_uv_meshes.append(mesh_name)

    bone_count = sum(len(s.get("joints", [])) for s in skins)
    file_size_mb = round(len(raw) / (1024 * 1024), 4)
    if bb_min[0] == float("inf"):
        bbox = {"min": [0.0, 0.0, 0.0], "max": [0.0, 0.0, 0.0], "size": [0.0, 0.0, 0.0]}
    else:
        bbox = {
            "min": [round(v, 4) for v in bb_min],
            "max": [round(v, 4) for v in bb_max],
            "size": [round(bb_max[i] - bb_min[i], 4) for i in range(3)],
        }

    violations: list[str] = []
    if triangle_count > max_triangles:
        violations.append(f"三角形數量 {triangle_count} 超過上限 {max_triangles}")
    if len(materials) > max_materials:
        violations.append(f"材質數量 {len(materials)} 超過上限 {max_materials}")
    if file_size_mb > max_file_mb:
        violations.append(f"檔案大小 {file_size_mb} MB 超過上限 {max_file_mb} MB")
    if require_uvs and missing_uv_meshes:
        violations.append(f"缺少 UV 貼圖座標：{', '.join(missing_uv_meshes)}")

    return {
        "ok": True,
        "path": str(p),
        "file_size_mb": file_size_mb,
        "triangle_count": triangle_count,
        "vertex_count": vertex_count,
        "mesh_count": len(meshes),
        "node_count": len(nodes),
        "material_count": len(materials),
        "texture_count": len(textures),
        "skin_count": len(skins),
        "bone_count": bone_count,
        "animation_count": len(animations),
        "missing_uv_meshes": missing_uv_meshes,
        "bounding_box_m": bbox,
        "budget_passed": len(violations) == 0,
        "budget_violations": violations,
    }


def export_glb_with_blender(
    *,
    scene_name: str = "myjarvis_asset",
    template: str = "product_turntable",
    blend_path: str | None = None,
    draco: bool = False,
    render_turntable: bool = False,
    output_dir: str | None = None,
    backend: str = "auto",
    cfg: dict[str, Any] | None = None,
    timeout_seconds: int = 120,
    cancel_event: threading.Event | None = None,
    managed_root: Path | None = None,
) -> dict[str, Any]:
    """Export a .glb asset via Rust fast-path (`ultron-3d`) or headless Blender and run inspect_glb QA."""
    t0 = time.monotonic()
    cfg = cfg or load_config()
    out_dir = resolve_safe_output_dir(output_dir, scene_name, cfg, managed_root=managed_root)
    glb_path = out_dir / f"{scene_name}.glb"
    if glb_path.exists():
        return {"ok": False, "error_code": "overwrite_rejected", "error": f"拒絕覆寫既有檔案：{glb_path}"}

    preview_path = out_dir / f"{scene_name}_preview.png" if render_turntable else None
    spec_path = out_dir / f"{scene_name}_glb_spec_{uuid.uuid4().hex[:6]}.json"
    spec_payload = {
        "template": template,
        "blend_path": blend_path,
        "glb_path": str(glb_path),
        "draco": bool(draco),
        "preview_path": str(preview_path) if preview_path else None,
    }
    spec_path.write_text(json.dumps(spec_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    from myjarvis.jarvis_desktop.rust_3d_backend import detect_rust_3d, run_rust_3d

    use_rust = backend == "rust" or (
        backend == "auto"
        and blend_path is None
        and not draco
        and not render_turntable
        and detect_rust_3d(cfg).get("installed")
    )
    if use_rust:
        ok, err_code, detail = run_rust_3d(
            "export-glb",
            spec_path,
            cfg=cfg,
            timeout_seconds=min(30.0, float(timeout_seconds)),
            cancel_event=cancel_event,
        )
        if not ok:
            return {"ok": False, "error_code": err_code, "error": detail.get("error", "Rust GLB 匯出失敗")}
        qa = inspect_glb(glb_path)
        return {
            "ok": True,
            "engine": "rust",
            "glb_path": str(glb_path),
            "preview_path": None,
            "qa": qa,
            "elapsed_ms": round((time.monotonic() - t0) * 1000),
        }

    blender = detect_blender(cfg)
    if not blender.get("installed"):
        return {
            "ok": False,
            "error_code": "blender_missing",
            "error": blender.get("error") or "未偵測到 Blender",
        }

    cmd = [
        str(blender["executable"]),
        "--background",
        "--factory-startup",
        "--python",
        str(GLB_RUNNER_SCRIPT),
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
        creationflags=flags,
    )
    deadline = time.monotonic() + max(10, int(timeout_seconds))
    while proc.poll() is None:
        if cancel_event is not None and cancel_event.is_set():
            proc.terminate()
            return {"ok": False, "error_code": "cancelled", "error": "GLB 匯出已取消"}
        if time.monotonic() > deadline:
            proc.terminate()
            return {"ok": False, "error_code": "timeout", "error": f"Blender GLB 匯出逾時（>{timeout_seconds}s）"}
        time.sleep(0.2)

    stdout, stderr = proc.communicate()
    if proc.returncode != 0 or not glb_path.exists():
        return {
            "ok": False,
            "error_code": "blender_failed",
            "error": (stderr or stdout or "Blender 匯出失敗").strip()[-500:],
        }

    qa = inspect_glb(glb_path)
    return {
        "ok": True,
        "engine": "blender",
        "glb_path": str(glb_path),
        "preview_path": str(preview_path) if preview_path and preview_path.exists() else None,
        "qa": qa,
        "elapsed_ms": round((time.monotonic() - t0) * 1000),
    }


if not ToolRegistry.contains("glb_inspect"):

    @ToolRegistry.register("glb_inspect")
    class GlbInspectTool(BaseTool):
        tool_id = "glb_inspect"
        is_local = True

        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="glb_inspect",
                description="Inspect a .glb 3D asset (triangles, materials, UVs, bones, bounding box, and budget gate).",
                parameters={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "minLength": 1},
                        "max_triangles": {"type": "integer", "minimum": 100},
                        "max_materials": {"type": "integer", "minimum": 1},
                    },
                    "required": ["path"],
                },
                category="3d",
                safety_level="read_only",
                strict_schema=True,
            )

        def execute(self, **params: Any) -> ToolResult:
            res = inspect_glb(
                params["path"],
                max_triangles=int(params.get("max_triangles") or 100_000),
                max_materials=int(params.get("max_materials") or 16),
            )
            if not res.get("ok"):
                return ToolResult(
                    tool_name="glb_inspect",
                    content=res.get("error", "GLB 檢查失敗"),
                    success=False,
                    metadata={"error_code": res.get("error_code"), "structured": res},
                )
            msg = (
                f"GLB QA {'通過' if res['budget_passed'] else '未通過'}｜"
                f"三角形：{res['triangle_count']}｜材質：{res['material_count']}｜"
                f"骨骼：{res['bone_count']}｜大小：{res['file_size_mb']} MB"
            )
            return ToolResult(
                tool_name="glb_inspect",
                content=msg,
                success=True,
                metadata={"structured": res},
            )


if not ToolRegistry.contains("blender_glb_export"):

    @ToolRegistry.register("blender_glb_export")
    class BlenderGlbExportTool(BaseTool):
        tool_id = "blender_glb_export"
        is_local = True

        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="blender_glb_export",
                description="Export a game-ready .glb asset via headless Blender and run QA inspection.",
                parameters={
                    "type": "object",
                    "properties": {
                        "scene_name": {"type": "string"},
                        "template": {
                            "type": "string",
                            "enum": ["product_turntable", "simple_room", "abstract_sculpture"],
                        },
                        "draco": {"type": "boolean"},
                        "render_turntable": {"type": "boolean"},
                        "backend": {"type": "string", "enum": ["auto", "rust", "blender"]},
                    },
                },
                category="3d",
                safety_level="reversible",
                strict_schema=True,
            )

        def execute(self, **params: Any) -> ToolResult:
            res = export_glb_with_blender(
                scene_name=str(params.get("scene_name") or "myjarvis_asset"),
                template=str(params.get("template") or "product_turntable"),
                draco=bool(params.get("draco", False)),
                render_turntable=bool(params.get("render_turntable", False)),
                backend=str(params.get("backend") or "auto"),
            )
            if not res.get("ok"):
                return ToolResult(
                    tool_name="blender_glb_export",
                    content=res.get("error", "GLB 匯出失敗"),
                    success=False,
                    metadata={"error_code": res.get("error_code"), "structured": res},
                )
            qa = res["qa"]
            return ToolResult(
                tool_name="blender_glb_export",
                content=f"已匯出 GLB：{res['glb_path']}（三角形 {qa.get('triangle_count', 0)}）",
                success=True,
                metadata={"structured": res},
            )


__all__ = ["export_glb_with_blender", "inspect_glb"]
