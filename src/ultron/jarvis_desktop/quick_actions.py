"""免 LLM 即時系統快捷指令（<50ms，直接發送 Windows 媒體／音量虛擬按鍵）。"""

from __future__ import annotations

import ctypes
import time
from typing import Callable

_VK_VOLUME_MUTE = 0xAD
_VK_VOLUME_DOWN = 0xAE
_VK_VOLUME_UP = 0xAF
_VK_MEDIA_NEXT_TRACK = 0xB0
_VK_MEDIA_PREV_TRACK = 0xB1
_VK_MEDIA_PLAY_PAUSE = 0xB3
_KEYEVENTF_KEYUP = 0x0002


def send_vk(vk: int, repeat: int = 1) -> None:
    user32 = ctypes.windll.user32
    for _ in range(max(1, repeat)):
        user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.01)
        user32.keybd_event(vk, 0, _KEYEVENTF_KEYUP, 0)


def match_quick_action(text: str) -> tuple[str, Callable[[], None]] | None:
    q = (text or "").strip().lower()
    if not q:
        return None
    if any(k in q for k in ("大聲啲", "調高音量", "大聲一點", "volume up", "大聲")):
        return "調高音量", lambda: send_vk(_VK_VOLUME_UP, repeat=3)
    if any(k in q for k in ("細聲啲", "調低音量", "細聲一點", "volume down", "細聲")):
        return "調低音量", lambda: send_vk(_VK_VOLUME_DOWN, repeat=3)
    if q in ("靜音", "mute", "靜音模式", "開靜音", "熄聲") or "電腦靜音" in q:
        return "切換靜音", lambda: send_vk(_VK_VOLUME_MUTE, repeat=1)
    if any(k in q for k in ("暫停音樂", "播放音樂", "播歌", "停歌", "play pause", "pause music")):
        return "播放／暫停媒體", lambda: send_vk(_VK_MEDIA_PLAY_PAUSE, repeat=1)
    if any(k in q for k in ("下一首", "下首歌", "next track", "next song")):
        return "跳至下一首", lambda: send_vk(_VK_MEDIA_NEXT_TRACK, repeat=1)
    if any(k in q for k in ("上一首", "上首歌", "previous track", "prev song")):
        return "返回上一首", lambda: send_vk(_VK_MEDIA_PREV_TRACK, repeat=1)
    return None
