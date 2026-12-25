"""MAP-02/03/04: Game map .glb generator, level audit, character scale check, and MapBible staging handoff."""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from myjarvis.core.registry import ToolRegistry
from myjarvis.core.types import ToolResult
from myjarvis.jarvis_desktop.blender_glb_skill import inspect_glb
from myjarvis.jarvis_desktop.blender_skill import resolve_safe_output_dir
from myjarvis.jarvis_desktop.config import assert_not_forbidden_drive, load_config, resolve_path
from myjarvis.jarvis_desktop.constraints import detect_blender
from myjarvis.jarvis_desktop.file_access import check_access
from myjarvis.jarvis_desktop.mapbible_contract import BIOME_IDS, MAPBIBLE_CONTRACT_VERSION, validate_mapbible_bundle
from myjarvis.tools._stubs import BaseTool, ToolSpec

MAP_RUNNER_SCRIPT = Path(__file__).resolve().with_name("blender_map_runner.py")
_DEFAULT_MAP_STAGING = Path.home() / ".openjarvis" / "mapbible_exports"
_DEFAULT_HANDOFF_JOURNAL = Path.home() / ".openjarvis" / "mapbible_handoff_journal"


class GameMapSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    map_id: str = Field(default="cyber_blockout_01", pattern=r"^[a-z0-9][a-z0-9_-]{0,47}$")
    biome: Literal["urban", "forest", "desert", "ruins", "cyber", "interior", "coastal", "mountain"] = "cyber"
    chunk_size_m: float = Field(default=32.0, ge=8.0, le=256.0)
    grid_chunks: tuple[int, int] = (2, 2)
    terrain_seed: int = 42
    elevation_max_m: float = Field(default=4.0, ge=0.0, le=32.0)
    zone_count: int = Field(default=4, ge=1, le=12)
    prop_count: int = Field(default=12, ge=0, le=60)
    lighting_mood: Literal["day", "dusk", "night", "overcast"] = "day"
    render_previews: bool = True
    save_blend: bool = False
    backend: Literal["auto", "rust", "blender"] = "auto"
    output_dir: Optional[str] = None

    def model_post_init(self, __context: Any) -> None:
        if not (1 <= int(self.grid_chunks[0]) <= 16 and 1 <= int(self.grid_chunks[1]) <= 16):
            raise ValueError("grid_chunks must be between 1 and 16")


