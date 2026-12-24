"""Chrome 擴充功能橋接服務（免 API Key 連接 Gemini / Grok / Muse 網頁或 Chrome 桌面程式）。"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any


class WebBridgeManager:
    def __init__(self) -> None:
        self._tabs: list[dict[str, Any]] = []
        self._last_heartbeat: float = 0.0
        self._queue: list[dict[str, Any]] = []
        self._futures: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._ws: Any | None = None
        self._last_snapshot: tuple[bool, tuple[str, ...]] = (False, ())

    def heartbeat(self, tabs: list[dict[str, Any]]) -> dict[str, Any]:
        self._tabs = list(tabs or [])
        self._last_heartbeat = time.monotonic()
        return {"ok": True, "tabs_count": len(self._tabs)}

    def status(self) -> dict[str, Any]:
        connected = (self._ws is not None) or (
            self._last_heartbeat > 0 and (time.monotonic() - self._last_heartbeat) < 40.0
        )
        providers_online = (
            sorted({str(t.get("provider", "")) for t in self._tabs if t.get("provider")})
            if connected
            else []
        )
        return {
            "extension_connected": connected,
            "providers_online": providers_online,
            "tabs": self._tabs if connected else [],
        }

    def snapshot_changed(self) -> bool:
        st = self.status()
        snap = (bool(st["extension_connected"]), tuple(st["providers_online"]))
        if snap != self._last_snapshot:
            self._last_snapshot = snap
            return True
        return False

    async def attach_ws(self, ws: Any) -> None:
        self._ws = ws
        self._last_heartbeat = time.monotonic()
        while self._queue:
            job = self._queue.pop(0)
            try:
                await ws.send_json({"type": "job", "job": job})
            except Exception:
                self._queue.insert(0, job)
                self._ws = None
                break

    def detach_ws(self, ws: Any) -> None:
        if self._ws is ws:
            self._ws = None

    def poll_job(self) -> dict[str, Any] | None:
        if not self._queue:
            return None
        return self._queue.pop(0)

    def submit_reply(
        self,
        request_id: str,
        ok: bool,
        reply: str,
        error: str,
        raw_text: str = "",
        visuals: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        fut = self._futures.pop(request_id, None)
        if fut and not fut.done():
            if ok:
                fut.set_result(
                    {
                        "reply": reply,
                        "raw_text": raw_text or reply,
                        "visuals": list(visuals or []),
                    }
                )
            else:
                fut.set_exception(RuntimeError(error or "Chrome 網頁橋接回覆失敗"))
        return {"ok": True}

    async def ask(self, provider: str, prompt: str, timeout_s: float = 120.0) -> dict[str, Any]:
        st = self.status()
        if not st["extension_connected"]:
            raise RuntimeError(
                "未偵測到 Jarvis Chrome Bridge 擴充功能。請於 Chrome 開啟 chrome://extensions 載入 jarvis-chrome-bridge 資料夾。"
            )
        if provider not in st["providers_online"]:
            raise RuntimeError(
                f"Chrome 目前未開啟 {provider} 分頁或桌面程式，請先開啟並登入後再試。"
            )

        loop = asyncio.get_running_loop()
        req_id = uuid.uuid4().hex[:12]
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._futures[req_id] = fut
        job = {"request_id": req_id, "provider": provider, "prompt": prompt}

        if self._ws is not None:
            try:
                await self._ws.send_json({"type": "job", "job": job})
            except Exception:
                self._ws = None
                self._queue.append(job)
        else:
            self._queue.append(job)

        try:
            return await asyncio.wait_for(fut, timeout=timeout_s)
        except asyncio.TimeoutError as exc:
            self._futures.pop(req_id, None)
            raise TimeoutError(f"等待 Chrome {provider} 回覆逾時（{int(timeout_s)} 秒）") from exc
