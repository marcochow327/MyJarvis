"""FastAPI 路由：提供全螢幕桌面 App 所需的所有本機 API 與 SSE 事件串流。"""

from __future__ import annotations

import asyncio
import atexit
import json
import os
import subprocess
import subprocess
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

from ultron.jarvis_desktop import auto_route, perf_tracker, retention
from ultron.jarvis_desktop.cloud_models import list_cloud_providers, migrate_keys_to_dpapi, save_cloud_provider
from ultron.jarvis_desktop.command_router import CommandRouter
from ultron.jarvis_desktop.config import load_config, load_state, save_state
from ultron.jarvis_desktop.dev_workspace import read_git_workspace
from ultron.jarvis_desktop.file_access import list_folder_rules, save_folder_rules
from ultron.jarvis_desktop.hotkeys import GlobalHotkeys
from ultron.jarvis_desktop.hide_me import hide_me_status, open_hide_me, set_hide_me_preferences
from ultron.jarvis_desktop.memory_store import MemoryStore
from ultron.jarvis_desktop.model_manager import ModelManager
from ultron.jarvis_desktop.outcomes import OutcomeManager
from ultron.jarvis_desktop.privacy import clear_cloud_log, get_privacy_mode, read_cloud_log, set_privacy_mode
from ultron.jarvis_desktop.proton_vpn import open_proton_vpn, proton_vpn_status
from ultron.jarvis_desktop.routines import (
    RoutineScheduler,
    delete_routine,
    delete_watch,
    list_routines,
    list_watches,
    save_routine,
    save_watch,
)
from ultron.jarvis_desktop.security import SESSION_TOKEN, verify_local_request
from ultron.jarvis_desktop.stt_sensevoice import SenseVoiceSTT
from ultron.jarvis_desktop.telemetry_hub import TelemetryHub
from ultron.jarvis_desktop.tts_cosyvoice import CosyVoiceTTSAdapter
from ultron.jarvis_desktop.visual_extractor import extract_visual_and_clean_reply
from ultron.jarvis_desktop.wake_word import DEFAULT_WAKE_WORD, WakeWordPreFilter, check_audio_gate, match_wake_word
from ultron.jarvis_desktop.web_bridge import WebBridgeManager
from ultron.jarvis_desktop.web_search_service import (
    fetch_live_weather,
    format_search_context,
    is_weather_query,
    needs_web_search,
    search_web,
    search_web_detailed,
)

router = APIRouter(
    prefix="/api/jarvis",
    tags=["jarvis-desktop"],
    dependencies=[Depends(verify_local_request)],
)

_CFG = load_config()
_MODELS = ModelManager(_CFG)
_STT = SenseVoiceSTT(_CFG)
_KWS = WakeWordPreFilter(_CFG)
_TTS = CosyVoiceTTSAdapter(_CFG)
_TELEMETRY = TelemetryHub(_CFG)
_MEMORY = MemoryStore()
_OUTCOMES = OutcomeManager(cfg=_CFG)
_ROUTINES = RoutineScheduler(_CFG)
_COMMANDS = CommandRouter(_CFG, memory=_MEMORY, outcomes=_OUTCOMES)
_WEB_BRIDGE = WebBridgeManager()
_SSE_QUEUES: list[asyncio.Queue[tuple[str, Any]]] = []
_MAIN_LOOP: asyncio.AbstractEventLoop | None = None
_HOTKEYS: GlobalHotkeys | None = None
_ROUTINE_TASK: asyncio.Task[Any] | None = None
_EMERGENCY_TS: float = 0.0
_METRICS_LOCK = asyncio.Lock()


async def _collect_metrics() -> dict[str, Any]:
    async with _METRICS_LOCK:
        return await asyncio.to_thread(_TELEMETRY.collect_metrics)


def _broadcast(event: str, data: Any) -> None:
    for q in list(_SSE_QUEUES):
        try:
            q.put_nowait((event, data))
        except Exception:
            pass


def _broadcast_threadsafe(event: str, data: Any) -> None:
    if _MAIN_LOOP is not None and not _MAIN_LOOP.is_closed():
        _MAIN_LOOP.call_soon_threadsafe(_broadcast, event, data)
    else:
        _broadcast(event, data)


