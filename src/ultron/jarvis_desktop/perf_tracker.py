"""效能遙測追蹤（STT / LLM / TTFT / TTS 耗時與 VRAM 峰值）。"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

PERF_LOG_PATH = Path.home() / ".openjarvis" / "perf_metrics.jsonl"
_LOCK = threading.Lock()


def record(
    kind: str,
    duration_ms: int,
    *,
    ttft_ms: int | None = None,
    model: str = "",
    vram_mib: int = 0,
) -> None:
    entry: dict[str, Any] = {
        "ts": time.strftime("%H:%M:%S"),
        "kind": kind,
        "duration_ms": max(0, int(duration_ms)),
        "model": model,
        "vram_mib": max(0, int(vram_mib)),
    }
    if ttft_ms is not None:
        entry["ttft_ms"] = max(0, int(ttft_ms))

    with _LOCK:
        PERF_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        lines: list[str] = []
        if PERF_LOG_PATH.is_file():
            lines = [
                ln.strip()
                for ln in PERF_LOG_PATH.read_text(encoding="utf-8", errors="ignore").splitlines()
                if ln.strip()
            ]
        lines.append(json.dumps(entry, ensure_ascii=False))
        lines = lines[-200:]
        tmp = PERF_LOG_PATH.with_name(f"{PERF_LOG_PATH.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp, PERF_LOG_PATH)


def clear() -> None:
    with _LOCK:
        if PERF_LOG_PATH.is_file():
            PERF_LOG_PATH.unlink()


def summary(limit: int = 60) -> dict[str, Any]:
    with _LOCK:
        if not PERF_LOG_PATH.is_file():
            items: list[dict[str, Any]] = []
        else:
            items = []
            for ln in PERF_LOG_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
                s = ln.strip()
                if not s:
                    continue
                try:
                    obj = json.loads(s)
                    if isinstance(obj, dict):
                        items.append(obj)
                except ValueError:
                    continue
            items = items[-limit:]

    def _avg(vals: list[int]) -> int:
        return round(sum(vals) / len(vals)) if vals else 0

    stt_vals = [int(x["duration_ms"]) for x in items if x.get("kind") == "stt"]
    llm_vals = [int(x["duration_ms"]) for x in items if x.get("kind") == "llm"]
    ttft_vals = [int(x["ttft_ms"]) for x in items if x.get("kind") == "llm" and x.get("ttft_ms") is not None]
    tts_vals = [int(x["duration_ms"]) for x in items if x.get("kind") == "tts"]
    vram_peak = max((int(x.get("vram_mib", 0)) for x in items), default=0)

    return {
        "recent": items,
        "stats": {
            "stt_avg_ms": _avg(stt_vals),
            "llm_avg_ms": _avg(llm_vals),
            "llm_ttft_avg_ms": _avg(ttft_vals),
            "tts_avg_ms": _avg(tts_vals),
            "vram_peak_mib": vram_peak,
            "count": len(items),
        },
    }
