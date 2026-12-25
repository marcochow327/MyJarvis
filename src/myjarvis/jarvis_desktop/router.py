"""FastAPI 主路由聚合與核心對話／SSE 事件串流。"""

from __future__ import annotations

import asyncio
import atexit
import json
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from myjarvis.jarvis_desktop import auto_route, perf_tracker, retention
from myjarvis.jarvis_desktop.cloud_models import migrate_keys_to_dpapi
from myjarvis.jarvis_desktop.command_router import CommandRouter
from myjarvis.jarvis_desktop.constraints import collect_deployment_constraints
from myjarvis.jarvis_desktop.gpu_lease import GpuLeaseManager
from myjarvis.jarvis_desktop.local_docs import LocalDocumentIndex
from myjarvis.jarvis_desktop.skills_runtime import MyJarvisSkillRuntime
from myjarvis.jarvis_desktop.config import load_config, load_state
from myjarvis.jarvis_desktop.conversation_store import ConversationStore
from myjarvis.jarvis_desktop.hotkeys import GlobalHotkeys
from myjarvis.jarvis_desktop.knowledge_store import KnowledgeStore
from myjarvis.jarvis_desktop.memory_store import MemoryStore
from myjarvis.jarvis_desktop.model_manager import ModelManager
from myjarvis.jarvis_desktop.outcomes import OutcomeManager
from myjarvis.jarvis_desktop.privacy import get_privacy_mode, redact_text
from myjarvis.jarvis_desktop.routines import RoutineScheduler
from myjarvis.jarvis_desktop.security import verify_local_request
from myjarvis.jarvis_desktop.stt_sensevoice import SenseVoiceSTT
from myjarvis.jarvis_desktop.telemetry_hub import TelemetryHub
from myjarvis.jarvis_desktop.tts_cosyvoice import CosyVoiceTTSAdapter
from myjarvis.jarvis_desktop.visual_extractor import extract_visual_and_clean_reply
from myjarvis.jarvis_desktop.wake_word import WakeWordPreFilter
from myjarvis.jarvis_desktop.web_bridge import WebBridgeManager
from myjarvis.jarvis_desktop.web_search_service import (
    fetch_live_weather,
    format_search_context,
    is_weather_query,
    needs_web_search,
    resolve_followup_search_query,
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
_CONVERSATIONS = ConversationStore()
_KNOWLEDGE = KnowledgeStore(cfg=_CFG)
_OUTCOMES = OutcomeManager(cfg=_CFG)
_LOCAL_DOCS = LocalDocumentIndex(cfg=_CFG)
_GPU_LEASE = GpuLeaseManager(telemetry=_TELEMETRY, models=_MODELS, tts=_TTS)
_SKILLS = MyJarvisSkillRuntime(
    cfg=_CFG,
    telemetry=_TELEMETRY,
    models=_MODELS,
    outcomes=_OUTCOMES,
    local_docs=_LOCAL_DOCS,
    memory=_MEMORY,
    gpu_lease=_GPU_LEASE,
)
_ROUTINES = RoutineScheduler(_CFG)
_COMMANDS = CommandRouter(_CFG, memory=_MEMORY, outcomes=_OUTCOMES, skills=_SKILLS, local_docs=_LOCAL_DOCS)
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
    cancelled += _SKILLS.cancel_all()
    try:
        from myjarvis.server import pilot_mode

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
            retention.prune_all(_MEMORY, _OUTCOMES, _CFG, conversations=_CONVERSATIONS)
        except Exception:
            pass


class ChatReq(BaseModel):
    text: str
    history: list[dict[str, str]] = []
    speak: bool = True
    conversation_id: str | None = None
    images: list[str] = []


def _validate_images(images: list[str]) -> list[str]:
    valid: list[str] = []
    for img in (images or [])[:4]:
        s = str(img or "").strip()
        if s.startswith("data:image/") and len(s) <= 8_000_000:
            valid.append(s)
    return valid


def _build_user_message_content(user_content: str, images: list[str]) -> str | list[dict[str, Any]]:
    valid = _validate_images(images)
    if not valid:
        return user_content
    parts: list[dict[str, Any]] = [{"type": "text", "text": user_content}]
    for img in valid:
        parts.append({"type": "image_url", "image_url": {"url": img}})
    return parts


async def _prepare_chat_context(
    text: str,
    models_info: dict[str, Any],
    history: list[dict[str, str]] | None = None,
) -> tuple[str, str | None, str, dict[str, Any] | None, dict[str, Any] | None, str]:
    st = load_state(_CFG)
    privacy_mode = get_privacy_mode(_CFG)
    override_id, route_reason = auto_route.pick_model(text, models_info, st, privacy_mode, cfg=_CFG)
    eff_model = (
        next((m for m in models_info["models"] if m["id"] == override_id), None)
        if override_id
        else models_info.get("active_model")
    )
    active_source = (eff_model or {}).get("source", "")

    context_blocks: list[str] = []
    if st.get("knowledge_rag_enabled", True):
        try:
            kb_block = await asyncio.to_thread(_KNOWLEDGE.prompt_block, text)
            if kb_block:
                context_blocks.append(kb_block)
        except Exception:
            pass

    web_search_on = st.get("web_search_enabled", True)
    live_visual: dict[str, Any] | None = None
    if web_search_on and active_source != "web_bridge" and privacy_mode != "strict":
        contextual_query = resolve_followup_search_query(text, history)
        search_query = redact_text(contextual_query)[0] if privacy_mode == "guarded" else contextual_query
        if is_weather_query(search_query):
            try:
                w_ctx, w_vis = await asyncio.to_thread(fetch_live_weather, search_query)
                if w_ctx:
                    context_blocks.append(w_ctx)
                    live_visual = w_vis
            except Exception:
                pass
        elif needs_web_search(search_query):
            try:
                hits = await asyncio.to_thread(search_web_detailed, search_query, 5, 2)
                ctx = format_search_context(hits)
                if ctx:
                    context_blocks.append(ctx)
            except Exception:
                pass

    user_content = (
        "\n\n".join(context_blocks) + f"\n\n使用者問題：{text}"
        if context_blocks
        else text
    )
    return user_content, override_id, route_reason, eff_model, live_visual, privacy_mode


async def _chat_core(
    text: str,
    history: list[dict[str, str]],
    *,
    conversation_id: str | None = None,
    images: list[str] | None = None,
) -> dict[str, Any]:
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

    user_content, override_id, route_reason, eff_model, live_visual, _ = await _prepare_chat_context(
        text, models_info, history=history
    )
    if not images and any(k in text.lower() for k in ("睇我個芒", "睇下我個芒", "睇我個螢幕", "睇下我個螢幕", "see my screen")):
        from myjarvis.jarvis_desktop.screen_inspect_skill import capture_screen_snapshot
        from urllib.parse import quote

        snap = capture_screen_snapshot(note=text)
        if snap.get("ok") and snap.get("data_url"):
            images = [snap["data_url"]]
            live_visual = {
                "kind": "image",
                "title": "目前螢幕畫面",
                "src": f"/api/jarvis/media/file?path={quote(snap['image_path'])}",
                "file_path": snap["image_path"],
            }

    if (
        eff_model
        and eff_model.get("source") in ("locmodel", "ollama", "cloud")
        and not images
        and bool(_CFG.get("locmodel", {}).get("tool_calling", True))
    ):
        from myjarvis.jarvis_desktop.local_tool_loop import run_local_tool_loop
        from myjarvis.jarvis_desktop.privacy import is_local_only

        tool_res = await run_local_tool_loop(
            text,
            history[-10:],
            models=_MODELS,
            skills_runtime=_SKILLS,
            cfg=_CFG,
            memory_block=_MEMORY.prompt_block(),
            local_only=is_local_only(_CFG),
            override_model_id=override_id,
        )
        if tool_res.get("kind") == "confirm_required":
            ps = tool_res["pending_skill"]
            pending = _COMMANDS._create_pending(
                kind="skill_confirm",
                title=f"批核執行技能：{ps['skill']}",
                will_do=f"即將執行需要確認的本機技能「{ps['skill']}」，參數：{json.dumps(ps.get('inputs') or {}, ensure_ascii=False)}",
                target=json.dumps({"skill": ps["skill"], "inputs": ps.get("inputs") or {}}, ensure_ascii=False),
                risk_reason="此技能屬於 approval_gated 安全等級，執行前必須由你確認。",
            )
            return {
                "kind": "confirm_required",
                "pending_action": pending["pending_action"],
                "tts": _TTS.status(),
                "elapsed_ms": round((time.monotonic() - t0) * 1000),
            }
        if tool_res.get("kind") == "chat":
            parsed = extract_visual_and_clean_reply(
                reply=tool_res["reply"],
                raw_text=tool_res["reply"],
                dom_visuals=[],
                user_query=text,
            )
            final_visual = tool_res.get("visual") or parsed["visual"] or live_visual
            model_name = tool_res.get("model_name") or (eff_model or {}).get("name", "local")
            elapsed_ms = round((time.monotonic() - t0) * 1000)
            conv_id = conversation_id
            if conv_id is not None:
                _CONVERSATIONS.append_message(conv_id, role="user", text=text)
                _CONVERSATIONS.append_message(
                    conv_id,
                    role="assistant",
                    text=parsed["reply"],
                    spoken_text=parsed["spoken_text"],
                    visual=final_visual,
                    model=str(model_name),
                    elapsed_ms=elapsed_ms,
                    route_reason=route_reason,
                )
            return {
                "kind": "chat",
                "conversation_id": conv_id,
                "reply": parsed["reply"],
                "spoken_text": parsed["spoken_text"],
                "visual": final_visual,
                "model": model_name,
                "route_reason": route_reason,
                "tool_trace": tool_res.get("tool_trace", []),
                "tts": _TTS.status(),
                "elapsed_ms": elapsed_ms,
            }

    if images and eff_model and not eff_model.get("supports_vision"):
        raise RuntimeError(
            f"模型「{eff_model.get('name', '目前模型')}」不支援圖像分析（無視覺元件），請切換至標有「視覺」嘅模型重試。"
        )

    msg_content = _build_user_message_content(user_content, images or [])
    clean_history = [m for m in history[-16:] if str(m.get("content") or "").strip()]
    messages = [*clean_history, {"role": "user", "content": msg_content}]
    resp = await _MODELS.chat_completion(
        messages,
        web_bridge=_WEB_BRIDGE,
        override_model_id=override_id,
        memory_block=_MEMORY.prompt_block(),
    )
    raw_reply = resp["choices"][0]["message"]["content"]
    from myjarvis.jarvis_desktop.local_tool_loop import looks_like_capability_refusal, rescue_with_local_skill
    from myjarvis.jarvis_desktop.privacy import is_local_only

    rescued_visual: dict[str, Any] | None = None
    if looks_like_capability_refusal(str(raw_reply or "")):
        rescued = await rescue_with_local_skill(text, _SKILLS, local_only=is_local_only(_CFG))
        if rescued is not None:
            if rescued["kind"] == "confirm_required":
                ps = rescued["pending_skill"]
                pending = _COMMANDS._create_pending(
                    kind="skill_confirm",
                    title=f"批核執行技能：{ps['skill']}",
                    will_do=f"即將執行需要確認的本機技能「{ps['skill']}」，參數：{json.dumps(ps.get('inputs') or {}, ensure_ascii=False)}",
                    target=json.dumps({"skill": ps["skill"], "inputs": ps.get("inputs") or {}}, ensure_ascii=False),
                    risk_reason="此技能屬於 approval_gated 安全等級，執行前必須由你確認。",
                )
                return {
                    "kind": "confirm_required",
                    "pending_action": pending["pending_action"],
                    "tts": _TTS.status(),
                    "elapsed_ms": round((time.monotonic() - t0) * 1000),
                }
            raw_reply = rescued["reply"]
            rescued_visual = rescued.get("visual")
    parsed = extract_visual_and_clean_reply(
        reply=raw_reply,
        raw_text=str(resp.get("raw_text", "")),
        dom_visuals=resp.get("dom_visuals") or [],
        user_query=text,
    )
    final_visual = rescued_visual or parsed["visual"] or live_visual
    model_name = resp.get("model_name") or (eff_model or {}).get("name", "local")
    elapsed_ms = round((time.monotonic() - t0) * 1000)

    conv_id = conversation_id
    if conv_id is not None:
        _CONVERSATIONS.append_message(conv_id, role="user", text=text)
        _CONVERSATIONS.append_message(
            conv_id,
            role="assistant",
            text=parsed["reply"],
            spoken_text=parsed["spoken_text"],
            visual=final_visual,
            model=str(model_name),
            elapsed_ms=elapsed_ms,
            route_reason=route_reason,
        )

    return {
        "kind": "chat",
        "conversation_id": conv_id,
        "reply": parsed["reply"],
        "spoken_text": parsed["spoken_text"],
        "visual": final_visual,
        "model": model_name,
        "route_reason": route_reason,
        "tts": _TTS.status(),
        "elapsed_ms": elapsed_ms,
    }


@router.post("/chat")
async def chat(req: ChatReq) -> dict[str, Any]:
    _ensure_background_tasks()
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="請輸入或講出指令")
    try:
        return await _chat_core(text, req.history, conversation_id=req.conversation_id, images=req.images)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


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
    for store in (_MEMORY, _CONVERSATIONS, _KNOWLEDGE, _TELEMETRY):
        try:
            store.close()
        except Exception:
            pass


