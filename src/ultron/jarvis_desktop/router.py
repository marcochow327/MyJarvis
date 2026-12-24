"""FastAPI 路由：提供全螢幕桌面 App 所需的所有本機 API 與 SSE 事件串流。"""

from __future__ import annotations

import asyncio
import atexit
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

from ultron.jarvis_desktop.cloud_models import list_cloud_providers, save_cloud_provider
from ultron.jarvis_desktop.command_router import CommandRouter
from ultron.jarvis_desktop.config import load_config, load_state, save_state
from ultron.jarvis_desktop.file_access import list_folder_rules, save_folder_rules
from ultron.jarvis_desktop.model_manager import ModelManager
from ultron.jarvis_desktop.stt_sensevoice import SenseVoiceSTT
from ultron.jarvis_desktop.telemetry_hub import TelemetryHub
from ultron.jarvis_desktop.tts_cosyvoice import CosyVoiceTTSAdapter
from ultron.jarvis_desktop.visual_extractor import extract_visual_and_clean_reply
from ultron.jarvis_desktop.web_bridge import WebBridgeManager
from ultron.jarvis_desktop.web_search_service import (
    fetch_live_weather,
    format_search_context,
    is_weather_query,
    needs_web_search,
    search_web,
    search_web_detailed,
)

router = APIRouter(prefix="/api/jarvis", tags=["jarvis-desktop"])

_CFG = load_config()
_MODELS = ModelManager(_CFG)
_STT = SenseVoiceSTT(_CFG)
_TTS = CosyVoiceTTSAdapter(_CFG)
_TELEMETRY = TelemetryHub(_CFG)
_COMMANDS = CommandRouter(_CFG)
_WEB_BRIDGE = WebBridgeManager()
_SSE_QUEUES: list[asyncio.Queue[tuple[str, Any]]] = []


def _broadcast(event: str, data: Any) -> None:
    for q in list(_SSE_QUEUES):
        try:
            q.put_nowait((event, data))
        except Exception:
            pass


class ModelIdReq(BaseModel):
    model_id: str


class ChatReq(BaseModel):
    text: str
    history: list[dict[str, str]] = []
    speak: bool = True


class TTSReq(BaseModel):
    text: str


class ConfirmReq(BaseModel):
    approved: bool


class AgentUpdateReq(BaseModel):
    id: str
    status: str | None = None
    task: str | None = None
    progress: int | None = None


class PreferencesReq(BaseModel):
    selected_mic_id: str | None = None
    selected_mic_label: str | None = None
    mic_on: bool | None = None
    camera_on: bool | None = None
    tts_auto_play: bool | None = None
    tts_muted: bool | None = None
    tts_device: str | None = None
    tts_mode: str | None = None
    tts_edge_voice: str | None = None
    tts_gemini_voice: str | None = None
    tts_sapi_voice: str | None = None
    performance_mode: bool | None = None
    workspace: str | None = None
    web_search_enabled: bool | None = None


@router.post("/preferences")
def update_preferences(req: PreferencesReq) -> dict[str, Any]:
    patch = {k: v for k, v in req.model_dump().items() if v is not None}
    saved = save_state(patch, _CFG)
    if req.tts_edge_voice is not None or req.tts_gemini_voice is not None or req.tts_sapi_voice is not None:
        _TTS.set_voices(
            edge_voice=req.tts_edge_voice,
            gemini_voice=req.tts_gemini_voice,
            sapi_voice=req.tts_sapi_voice,
        )
    if req.tts_mode is not None:
        _TTS.set_mode(req.tts_mode)
        if req.tts_mode == "cosyvoice":
            import threading

            threading.Thread(target=lambda: _TTS.ensure_started(timeout_s=90.0), daemon=True).start()
    if req.tts_mode is not None or req.tts_edge_voice is not None or req.tts_gemini_voice is not None or req.tts_sapi_voice is not None:
        _broadcast("tts", _TTS.status())
    return {"ok": True, "persisted": saved}


class CloudProviderReq(BaseModel):
    id: str
    base_url: str | None = None
    model: str | None = None
    enabled: bool | None = None
    api_key: str | None = None


@router.get("/cloud-providers")
def get_cloud_providers() -> dict[str, Any]:
    return {"providers": list_cloud_providers(_CFG)}


@router.post("/cloud-providers")
def update_cloud_provider(req: CloudProviderReq) -> dict[str, Any]:
    providers = save_cloud_provider(
        req.id,
        base_url=req.base_url,
        model=req.model,
        enabled=req.enabled,
        api_key=req.api_key,
        cfg=_CFG,
    )
    _broadcast("models", _MODELS.list_models(_WEB_BRIDGE.status()))
    return {"ok": True, "providers": providers}