def _run_map_blender(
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
        str(MAP_RUNNER_SCRIPT),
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
            return False, "cancelled", "地圖生成已取消"
        if time.monotonic() >= deadline:
            proc.terminate()
            return False, "timeout", f"Blender 地圖生成逾時（>{timeout_seconds:.0f}s）"
        time.sleep(0.1)
    stdout_txt, stderr_txt = proc.communicate()
    if proc.returncode != 0:
        return False, "blender_failed", (stderr_txt or stdout_txt or "Blender 執行失敗").strip()[-500:]
    return True, "", stdout_txt


def create_game_map(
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
        spec = GameMapSpec.model_validate(spec_dict)
    except Exception as exc:
        return {"ok": False, "error_code": "invalid_spec", "error": f"地圖規格驗證失敗：{exc}"}

    try:
        out_dir = resolve_safe_output_dir(
            spec.output_dir,
            spec.map_id,
            cfg,
            managed_root=managed_root or _DEFAULT_MAP_STAGING,
        )
    except Exception as exc:
        return {"ok": False, "error_code": "unsafe_output_dir", "error": str(exc)}

    blend_path = out_dir / f"{spec.map_id}.blend"
    glb_path = out_dir / f"{spec.map_id}.glb"
    collider_path = out_dir / f"{spec.map_id}_collider.glb"
    minimap_path = out_dir / f"{spec.map_id}_minimap.png"
    eyelevel_path = out_dir / f"{spec.map_id}_eyelevel.png"
    manifest_path = out_dir / "map_manifest.json"
    spec_path = out_dir / "map_spec.json"

    payload = spec.model_dump()
    payload.update(
        {
            "mode": "generate_map",
            "blend_path": str(blend_path),
            "glb_path": str(glb_path),
            "collider_path": str(collider_path),
            "minimap_path": str(minimap_path),
            "eyelevel_path": str(eyelevel_path),
        }
    )
    spec_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    from myjarvis.jarvis_desktop.rust_3d_backend import detect_rust_3d, run_rust_3d

    use_rust = spec.backend == "rust" or (
        spec.backend == "auto"
        and not spec.save_blend
        and detect_rust_3d(cfg).get("installed")
    )
    engine_used = "rust" if use_rust else "blender"
    if use_rust:
        ok, err_code, detail_obj = run_rust_3d(
            "game-map",
            spec_path,
            cfg=cfg,
            timeout_seconds=min(30.0, float(timeout_seconds)),
            cancel_event=cancel_event,
        )
        if not ok:
            return {"ok": False, "error_code": err_code, "error": detail_obj.get("error", "Rust 地圖生成失敗")}
    else:
        ok, err_code, detail = _run_map_blender(
            spec_path, cfg=cfg, timeout_seconds=timeout_seconds, cancel_event=cancel_event
        )
        if not ok:
            return {"ok": False, "error_code": err_code, "error": detail}
    if not glb_path.is_file() or not collider_path.is_file():
        return {"ok": False, "error_code": "missing_output", "error": "未產生完整地圖或碰撞體 .glb"}

    max_x = spec.grid_chunks[0] * spec.chunk_size_m
    max_z = spec.grid_chunks[1] * spec.chunk_size_m
    markers = [
        {"id": "spawn_main", "type": "player_spawn", "position": [round(max_x * 0.12, 2), 0.5, round(max_z * 0.5, 2)]},
        {"id": "obj_main", "type": "objective", "position": [round(max_x * 0.88, 2), 0.5, round(max_z * 0.5, 2)]},
        {"id": "poi_center", "type": "poi", "position": [round(max_x * 0.5, 2), 0.5, round(max_z * 0.5, 2)]},
    ]
    manifest = {
        "contract_version": MAPBIBLE_CONTRACT_VERSION,
        "map_id": spec.map_id,
        "coordinate_system": "y_up_meters",
        "biome": spec.biome,
        "chunk_size_m": spec.chunk_size_m,
        "grid_chunks": list(spec.grid_chunks),
        "lighting_mood": spec.lighting_mood,
        "markers": markers,
        "assets": [
            {"filename": glb_path.name, "path": glb_path.name, "pivot": "origin", "scale_m": 1.0, "role": "map"},
            {"filename": collider_path.name, "path": collider_path.name, "pivot": "origin", "scale_m": 1.0, "role": "collider"},
        ],
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    contract = validate_mapbible_bundle(manifest_path)
    return {
        "ok": bool(contract.get("ok")),
        "engine": engine_used,
        "map_id": spec.map_id,
        "staging_dir": str(out_dir),
        "manifest_path": str(manifest_path),
        "blend_path": str(blend_path) if blend_path.is_file() else None,
        "glb_path": str(glb_path),
        "collider_path": str(collider_path),
        "minimap_path": str(minimap_path) if minimap_path.is_file() else None,
        "eyelevel_path": str(eyelevel_path) if eyelevel_path.is_file() else None,
        "contract": contract,
        "elapsed_ms": round((time.monotonic() - t0) * 1000),
    }


def audit_mapbible_level(
    manifest_path: str | Path,
    *,
    max_triangles: int = 150_000,
    max_materials: int = 24,
) -> dict[str, Any]:
    """Audit a MapBible staging bundle for contract compliance, reachability, colliders, and budgets."""
    contract = validate_mapbible_bundle(
        manifest_path, max_triangles=max_triangles, max_materials=max_materials
    )
    if not contract.get("ok"):
        return {
            "ok": False,
            "passed": False,
            "contract": contract,
            "reachability": {"ok": False},
            "collider_ok": False,
            "errors": contract.get("errors", []),
        }

    p = Path(manifest_path).expanduser()
    data = json.loads(p.read_text(encoding="utf-8"))
    markers = data.get("markers", [])
    spawns = [m for m in markers if m.get("type") == "player_spawn"]
    objectives = [m for m in markers if m.get("type") in ("objective", "extract", "poi")]

    reach_dist = 0.0
    reach_ok = bool(spawns)
    if spawns and objectives:
        s_pos = spawns[0]["position"]
        o_pos = objectives[0]["position"]
        reach_dist = round(
            math.sqrt(sum((float(s_pos[i]) - float(o_pos[i])) ** 2 for i in range(3))), 2
        )
        reach_ok = reach_dist >= 2.0

    assets = data.get("assets", [])
    collider_ok = any("collider" in str(a.get("filename", "")).lower() for a in assets)
    total_tris = sum(int(r.get("triangle_count", 0)) for r in contract.get("asset_reports", []))

    warnings: list[str] = []
    if not collider_ok:
        warnings.append("未發現獨立碰撞代理 (_collider.glb)")

    return {
        "ok": True,
        "passed": bool(contract["ok"] and reach_ok),
        "map_id": contract.get("map_id", ""),
        "contract": contract,
        "reachability": {"ok": reach_ok, "spawn_to_objective_m": reach_dist},
        "collider_ok": collider_ok,
        "total_triangles": total_tris,
        "warnings": warnings,
        "errors": [],
    }


def check_character_in_map_scale(
    character_glb: str | Path,
    map_glb: str | Path,
    *,
    cfg: dict[str, Any] | None = None,
    timeout_seconds: float = 90.0,
    cancel_event: threading.Event | None = None,
    managed_root: Path | None = None,
) -> dict[str, Any]:
    """Verify character vs map scale bounds and optionally render a verification shot."""
    cfg = cfg or load_config()
    c_qa = inspect_glb(character_glb, require_uvs=False)
    m_qa = inspect_glb(map_glb, require_uvs=False)
    if not c_qa.get("ok") or not m_qa.get("ok"):
        return {
            "ok": False,
            "error_code": "invalid_glb",
            "error": c_qa.get("error") or m_qa.get("error") or "GLB 檢查失敗",
        }

    char_h = float(c_qa["bounding_box_m"]["size"][1])
    map_w = float(m_qa["bounding_box_m"]["size"][0])
    scale_ok = 0.8 <= char_h <= 3.2 and map_w >= char_h * 2.0

    preview_path: str | None = None
    if detect_blender(cfg).get("installed"):
        out_dir = resolve_safe_output_dir(
            None, "scale_check", cfg, managed_root=managed_root or _DEFAULT_MAP_STAGING
        )
        prev = out_dir / "scale_check_preview.png"
        spec_path = out_dir / "scale_spec.json"
        spec_path.write_text(
            json.dumps(
                {
                    "mode": "scale_check",
                    "character_glb": str(Path(character_glb).resolve()),
                    "map_glb": str(Path(map_glb).resolve()),
                    "preview_path": str(prev),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        ok, _, _ = _run_map_blender(
            spec_path, cfg=cfg, timeout_seconds=timeout_seconds, cancel_event=cancel_event
        )
        if ok and prev.is_file():
            preview_path = str(prev)

    return {
        "ok": True,
        "scale_ok": scale_ok,
        "character_height_m": round(char_h, 3),
        "map_width_m": round(map_w, 3),
        "preview_path": preview_path,
    }


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def plan_or_execute_mapbible_handoff(
    manifest_path: str | Path,
    target_dir: str | Path,
    *,
    approved: bool = False,
    cfg: dict[str, Any] | None = None,
    journal_dir: Path | None = None,
) -> dict[str, Any]:
    """Preview or execute approval-gated promotion from staging to a MapBible folder."""
    cfg = cfg or load_config()
    if ".." in Path(target_dir).parts:
        return {"ok": False, "error_code": "path_traversal", "error": "拒絕路徑穿越：target_dir 不可包含 '..'"}

    dest_root = resolve_path(target_dir)
    try:
        assert_not_forbidden_drive(dest_root, cfg)
    except ValueError as exc:
        return {"ok": False, "error_code": "forbidden_drive", "error": str(exc)}

    allowed, msg = check_access(dest_root, "write", cfg)
    if not allowed:
        return {"ok": False, "error_code": "permission_denied", "error": msg}

    audit = audit_mapbible_level(manifest_path)
    if not audit.get("passed"):
        return {
            "ok": False,
            "error_code": "audit_failed",
            "error": "MapBible 關卡審計未通過，禁止匯出。",
            "audit": audit,
        }

    src_manifest = resolve_path(manifest_path)
    src_dir = src_manifest.parent
    data = json.loads(src_manifest.read_text(encoding="utf-8"))
    files_to_copy = [src_manifest]
    for a in data.get("assets", []):
        ap = src_dir / str(a.get("path") or a.get("filename"))
        if ap.is_file():
            files_to_copy.append(ap)

    plan_items = [
        {
            "src": str(f),
            "dst": str(dest_root / f.name),
            "sha256": _sha256(f),
            "exists": (dest_root / f.name).exists(),
        }
        for f in files_to_copy
    ]

    if not approved:
        return {
            "ok": False,
            "status": "confirm_required",
            "error_code": "approval_required",
            "target_dir": str(dest_root),
            "items": plan_items,
            "error": f"即將複製 {len(plan_items)} 個已驗證檔案到 {dest_root}，請確認執行。",
        }

    handoff_id = uuid.uuid4().hex[:10]
    j_root = (journal_dir or _DEFAULT_HANDOFF_JOURNAL) / handoff_id
    j_root.mkdir(parents=True, exist_ok=True)
    dest_root.mkdir(parents=True, exist_ok=True)

    journal_entries: list[dict[str, Any]] = []
    for item in plan_items:
        src_p = Path(item["src"])
        dst_p = Path(item["dst"])
        backup_p = None
        if dst_p.exists():
            backup_p = j_root / dst_p.name
            shutil.copy2(dst_p, backup_p)
        shutil.copy2(src_p, dst_p)
        journal_entries.append(
            {"dst": str(dst_p), "backup": str(backup_p) if backup_p else ""}
        )

    journal_file = j_root / "handoff.json"
    journal_file.write_text(
        json.dumps({"handoff_id": handoff_id, "entries": journal_entries}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {
        "ok": True,
        "handoff_id": handoff_id,
        "target_dir": str(dest_root),
        "copied_count": len(journal_entries),
        "journal_path": str(journal_file),
    }


def undo_mapbible_handoff(
    handoff_id: str,
    *,
    journal_dir: Path | None = None,
) -> dict[str, Any]:
    j_file = (journal_dir or _DEFAULT_HANDOFF_JOURNAL) / handoff_id / "handoff.json"
    if not j_file.is_file():
        return {"ok": False, "error_code": "not_found", "error": f"找不到還原紀錄：{handoff_id}"}
    data = json.loads(j_file.read_text(encoding="utf-8"))
    restored = 0
    for entry in reversed(data.get("entries", [])):
        dst_p = Path(entry["dst"])
        backup = entry.get("backup")
        if backup and Path(backup).is_file():
            shutil.copy2(backup, dst_p)
            restored += 1
        elif dst_p.exists():
            dst_p.unlink()
            restored += 1
    return {"ok": True, "handoff_id": handoff_id, "restored": restored}


def create_mapbible_biome_kit(
    spec_dict: dict[str, Any],
    *,
    cfg: dict[str, Any] | None = None,
    timeout_seconds: float = 120.0,
    cancel_event: threading.Event | None = None,
    managed_root: Path | None = None,
) -> dict[str, Any]:
    """Compose seamless PBR texture (optional) + themed prop kit .glb + glb-inspect QA."""
    t0 = time.monotonic()
    cfg = cfg or load_config()
    biome = str(spec_dict.get("biome") or "cyber").strip().lower()
    if biome not in BIOME_IDS:
        return {
            "ok": False,
            "error_code": "invalid_biome",
            "error": f"不支援的 Biome：{biome}（可用：{', '.join(BIOME_IDS)}）",
        }
    kit_name = str(spec_dict.get("kit_name") or f"{biome}_prop_kit").strip().lower()
    if not kit_name or not all(c.isalnum() or c in "_-" for c in kit_name):
        return {"ok": False, "error_code": "invalid_kit_name", "error": "kit_name 格式無效"}

    backend = str(spec_dict.get("backend") or "auto").strip().lower()
    if backend not in ("auto", "rust", "blender"):
        backend = "auto"
    generate_texture = bool(spec_dict.get("generate_texture", False))
    texture_prompt = str(
        spec_dict.get("texture_prompt") or f"seamless PBR {biome} environment surface texture"
    ).strip()

    try:
        out_dir = resolve_safe_output_dir(
            spec_dict.get("output_dir"),
            kit_name,
            cfg,
            managed_root=managed_root or _DEFAULT_MAP_STAGING,
        )
    except Exception as exc:
        return {"ok": False, "error_code": "invalid_output_dir", "error": str(exc)}

    texture_info: dict[str, Any] = {"requested": generate_texture, "generated": False}
    if generate_texture:
        try:
            from myjarvis.jarvis_desktop.local_media_skill import generate_local_texture

            tex_res = generate_local_texture(
                {"prompt": texture_prompt, "output_dir": str(out_dir / "textures")},
                cfg=cfg,
            )
            texture_info = {
                "requested": True,
                "generated": bool(tex_res.get("ok")),
                "prompt": texture_prompt,
                "result": tex_res,
            }
        except Exception as exc:
            texture_info = {
                "requested": True,
                "generated": False,
                "prompt": texture_prompt,
                "error": str(exc),
            }

    from myjarvis.jarvis_desktop.blender_glb_skill import export_glb_with_blender

    tmpl_map = {
        "urban": "simple_room",
        "interior": "simple_room",
        "cyber": "product_turntable",
    }
    template = tmpl_map.get(biome, "abstract_sculpture")
    glb_res = export_glb_with_blender(
        scene_name=kit_name,
        template=template,
        managed_root=out_dir,
        backend=backend,
        cfg=cfg,
        timeout_seconds=timeout_seconds,
        cancel_event=cancel_event,
    )
    if not glb_res.get("ok"):
        return {
            "ok": False,
            "error_code": glb_res.get("error_code", "glb_export_failed"),
            "error": glb_res.get("error", "Biome kit .glb 生成失敗"),
            "texture": texture_info,
        }

    qa = inspect_glb(glb_res["glb_path"])
    manifest = {
        "contract_version": MAPBIBLE_CONTRACT_VERSION,
        "biome": biome,
        "kit_name": kit_name,
        "engine": glb_res.get("engine", backend),
        "glb_path": glb_res["glb_path"],
        "texture": texture_info,
        "qa": qa,
    }
    manifest_path = out_dir / "biome_kit_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "ok": True,
        "biome": biome,
        "kit_name": kit_name,
        "engine": glb_res.get("engine", backend),
        "glb_path": glb_res["glb_path"],
        "manifest_path": str(manifest_path),
        "texture": texture_info,
        "qa": qa,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000),
    }


def assemble_mapbible_scene(
    spec_dict: dict[str, Any],
    *,
    cfg: dict[str, Any] | None = None,
    managed_root: Path | None = None,
) -> dict[str, Any]:
    """Assemble a MapBible map .glb + character .glb + biome prop kit into a unified scene manifest."""
    cfg = cfg or load_config()
    map_manifest_path = Path(str(spec_dict.get("map_manifest_path") or "")).expanduser()
    if not map_manifest_path.is_file():
        return {"ok": False, "error_code": "map_manifest_not_found", "error": f"找不到 map_manifest.json：{map_manifest_path}"}

    try:
        map_data = json.loads(map_manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "error_code": "invalid_manifest", "error": f"讀取 map_manifest.json 失敗：{exc}"}

    map_glb = str(map_data.get("glb_path") or "").strip()
    if not map_glb and isinstance(map_data.get("assets"), list):
        for item in map_data["assets"]:
            if isinstance(item, dict) and str(item.get("path", "")).lower().endswith(".glb") and "collider" not in str(item.get("role", "")).lower():
                map_glb = str(item["path"]).strip()
                break
    if not map_glb:
        for cand in sorted(map_manifest_path.parent.glob("*.glb")):
            if "collider" not in cand.name.lower():
                map_glb = str(cand)
                break
    if map_glb and not Path(map_glb).is_absolute():
        map_glb = str((map_manifest_path.parent / map_glb).resolve())
    if not map_glb or not Path(map_glb).is_file():
        return {"ok": False, "error_code": "map_glb_not_found", "error": "map_manifest.json 缺少有效的 glb_path"}

    scene_name = str(spec_dict.get("scene_name") or f"{map_data.get('map_id', 'scene')}_assembled").strip()
    out_dir = resolve_safe_output_dir(
        spec_dict.get("output_dir"),
        scene_name,
        cfg,
        managed_root=managed_root or _DEFAULT_MAP_STAGING,
    )

    placements: list[dict[str, Any]] = [
        {"role": "terrain_map", "glb_path": map_glb, "position": [0.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0]}
    ]
    spawns = map_data.get("spawns") or [{"position": [0.0, 0.0, 0.0]}]
    pois = map_data.get("pois") or []

    char_glb = str(spec_dict.get("character_glb") or "").strip()
    if char_glb and Path(char_glb).is_file():
        sp0 = spawns[0].get("position", [0.0, 0.0, 0.0]) if isinstance(spawns[0], dict) else [0.0, 0.0, 0.0]
        placements.append({"role": "player_character", "glb_path": char_glb, "position": sp0, "rotation_deg": [0.0, 0.0, 0.0]})

    kit_manifest_raw = str(spec_dict.get("biome_kit_manifest_path") or "").strip()
    if kit_manifest_raw and Path(kit_manifest_raw).is_file():
        kit_data = json.loads(Path(kit_manifest_raw).read_text(encoding="utf-8"))
        kit_glb = str(kit_data.get("glb_path") or "").strip()
        if kit_glb and Path(kit_glb).is_file():
            targets = pois if pois else [{"position": [4.0, 0.0, 4.0]}]
            for idx, poi in enumerate(targets[:6]):
                pos = poi.get("position", [4.0 * (idx + 1), 0.0, 0.0]) if isinstance(poi, dict) else [4.0 * (idx + 1), 0.0, 0.0]
                placements.append({"role": f"biome_prop_{idx + 1}", "glb_path": kit_glb, "position": pos, "rotation_deg": [0.0, float((idx * 45) % 360), 0.0]})

    assembled = {
        "contract_version": MAPBIBLE_CONTRACT_VERSION,
        "scene_name": scene_name,
        "map_id": map_data.get("map_id", ""),
        "biome": map_data.get("biome", ""),
        "glb_path": map_glb,
        "placements": placements,
    }
    out_manifest = out_dir / "assembled_scene_manifest.json"
    out_manifest.write_text(json.dumps(assembled, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "ok": True,
        "scene_name": scene_name,
        "glb_path": map_glb,
        "manifest_path": str(out_manifest),
        "placement_count": len(placements),
        "placements": placements,
    }


def _register_mapbible_tools() -> None:
    if not ToolRegistry.contains("game_map_create"):

        @ToolRegistry.register("game_map_create")
        class GameMapCreateTool(BaseTool):
            tool_id = "game_map_create"
            is_local = True
            supports_cancellation = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="game_map_create",
                    description="Create a playable-scale game map .glb, collider, and map_manifest.json in staging.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "map_id": {"type": "string"},
                            "biome": {"type": "string", "enum": list(BIOME_IDS)},
                            "chunk_size_m": {"type": "number", "minimum": 8, "maximum": 256},
                            "render_previews": {"type": "boolean"},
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
                res = create_game_map(params, cancel_event=ev)
                return ToolResult(
                    tool_name="game_map_create",
                    content=(
                        f"已建立遊戲地圖：{res.get('glb_path')}（Manifest：{res.get('manifest_path')}）"
                        if res.get("ok")
                        else str(res.get("error", "地圖建立失敗"))
                    ),
                    success=bool(res.get("ok")),
                    metadata={"structured": res, "error_code": res.get("error_code", "")},
                )

    if not ToolRegistry.contains("mapbible_level_audit"):

        @ToolRegistry.register("mapbible_level_audit")
        class MapBibleLevelAuditTool(BaseTool):
            tool_id = "mapbible_level_audit"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="mapbible_level_audit",
                    description="Audit a MapBible map_manifest.json for contract, reachability, colliders, and budgets.",
                    parameters={
                        "type": "object",
                        "properties": {"manifest_path": {"type": "string", "minLength": 1}},
                        "required": ["manifest_path"],
                    },
                    category="3d",
                    safety_level="read_only",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                res = audit_mapbible_level(params["manifest_path"])
                ok = bool(res.get("ok") and res.get("passed"))
                return ToolResult(
                    tool_name="mapbible_level_audit",
                    content=f"關卡審計{'通過' if ok else '未通過'}（{res.get('map_id', '')}）",
                    success=ok,
                    metadata={"structured": res},
                )

    if not ToolRegistry.contains("character_in_map_scale_check"):

        @ToolRegistry.register("character_in_map_scale_check")
        class CharacterInMapScaleCheckTool(BaseTool):
            tool_id = "character_in_map_scale_check"
            is_local = True
            supports_cancellation = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="character_in_map_scale_check",
                    description="Verify character .glb vs map .glb scale proportions and render verification shot.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "character_glb": {"type": "string", "minLength": 1},
                            "map_glb": {"type": "string", "minLength": 1},
                        },
                        "required": ["character_glb", "map_glb"],
                    },
                    category="3d",
                    safety_level="reversible",
                    timeout_seconds=90.0,
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                ev = params.pop("_cancel_event", None)
                res = check_character_in_map_scale(
                    params["character_glb"], params["map_glb"], cancel_event=ev
                )
                ok = bool(res.get("ok") and res.get("scale_ok"))
                return ToolResult(
                    tool_name="character_in_map_scale_check",
                    content=f"角色／地圖比例檢查：{'正常' if ok else '異常'}（角色高 {res.get('character_height_m', 0)}m）",
                    success=ok,
                    metadata={"structured": res},
                )

    if not ToolRegistry.contains("mapbible_staging_export"):

        @ToolRegistry.register("mapbible_staging_export")
        class MapBibleStagingExportTool(BaseTool):
            tool_id = "mapbible_staging_export"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="mapbible_staging_export",
                    description="Approval-gated promotion of validated staging map bundles into a target directory.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "manifest_path": {"type": "string", "minLength": 1},
                            "target_dir": {"type": "string", "minLength": 1},
                            "approved": {"type": "boolean"},
                        },
                        "required": ["manifest_path", "target_dir"],
                    },
                    category="3d",
                    safety_level="approval_gated",
                    requires_confirmation=True,
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                res = plan_or_execute_mapbible_handoff(
                    params["manifest_path"],
                    params["target_dir"],
                    approved=bool(params.get("approved", False)),
                )
                return ToolResult(
                    tool_name="mapbible_staging_export",
                    content=(
                        f"已匯出 {res.get('copied_count', 0)} 個檔案到 {res.get('target_dir')}"
                        if res.get("ok")
                        else str(res.get("error", "需要批核"))
                    ),
                    success=bool(res.get("ok")),
                    metadata={"structured": res, "error_code": res.get("error_code", "")},
                )


    if not ToolRegistry.contains("mapbible_biome_kit"):

        @ToolRegistry.register("mapbible_biome_kit")
        class MapBibleBiomeKitTool(BaseTool):
            tool_id = "mapbible_biome_kit"
            is_local = True
            supports_cancellation = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="mapbible_biome_kit",
                    description="Build a themed MapBible biome prop kit .glb (with optional PBR texture) and run glb-inspect QA.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "biome": {"type": "string", "enum": list(BIOME_IDS)},
                            "kit_name": {"type": "string"},
                            "backend": {"type": "string", "enum": ["auto", "rust", "blender"]},
                            "generate_texture": {"type": "boolean"},
                            "texture_prompt": {"type": "string"},
                        },
                    },
                    category="3d",
                    safety_level="reversible",
                    timeout_seconds=120.0,
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                ev = params.pop("_cancel_event", None)
                res = create_mapbible_biome_kit(params, cancel_event=ev)
                return ToolResult(
                    tool_name="mapbible_biome_kit",
                    content=(
                        f"已建立 Biome Kit：{res.get('glb_path')}（Manifest：{res.get('manifest_path')}）"
                        if res.get("ok")
                        else str(res.get("error", "Biome Kit 建立失敗"))
                    ),
                    success=bool(res.get("ok")),
                    metadata={"structured": res, "error_code": res.get("error_code", "")},
                )


    if not ToolRegistry.contains("mapbible_scene_assemble"):

        @ToolRegistry.register("mapbible_scene_assemble")
        class MapBibleSceneAssembleTool(BaseTool):
            tool_id = "mapbible_scene_assemble"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="mapbible_scene_assemble",
                    description="Assemble a MapBible map .glb, character .glb, and biome prop kit into a unified scene manifest.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "map_manifest_path": {"type": "string", "minLength": 1},
                            "character_glb": {"type": "string"},
                            "biome_kit_manifest_path": {"type": "string"},
                            "scene_name": {"type": "string"},
                        },
                        "required": ["map_manifest_path"],
                    },
                    category="3d",
                    safety_level="reversible",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                res = assemble_mapbible_scene(params)
                return ToolResult(
                    tool_name="mapbible_scene_assemble",
                    content=(
                        f"已組裝 3D 場景（共 {res.get('placement_count', 0)} 個物件）：{res.get('manifest_path')}"
                        if res.get("ok")
                        else str(res.get("error", "場景組裝失敗"))
                    ),
                    success=bool(res.get("ok")),
                    metadata={"structured": res, "error_code": res.get("error_code", "")},
                )


_register_mapbible_tools()

__all__ = [
    "GameMapSpec",
    "assemble_mapbible_scene",
    "audit_mapbible_level",
    "check_character_in_map_scale",
    "create_game_map",
    "create_mapbible_biome_kit",
    "plan_or_execute_mapbible_handoff",
    "undo_mapbible_handoff",
]