atexit.register(_cleanup_on_exit)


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
        agent_steps: list[dict[str, str]] = []
        full_thoughts = ""

        def _emit_step(step_id: str, label: str, status: str, detail: str = "") -> str:
            for st in agent_steps:
                if st["id"] == step_id:
                    st["label"] = label
                    st["status"] = status
                    st["detail"] = detail
                    return _sse("step", st)
            st = {"id": step_id, "label": label, "status": status, "detail": detail}
            agent_steps.append(st)
            return _sse("step", st)

        yield _emit_step("route", "分析指令與安全路由", "running")
        models_info = _MODELS.list_models(_WEB_BRIDGE.status())
        routed = _COMMANDS.route(text, models_info["models"])
        _broadcast("actions", _COMMANDS.list_log())
        yield _emit_step("route", "分析指令與安全路由", "done", routed.get("kind", "chat"))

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

        conv_id = req.conversation_id
        if not conv_id:
            conv_id = _CONVERSATIONS.create_conversation(title=text[:28] or "新對話")["id"]
        _CONVERSATIONS.append_message(conv_id, role="user", text=text)

        yield _emit_step("context", "準備上下文（知識庫／搜尋／氣象）", "running")
        user_content, override_id, route_reason, eff_model, live_visual, privacy_mode = await _prepare_chat_context(
            text, models_info, history=req.history
        )
        yield _emit_step("context", "準備上下文（知識庫／搜尋／氣象）", "done", route_reason or "就緒")
        req_images = list(req.images or [])
        if not req_images and any(k in text.lower() for k in ("睇我個芒", "睇下我個芒", "睇我個螢幕", "睇下我個螢幕", "see my screen")):
            from myjarvis.jarvis_desktop.screen_inspect_skill import capture_screen_snapshot
            from urllib.parse import quote

            snap = capture_screen_snapshot(note=text)
            if snap.get("ok") and snap.get("data_url"):
                req_images = [snap["data_url"]]
                live_visual = {
                    "kind": "image",
                    "title": "目前螢幕畫面",
                    "src": f"/api/jarvis/media/file?path={quote(snap['image_path'])}",
                    "file_path": snap["image_path"],
                }

        if (
            eff_model
            and eff_model.get("source") in ("locmodel", "ollama", "cloud")
            and not req_images
            and bool(_CFG.get("locmodel", {}).get("tool_calling", True))
        ):
            from myjarvis.jarvis_desktop.local_tool_loop import stream_local_tool_loop
            from myjarvis.jarvis_desktop.privacy import is_local_only

            handled_by_tool_loop = False
            async for ev in stream_local_tool_loop(
                text,
                req.history[-10:],
                models=_MODELS,
                skills_runtime=_SKILLS,
                cfg=_CFG,
                memory_block=_MEMORY.prompt_block(),
                local_only=is_local_only(_CFG),
                override_model_id=override_id,
            ):
                ev_type = ev.get("type")
                if ev_type in ("skip", "fallback"):
                    break
                if ev_type == "confirm_required":
                    ps = ev["pending_skill"]
                    pending = _COMMANDS._create_pending(
                        kind="skill_confirm",
                        title=f"批核執行技能：{ps['skill']}",
                        will_do=f"即將執行需要確認的本機技能「{ps['skill']}」，參數：{json.dumps(ps.get('inputs') or {}, ensure_ascii=False)}",
                        target=json.dumps({"skill": ps["skill"], "inputs": ps.get("inputs") or {}}, ensure_ascii=False),
                        risk_reason="此技能屬於 approval_gated 安全等級，執行前必須由你確認。",
                    )
                    yield _sse("complete", {
                        "kind": "confirm_required",
                        "pending_action": pending["pending_action"],
                        "tts": _TTS.status(),
                        "elapsed_ms": round((time.monotonic() - t0) * 1000),
                    })
                    return
                if ev_type == "thought" and ev.get("text"):
                    th = str(ev["text"])
                    full_thoughts += th
                    yield _sse("thought", {"delta": th})
                    continue
                if ev_type == "tool_start":
                    for sk in (ev.get("skills") or []):
                        yield _emit_step(f"tool_{sk}", f"執行本機技能：{sk}", "running")
                    yield _sse("tool_start", {"skills": ev.get("skills") or []})
                    continue
                if ev_type == "tool_done":
                    for tr in (ev.get("tool_trace") or []):
                        sk = str(tr.get("skill") or "")
                        if sk:
                            yield _emit_step(
                                f"tool_{sk}",
                                f"執行本機技能：{sk}",
                                "done" if tr.get("ok", True) else "error",
                                f"{tr.get('elapsed_ms', 0)} ms",
                            )
                    yield _sse("tool_done", {"skills": [t.get("skill") for t in (ev.get("tool_trace") or [])]})
                    continue
                if ev_type == "delta":
                    handled_by_tool_loop = True
                    delta_txt = str(ev.get("text") or "")
                    if delta_txt:
                        yield _sse("delta", {"delta": delta_txt})
                elif ev_type == "complete":
                    handled_by_tool_loop = True
                    reply_txt = str(ev.get("reply") or "")
                    parsed = extract_visual_and_clean_reply(
                        reply=reply_txt,
                        raw_text=reply_txt,
                        dom_visuals=[],
                        user_query=text,
                    )
                    final_visual = ev.get("visual") or parsed["visual"] or live_visual
                    model_name = ev.get("model_name") or (eff_model or {}).get("name", "local")
                    elapsed_ms = round((time.monotonic() - t0) * 1000)
                    _CONVERSATIONS.append_message(
                        conv_id,
                        role="assistant",
                        text=parsed["reply"],
                        spoken_text=parsed["spoken_text"],
                        visual=final_visual,
                        model=str(model_name),
                        elapsed_ms=elapsed_ms,
                        route_reason=route_reason,
                        thoughts=full_thoughts,
                        steps=agent_steps,
                    )
                    yield _sse("complete", {
                        "kind": "chat",
                        "conversation_id": conv_id,
                        "reply": parsed["reply"],
                        "spoken_text": parsed["spoken_text"],
                        "visual": final_visual,
                        "model": model_name,
                        "route_reason": route_reason,
                        "tool_trace": ev.get("tool_trace", []),
                        "steps": agent_steps,
                        "thoughts": full_thoughts,
                        "tts": _TTS.status(),
                        "elapsed_ms": elapsed_ms,
                    })
                    return
            if handled_by_tool_loop:
                return

        if req_images and eff_model and not eff_model.get("supports_vision"):
            cands = _MODELS.list_fallback_candidates(
                exclude_id=eff_model.get("id"),
                web_bridge_status=_WEB_BRIDGE.status(),
                privacy_mode=privacy_mode,
                require_vision=True,
            )
            yield _sse(
                "error",
                {
                    "detail": f"模型「{eff_model.get('name', '目前模型')}」不支援圖像分析（無視覺元件），請切換至標有「視覺」嘅模型重試。",
                    "fallback_candidates": cands,
                },
            )
            return

        msg_content = _build_user_message_content(user_content, req_images)
        clean_history = [m for m in req.history[-16:] if str(m.get("content") or "").strip()]
        messages = [*clean_history, {"role": "user", "content": msg_content}]
        full_reply = ""
        sent_buf = ""
        ttft_ms: int | None = None
        meta: dict[str, Any] = {}
        infer_model_label = (eff_model or {}).get("name", "local")
        yield _emit_step("infer", f"模型推論（{infer_model_label}）", "running")
        try:
            async for item in _MODELS.stream_chat_completion(
                messages,
                web_bridge=_WEB_BRIDGE,
                override_model_id=override_id,
                memory_block=_MEMORY.prompt_block(),
            ):
                if item.get("type") == "thought":
                    th = str(item.get("text", ""))
                    if th:
                        full_thoughts += th
                        yield _sse("thought", {"delta": th})
                elif item.get("type") == "delta":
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

            if not full_reply.strip():
                raise RuntimeError("模型回傳空白內容，請重試或切換後備模型。")

            from myjarvis.jarvis_desktop.local_tool_loop import looks_like_capability_refusal, rescue_with_local_skill
            from myjarvis.jarvis_desktop.privacy import is_local_only

            rescued_visual: dict[str, Any] | None = None
            if looks_like_capability_refusal(full_reply):
                rescued = await rescue_with_local_skill(text, _SKILLS, local_only=is_local_only(_CFG))
                if rescued is not None:
                    if rescued["kind"] == "confirm_required":
                        ps = rescued["pending_skill"]
                        pending = _COMMANDS._create_pending(
                            kind="skill_confirm",
                            title=f"批核執行技能：{ps['skill']}",
                            will_do=f"即將執行需要確認的本機技能「{ps['skill']}」，參數：{json.dumps(ps.get('inputs') or {}, ensure_ascii=False)}",
                            target=json.dumps({"skill": ps["skill"], "inputs": ps.get("inputs") or {}}, ensure_ascii=False),
                            risk_reason="此技能屬於 approval_gated 安全等級，執行前必須由你確認。",
                        )
                        yield _sse("complete", {
                            "kind": "confirm_required",
                            "pending_action": pending["pending_action"],
                            "tts": _TTS.status(),
                            "elapsed_ms": round((time.monotonic() - t0) * 1000),
                        })
                        return
                    full_reply = str(rescued["reply"] or full_reply)
                    rescued_visual = rescued.get("visual")
                    yield _emit_step("rescue", "自動改用本機技能補救", "done", str(rescued.get("skill") or ""))

            parsed = extract_visual_and_clean_reply(
                reply=full_reply,
                raw_text=str(meta.get("raw_text", "")),
                dom_visuals=meta.get("dom_visuals") or [],
                user_query=text,
            )
            final_visual = rescued_visual or parsed["visual"] or live_visual
            model_name = meta.get("model_name") or (eff_model or {}).get("name", "local")
            elapsed_ms = round((time.monotonic() - t0) * 1000)
            vram = int((await asyncio.to_thread(_TELEMETRY.query_gpu)).get("vram_used_mib", 0) or 0)
            perf_tracker.record("llm", elapsed_ms, ttft_ms=ttft_ms, model=str(model_name), vram_mib=vram)

            _CONVERSATIONS.append_message(
                conv_id,
                role="assistant",
                text=parsed["reply"],
                spoken_text=parsed["spoken_text"],
                visual=final_visual,
                model=str(model_name),
                elapsed_ms=elapsed_ms,
                route_reason=route_reason,
                thoughts=full_thoughts,
                steps=agent_steps,
            )

            yield _emit_step("infer", f"模型推論（{model_name}）", "done", f"{elapsed_ms} ms")
            yield _sse("complete", {
                "kind": "chat",
                "conversation_id": conv_id,
                "reply": parsed["reply"],
                "spoken_text": parsed["spoken_text"],
                "visual": final_visual,
                "model": model_name,
                "route_reason": route_reason,
                "steps": agent_steps,
                "thoughts": full_thoughts,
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


from myjarvis.jarvis_desktop.routers import (  # noqa: E402
    conversations as _conversations_router,
    knowledge as _knowledge_router,
    models as _models_router,
    privacy as _privacy_router,
    voice as _voice_router,
    workspace as _workspace_router,
)

router.include_router(_models_router.router)
router.include_router(_voice_router.router)
router.include_router(_privacy_router.router)
router.include_router(_workspace_router.router)
router.include_router(_conversations_router.router)
router.include_router(_knowledge_router.router)


class SkillRunReq(BaseModel):
    inputs: dict[str, Any] = {}
    timeout_seconds: float | None = None
    local_only: bool | None = None
    approved: bool = False


class DocIndexReq(BaseModel):
    path: str


class DocSearchReq(BaseModel):
    query: str
    top_k: int = 5
    root_filter: str | None = None


class DocSourceReq(BaseModel):
    source_path: str


class AgentUpdateReq(BaseModel):
    status: str | None = None
    task: str | None = None
    progress: int | None = None
    delta_progress: int | None = None
    reset: bool = False


@router.post("/agents/{agent_id}")
def update_jarvis_agent(agent_id: str, req: AgentUpdateReq) -> dict[str, Any]:
    if req.reset:
        data = _TELEMETRY.reset_agent(agent_id)
    elif req.delta_progress is not None:
        data = _TELEMETRY.adjust_agent_progress(agent_id, req.delta_progress)
    else:
        data = _TELEMETRY.update_agent(
            agent_id, status=req.status, task=req.task, progress=req.progress
        )
    _broadcast("agents", data)
    return data


@router.get("/media/file")
def serve_jarvis_media_file(path: str) -> Any:
    """Serve generated images/3D .glb files strictly from ~/.openjarvis staging."""
    from fastapi.responses import FileResponse

    allowed_root = (Path.home() / ".openjarvis").resolve()
    try:
        target = Path(path).resolve()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="無效的檔案路徑") from exc
    if not target.is_relative_to(allowed_root):
        raise HTTPException(status_code=403, detail="僅允許存取 ~/.openjarvis 目錄內的生成資產")
    ext = target.suffix.lower()
    media_types = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".glb": "model/gltf-binary",
        ".gltf": "model/gltf+json",
        ".mp4": "video/mp4",
        ".wav": "audio/wav",
    }
    if ext not in media_types:
        raise HTTPException(status_code=403, detail="不支援的媒體檔案類型")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="找不到指定的媒體檔案")
    return FileResponse(path=str(target), media_type=media_types[ext])