@router.get("/folder-permissions")
def get_folder_permissions() -> dict[str, Any]:
    return {"rules": list_folder_rules(_CFG)}


@router.post("/folder-permissions")
async def update_folder_permissions(request: Request) -> dict[str, Any]:
    body = await request.json()
    rules = save_folder_rules(body.get("rules", []), _CFG)
    return {"ok": True, "rules": rules}


@router.post("/web-search/test")
async def test_web_search(request: Request) -> dict[str, Any]:
    body = await request.json()
    q = str(body.get("query", "香港今日天氣")).strip() or "香港今日天氣"
    try:
        res = search_web(q, max_results=3)
        return {"ok": True, "results": res}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"上網搜尋測試失敗：{exc}") from exc


@router.post("/web-bridge/heartbeat")
async def web_bridge_heartbeat(request: Request) -> dict[str, Any]:
    body = await request.json()
    res = _WEB_BRIDGE.heartbeat(body.get("tabs", []))
    if _WEB_BRIDGE.snapshot_changed():
        wb = _WEB_BRIDGE.status()
        _broadcast("web_bridge", wb)
        _broadcast("models", _MODELS.list_models(wb))
    return res


@router.websocket("/web-bridge/ws")
async def web_bridge_ws(ws: WebSocket) -> None:
    await ws.accept()
    await _WEB_BRIDGE.attach_ws(ws)
    wb = _WEB_BRIDGE.status()
    _broadcast("web_bridge", wb)
    _broadcast("models", _MODELS.list_models(wb))
    try:
        while True:
            msg = await ws.receive_json()
            mtype = msg.get("type")
            if mtype == "heartbeat":
                _WEB_BRIDGE.heartbeat(msg.get("tabs", []))
                if _WEB_BRIDGE.snapshot_changed():
                    wb = _WEB_BRIDGE.status()
                    _broadcast("web_bridge", wb)
                    _broadcast("models", _MODELS.list_models(wb))
                await ws.send_json({"type": "ack", "ok": True})
            elif mtype == "reply":
                _WEB_BRIDGE.submit_reply(
                    str(msg.get("request_id", "")),
                    bool(msg.get("ok", False)),
                    str(msg.get("reply", "")),
                    str(msg.get("error", "")),
                    raw_text=str(msg.get("raw_text", "")),
                    visuals=msg.get("visuals") or [],
                )
    except (WebSocketDisconnect, Exception):
        _WEB_BRIDGE.detach_ws(ws)
        wb = _WEB_BRIDGE.status()
        _broadcast("web_bridge", wb)
        _broadcast("models", _MODELS.list_models(wb))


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
    ext_dir = Path(__file__).resolve().parents[3] / "jarvis-chrome-bridge"
    if not ext_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"找不到擴充功能資料夾：{ext_dir}")
    subprocess.Popen(["explorer.exe", str(ext_dir)])  # noqa: S603
    return {"ok": True, "path": str(ext_dir)}


@router.post("/web-bridge/open-chrome-extensions")
def open_chrome_extensions() -> dict[str, Any]:
    ext_dir = Path(__file__).resolve().parents[3] / "jarvis-chrome-bridge"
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
    return _WEB_BRIDGE.status()


@router.get("/web-bridge/poll")
def web_bridge_poll() -> dict[str, Any]:
    return {"job": _WEB_BRIDGE.poll_job()}


@router.post("/web-bridge/reply")
async def web_bridge_reply(request: Request) -> dict[str, Any]:
    body = await request.json()
    return _WEB_BRIDGE.submit_reply(
        str(body.get("request_id", "")),
        bool(body.get("ok", False)),
        str(body.get("reply", "")),
        str(body.get("error", "")),
        raw_text=str(body.get("raw_text", "")),
        visuals=body.get("visuals") or [],
    )


@router.get("/ping")
def ping() -> dict[str, Any]:
    return {"ok": True, "service": "jarvis-desktop"}


@router.get("/state")
def get_state() -> dict[str, Any]:
    wb = _WEB_BRIDGE.status()
    return {
        "app": _CFG.get("app", {}),
        "persisted": load_state(_CFG),
        "models": _MODELS.list_models(wb),
        "web_bridge": wb,
        "cloud_providers": list_cloud_providers(_CFG),
        "folder_permissions": list_folder_rules(_CFG),
        "stt": _STT.status(),
        "tts": _TTS.status(),
        "actions_log": _COMMANDS.list_log(),
    }


