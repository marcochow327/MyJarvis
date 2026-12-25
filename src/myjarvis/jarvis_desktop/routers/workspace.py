"""系統狀態、遙測、Agent、排程任務、截圖視覺與開發工作區路由。"""

from __future__ import annotations

import asyncio
import base64
import io
import subprocess
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from myjarvis.jarvis_desktop import perf_tracker
from myjarvis.jarvis_desktop.cloud_models import list_cloud_providers
from myjarvis.jarvis_desktop.config import PROJECT_ROOT, get_user_display_name, load_state
from myjarvis.jarvis_desktop.dev_workspace import read_git_workspace
from myjarvis.jarvis_desktop.file_access import list_folder_rules
from myjarvis.jarvis_desktop.hide_me import hide_me_status
from myjarvis.jarvis_desktop.privacy import get_privacy_mode
from myjarvis.jarvis_desktop.routines import (
    delete_routine,
    delete_watch,
    list_routines,
    list_watches,
    save_routine,
    save_watch,
)
from myjarvis.jarvis_desktop.security import SESSION_TOKEN
from myjarvis.jarvis_desktop.wake_word import DEFAULT_WAKE_WORD

router = APIRouter()


class AgentUpdateReq(BaseModel):
    id: str
    status: str | None = None
    task: str | None = None
    progress: int | None = None


class RoutineReq(BaseModel):
    id: str | None = None
    name: str
    cron: str
    prompt: str
    enabled: bool = True


class WatchReq(BaseModel):
    path: str
    enabled: bool = True


@router.get("/ping")
def ping() -> dict[str, Any]:
    return {"ok": True, "service": "jarvis-desktop"}


@router.get("/session")
def get_session_token() -> dict[str, Any]:
    return {"ok": True, "token": SESSION_TOKEN}


@router.get("/state")
def get_state() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    wb = hub._WEB_BRIDGE.status()
    st = load_state(hub._CFG)
    return {
        "app": hub._CFG.get("app", {}),
        "user": {"display_name": get_user_display_name(hub._CFG)},
        "chrome_bridge_dir": str(PROJECT_ROOT / "jarvis-chrome-bridge"),
        "persisted": st,
        "models": hub._MODELS.list_models(wb),
        "web_bridge": wb,
        "cloud_providers": list_cloud_providers(hub._CFG),
        "folder_permissions": list_folder_rules(hub._CFG),
        "stt": hub._STT.status(),
        "tts": hub._TTS.status(),
        "actions_log": hub._COMMANDS.list_log(),
        "privacy_mode": get_privacy_mode(hub._CFG),
        "hotkeys": hub._HOTKEYS.status() if hub._HOTKEYS else {},
        "auto_route": {
            "enabled": bool(st.get("auto_route_enabled", False)),
            "fast_model_id": str(st.get("auto_route_fast_model_id", "")),
            "strong_model_id": str(st.get("auto_route_strong_model_id", "")),
        },
        "memory_count": hub._MEMORY.count(),
        "knowledge": hub._KNOWLEDGE.stats(),
        "wake_word": {
            "enabled": bool(st.get("wake_word_enabled", hub._CFG.get("stt", {}).get("wake_word_enabled", True))),
            "word": str(hub._CFG.get("stt", {}).get("wake_word", DEFAULT_WAKE_WORD)),
        },
        "vpn": hide_me_status(hub._CFG),
    }


@router.post("/web-search/test")
async def test_web_search(request: Request) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    body = await request.json()
    q = str(body.get("query", "香港今日天氣")).strip() or "香港今日天氣"
    try:
        res = await asyncio.to_thread(hub.search_web, q, 3)
        return {"ok": True, "results": res}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"上網搜尋測試失敗：{exc}") from exc


def _capture_screen_data_url() -> str:
    try:
        from PIL import ImageGrab
    except ImportError:
        from myjarvis.jarvis_desktop.screen_inspect_skill import capture_screen_snapshot

        snap = capture_screen_snapshot(note="vision_capture")
        if snap.get("ok") and snap.get("data_url"):
            return str(snap["data_url"])
        raise RuntimeError(str(snap.get("error") or "螢幕截圖失敗"))

    img = ImageGrab.grab(all_screens=False)
    if img.mode != "RGB":
        img = img.convert("RGB")
    max_w = 1280
    if img.width > max_w:
        ratio = max_w / float(img.width)
        img = img.resize((max_w, max(1, int(round(img.height * ratio)))))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


@router.post("/vision/capture-screen")
async def capture_screen() -> dict[str, Any]:
    try:
        data_url = await asyncio.to_thread(_capture_screen_data_url)
        return {"ok": True, "image": data_url}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"螢幕截圖失敗：{exc}") from exc


@router.get("/agents")
def get_agents() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return hub._TELEMETRY.read_agents()


@router.post("/agents")
def update_agent(req: AgentUpdateReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    data = hub._TELEMETRY.update_agent(req.id, status=req.status, task=req.task, progress=req.progress)
    hub._broadcast("agents", data)
    return data


@router.get("/routines")
def get_routines() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return {"routines": list_routines(hub._CFG), "watches": list_watches(hub._CFG)}


@router.post("/routines")
def upsert_routine(req: RoutineReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    try:
        items = save_routine(req.model_dump(), hub._CFG)
        return {"ok": True, "routines": items}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/routines/{rid}")
def remove_routine(rid: str) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return {"ok": True, "routines": delete_routine(rid, hub._CFG)}


@router.post("/routines/{rid}/run")
async def run_routine_now(rid: str) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    hub._ensure_background_tasks()
    r = next((x for x in list_routines(hub._CFG) if x.get("id") == rid), None)
    if not r:
        raise HTTPException(status_code=404, detail="找不到例行任務")
    try:
        res = await hub._chat_core(str(r["prompt"]), [])
        hub._broadcast("routine_result", {"routine": r, **res})
        return {"ok": True, **res}
    except Exception as exc:
        hub._broadcast("routine_result", {"routine": r, "error": str(exc)})
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/folder-watches")
def add_folder_watch(req: WatchReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    try:
        watches = save_watch(req.path, req.enabled, hub._CFG)
        return {"ok": True, "watches": watches}
    except (PermissionError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/folder-watches/{wid}")
def remove_folder_watch(wid: str) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return {"ok": True, "watches": delete_watch(wid, hub._CFG)}


@router.get("/perf")
def get_perf_summary() -> dict[str, Any]:
    return perf_tracker.summary(60)


@router.delete("/perf")
def clear_perf_summary() -> dict[str, Any]:
    perf_tracker.clear()
    return {"ok": True}


@router.get("/shutdown")
@router.post("/shutdown")
def shutdown_jarvis() -> dict[str, str]:
    from myjarvis.jarvis_desktop import router as hub

    hub._cleanup_on_exit()
    return {"status": "shutting_down"}


@router.get("/check")
def run_diagnostics() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub
    from myjarvis.jarvis_desktop.check import run_all_checks

    return run_all_checks(hub._CFG, models=hub._MODELS, stt=hub._STT, tts=hub._TTS)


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