@router.post("/feedback")
def submit_chat_feedback(body: dict[str, Any]) -> dict[str, Any]:
    from myjarvis.jarvis_desktop.dataset_curator import record_chat_feedback

    return record_chat_feedback(
        rating=str(body.get("rating") or "up"),
        prompt=str(body.get("prompt") or ""),
        reply=str(body.get("reply") or ""),
        model=str(body.get("model") or ""),
        tool_trace=body.get("tool_trace") if isinstance(body.get("tool_trace"), list) else None,
    )


@router.get("/skills")
def list_jarvis_skills() -> dict[str, Any]:
    return {"skills": _SKILLS.list_skills()}


@router.post("/skills/{skill_name}/run")
async def run_jarvis_skill(skill_name: str, req: SkillRunReq) -> dict[str, Any]:
    res = await asyncio.to_thread(
        _SKILLS.run_skill,
        skill_name,
        req.inputs,
        timeout_seconds=req.timeout_seconds,
        local_only=req.local_only,
        approved=req.approved,
    )
    _broadcast("actions", _COMMANDS.list_log())
    return res


@router.post("/skills/jobs/{job_id}/cancel")
def cancel_jarvis_skill_job(job_id: str) -> dict[str, Any]:
    ok = _SKILLS.cancel_job(job_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"找不到進行中的技能任務：{job_id}")
    return {"ok": True, "job_id": job_id}


