"""模型管理、雲端供應商、自動路由、Chrome 橋接與 VPN 路由。"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from myjarvis.jarvis_desktop.cloud_models import list_cloud_providers, save_cloud_provider
from myjarvis.jarvis_desktop.config import load_state, save_state
from myjarvis.jarvis_desktop.hide_me import hide_me_status, open_hide_me, set_hide_me_preferences
from myjarvis.jarvis_desktop.privacy import get_privacy_mode
from myjarvis.jarvis_desktop.proton_vpn import open_proton_vpn, proton_vpn_status
from myjarvis.jarvis_desktop.security import is_allowed_origin

router = APIRouter()


class ModelIdReq(BaseModel):
    model_id: str


class CloudProviderReq(BaseModel):
    id: str
    base_url: str | None = None
    model: str | None = None
    enabled: bool | None = None
    api_key: str | None = None


class AutoRouteReq(BaseModel):
    enabled: bool
    fast_model_id: str = ""
    strong_model_id: str = ""


class VpnPrefsReq(BaseModel):
    vpn_enabled: bool | None = None
    vpn_region: str | None = None


@router.get("/cloud-providers")
def get_cloud_providers() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return {"providers": list_cloud_providers(hub._CFG)}


@router.post("/cloud-providers")
def update_cloud_provider(req: CloudProviderReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    providers = save_cloud_provider(
        req.id,
        base_url=req.base_url,
        model=req.model,
        enabled=req.enabled,
        api_key=req.api_key,
        cfg=hub._CFG,
    )
    hub._broadcast("models", hub._MODELS.list_models(hub._WEB_BRIDGE.status()))
    return {"ok": True, "providers": providers}


@router.post("/web-bridge/heartbeat")
async def web_bridge_heartbeat(request: Request) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    body = await request.json()
    res = hub._WEB_BRIDGE.heartbeat(body.get("tabs", []))
    if hub._WEB_BRIDGE.snapshot_changed():
        wb = hub._WEB_BRIDGE.status()
        hub._broadcast("web_bridge", wb)
        hub._broadcast("models", hub._MODELS.list_models(wb))
    return res


@router.websocket("/web-bridge/ws")
async def web_bridge_ws(ws: WebSocket) -> None:
    from myjarvis.jarvis_desktop import router as hub

    origin = ws.headers.get("origin", "").strip()
    if origin and not is_allowed_origin(origin, allow_extension=True):
        await ws.close(code=1008)
        return
    await ws.accept()
    await hub._WEB_BRIDGE.attach_ws(ws)
    wb = hub._WEB_BRIDGE.status()
    hub._broadcast("web_bridge", wb)
    hub._broadcast("models", hub._MODELS.list_models(wb))
    try:
        while True:
            msg = await ws.receive_json()
            mtype = msg.get("type")
            if mtype == "heartbeat":
                hub._WEB_BRIDGE.heartbeat(msg.get("tabs", []))
                if hub._WEB_BRIDGE.snapshot_changed():
                    wb = hub._WEB_BRIDGE.status()
                    hub._broadcast("web_bridge", wb)
                    hub._broadcast("models", hub._MODELS.list_models(wb))
                await ws.send_json({"type": "ack", "ok": True})
            elif mtype == "reply":
                hub._WEB_BRIDGE.submit_reply(
                    str(msg.get("request_id", "")),
                    bool(msg.get("ok", False)),
                    str(msg.get("reply", "")),
                    str(msg.get("error", "")),
                    raw_text=str(msg.get("raw_text", "")),
                    visuals=msg.get("visuals") or [],
                )
    except (WebSocketDisconnect, Exception):
        hub._WEB_BRIDGE.detach_ws(ws)
        wb = hub._WEB_BRIDGE.status()
        hub._broadcast("web_bridge", wb)
        hub._broadcast("models", hub._MODELS.list_models(wb))


def _find_chrome_exe() -> str | None:
    local_app = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.join(local_app, r"Google\Chrome\Application\chrome.exe") if local_app else "",
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return None


@router.post("/web-bridge/open-extensions-folder")
def open_extensions_folder() -> dict[str, Any]:
    ext_dir = Path(__file__).resolve().parents[4] / "jarvis-chrome-bridge"
    if not ext_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"找不到擴充功能資料夾：{ext_dir}")
    subprocess.Popen(["explorer.exe", str(ext_dir)])  # noqa: S603
    return {"ok": True, "path": str(ext_dir)}


@router.post("/web-bridge/open-chrome-extensions")
def open_chrome_extensions() -> dict[str, Any]:
    ext_dir = Path(__file__).resolve().parents[4] / "jarvis-chrome-bridge"
    chrome = _find_chrome_exe()
    if not chrome:
        raise HTTPException(status_code=404, detail="找不到 Google Chrome 執行檔")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(
        [chrome, "--profile-directory=Default", "chrome://extensions"],
        creationflags=flags,
    )  # noqa: S603
    return {"ok": True, "ext_path": str(ext_dir)}


@router.post("/web-bridge/open-provider")
async def open_web_provider(request: Request) -> dict[str, Any]:
    body = await request.json()
    provider = str(body.get("provider", "gemini")).lower().strip()
    if provider == "gemini":
        lnk_candidates = [
            Path.home() / "Desktop" / "Gemini.lnk",
            Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Chrome Apps" / "Gemini.lnk",
        ]
        for lnk in lnk_candidates:
            if lnk.is_file():
                os.startfile(str(lnk))  # noqa: S606
                return {"ok": True, "provider": provider}
    url_map = {
        "gemini": "https://gemini.google.com",
        "grok": "https://grok.com",
        "muse": "https://muse.ai",
    }
    target_url = url_map.get(provider, "https://gemini.google.com")
    chrome = _find_chrome_exe()
    if chrome:
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen([chrome, "--profile-directory=Default", target_url], creationflags=flags)  # noqa: S603
    else:
        import webbrowser

        webbrowser.open(target_url)
    return {"ok": True, "provider": provider}


@router.get("/web-bridge/status")
def web_bridge_status() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return hub._WEB_BRIDGE.status()


@router.get("/web-bridge/poll")
def web_bridge_poll() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return {"job": hub._WEB_BRIDGE.poll_job()}


@router.post("/web-bridge/reply")
async def web_bridge_reply(request: Request) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    body = await request.json()
    return hub._WEB_BRIDGE.submit_reply(
        str(body.get("request_id", "")),
        bool(body.get("ok", False)),
        str(body.get("reply", "")),
        str(body.get("error", "")),
        raw_text=str(body.get("raw_text", "")),
        visuals=body.get("visuals") or [],
    )


@router.get("/vpn/status")
def get_vpn_status() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return hide_me_status(hub._CFG)


@router.get("/vpn/proton/status")
def get_proton_vpn_status() -> dict[str, bool]:
    return proton_vpn_status()


@router.post("/vpn/proton/open")
def launch_proton_vpn() -> dict[str, str]:
    try:
        open_proton_vpn()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"無法開啟 Proton VPN：{exc}") from exc
    return {"detail": "已啟動 Proton VPN；請在用戶端確認連線及伺服器位置。"}


@router.post("/vpn/open")
def open_vpn() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    set_hide_me_preferences(True, "United States", hub._CFG)
    return open_hide_me(hub._CFG)


@router.post("/vpn/preferences")
def update_vpn_preferences(req: VpnPrefsReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return set_hide_me_preferences(
        req.vpn_enabled if req.vpn_enabled is not None else bool(load_state(hub._CFG).get("vpn_enabled", False)),
        req.vpn_region,
        hub._CFG,
    )


@router.get("/models")
def list_models() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return hub._MODELS.list_models(hub._WEB_BRIDGE.status())


@router.post("/models/load")
def load_model(req: ModelIdReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    try:
        active = hub._MODELS.load_model(req.model_id)
        hub._broadcast("models", hub._MODELS.list_models(hub._WEB_BRIDGE.status()))
        return {"ok": True, "active_model": active}
    except Exception as exc:
        hub._broadcast("models", hub._MODELS.list_models(hub._WEB_BRIDGE.status()))
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/models/unload")
def unload_model() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    hub._MODELS.unload_active_model()
    hub._broadcast("models", hub._MODELS.list_models(hub._WEB_BRIDGE.status()))
    return {"ok": True}


@router.get("/models/{model_id:path}/download-preview")
def download_preview(model_id: str) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    try:
        return hub._MODELS.get_download_preview(model_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/models/download")
async def start_download(req: ModelIdReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    try:
        dl = await hub._MODELS.start_download(
            req.model_id,
            on_progress=lambda prog: hub._broadcast("download", prog),
        )
        hub._broadcast("models", hub._MODELS.list_models(hub._WEB_BRIDGE.status()))
        return dl
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/models/download/cancel")
def cancel_download(req: ModelIdReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    res = hub._MODELS.cancel_download(req.model_id)
    hub._broadcast("models", hub._MODELS.list_models(hub._WEB_BRIDGE.status()))
    return res


@router.post("/auto-route")
def update_auto_route(req: AutoRouteReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    save_state(
        {
            "auto_route_enabled": bool(req.enabled),
            "auto_route_fast_model_id": req.fast_model_id.strip(),
            "auto_route_strong_model_id": req.strong_model_id.strip(),
        },
        hub._CFG,
    )
    return {"ok": True}


@router.get("/models/fallbacks")
def get_fallback_models(exclude_id: str = "") -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    wb = hub._WEB_BRIDGE.status()
    return {
        "candidates": hub._MODELS.list_fallback_candidates(
            exclude_id=exclude_id or None,
            web_bridge_status=wb,
            privacy_mode=get_privacy_mode(hub._CFG),
        )
    }
