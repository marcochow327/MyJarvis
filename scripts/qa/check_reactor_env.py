"""Read-only ComfyUI-ReActor readiness preflight for MyJarvis wedding-video pilot."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

COMFY_ROOT = Path(r"E:\ComfyUI\ComfyUI")
REACTOR_DIR = COMFY_ROOT / "custom_nodes" / "ComfyUI-ReActor"
INSIGHTFACE_DIR = COMFY_ROOT / "models" / "insightface"
FACERESTORE_DIR = COMFY_ROOT / "models" / "facerestore_models"
PYTHON_CANDIDATES = [
    Path(r"E:\ComfyUI\python_embeded\python.exe"),
    Path(r"E:\ComfyUI\venv\Scripts\python.exe"),
    Path(r"E:\ComfyUI\ComfyUI\.venv\Scripts\python.exe"),
]


def _check_python_imports(py_exe: Path) -> dict[str, Any]:
    if not py_exe.is_file():
        return {"exists": False, "insightface": False, "onnxruntime": False, "cv2": False}
    code = (
        "import importlib.util, json; "
        "mods = ('insightface', 'onnxruntime', 'cv2'); "
        "print(json.dumps({m: importlib.util.find_spec(m) is not None for m in mods}))"
    )
    try:
        out = subprocess.check_output([str(py_exe), "-c", code], text=True, timeout=10).strip()
        data = json.loads(out)
        return {"exists": True, "path": str(py_exe), **data}
    except Exception as exc:
        return {"exists": True, "path": str(py_exe), "error": str(exc)}


def run_preflight() -> dict[str, Any]:
    reactor_ok = REACTOR_DIR.is_dir()
    inswapper_files = (
        [str(p) for p in sorted(INSIGHTFACE_DIR.rglob("*.onnx"))]
        if INSIGHTFACE_DIR.is_dir()
        else []
    )
    facerestore_files = (
        [p.name for p in sorted(FACERESTORE_DIR.iterdir()) if p.is_file()]
        if FACERESTORE_DIR.is_dir()
        else []
    )
    py_results = [_check_python_imports(p) for p in PYTHON_CANDIDATES if p.is_file()]

    ready = bool(
        reactor_ok
        and inswapper_files
        and any(r.get("insightface") and r.get("onnxruntime") for r in py_results)
    )
    return {
        "ready": ready,
        "reactor_dir_exists": reactor_ok,
        "reactor_dir": str(REACTOR_DIR),
        "insightface_models": inswapper_files,
        "facerestore_models": facerestore_files,
        "python_envs": py_results,
        "safety_rules": [
            "小學童臉永遠唔換",
            "已鎖定影片段永不重做",
            "先以 1 段 3.5 秒成人測試鏡驗證",
        ],
    }


def main() -> int:
    report = run_preflight()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
