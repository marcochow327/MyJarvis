"""Native Rust 3D fast-path backend (`ultron-3d`) + Blender compatibility & benchmark helpers."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from myjarvis.jarvis_desktop.config import PROJECT_ROOT, load_config, resolve_path
from myjarvis.jarvis_desktop.constraints import detect_blender


def detect_rust_3d(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Detect compiled `ultron-3d` binary without triggering any build or network access."""
    cfg = cfg or load_config()
    candidates: list[str] = []

    configured = str(cfg.get("rust_3d", {}).get("executable", "") or "").strip()
    if configured:
        p = resolve_path(configured)
        if p.is_file():
            candidates.append(str(p))

    for rel in (
        PROJECT_ROOT / "rust" / "target" / "release" / "ultron-3d.exe",
        PROJECT_ROOT / "rust" / "target" / "debug" / "ultron-3d.exe",
    ):
        if rel.is_file() and str(rel) not in candidates:
            candidates.append(str(rel))

    which_exe = shutil.which("ultron-3d")
    if which_exe and which_exe not in candidates:
        candidates.append(which_exe)

    if not candidates:
        return {
            "installed": False,
            "executable": "",
            "version": "",
            "error": "ultron-3d binary not found in rust/target/release or PATH.",
        }

    exe = candidates[0]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        out = subprocess.check_output(
            [exe, "--version"],
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5.0,
            creationflags=flags,
        ).strip()
        return {
            "installed": True,
            "executable": exe,
            "version": out.splitlines()[0].strip() if out else "unknown",
            "error": "",
        }
    except Exception as exc:
        return {
            "installed": True,
            "executable": exe,
            "version": "unknown",
            "error": f"Failed to query ultron-3d version: {exc}",
        }


def run_rust_3d(
    subcommand: str,
    spec_path: Path,
    *,
    cfg: dict[str, Any] | None = None,
    timeout_seconds: float = 30.0,
    cancel_event: threading.Event | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """Execute `ultron-3d <subcommand> --spec <spec_path>` and parse JSON stdout."""
    info = detect_rust_3d(cfg)
    if not info.get("installed"):
        return False, "rust_3d_missing", {"error": info.get("error") or "未偵測到 ultron-3d"}

    cmd = [str(info["executable"]), subcommand, "--spec", str(spec_path)]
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
    deadline = time.monotonic() + max(5.0, float(timeout_seconds))
    while proc.poll() is None:
        if cancel_event is not None and cancel_event.is_set():
            proc.terminate()
            return False, "cancelled", {"error": "Rust 3D 任務已取消"}
        if time.monotonic() >= deadline:
            proc.terminate()
            return False, "timeout", {"error": f"Rust 3D 逾時（>{timeout_seconds:.0f}s）"}
        time.sleep(0.01)

    stdout_txt, stderr_txt = proc.communicate()
    if proc.returncode != 0:
        return (
            False,
            "rust_3d_failed",
            {"error": (stderr_txt or stdout_txt or "ultron-3d 執行失敗").strip()[-500:]},
        )

    try:
        parsed = json.loads((stdout_txt or "").strip().splitlines()[-1])
        return True, "", parsed
    except Exception:
        return True, "", {"ok": True, "raw": stdout_txt}


def verify_glb_blender_import(
    glb_path: str | Path,
    *,
    expect_armature: bool = False,
    cfg: dict[str, Any] | None = None,
    timeout_seconds: float = 45.0,
) -> dict[str, Any]:
    """Verify a .glb file imports cleanly into headless Blender 5.3."""
    blender = detect_blender(cfg)
    if not blender.get("installed"):
        return {"ok": False, "error_code": "blender_missing", "error": "Blender not installed"}

    p = str(Path(glb_path).resolve()).replace("\\", "/")
    expr = (
        "import bpy, json; "
        "bpy.ops.wm.read_factory_settings(use_empty=True); "
        f"bpy.ops.import_scene.gltf(filepath='{p}'); "
        "meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']; "
        "arms = [o for o in bpy.context.scene.objects if o.type == 'ARMATURE']; "
        "print('BLENDER_IMPORT_JSON:' + json.dumps({'meshes': len(meshes), 'armatures': len(arms), 'actions': len(bpy.data.actions)}))"
    )
    cmd = [
        str(blender["executable"]),
        "--background",
        "--factory-startup",
        "--python-expr",
        expr,
    ]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_seconds,
        creationflags=flags,
        check=False,
    )
    if proc.returncode != 0:
        return {"ok": False, "error": (proc.stderr or proc.stdout)[-400:]}
    for line in (proc.stdout or "").splitlines():
        if line.startswith("BLENDER_IMPORT_JSON:"):
            data = json.loads(line.split("BLENDER_IMPORT_JSON:", 1)[1])
            ok = data.get("meshes", 0) >= 1 and (not expect_armature or data.get("armatures", 0) >= 1)
            return {"ok": ok, **data}
    return {"ok": False, "error": "Missing BLENDER_IMPORT_JSON output"}


