"""Windows 全域熱鍵註冊（Ctrl+Alt+J 語音切換、Ctrl+Alt+Shift+J 緊急停止）。"""

from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes
from typing import Any, Callable

_MOD_ALT = 0x0001
_MOD_CONTROL = 0x0002
_MOD_SHIFT = 0x0004
_MOD_WIN = 0x0008
_MOD_NOREPEAT = 0x4000
_WM_HOTKEY = 0x0312


def _parse_combo(combo: str) -> tuple[int, int]:
    mods = 0
    vk = 0
    for part in (combo or "").lower().split("+"):
        p = part.strip()
        if not p:
            continue
        if p in ("ctrl", "control"):
            mods |= _MOD_CONTROL
        elif p == "alt":
            mods |= _MOD_ALT
        elif p == "shift":
            mods |= _MOD_SHIFT
        elif p in ("win", "super"):
            mods |= _MOD_WIN
        elif p == "space":
            vk = 0x20
        elif len(p) == 1 and p.isalnum():
            vk = ord(p.upper())
    if not vk:
        raise ValueError(f"無效熱鍵組合：{combo}")
    return mods, vk


class GlobalHotkeys(threading.Thread):
    def __init__(self, cfg: dict[str, Any], callback: Callable[[str], None]) -> None:
        super().__init__(daemon=True, name="jarvis-global-hotkeys")
        self._cfg = cfg
        self._callback = callback
        hk = cfg.get("hotkeys", {})
        self._combos = {
            "talk": str(hk.get("talk", "ctrl+alt+j")),
            "emergency": str(hk.get("emergency", "ctrl+alt+shift+j")),
        }
        self._status: dict[str, dict[str, Any]] = {
            "talk": {"combo": self._combos["talk"], "ok": False, "error": "初始化中"},
            "emergency": {"combo": self._combos["emergency"], "ok": False, "error": "初始化中"},
        }
        self._ready = threading.Event()

    def status(self) -> dict[str, dict[str, Any]]:
        self._ready.wait(timeout=1.5)
        return dict(self._status)

    def run(self) -> None:
        user32 = ctypes.windll.user32
        id_map = {1: "talk", 2: "emergency"}
        for hid, action in id_map.items():
            combo = self._combos[action]
            try:
                mods, vk = _parse_combo(combo)
                ok = bool(user32.RegisterHotKey(None, hid, mods | _MOD_NOREPEAT, vk))
                self._status[action] = {
                    "combo": combo,
                    "ok": ok,
                    "error": "" if ok else "已被其他程式佔用",
                }
            except Exception as exc:
                self._status[action] = {"combo": combo, "ok": False, "error": str(exc)}

        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == _WM_HOTKEY:
                action = id_map.get(int(msg.wParam))
                if action:
                    try:
                        self._callback(action)
                    except Exception:
                        pass
