"""私隱三模式（strict / guarded / standard）、機密自動脫敏與本機雲端呼叫紀錄。"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

from myjarvis.jarvis_desktop.config import load_state, save_state

VALID_MODES = ("strict", "guarded", "standard")
CLOUD_LOG_PATH = Path.home() / ".openjarvis" / "cloud_calls.jsonl"
_CLOUD_LOG_LOCK = threading.Lock()

_PATTERNS: list[tuple[str, re.Pattern[str], bool]] = [
    ("PEM私鑰", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"), False),
    ("OpenAI/OpenRouter金鑰", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), False),
    ("Google金鑰", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"), False),
    ("NVIDIA金鑰", re.compile(r"\bnvapi-[A-Za-z0-9_-]{20,}\b"), False),
    ("xAI金鑰", re.compile(r"\bxai-[A-Za-z0-9]{20,}\b"), False),
    ("GitHub權杖", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), False),
    ("Slack權杖", re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}\b"), False),
    ("AWS金鑰", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), False),
    ("JWT權杖", re.compile(r"\beyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]{10,}\b"), False),
    ("Bearer權杖", re.compile(r"\bBearer\s+[\w\-.=]{16,}", re.I), False),
    ("機密欄位", re.compile(r"(?i)(\b(?:password|passwd|pwd|secret|token|api[_-]?key)\s*[:=]\s*)\S+"), True),
    ("機密欄位", re.compile(r"((?:密碼|密碼係|口令|金鑰|token)\s*[:：是係]?\s*)\S+", re.I), True),
]
_CC_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")


def _luhn_ok(digits: str) -> bool:
    if not (13 <= len(digits) <= 19):
        return False
    total = 0
    alt = False
    for ch in reversed(digits):
        n = ord(ch) - 48
        if alt:
            n *= 2
            if n > 9:
                n -= 9
        total += n
        alt = not alt
    return total % 10 == 0


def is_local_only(cfg: dict[str, Any] | None = None) -> bool:
    """Return True when strict local-only mode is active via env, config, or state."""
    env_flag = os.environ.get("OPENJARVIS_LOCAL_ONLY", "").strip().lower()
    if env_flag in ("1", "true", "yes"):
        return True
    app_cfg = (cfg or {}).get("app", {})
    if bool(app_cfg.get("local_only", False)) or bool(app_cfg.get("disable_cloud", False)):
        return True
    mode = str(load_state(cfg).get("privacy_mode", "guarded")).strip().lower()
    return mode == "strict"


def get_privacy_mode(cfg: dict[str, Any] | None = None) -> str:
    env_flag = os.environ.get("OPENJARVIS_LOCAL_ONLY", "").strip().lower()
    app_cfg = (cfg or {}).get("app", {})
    if env_flag in ("1", "true", "yes") or bool(app_cfg.get("local_only", False)) or bool(app_cfg.get("disable_cloud", False)):
        return "strict"
    mode = str(load_state(cfg).get("privacy_mode", "guarded")).strip().lower()
    return mode if mode in VALID_MODES else "guarded"


def set_privacy_mode(mode: str, cfg: dict[str, Any] | None = None) -> str:
    m = (mode or "").strip().lower()
    if m not in VALID_MODES:
        raise ValueError(f"無效私隱模式：{mode}（可選：{', '.join(VALID_MODES)}）")
    save_state({"privacy_mode": m}, cfg)
    return m


def redact_text(text: str) -> tuple[str, int]:
    if not text:
        return text, 0
    out = text
    count = 0
    for label, pat, keep_group1 in _PATTERNS:
        if keep_group1:
            out, n = pat.subn(rf"\1[已遮罩:{label}]", out)
        else:
            out, n = pat.subn(f"[已遮罩:{label}]", out)
        count += n

    def _cc_sub(m: re.Match[str]) -> str:
        nonlocal count
        digits = re.sub(r"[^\d]", "", m.group(0))
        if _luhn_ok(digits):
            count += 1
            return "[已遮罩:信用卡號]"
        return m.group(0)

    out = _CC_RE.sub(_cc_sub, out)
    return out, count


def redact_messages(msgs: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    total = 0
    cleaned: list[dict[str, Any]] = []
    for m in msgs:
        item = dict(m)
        c = item.get("content")
        if isinstance(c, str):
            redacted, n = redact_text(c)
            item["content"] = redacted
            total += n
        elif isinstance(c, list):
            new_parts: list[Any] = []
            for part in c:
                if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
                    redacted, n = redact_text(part["text"])
                    new_parts.append({**part, "text": redacted})
                    total += n
                else:
                    new_parts.append(part)
            item["content"] = new_parts
        cleaned.append(item)
    return cleaned, total


def log_cloud_call(
    provider: str,
    model: str,
    n_messages: int,
    redactions: int,
    *,
    blocked: bool = False,
    mode: str = "",
) -> None:
    """只記錄供應商、模型與脫敏數量，絕不記錄對話內容。"""
    CLOUD_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "provider": provider,
        "model": model,
        "n_messages": int(n_messages),
        "redactions": int(redactions),
        "mode": mode,
        "blocked": bool(blocked),
    }
    with _CLOUD_LOG_LOCK:
        CLOUD_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with CLOUD_LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_cloud_log(limit: int = 100) -> list[dict[str, Any]]:
    with _CLOUD_LOG_LOCK:
        if not CLOUD_LOG_PATH.is_file():
            return []
        raw_lines = CLOUD_LOG_PATH.read_text(encoding="utf-8", errors="ignore").splitlines()
    items: list[dict[str, Any]] = []
    for ln in raw_lines:
        ln = ln.strip()
        if not ln:
            continue
        try:
            obj = json.loads(ln)
            if isinstance(obj, dict):
                items.append(obj)
        except ValueError:
            continue
    return list(reversed(items[-limit:]))


def clear_cloud_log() -> int:
    with _CLOUD_LOG_LOCK:
        if not CLOUD_LOG_PATH.is_file():
            return 0
        cnt = sum(1 for ln in CLOUD_LOG_PATH.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip())
        CLOUD_LOG_PATH.unlink()
        return cnt


def prune_cloud_log(cutoff_str: str) -> int:
    with _CLOUD_LOG_LOCK:
        if not CLOUD_LOG_PATH.is_file():
            return 0
        kept: list[str] = []
        pruned = 0
        for ln in CLOUD_LOG_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = ln.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
                ts = str(obj.get("ts", ""))
                if ts and ts < cutoff_str:
                    pruned += 1
                    continue
            except ValueError:
                pass
            kept.append(s)
        if pruned > 0:
            tmp = CLOUD_LOG_PATH.with_name(f"{CLOUD_LOG_PATH.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
            os.replace(tmp, CLOUD_LOG_PATH)
        return pruned