def benchmark_rust_vs_blender(
    output_root: str | Path | None = None,
    *,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run real head-to-head timing comparisons between Rust `ultron-3d` and headless Blender 5.3."""
    from myjarvis.jarvis_desktop.blender_character_skill import (
        bake_glb_lods_and_collider,
        create_character_glb,
    )
    from myjarvis.jarvis_desktop.blender_glb_skill import export_glb_with_blender
    from myjarvis.jarvis_desktop.mapbible_skills import create_game_map

    cfg = cfg or load_config()
    if not detect_rust_3d(cfg).get("installed"):
        return {"ok": False, "error": "ultron-3d not installed"}
    if not detect_blender(cfg).get("installed"):
        return {"ok": False, "error": "Blender not installed"}

    tmp_ctx = tempfile.TemporaryDirectory() if output_root is None else None
    root = Path(tmp_ctx.name) if tmp_ctx else Path(output_root)
    try:
        results: dict[str, Any] = {}

        # 1. Procedural GLB export
        t0 = time.perf_counter()
        r_glb = export_glb_with_blender(
            scene_name="bench_orb_rust",
            template="product_turntable",
            managed_root=root / "glb_rust",
            backend="rust",
            cfg=cfg,
        )
        rust_glb_ms = round((time.perf_counter() - t0) * 1000, 1)

        t0 = time.perf_counter()
        b_glb = export_glb_with_blender(
            scene_name="bench_orb_blender",
            template="product_turntable",
            managed_root=root / "glb_blender",
            backend="blender",
            cfg=cfg,
        )
        blender_glb_ms = round((time.perf_counter() - t0) * 1000, 1)
        results["export_glb"] = {
            "rust_ms": rust_glb_ms,
            "blender_ms": blender_glb_ms,
            "speedup_x": round(blender_glb_ms / max(0.1, rust_glb_ms), 1),
            "rust_ok": bool(r_glb.get("ok")),
            "blender_ok": bool(b_glb.get("ok")),
        }

        # 2. Rigged character GLB
        t0 = time.perf_counter()
        r_char = create_character_glb(
            {"character_name": "bench_char_rust", "animations": ["idle", "walk"], "backend": "rust"},
            managed_root=root / "char_rust",
            cfg=cfg,
        )
        rust_char_ms = round((time.perf_counter() - t0) * 1000, 1)

        t0 = time.perf_counter()
        b_char = create_character_glb(
            {"character_name": "bench_char_blender", "animations": ["idle", "walk"], "backend": "blender"},
            managed_root=root / "char_blender",
            cfg=cfg,
        )
        blender_char_ms = round((time.perf_counter() - t0) * 1000, 1)
        results["character_glb"] = {
            "rust_ms": rust_char_ms,
            "blender_ms": blender_char_ms,
            "speedup_x": round(blender_char_ms / max(0.1, rust_char_ms), 1),
            "rust_ok": bool(r_char.get("ok")),
            "blender_ok": bool(b_char.get("ok")),
        }

        # 3. LOD + Collider bake
        t0 = time.perf_counter()
        r_lod = bake_glb_lods_and_collider(
            {"source_path": r_char["glb_path"], "collider_type": "box", "backend": "rust"},
            managed_root=root / "lod_rust",
            cfg=cfg,
        )
        rust_lod_ms = round((time.perf_counter() - t0) * 1000, 1)

        t0 = time.perf_counter()
        b_lod = bake_glb_lods_and_collider(
            {"source_path": r_char["glb_path"], "collider_type": "box", "backend": "blender"},
            managed_root=root / "lod_blender",
            cfg=cfg,
        )
        blender_lod_ms = round((time.perf_counter() - t0) * 1000, 1)
        results["lod_collider"] = {
            "rust_ms": rust_lod_ms,
            "blender_ms": blender_lod_ms,
            "speedup_x": round(blender_lod_ms / max(0.1, rust_lod_ms), 1),
            "rust_ok": bool(r_lod.get("ok")),
            "blender_ok": bool(b_lod.get("ok")),
        }

        # 4. Game map + collider + minimap/eyelevel PNGs
        t0 = time.perf_counter()
        r_map = create_game_map(
            {"map_id": "bench_map_rust", "biome": "cyber", "render_previews": True, "backend": "rust"},
            managed_root=root / "map_rust",
            cfg=cfg,
        )
        rust_map_ms = round((time.perf_counter() - t0) * 1000, 1)

        t0 = time.perf_counter()
        b_map = create_game_map(
            {"map_id": "bench_map_blender", "biome": "cyber", "render_previews": True, "backend": "blender"},
            managed_root=root / "map_blender",
            cfg=cfg,
        )
        blender_map_ms = round((time.perf_counter() - t0) * 1000, 1)
        results["game_map"] = {
            "rust_ms": rust_map_ms,
            "blender_ms": blender_map_ms,
            "speedup_x": round(blender_map_ms / max(0.1, rust_map_ms), 1),
            "rust_ok": bool(r_map.get("ok")),
            "blender_ok": bool(b_map.get("ok")),
        }

        return {"ok": True, "benchmarks": results}
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


__all__ = [
    "benchmark_rust_vs_blender",
    "detect_rust_3d",
    "run_rust_3d",
    "verify_glb_blender_import",
]
