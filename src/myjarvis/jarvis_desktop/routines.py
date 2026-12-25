"""排程例行任務（croniter）與本機資料夾變動監控。"""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable

from croniter import croniter

from myjarvis.jarvis_desktop.config import load_config, load_state, resolve_path, save_state
from myjarvis.jarvis_desktop.file_access import check_access

DEFAULT_ROUTINES: list[dict[str, Any]] = [
    {
        "id": "daily_brief",
        "name": "每日廣東話簡報",
        "cron": "0 9 * * *",
        "prompt": "用廣東話簡短報告今日香港天氣，再講三條今日重要科技新聞重點。",
        "enabled": False,
        "last_run": "",
    }
]


def list_routines(cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    st = load_state(cfg)
    items = st.get("routines")
    if isinstance(items, list) and items:
        return [dict(r) for r in items]
    return [dict(r) for r in DEFAULT_ROUTINES]


def save_routine(item: dict[str, Any], cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    cron = str(item.get("cron", "")).strip()
    if not croniter.is_valid(cron):
        raise ValueError(f"無效 Cron 格式：{cron}（例如 0 9 * * * 代表每日 09:00）")
    name = str(item.get("name", "")).strip() or "未命名任務"
    prompt = str(item.get("prompt", "")).strip()
    if not prompt:
        raise ValueError("任務指令不可為空")
    rid = str(item.get("id", "")).strip() or uuid.uuid4().hex[:8]
    routines = list_routines(cfg)
    updated = {
        "id": rid,
        "name": name,
        "cron": cron,
        "prompt": prompt,
        "enabled": bool(item.get("enabled", False)),
        "last_run": str(item.get("last_run", "")),
    }
    replaced = False
    for i, r in enumerate(routines):
        if r.get("id") == rid:
            if not updated["last_run"]:
                updated["last_run"] = str(r.get("last_run", ""))
            routines[i] = updated
            replaced = True
            break
    if not replaced:
        routines.append(updated)
    save_state({"routines": routines}, cfg)
    return routines


def delete_routine(rid: str, cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    routines = [r for r in list_routines(cfg) if r.get("id") != rid]
    save_state({"routines": routines}, cfg)
    return routines


def list_watches(cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    items = load_state(cfg).get("folder_watches")
    return [dict(w) for w in items] if isinstance(items, list) else []


def save_watch(path: str, enabled: bool = True, cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    resolved = resolve_path(path)
    ok, msg = check_access(resolved, "read", cfg)
    if not ok:
        raise PermissionError(msg)
    if not resolved.exists() or not resolved.is_dir():
        raise ValueError(f"找不到資料夾：{resolved}")
    watches = list_watches(cfg)
    for w in watches:
        if str(resolve_path(w["path"])).lower() == str(resolved).lower():
            w["enabled"] = bool(enabled)
            save_state({"folder_watches": watches}, cfg)
            return watches
    watches.append({"id": uuid.uuid4().hex[:8], "path": str(resolved), "enabled": bool(enabled)})
    save_state({"folder_watches": watches}, cfg)
    return watches


def delete_watch(wid: str, cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    watches = [w for w in list_watches(cfg) if w.get("id") != wid]
    save_state({"folder_watches": watches}, cfg)
    return watches


class RoutineScheduler:
    def __init__(self, cfg: dict[str, Any] | None = None) -> None:
        self._cfg = cfg or load_config()
        self._seen: dict[str, set[str]] = {}

    async def loop(
        self,
        run_prompt: Callable[[str], Awaitable[dict[str, Any]]],
        notify: Callable[[str, Any], None],
    ) -> None:
        while True:
            try:
                now = datetime.now()
                routines = list_routines(self._cfg)
                changed = False
                for r in routines:
                    if not r.get("enabled"):
                        continue
                    cron = str(r.get("cron", ""))
                    if not croniter.is_valid(cron):
                        continue
                    base = now - timedelta(seconds=60)
                    if r.get("last_run"):
                        try:
                            base = datetime.fromisoformat(str(r["last_run"]))
                        except ValueError:
                            pass
                    next_dt = croniter(cron, base).get_next(datetime)
                    if next_dt <= now:
                        r["last_run"] = now.isoformat(timespec="seconds")
                        changed = True
                        save_state({"routines": routines}, self._cfg)
                        try:
                            res = await run_prompt(str(r["prompt"]))
                            notify("routine_result", {"routine": r, **res})
                        except Exception as exc:
                            notify("routine_result", {"routine": r, "error": str(exc)})
                if changed:
                    save_state({"routines": routines}, self._cfg)

                for w in list_watches(self._cfg):
                    if not w.get("enabled"):
                        continue
                    p = Path(w["path"])
                    if not p.is_dir():
                        continue
                    names = [e.name for e in sorted(p.iterdir(), key=lambda x: x.name)[:2000]]
                    key = str(p).lower()
                    if key not in self._seen:
                        self._seen[key] = set(names)
                        continue
                    new_files = [n for n in names if n not in self._seen[key]]
                    if new_files:
                        self._seen[key].update(new_files)
                        notify(
                            "folder_watch",
                            {
                                "path": str(p),
                                "new_files": new_files[:10],
                                "count": len(new_files),
                                "ts": time.strftime("%H:%M:%S"),
                            },
                        )
            except Exception:
                pass
            await asyncio.sleep(30)