@router.get("/system/constraints")
async def get_system_constraints() -> dict[str, Any]:
    return await asyncio.to_thread(
        collect_deployment_constraints, _CFG, telemetry=_TELEMETRY, models=_MODELS, probe_cli=True
    )


@router.get("/docs/roots")
def list_local_doc_roots() -> dict[str, Any]:
    return {"roots": _LOCAL_DOCS.list_roots(), "stats": _LOCAL_DOCS.stats()}


@router.post("/docs/index")
async def index_local_docs(req: DocIndexReq) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(_LOCAL_DOCS.index_root, req.path)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/docs/search")
async def search_local_docs(req: DocSearchReq) -> dict[str, Any]:
    return await asyncio.to_thread(
        _LOCAL_DOCS.search, req.query, top_k=req.top_k, root_filter=req.root_filter
    )


@router.delete("/docs/source")
def remove_local_doc_source(req: DocSourceReq) -> dict[str, Any]:
    return _LOCAL_DOCS.remove_source(req.source_path)


@router.delete("/docs")
def clear_local_docs() -> dict[str, Any]:
    return _LOCAL_DOCS.clear_index()


class AutonomyGoalReq(BaseModel):
    goal: str
    approved: bool = False
    max_steps: int = 6


@router.post("/autonomy/plan")
def plan_offline_autonomy(req: AutonomyGoalReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop.offline_autonomy import OfflineTaskBudget, plan_offline_workflow

    return plan_offline_workflow(
        req.goal, _SKILLS, budget=OfflineTaskBudget(max_steps=req.max_steps)
    )


@router.post("/autonomy/run")
async def run_offline_autonomy(req: AutonomyGoalReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop.offline_autonomy import (
        OfflineTaskBudget,
        execute_offline_workflow,
        plan_offline_workflow,
    )

    plan = plan_offline_workflow(
        req.goal, _SKILLS, budget=OfflineTaskBudget(max_steps=req.max_steps)
    )
    if not plan.get("ok"):
        return plan
    return await asyncio.to_thread(
        execute_offline_workflow, plan, _SKILLS, approved=req.approved
    )


@router.get("/autonomy/audit")
def get_offline_autonomy_audit(limit: int = 50) -> dict[str, Any]:
    from myjarvis.jarvis_desktop.offline_autonomy import read_autonomy_audit

    return {"items": read_autonomy_audit(limit=limit)}