@router.get("/models")
def list_models() -> dict[str, Any]:
    return _MODELS.list_models(_WEB_BRIDGE.status())


@router.post("/models/load")
def load_model(req: ModelIdReq) -> dict[str, Any]:
    try:
        active = _MODELS.load_model(req.model_id)
        _broadcast("models", _MODELS.list_models(_WEB_BRIDGE.status()))
        return {"ok": True, "active_model": active}
    except Exception as exc:
        _broadcast("models", _MODELS.list_models(_WEB_BRIDGE.status()))
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/models/unload")
def unload_model() -> dict[str, Any]:
    _MODELS.unload_active_model()
    _broadcast("models", _MODELS.list_models(_WEB_BRIDGE.status()))
    return {"ok": True}


@router.get("/models/{model_id:path}/download-preview")
def download_preview(model_id: str) -> dict[str, Any]:
    try:
        return _MODELS.get_download_preview(model_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/models/download")
async def start_download(req: ModelIdReq) -> dict[str, Any]:
    try:
        dl = await _MODELS.start_download(
            req.model_id,
            on_progress=lambda prog: _broadcast("download", prog),
        )
        _broadcast("models", _MODELS.list_models(_WEB_BRIDGE.status()))
        return dl
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/models/download/cancel")
def cancel_download(req: ModelIdReq) -> dict[str, Any]:
    res = _MODELS.cancel_download(req.model_id)
    _broadcast("models", _MODELS.list_models(_WEB_BRIDGE.status()))
    return res


@router.post("/stt/transcribe")
async def transcribe_audio(file: UploadFile = File(...)) -> dict[str, Any]:
    try:
        wav_bytes = await file.read()
        res = _STT.transcribe_wav_bytes(wav_bytes)
        return {"ok": True, **res}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"SenseVoice 聽寫失敗：{exc}") from exc


@router.post("/tts/speak")
def speak_cantonese(req: TTSReq) -> Response:
    audio_bytes, media_type, st = _TTS.synthesize(req.text)
    if audio_bytes is None:
        return Response(
            content=json.dumps({"ok": False, **st}, ensure_ascii=False),
            status_code=503,
            media_type="application/json; charset=utf-8",
        )
    return Response(content=audio_bytes, media_type=media_type)


