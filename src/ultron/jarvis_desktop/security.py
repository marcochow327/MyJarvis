"""本機 API CSRF / Origin / Session Token 防護。"""

from __future__ import annotations

import re
import secrets
from pathlib import Path

from fastapi import HTTPException
from starlette.requests import HTTPConnection

SESSION_TOKEN = secrets.token_hex(32)
TOKEN_PATH = Path.home() / ".openjarvis" / "session.token"

try:
    TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_PATH.write_text(SESSION_TOKEN, encoding="utf-8")
except OSError:
    pass

ALLOWED_ORIGINS = {
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "tauri://localhost",
    "http://tauri.localhost",
}
_EXT_RE = re.compile(r"^chrome-extension://[a-z]{32}$")
_TOKEN_EXEMPT_PATHS = {"/api/jarvis/ping", "/api/jarvis/session", "/api/jarvis/events"}


def is_allowed_origin(origin: str, *, allow_extension: bool = False) -> bool:
    if not origin:
        return True
    if origin in ALLOWED_ORIGINS:
        return True
    if allow_extension and _EXT_RE.fullmatch(origin):
        return True
    return False


async def verify_local_request(request: HTTPConnection) -> None:
    path = request.url.path
    origin = request.headers.get("origin", "").strip()
    sec_fetch = request.headers.get("sec-fetch-site", "").strip().lower()

    if path.startswith("/api/jarvis/web-bridge"):
        if origin and not is_allowed_origin(origin, allow_extension=True):
            raise HTTPException(status_code=403, detail=f"拒絕未授權來源：{origin}")
        if sec_fetch == "cross-site" and not _EXT_RE.fullmatch(origin):
            raise HTTPException(status_code=403, detail="拒絕跨站請求（CSRF 保護）")
        return

    if sec_fetch == "cross-site":
        raise HTTPException(status_code=403, detail="拒絕跨站請求（CSRF 保護）")
    if origin and not is_allowed_origin(origin, allow_extension=False):
        raise HTTPException(status_code=403, detail=f"拒絕未授權來源：{origin}")

    if path in _TOKEN_EXEMPT_PATHS:
        return

    if getattr(request, "method", "GET").upper() in ("POST", "PUT", "DELETE", "PATCH"):
        tok = request.headers.get("x-jarvis-token", "").strip()
        if not secrets.compare_digest(tok, SESSION_TOKEN):
            raise HTTPException(status_code=403, detail="缺少或無效的本機 Session Token（X-Jarvis-Token）")
