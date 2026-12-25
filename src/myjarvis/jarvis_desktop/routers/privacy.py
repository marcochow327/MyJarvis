"""私隱模式、資料保留、資料夾權限、長期記憶、操作計劃與緊急停止路由。"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from myjarvis.jarvis_desktop import retention
from myjarvis.jarvis_desktop.file_access import list_folder_rules, save_folder_rules
from myjarvis.jarvis_desktop.privacy import clear_cloud_log, get_privacy_mode, read_cloud_log, set_privacy_mode

router = APIRouter()


class ConfirmReq(BaseModel):
    approved: bool


class PrivacyReq(BaseModel):
    mode: str


class PlanApproveReq(BaseModel):
    step_ids: list[str] | None = None


class MemoryAddReq(BaseModel):
    text: str
    category: str = "fact"


class RetentionReq(BaseModel):
    days: int


@router.get("/folder-permissions")
def get_folder_permissions() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return {"rules": list_folder_rules(hub._CFG)}


@router.post("/folder-permissions")
async def update_folder_permissions(request: Request) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    body = await request.json()
    rules = save_folder_rules(body.get("rules", []), hub._CFG)
    return {"ok": True, "rules": rules}


@router.post("/actions/{action_id}/confirm")
def confirm_action(action_id: str, req: ConfirmReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    try:
        res = hub._COMMANDS.confirm_action(action_id, req.approved)
        hub._broadcast("actions", hub._COMMANDS.list_log())
        return res
    except Exception as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/actions/log")
def get_actions_log() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return {"items": hub._COMMANDS.list_log(), "storage_error": hub._COMMANDS.log_storage_error}


@router.delete("/actions/log")
def clear_actions_log() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return {"ok": True, "deleted": hub._COMMANDS.clear_log()}


@router.get("/privacy")
def get_privacy() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return {"mode": get_privacy_mode(hub._CFG), "log": read_cloud_log(50)}


@router.post("/privacy")
def update_privacy(req: PrivacyReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    try:
        m = set_privacy_mode(req.mode, hub._CFG)
        hub._broadcast("privacy", {"mode": m})
        return {"ok": True, "mode": m}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/privacy/log")
def clear_privacy_cloud_log() -> dict[str, Any]:
    return {"ok": True, "deleted": clear_cloud_log()}


@router.post("/emergency-stop")
def emergency_stop() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return hub._do_emergency_stop()


@router.get("/hotkeys")
def get_hotkeys() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    if hub._HOTKEYS is None:
        return {
            "talk": {"combo": "ctrl+alt+j", "ok": False, "error": "尚未啟動"},
            "emergency": {"combo": "ctrl+alt+shift+j", "ok": False, "error": "尚未啟動"},
        }
    return hub._HOTKEYS.status()


@router.get("/plans")
def list_all_plans() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return {"plans": hub._OUTCOMES.list_plans(20)}


@router.get("/plans/{plan_id}")
def get_one_plan(plan_id: str) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    try:
        return hub._OUTCOMES.get_plan(plan_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/plans/{plan_id}/approve")
async def approve_plan(plan_id: str, req: PlanApproveReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    started_ts = time.time()
    try:
        res = await asyncio.to_thread(
            hub._OUTCOMES.execute_plan,
            plan_id,
            req.step_ids,
            lambda: hub._EMERGENCY_TS > started_ts,
        )
        hub._COMMANDS._record({  # noqa: SLF001
            "kind": "plan",
            "title": f"執行計劃 {plan_id}",
            "status": res["status"],
            "detail": f"完成 {res['done']}，失敗 {res['errors']}",
        })
        hub._broadcast("actions", hub._COMMANDS.list_log())
        return res
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/plans/{plan_id}/cancel")
def cancel_plan(plan_id: str) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    try:
        res = hub._OUTCOMES.cancel_plan(plan_id)
        hub._COMMANDS._record({  # noqa: SLF001
            "kind": "plan",
            "title": f"取消計劃 {plan_id}",
            "status": "cancelled",
            "detail": "使用者取消",
        })
        hub._broadcast("actions", hub._COMMANDS.list_log())
        return res
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/plans/{plan_id}/undo")
async def undo_plan(plan_id: str) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    try:
        res = await asyncio.to_thread(hub._OUTCOMES.undo_plan, plan_id)
        hub._COMMANDS._record({  # noqa: SLF001
            "kind": "plan",
            "title": f"還原計劃 {plan_id}",
            "status": "undone",
            "detail": f"已還原 {res['restored']} 項",
        })
        hub._broadcast("actions", hub._COMMANDS.list_log())
        return res
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/plans")
def clear_all_plans() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return {"ok": True, "deleted": hub._OUTCOMES.clear_all()}


@router.get("/memory")
def get_memories() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return {"items": hub._MEMORY.list(200)}


@router.post("/memory")
def add_memory(req: MemoryAddReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    try:
        item = hub._MEMORY.add(req.text, category=req.category, source="settings")
        return {"ok": True, "item": item}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/memory/{mem_id}")
def delete_memory(mem_id: int) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    ok = hub._MEMORY.delete(mem_id)
    if not ok:
        raise HTTPException(status_code=404, detail="找不到該記憶")
    return {"ok": True}


@router.delete("/memory")
def clear_all_memories() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return {"ok": True, "deleted": hub._MEMORY.clear_all()}


@router.get("/retention")
def get_retention() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return {"retention_days": retention.get_retention_days(hub._CFG)}


@router.post("/retention")
def update_retention(req: RetentionReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    days = retention.set_retention_days(req.days, hub._CFG)
    pruned = retention.prune_all(hub._MEMORY, hub._OUTCOMES, hub._CFG, conversations=hub._CONVERSATIONS)
    return {"ok": True, "retention_days": days, **pruned}
