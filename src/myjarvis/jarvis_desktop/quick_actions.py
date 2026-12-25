"""免 LLM 即時系統快捷指令（<50ms，直接發送 Windows 媒體／音量虛擬按鍵）。"""

from __future__ import annotations

import ctypes
import re
import time
from typing import Callable

_VK_VOLUME_MUTE = 0xAD
_VK_VOLUME_DOWN = 0xAE
_VK_VOLUME_UP = 0xAF
_VK_MEDIA_NEXT_TRACK = 0xB0
_VK_MEDIA_PREV_TRACK = 0xB1
_VK_MEDIA_PLAY_PAUSE = 0xB3
_KEYEVENTF_KEYUP = 0x0002

_CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def send_vk(vk: int, repeat: int = 1, delay: float = 0.01) -> None:
    user32 = ctypes.windll.user32
    for _ in range(max(1, repeat)):
        user32.keybd_event(vk, 0, 0, 0)
        time.sleep(delay)
        user32.keybd_event(vk, 0, _KEYEVENTF_KEYUP, 0)


def _parse_cn_or_int(raw: str) -> int | None:
    s = (raw or "").strip().rstrip("%％")
    if not s:
        return None
    if s in ("最大", "最響", "滿", "max"):
        return 100
    if s in ("最細", "最小", "min"):
        return 0
    if s == "一半":
        return 50
    if s.isdigit():
        return max(0, min(100, int(s)))
    if s in ("一百", "100"):
        return 100
    if s == "十":
        return 10
    if len(s) == 1 and s in _CN_DIGITS:
        return _CN_DIGITS[s]
    if s.startswith("十") and len(s) == 2 and s[1] in _CN_DIGITS:
        return 10 + _CN_DIGITS[s[1]]
    if len(s) == 2 and s[1] == "十" and s[0] in _CN_DIGITS:
        return _CN_DIGITS[s[0]] * 10
    if len(s) == 3 and s[1] == "十" and s[0] in _CN_DIGITS and s[2] in _CN_DIGITS:
        return _CN_DIGITS[s[0]] * 10 + _CN_DIGITS[s[2]]
    return None


def set_volume_percent(pct: int) -> None:
    p = max(0, min(100, int(pct)))
    if p >= 100:
        send_vk(_VK_VOLUME_UP, repeat=50, delay=0.002)
    elif p <= 0:
        send_vk(_VK_VOLUME_DOWN, repeat=50, delay=0.002)
    else:
        send_vk(_VK_VOLUME_DOWN, repeat=50, delay=0.002)
        send_vk(_VK_VOLUME_UP, repeat=max(1, round(p / 2)), delay=0.002)


def match_quick_action(text: str) -> tuple[str, Callable[[], None]] | None:
    q = (text or "").strip().lower()
    if not q:
        return None
    m_vol = re.search(
        r"(?:音量|聲音|系統音量|volume)\s*(?:校到|調到|調至|設為|設定為|開到|去到|to|=)?\s*"
        r"(一百|100|[零〇一二兩三四五六七八九十]+|\d{1,3}\s*[%％]?|最大|最響|滿|一半|最細|最小|max|min)",
        q,
        re.I,
    )
    if m_vol:
        pct = _parse_cn_or_int(m_vol.group(1))
        if pct is not None:
            return f"將系統音量設定為 {pct}%", lambda p=pct: set_volume_percent(p)
    if any(k in q for k in ("大聲啲", "調高音量", "大聲一點", "volume up", "大聲")):
        return "調高音量", lambda: send_vk(_VK_VOLUME_UP, repeat=3)
    if any(k in q for k in ("細聲啲", "調低音量", "細聲一點", "volume down", "細聲")):
        return "調低音量", lambda: send_vk(_VK_VOLUME_DOWN, repeat=3)
    if q in ("靜音", "mute", "靜音模式", "開靜音", "熄聲", "取消靜音", "開返聲", "unmute") or "電腦靜音" in q:
        return "切換靜音", lambda: send_vk(_VK_VOLUME_MUTE, repeat=1)
    if any(k in q for k in ("暫停音樂", "播放音樂", "播歌", "停歌", "play pause", "pause music")):
        return "播放／暫停媒體", lambda: send_vk(_VK_MEDIA_PLAY_PAUSE, repeat=1)
    if any(k in q for k in ("下一首", "下首歌", "next track", "next song")):
        return "跳至下一首", lambda: send_vk(_VK_MEDIA_NEXT_TRACK, repeat=1)
    if any(k in q for k in ("上一首", "上首歌", "previous track", "prev song")):
        return "返回上一首", lambda: send_vk(_VK_MEDIA_PREV_TRACK, repeat=1)
    return None
