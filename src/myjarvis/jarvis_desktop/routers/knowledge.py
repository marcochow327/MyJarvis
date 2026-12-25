"""本機知識庫（SQLite FTS5 RAG）索引、搜尋與清除路由。"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter()


class KnowledgeIndexReq(BaseModel):
    folder: str


class KnowledgeSearchReq(BaseModel):
    query: str
    limit: int = 5


@router.get("/knowledge/sources")
def list_knowledge_sources() -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    return {
        "sources": hub._KNOWLEDGE.list_sources(),
        "stats": hub._KNOWLEDGE.stats(),
    }


@router.post("/knowledge/index")
async def index_knowledge_folder(req: KnowledgeIndexReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    try:
        res = await asyncio.to_thread(hub._KNOWLEDGE.index_folder, req.folder)
        return {"ok": True, **res, "stats": hub._KNOWLEDGE.stats()}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"知識庫索引失敗：{exc}") from exc


@router.post("/knowledge/search")
async def search_knowledge(req: KnowledgeSearchReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    hits = await asyncio.to_thread(hub._KNOWLEDGE.search, req.query, req.limit)
    return {"ok": True, "hits": hits}


@router.delete("/knowledge")
def clear_knowledge(folder: str = "") -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    if folder.strip():
        removed = hub._KNOWLEDGE.remove_source(folder.strip())
    else:
        removed = hub._KNOWLEDGE.clear_all()
    return {"ok": True, "removed": removed, "stats": hub._KNOWLEDGE.stats()}
