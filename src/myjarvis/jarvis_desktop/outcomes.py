"""多步驟操作預覽、單次批核執行與一鍵反向還原（Plan → Approve → Undo）。"""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from myjarvis.jarvis_desktop.config import load_config, resolve_path
from myjarvis.jarvis_desktop.file_access import check_access

DEFAULT_JOURNAL_DIR = Path.home() / ".openjarvis" / "journal"
_PLAN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

CATEGORY_MAP: dict[str, str] = {
    **{ext: "圖片" for ext in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".svg")},
    **{ext: "文件" for ext in (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".md", ".csv", ".rtf", ".odt")},
    **{ext: "影片" for ext in (".mp4", ".mov", ".mkv", ".avi", ".webm")},
    **{ext: "音訊" for ext in (".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg")},
    **{ext: "壓縮檔" for ext in (".zip", ".rar", ".7z", ".tar", ".gz")},
    **{ext: "安裝與程式" for ext in (".exe", ".msi", ".bat", ".cmd", ".ps1", ".py", ".js")},
}
_CATEGORY_NAMES = set(CATEGORY_MAP.values()) | {"其他"}


def _unique_dest(dst: Path, reserved: set[str], suffix_tag: str = "") -> Path:
    candidate = dst
    if str(candidate).lower() not in reserved and not candidate.exists():
        reserved.add(str(candidate).lower())
        return candidate
    stem = dst.stem
    suf = dst.suffix
    idx = 1
    while True:
        name = f"{stem}{suffix_tag} ({idx}){suf}" if suffix_tag else f"{stem} ({idx}){suf}"
        cand = dst.with_name(name)
        if str(cand).lower() not in reserved and not cand.exists():
            reserved.add(str(cand).lower())
            return cand
        idx += 1