def _do_emergency_stop() -> dict[str, Any]:
    global _EMERGENCY_TS
    _EMERGENCY_TS = time.time()
    cancelled = _COMMANDS.cancel_all_pending()
    try:
        from ultron.server import pilot_mode

        if pilot_mode._RUN.locked():  # noqa: SLF001
            import ctypes

            user32 = ctypes.windll.user32
            for _ in range(2):
                user32.keybd_event(0x1B, 0, 0, 0)
                time.sleep(0.02)
                user32.keybd_event(0x1B, 0, 0x0002, 0)
                time.sleep(0.12)
    except Exception:
        pass
    _COMMANDS._record({"kind": "emergency", "title": "緊急停止", "status": "done", "detail": f"已取消 {cancelled} 項待確認操作"})  # noqa: SLF001
    payload = {"cancelled": cancelled, "ts": _EMERGENCY_TS}
    _broadcast_threadsafe("emergency_stop", payload)
    _broadcast_threadsafe("actions", _COMMANDS.list_log())
    return {"ok": True, **payload}


def _on_hotkey(action: str) -> None:
    if action == "emergency":
        _do_emergency_stop()
    elif action == "talk":
        _broadcast_threadsafe("hotkey", {"action": "toggle_talk"})


async def _run_prompt_for_routine(prompt: str) -> dict[str, Any]:
    return await _chat_core(prompt, [])


def _ensure_background_tasks() -> None:
    global _MAIN_LOOP, _HOTKEYS, _ROUTINE_TASK
    try:
        loop = asyncio.get_running_loop()
        _MAIN_LOOP = loop
        if _ROUTINE_TASK is None or _ROUTINE_TASK.done():
            _ROUTINE_TASK = loop.create_task(_ROUTINES.loop(_run_prompt_for_routine, _broadcast))
    except RuntimeError:
        pass
    if _HOTKEYS is None:
        _HOTKEYS = GlobalHotkeys(_CFG, _on_hotkey)
        _HOTKEYS.start()
        try:
            migrate_keys_to_dpapi()
            retention.prune_all(_MEMORY, _OUTCOMES, _CFG)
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
    continuous_mode: bool | None = None
    barge_in: bool | None = None
    vad_sensitivity: float | None = None
    wake_word_enabled: bool | None = None
    kws_strict_mode: bool | None = None
    vpn_enabled: bool | None = None
    vpn_region: str | None = None


@router.post("/preferences")
def update_preferences(req: PreferencesReq) -> dict[str, Any]:
    patch = {k: v for k, v in req.model_dump().items() if v is not None}
    saved = save_state(patch, _CFG)
    if req.vpn_enabled is not None or req.vpn_region is not None:
        vpn_status = set_hide_me_preferences(
            req.vpn_enabled if req.vpn_enabled is not None else bool(saved.get("vpn_enabled", False)),
            req.vpn_region,
            _CFG,
        )
        patch["vpn_status"] = vpn_status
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
    st = load_state(_CFG)
    return {
        "app": _CFG.get("app", {}),
        "persisted": st,
        "models": _MODELS.list_models(wb),
        "web_bridge": wb,
        "cloud_providers": list_cloud_providers(_CFG),
        "folder_permissions": list_folder_rules(_CFG),
        "stt": _STT.status(),
        "tts": _TTS.status(),
        "actions_log": _COMMANDS.list_log(),
        "privacy_mode": get_privacy_mode(_CFG),
        "hotkeys": _HOTKEYS.status() if _HOTKEYS else {},
        "auto_route": {
            "enabled": bool(st.get("auto_route_enabled", False)),
            "fast_model_id": str(st.get("auto_route_fast_model_id", "")),
            "strong_model_id": str(st.get("auto_route_strong_model_id", "")),
        },
        "memory_count": _MEMORY.count(),
        "wake_word": {
            "enabled": bool(st.get("wake_word_enabled", _CFG.get("stt", {}).get("wake_word_enabled", True))),
            "word": str(_CFG.get("stt", {}).get("wake_word", DEFAULT_WAKE_WORD)),
        },
        "vpn": hide_me_status(_CFG),
    }


@router.get("/vpn/status")
def get_vpn_status() -> dict[str, Any]:
    return hide_me_status(_CFG)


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
    set_hide_me_preferences(True, "United States", _CFG)
    return open_hide_me(_CFG)