@router.post("/chat")
async def chat(req: ChatReq) -> dict[str, Any]:
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="請輸入或講出指令")

    t0 = time.monotonic()
    models_info = _MODELS.list_models(_WEB_BRIDGE.status())
    routed = _COMMANDS.route(text, models_info["models"])
    _broadcast("actions", _COMMANDS.list_log())

    if routed["kind"] == "confirm_required":
        return {
            "kind": "confirm_required",
            "pending_action": routed["pending_action"],
            "tts": _TTS.status(),
            "elapsed_ms": round((time.monotonic() - t0) * 1000),
        }

    if routed["kind"] == "whitelist":
        return {
            "kind": "whitelist",
            "reply": routed["reply"],
            "ui_event": routed.get("ui_event"),
            "tts": _TTS.status(),
            "elapsed_ms": round((time.monotonic() - t0) * 1000),
        }

    user_content = text
    st = load_state(_CFG)
    active_source = (models_info.get("active_model") or {}).get("source", "")
    web_search_on = st.get("web_search_enabled", True)
    live_visual: dict[str, Any] | None = None
    if web_search_on and active_source != "web_bridge":
        if is_weather_query(text):
            try:
                w_ctx, w_vis = fetch_live_weather(text)
                if w_ctx:
                    user_content = f"{w_ctx}\n\n使用者問題：{text}"
                    live_visual = w_vis
            except Exception:
                pass
        elif needs_web_search(text):
            try:
                hits = search_web_detailed(text, max_results=5, fetch_top_pages=2)
                ctx = format_search_context(hits)
                if ctx:
                    user_content = f"{ctx}\n\n使用者問題：{text}"
            except Exception:
                pass

    messages = [*req.history[-10:], {"role": "user", "content": user_content}]
    try:
        resp = await _MODELS.chat_completion(messages, web_bridge=_WEB_BRIDGE)
        raw_reply = resp["choices"][0]["message"]["content"]
        parsed = extract_visual_and_clean_reply(
            reply=raw_reply,
            raw_text=str(resp.get("raw_text", "")),
            dom_visuals=resp.get("dom_visuals") or [],
            user_query=text,
        )
        final_visual = parsed["visual"] or live_visual
        model_name = (_MODELS.list_models(_WEB_BRIDGE.status()).get("active_model") or {}).get("name", "local")
        return {
            "kind": "chat",
            "reply": parsed["reply"],
            "spoken_text": parsed["spoken_text"],
            "visual": final_visual,
            "model": model_name,
            "tts": _TTS.status(),
            "elapsed_ms": round((time.monotonic() - t0) * 1000),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/actions/{action_id}/confirm")
def confirm_action(action_id: str, req: ConfirmReq) -> dict[str, Any]:
    try:
        res = _COMMANDS.confirm_action(action_id, req.approved)
        _broadcast("actions", _COMMANDS.list_log())
        return res
    except Exception as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/actions/log")
def get_actions_log() -> dict[str, Any]:
    return {"items": _COMMANDS.list_log()}


@router.get("/agents")
def get_agents() -> dict[str, Any]:
    return _TELEMETRY.read_agents()


@router.post("/agents")
def update_agent(req: AgentUpdateReq) -> dict[str, Any]:
    data = _TELEMETRY.update_agent(req.id, status=req.status, task=req.task, progress=req.progress)
    _broadcast("agents", data)
    return data


@router.post("/llm/v1/chat/completions")
async def openai_compat_proxy(request: Request) -> Any:
    """供 OpenUltron Pilot 使用的純本機 OpenAI 兼容代理端點（支援 stream）。"""
    body = await request.json()
    messages = body.get("messages", [])
    temperature = float(body.get("temperature", 0.2))
    max_tokens = int(body.get("max_tokens", 512))
    stream = bool(body.get("stream", False))
    result = await _MODELS.chat_completion(
        messages,
        temperature=temperature,
        max_tokens=max_tokens,
        inject_cantonese_prompt=False,
    )
    if not stream:
        return result

    content = ((result.get("choices") or [{}])[0].get("message") or {}).get("content", "")
    model_name = result.get("model", "local-active-model")

    async def sse_gen():
        chunk = {
            "id": result.get("id", "chatcmpl-local"),
            "object": "chat.completion.chunk",
            "model": model_name,
            "choices": [{"index": 0, "delta": {"content": content}, "finish_reason": "stop"}],
        }
        yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(sse_gen(), media_type="text/event-stream")


def _cleanup_on_exit() -> None:
    _MODELS.unload_active_model()
    _TTS.stop()


atexit.register(_cleanup_on_exit)


@router.post("/shutdown")
def shutdown_jarvis() -> dict[str, str]:
    """Unload active models, stop TTS worker, and release GPU VRAM."""
    _cleanup_on_exit()
    return {"status": "shutting_down"}


@router.get("/check")
def run_diagnostics() -> dict[str, Any]:
    from ultron.jarvis_desktop.check import run_all_checks

    return run_all_checks(_CFG, models=_MODELS, stt=_STT, tts=_TTS)


@router.get("/events")
async def sse_events(request: Request) -> StreamingResponse:
    q: asyncio.Queue[tuple[str, Any]] = asyncio.Queue(maxsize=64)
    _SSE_QUEUES.append(q)

    async def gen():
        last_tts = _TTS.status()
        last_wb = _WEB_BRIDGE.status()
        try:
            yield f"event: metrics\ndata: {json.dumps(_TELEMETRY.collect_metrics(), ensure_ascii=False)}\n\n"
            yield f"event: agents\ndata: {json.dumps(_TELEMETRY.read_agents(), ensure_ascii=False)}\n\n"
            yield f"event: tts\ndata: {json.dumps(last_tts, ensure_ascii=False)}\n\n"
            yield f"event: web_bridge\ndata: {json.dumps(last_wb, ensure_ascii=False)}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev, payload = await asyncio.wait_for(q.get(), timeout=2.0)
                    yield f"event: {ev}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield f"event: metrics\ndata: {json.dumps(_TELEMETRY.collect_metrics(), ensure_ascii=False)}\n\n"
                    cur_tts = _TTS.status()
                    if cur_tts != last_tts:
                        last_tts = cur_tts
                        yield f"event: tts\ndata: {json.dumps(cur_tts, ensure_ascii=False)}\n\n"
                    cur_wb = _WEB_BRIDGE.status()
                    if cur_wb != last_wb:
                        last_wb = cur_wb
                        yield f"event: web_bridge\ndata: {json.dumps(cur_wb, ensure_ascii=False)}\n\n"
        finally:
            if q in _SSE_QUEUES:
                _SSE_QUEUES.remove(q)

    return StreamingResponse(gen(), media_type="text/event-stream")
