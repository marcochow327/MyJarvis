"""Read-only local deployment constraints inventory (OFF-02)."""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import psutil

from myjarvis.jarvis_desktop.config import load_config, load_state, resolve_path
from myjarvis.jarvis_desktop.privacy import get_privacy_mode, is_local_only

_QUANT_RE = re.compile(
    r"(?:^|[-_.])(IQ[1-4]_(?:XXS|XS|S|M|L|NL)|Q[2-8]_(?:K(?:_[SML])?|[01])|BF16|F16|FP16|FP8|INT[48])(?:[-_.]|$)",
    re.I,
)


def parse_gguf_quantization(filename: str) -> str:
    """Extract GGUF quantization label from a filename, or 'unknown'."""
    m = _QUANT_RE.search(str(filename or ""))
    return m.group(1).upper() if m else "unknown"


def _blender_version_key(path_str: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", Path(path_str).parent.name)
    return tuple(int(n) for n in nums) if nums else (0,)


def detect_blender(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Detect installed Blender executable and version without installing anything."""
    cfg = cfg or load_config()
    candidates: list[str] = []

    configured = str(cfg.get("blender", {}).get("executable", "") or "").strip()
    if configured:
        p = resolve_path(configured)
        if p.is_file():
            candidates.append(str(p))

    which_exe = shutil.which("blender")
    if which_exe and which_exe not in candidates:
        candidates.append(which_exe)

    for root in (
        Path(r"C:\Program Files\Blender Foundation"),
        Path(r"C:\Program Files (x86)\Blender Foundation"),
    ):
        if root.is_dir():
            found = [str(p) for p in root.glob("Blender */blender.exe") if p.is_file()]
            found.sort(key=_blender_version_key, reverse=True)
            for item in found:
                if item not in candidates:
                    candidates.append(item)

    if not candidates:
        return {
            "installed": False,
            "executable": "",
            "version": "",
            "candidates": [],
            "error": "Blender not found in PATH or standard Blender Foundation directories.",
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
        first_line = out.splitlines()[0].strip() if out else ""
        return {
            "installed": True,
            "executable": exe,
            "version": first_line or "unknown",
            "candidates": candidates,
            "error": "",
        }
    except Exception as exc:
        return {
            "installed": True,
            "executable": exe,
            "version": "unknown",
            "candidates": candidates,
            "error": f"Failed to query Blender version: {exc}",
        }


def _probe_ollama_cli() -> dict[str, Any]:
    exe = shutil.which("ollama")
    if not exe:
        return {"cli_installed": False, "executable": "", "version": "unknown"}
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            [exe, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=3.0,
            creationflags=flags,
            check=False,
        )
        combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        m = re.search(r"(\d+\.\d+\.\d+)", combined)
        return {
            "cli_installed": True,
            "executable": exe,
            "version": m.group(1) if m else (combined.splitlines()[-1] if combined else "unknown"),
        }
    except Exception:
        return {"cli_installed": True, "executable": exe, "version": "unknown"}


def collect_deployment_constraints(
    cfg: dict[str, Any] | None = None,
    *,
    telemetry: Any = None,
    models: Any = None,
    probe_cli: bool = True,
) -> dict[str, Any]:
    """Collect read-only hardware, storage, and local model constraints."""
    cfg = cfg or load_config()
    measured: list[str] = []
    unknown: list[str] = []

    os_info = {
        "system": platform.system(),
        "release": platform.release(),
        "version": platform.version(),
        "machine": platform.machine(),
    }
    measured.append("os")

    cpu_info = {
        "processor": platform.processor() or "unknown",
        "physical_cores": psutil.cpu_count(logical=False),
        "logical_cores": psutil.cpu_count(logical=True),
    }
    measured.append("cpu")

    vm = psutil.virtual_memory()
    ram_info = {
        "total_gb": round(vm.total / (1024**3), 2),
        "available_gb": round(vm.available / (1024**3), 2),
        "percent_used": round(vm.percent, 1),
    }
    measured.append("ram")

    if telemetry is None:
        from myjarvis.jarvis_desktop.telemetry_hub import TelemetryHub

        telemetry = TelemetryHub(cfg)
    gpu_raw = telemetry.query_gpu()
    gpu_detected = bool(gpu_raw.get("vram_total_mib", 0))
    if gpu_detected:
        measured.append("gpu")
    else:
        unknown.append("gpu")

    if models is None:
        from myjarvis.jarvis_desktop.model_manager import ModelManager

        models = ModelManager(cfg)

    models_dir, server_exe = models._locmodel_paths()  # noqa: SLF001
    storage_drives: dict[str, dict[str, Any]] = {}
    candidate_roots = ["C:\\"]
    if models_dir.drive:
        candidate_roots.append(models_dir.drive + "\\")
    for root in dict.fromkeys(candidate_roots):
        try:
            du = psutil.disk_usage(root)
            key = root[0].upper()
            storage_drives[key] = {
                "free_gb": round(du.free / (1024**3), 2),
                "total_gb": round(du.total / (1024**3), 2),
                "percent_used": round(du.percent, 1),
            }
        except OSError:
            continue
    if storage_drives:
        measured.append("storage")
    else:
        unknown.append("storage")

    ggufs = models._scan_locmodel_ggufs(models_dir)  # noqa: SLF001
    locmodel_models = [
        {
            "id": m["id"],
            "name": m["name"],
            "size_gb": m["size_gb"],
            "quantization": parse_gguf_quantization(Path(m["path"]).name),
            "has_mmproj": bool(m.get("mmproj_path")),
        }
        for m in ggufs
    ]
    measured.append("locmodel_models")

    ol_items, _, ol_ok, ol_err = models._query_ollama_models()  # noqa: SLF001
    ollama_cli = _probe_ollama_cli() if probe_cli else {"cli_installed": False, "executable": "", "version": "not_probed"}
    ollama_info = {
        "enabled": bool(cfg.get("ollama", {}).get("enabled", False)),
        "server_reachable": ol_ok,
        "server_error": ol_err,
        "models": [{"id": m["id"], "name": m["name"], "size_gb": m["size_gb"]} for m in ol_items],
        **ollama_cli,
    }
    if ollama_cli.get("version") not in ("unknown", "not_probed"):
        measured.append("ollama_version")
    else:
        unknown.append("ollama_version")

    blender_info = detect_blender(cfg) if probe_cli else {"installed": False, "executable": "", "version": "not_probed", "candidates": [], "error": ""}
    if blender_info.get("installed"):
        measured.append("blender")
    else:
        unknown.append("blender")

    from myjarvis.jarvis_desktop.rust_3d_backend import detect_rust_3d

    rust_3d_info = (
        detect_rust_3d(cfg)
        if probe_cli
        else {"installed": False, "executable": "", "version": "not_probed", "error": ""}
    )
    if rust_3d_info.get("installed"):
        measured.append("rust_3d")
    else:
        unknown.append("rust_3d")

    st = load_state(cfg)
    return {
        "read_only": True,
        "measured_fields": measured,
        "unknown_fields": unknown,
        "os": os_info,
        "python_version": sys.version.split()[0],
        "cpu": cpu_info,
        "ram": ram_info,
        "gpu": gpu_raw,
        "storage": storage_drives,
        "locmodel": {
            "models_dir": str(models_dir),
            "llama_server_exists": server_exe.is_file(),
            "models": locmodel_models,
        },
        "ollama": ollama_info,
        "blender": blender_info,
        "rust_3d": rust_3d_info,
        "configured_defaults": {
            "local_only": is_local_only(cfg),
            "privacy_mode": get_privacy_mode(cfg),
            "last_model_id": str(st.get("last_model_id", "")),
            "ollama_enabled": bool(cfg.get("ollama", {}).get("enabled", False)),
            "forbidden_drives": list(cfg.get("locmodel", {}).get("forbidden_drives", ["D:"])),
        },
    }


if __name__ == "__main__":
    print(json.dumps(collect_deployment_constraints(), ensure_ascii=False, indent=2))