@router.post("/vpn/preferences")
def update_vpn_preferences(req: PreferencesReq) -> dict[str, Any]:
    return set_hide_me_preferences(
        req.vpn_enabled if req.vpn_enabled is not None else bool(load_state(_CFG).get("vpn_enabled", False)),
        req.vpn_region,
        _CFG,
    )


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
async def transcribe_audio(file: UploadFile = File(...), partial: bool = False) -> dict[str, Any]:
    t0 = time.monotonic()
    try:
        wav_bytes = await file.read()
        res = await asyncio.to_thread(_STT.transcribe_wav_bytes, wav_bytes)
        if not partial:
            perf_tracker.record("stt", round((time.monotonic() - t0) * 1000), model="SenseVoiceSmall")
        return {"ok": True, **res}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"SenseVoice 聽寫失敗：{exc}") from exc


@router.post("/wake/check")
async def check_wake_word(file: UploadFile = File(...)) -> dict[str, Any]:
    import io
    import soundfile as sf

    wav_bytes = await file.read()
    wake_word = str(_CFG.get("stt", {}).get("wake_word", DEFAULT_WAKE_WORD))
    if not wav_bytes or len(wav_bytes) < 200:
        return {"ok": True, "matched": False, "command": "", "text": "", "matched_token": "", "wake_word": wake_word, "engine": "gate"}
    try:
        samples, sr = await asyncio.to_thread(lambda: sf.read(io.BytesIO(wav_bytes), dtype="float32"))
        gate_ok, dur_s = check_audio_gate(samples, sr)
        if not gate_ok:
            return {"ok": True, "matched": False, "command": "", "text": "", "matched_token": "", "wake_word": wake_word, "engine": "gate"}

        st = load_state(_CFG)
        kws_strict = bool(st.get("kws_strict_mode", _CFG.get("stt", {}).get("kws_strict_mode", False)))
        if _KWS.status().get("ready"):
            kws_hit = await asyncio.to_thread(_KWS.spot_jarvis, samples, sr)
            if kws_hit and dur_s <= 1.4:
                _COMMANDS._record({  # noqa: SLF001
                    "kind": "whitelist",
                    "title": f"本機喚醒詞 ({wake_word})",
                    "status": "done",
                    "detail": f"KWS 命中「{kws_hit}」",
                })
                _broadcast("actions", _COMMANDS.list_log())
                return {"ok": True, "text": kws_hit, "wake_word": wake_word, "matched": True, "command": "", "matched_token": kws_hit, "engine": "kws"}
            if not kws_hit and kws_strict:
                return {"ok": True, "matched": False, "command": "", "text": "", "matched_token": "", "wake_word": wake_word, "engine": "kws"}

        res = await asyncio.to_thread(_STT.transcribe_samples, samples, sr)
        text = (res.get("text") or "").strip()
        m = match_wake_word(text, wake_word)
        if m["matched"]:
            _COMMANDS._record({  # noqa: SLF001
                "kind": "whitelist",
                "title": f"本機喚醒詞 ({wake_word})",
                "status": "done",
                "detail": m["command"] or f"命中「{m['matched_token']}」",
            })
            _broadcast("actions", _COMMANDS.list_log())
        return {"ok": True, "text": text, "wake_word": wake_word, **m}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"喚醒詞辨識失敗：{exc}") from exc


@router.post("/tts/speak")
def speak_cantonese(req: TTSReq) -> Response:
    t0 = time.monotonic()
    audio_bytes, media_type, st = _TTS.synthesize(req.text)
    if audio_bytes is None:
        return Response(
            content=json.dumps({"ok": False, **st}, ensure_ascii=False),
            status_code=503,
            media_type="application/json; charset=utf-8",
        )
    vram = int(_TELEMETRY.query_gpu().get("vram_used_mib", 0) or 0)
    perf_tracker.record("tts", round((time.monotonic() - t0) * 1000), model=str(st.get("engine", "tts")), vram_mib=vram)
    return Response(content=audio_bytes, media_type=media_type)