class OutcomeManager:
    def __init__(self, journal_dir: str | Path | None = None, cfg: dict[str, Any] | None = None) -> None:
        self.journal_dir = Path(journal_dir) if journal_dir else DEFAULT_JOURNAL_DIR
        self.journal_dir.mkdir(parents=True, exist_ok=True)
        self._cfg = cfg or load_config()
        self._lock = threading.RLock()
        self._plans: dict[str, dict[str, Any]] = {}

    def _plan_path(self, plan_id: str) -> Path:
        if not _PLAN_ID_RE.fullmatch(plan_id or ""):
            raise ValueError(f"無效的操作計劃 ID：{plan_id}")
        return self.journal_dir / f"{plan_id}.json"

    def _save_plan(self, plan: dict[str, Any]) -> None:
        with self._lock:
            self._plans[plan["plan_id"]] = plan
            path = self._plan_path(plan["plan_id"])
            tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(
                json.dumps(plan, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            os.replace(tmp, path)

    def get_plan(self, plan_id: str) -> dict[str, Any]:
        if plan_id in self._plans:
            return self._plans[plan_id]
        p = self._plan_path(plan_id)
        if p.is_file():
            data = json.loads(p.read_text(encoding="utf-8"))
            self._plans[plan_id] = data
            return data
        raise ValueError(f"找不到操作計劃：{plan_id}")

    def list_plans(self, limit: int = 20) -> list[dict[str, Any]]:
        files = sorted(self.journal_dir.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)
        out: list[dict[str, Any]] = []
        for f in files[:limit]:
            try:
                out.append(json.loads(f.read_text(encoding="utf-8")))
            except Exception:
                continue
        return out

    def build_organize_plan(self, folder: str) -> dict[str, Any]:
        target = resolve_path(folder)
        ok, msg = check_access(target, "write", self._cfg)
        if not ok:
            raise PermissionError(f"{msg}。請到 設定 › 本機資料夾權限 將此資料夾設為「讀寫」。")
        if not target.exists() or not target.is_dir():
            raise ValueError(f"找不到資料夾：{target}")

        steps: list[dict[str, Any]] = []
        reserved: set[str] = set()
        for entry in sorted(target.iterdir(), key=lambda x: x.name.lower()):
            if entry.is_dir() or entry.name.startswith("."):
                continue
            cat = CATEGORY_MAP.get(entry.suffix.lower(), "其他")
            dst = _unique_dest(target / cat / entry.name, reserved)
            steps.append(
                {
                    "step_id": f"s{len(steps) + 1}",
                    "op": "move",
                    "src": str(entry),
                    "dst": str(dst),
                    "label": f"{cat}/{dst.name}",
                    "state": "preview",
                }
            )
            if len(steps) >= 500:
                break

        if not steps:
            raise ValueError("資料夾已經好整齊，冇需要搬動嘅檔案。")

        plan = {
            "plan_id": uuid.uuid4().hex[:10],
            "title": f"整理資料夾：{target.name or str(target)}",
            "folder": str(target),
            "steps": steps,
            "status": "preview",
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        self._save_plan(plan)
        return plan

    def cancel_plan(self, plan_id: str) -> dict[str, Any]:
        plan = self.get_plan(plan_id)
        plan["status"] = "cancelled"
        self._save_plan(plan)
        return plan

    def execute_plan(
        self,
        plan_id: str,
        enabled_step_ids: list[str] | None = None,
        should_abort: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        plan = self.get_plan(plan_id)
        enabled = set(enabled_step_ids) if enabled_step_ids is not None else {s["step_id"] for s in plan["steps"]}
        done = 0
        errors = 0
        skipped = 0
        aborted = False

        for step in plan["steps"]:
            if should_abort and should_abort():
                aborted = True
                break
            if step["step_id"] not in enabled:
                step["state"] = "skipped"
                skipped += 1
                continue

            src = Path(step["src"])
            dst = Path(step["dst"])
            ok, msg = check_access(src, "write", self._cfg)
            if not ok:
                step["state"] = "error"
                step["error"] = msg
                errors += 1
                continue
            if not src.exists():
                step["state"] = "error"
                step["error"] = "來源檔案已不存在"
                errors += 1
                continue

            if dst.exists():
                dst = _unique_dest(dst, set())
                step["dst"] = str(dst)

            step["state"] = "pending"
            self._save_plan(plan)
            try:
                os.makedirs(dst.parent, exist_ok=True)
                shutil.move(str(src), str(dst))
                step["state"] = "done"
                done += 1
            except Exception as exc:
                step["state"] = "error"
                step["error"] = str(exc)
                errors += 1
            self._save_plan(plan)

        plan["status"] = "aborted" if aborted else "done"
        self._save_plan(plan)
        return {"plan_id": plan_id, "done": done, "errors": errors, "skipped": skipped, "status": plan["status"]}

    def undo_plan(self, plan_id: str) -> dict[str, Any]:
        plan = self.get_plan(plan_id)
        restored = 0
        errors = 0
        touched_dirs: set[Path] = set()

        for step in reversed(plan["steps"]):
            if step.get("state") != "done":
                continue
            src = Path(step["src"])
            dst = Path(step["dst"])
            if not dst.exists():
                errors += 1
                continue
            target = _unique_dest(src, set(), suffix_tag=" (還原)") if src.exists() else src
            try:
                touched_dirs.add(dst.parent)
                os.makedirs(target.parent, exist_ok=True)
                shutil.move(str(dst), str(target))
                step["state"] = "undone"
                restored += 1
            except Exception as exc:
                step["undo_error"] = str(exc)
                errors += 1

        for d in touched_dirs:
            try:
                if d.is_dir() and d.name in _CATEGORY_NAMES and not any(d.iterdir()):
                    d.rmdir()
            except Exception:
                pass

        plan["status"] = "undone"
        self._save_plan(plan)
        return {"plan_id": plan_id, "restored": restored, "errors": errors, "status": "undone"}

    def clear_all(self) -> int:
        removed = 0
        for f in self.journal_dir.glob("*.json"):
            try:
                f.unlink()
                removed += 1
            except OSError:
                continue
        self._plans.clear()
        return removed
