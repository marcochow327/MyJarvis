"""本機喚醒詞「Jarvis」比對模組（基於 SenseVoiceSmall 離線聽寫，0 VRAM）。"""

from __future__ import annotations

import re
from typing import Any

DEFAULT_WAKE_WORD = "Jarvis"

_ASCII_VARIANTS = {
    "jarvis", "javis", "jevis", "jervis", "jerviis", "jervus",
    "jarvus", "javus", "jvus", "jarves", "jarviz", "jarvs",
    "garvis", "charvis", "chavis", "jabis", "jabvis", "jarv",
    "javes", "gevis", "gervis",
}
_CJK_VARIANTS = (
    "賈維斯",
    "查維斯",
    "渣維斯",
    "嘉維斯",
    "加維斯",
    "炸維斯",
    "扎維斯",
    "賈偉斯",
    "開MIC",
    "開咪",
    "開麥",
)
_CJK_RE = re.compile(
    r"(?:^|[\s，,。！？!?])(?:喂|哎|嗨|哈囉|你好|hey|hi|ok|okay)?"
    r"\s*(賈維斯|查維斯|渣維斯|嘉維斯|加維斯|炸維斯|扎維斯|賈偉斯|開\s*mic|開咪|開麥)",
    re.I,
)
_GREETING_RE = re.compile(
    r"[\s，,。！？!?]*(?:hey|hi|he|h|ok|okay|yo|hello|喂|哎|嗨|哈囉|你好)[\s，,。！？!?]*",
    re.I,
)
_FILLER_CHARS = {"", "啊", "呀", "呢", "嗯", "哦", "欸", "喂", "哎"}


def _levenshtein(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a):
        curr = [i + 1]
        for j, cb in enumerate(b):
            curr.append(min(prev[j + 1] + 1, curr[j] + 1, prev[j] + (ca != cb)))
        prev = curr
    return prev[-1]


def _is_wake_token(token: str, target: str) -> bool:
    tok = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff]", "", token).lower()
    if not tok:
        return False
    if tok == target.lower() or tok in _ASCII_VARIANTS or tok in _CJK_VARIANTS:
        return True
    if target.lower() == "jarvis":
        if (
            re.fullmatch(r"[jg][a-z]{3,8}", tok)
            and "v" in tok
            and _levenshtein(tok, "jarvis") <= 2
        ):
            return True
    return False


def _clean_command(raw: str) -> str:
    cmd = re.sub(r"^[\s，,。！？!?:：、\-]+|[\s，,。！？!?:：、\-]+$", "", raw).strip()
    if len(cmd) <= 1 and cmd in _FILLER_CHARS:
        return ""
    return cmd


def match_wake_word(text: str, wake_word: str = DEFAULT_WAKE_WORD) -> dict[str, Any]:
    raw = (text or "").strip()
    if not raw:
        return {"matched": False, "command": "", "matched_token": "", "raw_text": text}

    m_cjk = _CJK_RE.search(raw)
    if m_cjk:
        remainder = raw[: m_cjk.start()] + " " + raw[m_cjk.end() :]
        return {
            "matched": True,
            "command": _clean_command(remainder),
            "matched_token": m_cjk.group(1),
            "raw_text": text,
        }

    for m in re.finditer(r"[A-Za-z]+", raw):
        tok = m.group(0)
        if _is_wake_token(tok, wake_word):
            prefix = raw[: m.start()]
            if _GREETING_RE.fullmatch(prefix):
                remainder = raw[m.end() :]
            else:
                remainder = prefix + " " + raw[m.end() :]
            return {
                "matched": True,
                "command": _clean_command(remainder),
                "matched_token": tok,
                "raw_text": text,
            }

    return {"matched": False, "command": "", "matched_token": "", "raw_text": text}
