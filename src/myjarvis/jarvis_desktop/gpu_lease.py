"""MED-01: Single-owner GPU / VRAM lease coordinator for MyJarvis."""

from __future__ import annotations

import threading
import time
import uuid
from typing import Any


class GpuLeaseManager:
    """Coordinates exclusive GPU/VRAM access across local LLM, TTS, and media jobs."""

    def __init__(
        self,
        *,
        telemetry: Any = None,
        models: Any = None,
        tts: Any = None,
    ) -> None:
        self._telemetry = telemetry
        self._models = models
        self._tts = tts
        self._lock = threading.Lock()
        self._current: dict[str, Any] | None = None
        self._last_peak_vram_mib = 0

    def _query_gpu(self) -> dict[str, Any]:
        if self._telemetry is not None and hasattr(self._telemetry, "query_gpu"):
            try:
                return dict(self._telemetry.query_gpu())
            except Exception:
                pass
        return {
            "gpu_name": "未偵測",
            "gpu": 0,
            "vram_used_mib": 0,
            "vram_total_mib": 0,
            "vram_free_mib": 0,
        }

    def status(self) -> dict[str, Any]:
        with self._lock:
            gpu = self._query_gpu()
            vram_used = int(gpu.get("vram_used_mib") or 0)
            if self._current is not None and vram_used > self._current["peak_vram_mib"]:
                self._current["peak_vram_mib"] = vram_used
            return {
                "busy": self._current is not None,
                "active_lease": dict(self._current) if self._current else None,
                "last_peak_vram_mib": self._last_peak_vram_mib,
                "gpu": gpu,
            }

    def acquire(
        self,
        job_name: str,
        *,
        min_free_vram_mib: int = 0,
        unload_llm: bool = True,
        stop_tts: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            if self._current is not None:
                return {
                    "ok": False,
                    "error_code": "gpu_busy",
                    "error": f"GPU 正被「{self._current['job_name']}」佔用中。",
                    "active_lease": dict(self._current),
                }

            if unload_llm and self._models is not None and hasattr(self._models, "unload_active_model"):
                try:
                    self._models.unload_active_model()
                except Exception:
                    pass

            if stop_tts and self._tts is not None and hasattr(self._tts, "stop"):
                try:
                    self._tts.stop()
                except Exception:
                    pass

            gpu = self._query_gpu()
            free_mib = int(gpu.get("vram_free_mib") or 0)
            total_mib = int(gpu.get("vram_total_mib") or 0)
            if min_free_vram_mib > 0 and total_mib > 0 and free_mib < min_free_vram_mib:
                return {
                    "ok": False,
                    "error_code": "insufficient_vram",
                    "error": f"可用 VRAM 不足（需要 {min_free_vram_mib} MiB，目前剩餘 {free_mib} MiB）。",
                    "gpu": gpu,
                }

            lease_id = uuid.uuid4().hex[:10]
            used_mib = int(gpu.get("vram_used_mib") or 0)
            self._current = {
                "lease_id": lease_id,
                "job_name": str(job_name),
                "acquired_at": time.time(),
                "peak_vram_mib": used_mib,
            }
            return {
                "ok": True,
                "lease_id": lease_id,
                "lease": dict(self._current),
                "gpu": gpu,
            }

    def release(self, lease_id: str) -> dict[str, Any]:
        with self._lock:
            if self._current is None or self._current["lease_id"] != lease_id:
                return {"ok": False, "error_code": "lease_not_found"}
            gpu = self._query_gpu()
            peak = max(self._current["peak_vram_mib"], int(gpu.get("vram_used_mib") or 0))
            self._last_peak_vram_mib = peak
            released = dict(self._current)
            released["peak_vram_mib"] = peak
            self._current = None
            return {"ok": True, "released": released}

    def force_release_all(self) -> bool:
        with self._lock:
            had = self._current is not None
            self._current = None
            return had


__all__ = ["GpuLeaseManager"]