async def _chat_core(text: str, history: list[dict[str, str]]) -> dict[str, Any]:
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

    if routed["kind"] == "plan_preview":
        return {
            "kind": "plan_preview",
            "plan": routed["plan"],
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

    st = load_state(_CFG)
    privacy_mode = get_privacy_mode(_CFG)
    override_id, route_reason = auto_route.pick_model(text, models_info, st, privacy_mode)
    eff_model = (
        next((m for m in models_info["models"] if m["id"] == override_id), None)
        if override_id
        else models_info.get("active_model")
    )
    active_source = (eff_model or {}).get("source", "")

    user_content = text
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

    messages = [*history[-10:], {"role": "user", "content": user_content}]
    resp = await _MODELS.chat_completion(
        messages,
        web_bridge=_WEB_BRIDGE,
        override_model_id=override_id,
        memory_block=_MEMORY.prompt_block(),
    )
    raw_reply = resp["choices"][0]["message"]["content"]
    parsed = extract_visual_and_clean_reply(
        reply=raw_reply,
        raw_text=str(resp.get("raw_text", "")),
        dom_visuals=resp.get("dom_visuals") or [],
        user_query=text,
    )
    final_visual = parsed["visual"] or live_visual
    model_name = resp.get("model_name") or (eff_model or {}).get("name", "local")
    return {
        "kind": "chat",
        "reply": parsed["reply"],
        "spoken_text": parsed["spoken_text"],
        "visual": final_visual,
        "model": model_name,
        "route_reason": route_reason,
        "tts": _TTS.status(),
        "elapsed_ms": round((time.monotonic() - t0) * 1000),
    }


@router.post("/chat")
async def chat(req: ChatReq) -> dict[str, Any]:
    _ensure_background_tasks()
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="請輸入或講出指令")
    try:
        return await _chat_core(text, req.history)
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
    return {"items": _COMMANDS.list_log(), "storage_error": _COMMANDS.log_storage_error}


@router.delete("/actions/log")
def clear_actions_log() -> dict[str, Any]:
    return {"ok": True, "deleted": _COMMANDS.clear_log()}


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


@router.get("/integrations/mcp")
def get_mcp_tools(request: Request) -> dict[str, Any]:
    manager = getattr(request.app.state, "agent_manager", None)
    discover = getattr(manager, "get_managed_agent_mcp_tools", None)
    if not callable(discover):
        return {"available": False, "tools": [], "detail": "目前桌面執行環境未載入 MCP 管理器。"}
    try:
        tools, _clients = discover()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"MCP 工具探索失敗：{exc}") from exc
    return {
        "available": True,
        "tools": [
            {
                "name": str(getattr(getattr(tool, "spec", None), "name", "")),
                "description": str(getattr(getattr(tool, "spec", None), "description", "")),
            }
            for tool in tools
            if getattr(getattr(tool, "spec", None), "name", None)
        ],
    }


@router.get("/workspace/git")
def get_git_workspace() -> dict[str, Any]:
    try:
        return read_git_workspace()
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        raise HTTPException(status_code=503, detail=f"Git 工作區讀取失敗：{exc}") from exc


@router.get("/events")
async def sse_events(request: Request) -> StreamingResponse:
    _ensure_background_tasks()
    q: asyncio.Queue[tuple[str, Any]] = asyncio.Queue(maxsize=64)
    _SSE_QUEUES.append(q)

    async def gen():
        last_tts = _TTS.status()
        last_wb = _WEB_BRIDGE.status()
        static_index = Path(__file__).resolve().parent.parent / "server" / "static" / "index.html"
        last_ui_mtime = static_index.stat().st_mtime_ns if static_index.is_file() else 0
        try:
            metrics = await _collect_metrics()
            yield f"event: metrics\ndata: {json.dumps(metrics, ensure_ascii=False)}\n\n"
            yield f"event: agents\ndata: {json.dumps(_TELEMETRY.read_agents(), ensure_ascii=False)}\n\n"
            yield f"event: tts\ndata: {json.dumps(last_tts, ensure_ascii=False)}\n\n"
            yield f"event: web_bridge\ndata: {json.dumps(last_wb, ensure_ascii=False)}\n\n"
            next_metrics = time.monotonic() + 0.2
            next_status = time.monotonic() + 2.0
            while True:
                if await request.is_disconnected():
                    break
                now = time.monotonic()
                if now >= next_metrics:
                    metrics = await _collect_metrics()
                    yield f"event: metrics\ndata: {json.dumps(metrics, ensure_ascii=False)}\n\n"
                    next_metrics = max(next_metrics + 0.2, time.monotonic())
                if now >= next_status:
                    cur_tts = _TTS.status()
                    if cur_tts != last_tts:
                        last_tts = cur_tts
                        yield f"event: tts\ndata: {json.dumps(cur_tts, ensure_ascii=False)}\n\n"
                    cur_wb = _WEB_BRIDGE.status()
                    if cur_wb != last_wb:
                        last_wb = cur_wb
                        yield f"event: web_bridge\ndata: {json.dumps(cur_wb, ensure_ascii=False)}\n\n"
                    cur_ui_mtime = static_index.stat().st_mtime_ns if static_index.is_file() else 0
                    if cur_ui_mtime and last_ui_mtime and cur_ui_mtime != last_ui_mtime:
                        last_ui_mtime = cur_ui_mtime
                        yield f"event: ui_updated\ndata: {json.dumps({'version': cur_ui_mtime})}\n\n"
                    next_status = time.monotonic() + 2.0
                try:
                    timeout = max(0.0, min(next_metrics, next_status) - time.monotonic())
                    ev, payload = await asyncio.wait_for(q.get(), timeout=timeout)
                    yield f"event: {ev}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    continue
        finally:
            if q in _SSE_QUEUES:
                _SSE_QUEUES.remove(q)

    return StreamingResponse(gen(), media_type="text/event-stream")


