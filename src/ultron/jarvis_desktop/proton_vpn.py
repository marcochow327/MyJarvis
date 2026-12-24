"""Launch the installed Proton VPN Windows client."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


def find_proton_vpn() -> Path | None:
    if os.name != "nt":
        return None
    for variable in ("ProgramFiles", "ProgramFiles(x86)"):
        root = os.environ.get(variable)
        if root:
            launcher = Path(root) / "Proton" / "VPN" / "ProtonVPN.Launcher.exe"
            if launcher.is_file():
                return launcher
    return None


def proton_vpn_status() -> dict[str, bool]:
    return {"installed": find_proton_vpn() is not None}


def open_proton_vpn() -> None:
    launcher = find_proton_vpn()
    if launcher is None:
        raise FileNotFoundError("未找到 Proton VPN；請先安裝官方 Windows 用戶端。")
    subprocess.Popen([str(launcher)])  # noqa: S603
