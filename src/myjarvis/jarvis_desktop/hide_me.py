"""Windows integration for the hide.me VPN desktop client."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import psutil

from myjarvis.jarvis_desktop.config import load_config, load_state, save_state


def find_hide_me_executable(cfg: dict[str, Any] | None = None) -> str | None:
    cfg = cfg or load_config()
    configured = str(cfg.get("vpn", {}).get("executable", "")).strip()
    candidates: list[Path] = []
    if configured:
        candidates.append(Path(os.path.expandvars(configured)).expanduser())

    candidates.extend(
        [
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            / "hide.me"
            / "hide.me.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            / "hide.me VPN"
            / "hide.me.exe",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
            / "hide.me"
            / "hide.me.exe",
            Path.home()
            / "AppData"
            / "Local"
            / "Programs"
            / "hide.me"
            / "hide.me.exe",
            Path.home()
            / "AppData"
            / "Local"
            / "Programs"
            / "hide.me VPN"
            / "hide.me.exe",
        ]
    )
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)

    return shutil.which("hide.me") or shutil.which("hide-me")


def hide_me_status(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or load_config()
    state = load_state(cfg)
    executable = find_hide_me_executable(cfg)
    running = False
    try:
        for proc in psutil.process_iter(["name"]):
            name = str(proc.info.get("name") or "").lower()
            if "hide.me" in name or "hideme" in name:
                running = True
                break
    except (OSError, psutil.Error):
        running = False

    return {
        "provider": "hide.me",
        "enabled": bool(
            state.get("vpn_enabled", cfg.get("vpn", {}).get("enabled", False))
        ),
        "region": str(
            state.get("vpn_region", cfg.get("vpn", {}).get("region", "United States"))
        ),
        "installed": executable is not None,
        "running": running,
        "executable": executable or "",
    }


def set_hide_me_preferences(
    enabled: bool,
    region: str | None = None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = cfg or load_config()
    patch: dict[str, Any] = {"vpn_enabled": bool(enabled)}
    if region:
        patch["vpn_region"] = region.strip() or "United States"
    save_state(patch, cfg)
    return hide_me_status(cfg)


def open_hide_me(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or load_config()
    executable = find_hide_me_executable(cfg)
    if not executable:
        return {
            **hide_me_status(cfg),
            "ok": False,
            "detail": "未找到 hide.me VPN Windows 用戶端。請先安裝官方程式。",
        }
    try:
        subprocess.Popen(
            [executable],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return {
            **hide_me_status(cfg),
            "ok": True,
            "detail": (
                "已開啟 hide.me VPN，"
                "請在用戶端選擇 United States（美國）伺服器。"
            ),
        }
    except OSError as exc:
        return {
            **hide_me_status(cfg),
            "ok": False,
            "detail": f"無法開啟 hide.me：{exc}",
        }