class PrivacyReq(BaseModel):
    mode: str


@router.get("/privacy")
def get_privacy() -> dict[str, Any]:
    return {"mode": get_privacy_mode(_CFG), "log": read_cloud_log(50)}


@router.post("/privacy")
def update_privacy(req: PrivacyReq) -> dict[str, Any]:
    try:
        m = set_privacy_mode(req.mode, _CFG)
        _broadcast("privacy", {"mode": m})
        return {"ok": True, "mode": m}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/emergency-stop")
def emergency_stop() -> dict[str, Any]:
    return _do_emergency_stop()


@router.get("/hotkeys")
def get_hotkeys() -> dict[str, Any]:
    if _HOTKEYS is None:
        return {"talk": {"combo": "ctrl+alt+j", "ok": False, "error": "尚未啟動"}, "emergency": {"combo": "ctrl+alt+shift+j", "ok": False, "error": "尚未啟動"}}
    return _HOTKEYS.status()


class PlanApproveReq(BaseModel):
    step_ids: list[str] | None = None


@router.get("/plans")
def list_all_plans() -> dict[str, Any]:
    return {"plans": _OUTCOMES.list_plans(20)}


@router.get("/plans/{plan_id}")
def get_one_plan(plan_id: str) -> dict[str, Any]:
    try:
        return _OUTCOMES.get_plan(plan_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/plans/{plan_id}/approve")
async def approve_plan(plan_id: str, req: PlanApproveReq) -> dict[str, Any]:
    started_ts = time.time()
    try:
        res = await asyncio.to_thread(
            _OUTCOMES.execute_plan,
            plan_id,
            req.step_ids,
            lambda: _EMERGENCY_TS > started_ts,
        )
        _COMMANDS._record({"kind": "plan", "title": f"執行計劃 {plan_id}", "status": res["status"], "detail": f"完成 {res['done']}，失敗 {res['errors']}"})  # noqa: SLF001
        _broadcast("actions", _COMMANDS.list_log())
        return res
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/plans/{plan_id}/cancel")
def cancel_plan(plan_id: str) -> dict[str, Any]:
    try:
        res = _OUTCOMES.cancel_plan(plan_id)
        _COMMANDS._record({"kind": "plan", "title": f"取消計劃 {plan_id}", "status": "cancelled", "detail": "使用者取消"})  # noqa: SLF001
        _broadcast("actions", _COMMANDS.list_log())
        return res
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/plans/{plan_id}/undo")
async def undo_plan(plan_id: str) -> dict[str, Any]:
    try:
        res = await asyncio.to_thread(_OUTCOMES.undo_plan, plan_id)
        _COMMANDS._record({"kind": "plan", "title": f"還原計劃 {plan_id}", "status": "undone", "detail": f"已還原 {res['restored']} 項"})  # noqa: SLF001
        _broadcast("actions", _COMMANDS.list_log())
        return res
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class MemoryAddReq(BaseModel):
    text: str
    category: str = "fact"


@router.get("/memory")
def get_memories() -> dict[str, Any]:
    return {"items": _MEMORY.list(200)}


@router.post("/memory")
def add_memory(req: MemoryAddReq) -> dict[str, Any]:
    try:
        item = _MEMORY.add(req.text, category=req.category, source="settings")
        return {"ok": True, "item": item}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/memory/{mem_id}")
def delete_memory(mem_id: int) -> dict[str, Any]:
    ok = _MEMORY.delete(mem_id)
    if not ok:
        raise HTTPException(status_code=404, detail="找不到該記憶")
    return {"ok": True}


class RoutineReq(BaseModel):
    id: str | None = None
    name: str
    cron: str
    prompt: str
    enabled: bool = True


class WatchReq(BaseModel):
    path: str
    enabled: bool = True


@router.get("/routines")
def get_routines() -> dict[str, Any]:
    return {"routines": list_routines(_CFG), "watches": list_watches(_CFG)}


@router.post("/routines")
def upsert_routine(req: RoutineReq) -> dict[str, Any]:
    try:
        items = save_routine(req.model_dump(), _CFG)
        return {"ok": True, "routines": items}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/routines/{rid}")
def remove_routine(rid: str) -> dict[str, Any]:
    return {"ok": True, "routines": delete_routine(rid, _CFG)}


@router.post("/routines/{rid}/run")
async def run_routine_now(rid: str) -> dict[str, Any]:
    _ensure_background_tasks()
    r = next((x for x in list_routines(_CFG) if x.get("id") == rid), None)
    if not r:
        raise HTTPException(status_code=404, detail="找不到例行任務")
    try:
        res = await _chat_core(str(r["prompt"]), [])
        _broadcast("routine_result", {"routine": r, **res})
        return {"ok": True, **res}
    except Exception as exc:
        _broadcast("routine_result", {"routine": r, "error": str(exc)})
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/folder-watches")
def add_folder_watch(req: WatchReq) -> dict[str, Any]:
    try:
        watches = save_watch(req.path, req.enabled, _CFG)
        return {"ok": True, "watches": watches}
    except (PermissionError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/folder-watches/{wid}")
def remove_folder_watch(wid: str) -> dict[str, Any]:
    return {"ok": True, "watches": delete_watch(wid, _CFG)}


class AutoRouteReq(BaseModel):
    enabled: bool
    fast_model_id: str = ""
    strong_model_id: str = ""


@router.post("/auto-route")
def update_auto_route(req: AutoRouteReq) -> dict[str, Any]:
    save_state(
        {
            "auto_route_enabled": bool(req.enabled),
            "auto_route_fast_model_id": req.fast_model_id.strip(),
            "auto_route_strong_model_id": req.strong_model_id.strip(),
        },
        _CFG,
    )
    return {"ok": True}


@router.get("/session")
def get_session_token() -> dict[str, Any]:
    return {"ok": True, "token": SESSION_TOKEN}


@router.get("/models/fallbacks")
def get_fallback_models(exclude_id: str = "") -> dict[str, Any]:
    wb = _WEB_BRIDGE.status()
    return {
        "candidates": _MODELS.list_fallback_candidates(
            exclude_id=exclude_id or None,
            web_bridge_status=wb,
            privacy_mode=get_privacy_mode(_CFG),
        )
    }


@router.post("/chat/stream")
async def chat_stream(req: ChatReq) -> StreamingResponse:
    _ensure_background_tasks()
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="請輸入或講出指令")

    def _sse(ev: str, data: Any) -> str:
        return f"event: {ev}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    async def gen():
        t0 = time.monotonic()
        models_info = _MODELS.list_models(_WEB_BRIDGE.status())
        routed = _COMMANDS.route(text, models_info["models"])
        _broadcast("actions", _COMMANDS.list_log())

        if routed["kind"] == "confirm_required":
            yield _sse("complete", {
                "kind": "confirm_required",
                "pending_action": routed["pending_action"],
                "tts": _TTS.status(),
                "elapsed_ms": round((time.monotonic() - t0) * 1000),
            })
            return

        if routed["kind"] == "plan_preview":
            yield _sse("complete", {
                "kind": "plan_preview",
                "plan": routed["plan"],
                "tts": _TTS.status(),
                "elapsed_ms": round((time.monotonic() - t0) * 1000),
            })
            return

        if routed["kind"] == "whitelist":
            yield _sse("complete", {
                "kind": "whitelist",
                "reply": routed["reply"],
                "ui_event": routed.get("ui_event"),
                "tts": _TTS.status(),
                "elapsed_ms": round((time.monotonic() - t0) * 1000),
            })
            return

        st = load_state(_CFG)
        privacy_mode = get_privacy_mode(_CFG)
        override_id, route_reason = auto_route.pick_model(text, models_info, st, privacy_mode)
        eff_model = (
            next((m for m in models_info["models"] if m["id"] == override_id), None)
            if override_id
            else models_info.get("active_model")
        )
        active_source = (eff_model or {}).get("source", "")
        user_content = text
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
        full_reply = ""
        sent_buf = ""
        ttft_ms: int | None = None
        meta: dict[str, Any] = {}
        try:
            async for item in _MODELS.stream_chat_completion(
                messages,
                web_bridge=_WEB_BRIDGE,
                override_model_id=override_id,
                memory_block=_MEMORY.prompt_block(),
            ):
                if item.get("type") == "delta":
                    delta = str(item.get("text", ""))
                    if not delta:
                        continue
                    if ttft_ms is None:
                        ttft_ms = round((time.monotonic() - t0) * 1000)
                    full_reply += delta
                    sent_buf += delta
                    yield _sse("delta", {"delta": delta})
                    while True:
                        idx = -1
                        for sep in ("。", "！", "？", "!", "?", "\n"):
                            pos = sent_buf.find(sep)
                            if pos >= 0 and (idx < 0 or pos < idx):
                                idx = pos
                        if idx < 0:
                            break
                        piece = sent_buf[: idx + 1].strip()
                        sent_buf = sent_buf[idx + 1 :]
                        if len(piece) >= 6:
                            yield _sse("sentence", {"sentence": piece})
                elif item.get("type") == "meta":
                    meta = item

            if sent_buf.strip():
                yield _sse("sentence", {"sentence": sent_buf.strip()})

            parsed = extract_visual_and_clean_reply(
                reply=full_reply,
                raw_text=str(meta.get("raw_text", "")),
                dom_visuals=meta.get("dom_visuals") or [],
                user_query=text,
            )
            final_visual = parsed["visual"] or live_visual
            model_name = meta.get("model_name") or (eff_model or {}).get("name", "local")
            elapsed_ms = round((time.monotonic() - t0) * 1000)
            vram = int(_TELEMETRY.query_gpu().get("vram_used_mib", 0) or 0)
            perf_tracker.record("llm", elapsed_ms, ttft_ms=ttft_ms, model=str(model_name), vram_mib=vram)
            yield _sse("complete", {
                "kind": "chat",
                "reply": parsed["reply"],
                "spoken_text": parsed["spoken_text"],
                "visual": final_visual,
                "model": model_name,
                "route_reason": route_reason,
                "tts": _TTS.status(),
                "elapsed_ms": elapsed_ms,
                "ttft_ms": ttft_ms,
            })
        except Exception as exc:
            exclude = (eff_model or {}).get("id")
            cands = _MODELS.list_fallback_candidates(
                exclude_id=exclude,
                web_bridge_status=_WEB_BRIDGE.status(),
                privacy_mode=privacy_mode,
            )
            yield _sse("error", {"detail": str(exc), "fallback_candidates": cands})

    return StreamingResponse(gen(), media_type="text/event-stream")


class RetentionReq(BaseModel):
    days: int


@router.get("/retention")
def get_retention() -> dict[str, Any]:
    return {"retention_days": retention.get_retention_days(_CFG)}


@router.post("/retention")
def update_retention(req: RetentionReq) -> dict[str, Any]:
    days = retention.set_retention_days(req.days, _CFG)
    pruned = retention.prune_all(_MEMORY, _OUTCOMES, _CFG)
    return {"ok": True, "retention_days": days, **pruned}


@router.delete("/memory")
def clear_all_memories() -> dict[str, Any]:
    return {"ok": True, "deleted": _MEMORY.clear_all()}


@router.delete("/privacy/log")
def clear_privacy_cloud_log() -> dict[str, Any]:
    return {"ok": True, "deleted": clear_cloud_log()}


@router.delete("/plans")
def clear_all_plans() -> dict[str, Any]:
    return {"ok": True, "deleted": _OUTCOMES.clear_all()}


@router.get("/perf")
def get_perf_summary() -> dict[str, Any]:
    return perf_tracker.summary(60)


@router.delete("/perf")
def clear_perf_summary() -> dict[str, Any]:
    perf_tracker.clear()
    return {"ok": True}
