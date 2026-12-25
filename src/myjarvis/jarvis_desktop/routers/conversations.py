"""多會話對話歷史管理路由（建立、列表、讀取、重新命名、刪除、匯出 Markdown）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter()


class ConversationCreateReq(BaseModel):
    title: str = "新對話"


class ConversationRenameReq(BaseModel):
    title: str


@router.get("/conversations")
def list_conversations(limit: int = 50) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return {"items": hub._CONVERSATIONS.list_conversations(limit=limit)}


@router.post("/conversations")
def create_conversation(req: ConversationCreateReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    item = hub._CONVERSATIONS.create_conversation(title=req.title)
    return {"ok": True, "item": item}


@router.get("/conversations/{conv_id}")
def get_conversation(conv_id: str) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    conv = hub._CONVERSATIONS.get_conversation(conv_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="找不到該對話")
    return {"ok": True, "conversation": conv}


@router.patch("/conversations/{conv_id}")
def rename_conversation(conv_id: str, req: ConversationRenameReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    try:
        item = hub._CONVERSATIONS.rename_conversation(conv_id, req.title)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if item is None:
        raise HTTPException(status_code=404, detail="找不到該對話")
    return {"ok": True, "item": item}


@router.delete("/conversations/{conv_id}")
def delete_conversation(conv_id: str) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    ok = hub._CONVERSATIONS.delete_conversation(conv_id)
    if not ok:
        raise HTTPException(status_code=404, detail="找不到該對話")
    return {"ok": True}


@router.get("/conversations/{conv_id}/export")
def export_conversation(conv_id: str) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    md = hub._CONVERSATIONS.export_markdown(conv_id)
    if md is None:
        raise HTTPException(status_code=404, detail="找不到該對話")
    return {"ok": True, "filename": f"myjarvis-{conv_id}.md", "markdown": md}
