"""跨對話長期記憶儲存（SQLite 本機持久化）。"""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path.home() / ".openjarvis" / "jarvis_memory.db"


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class MemoryStore:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    category TEXT DEFAULT 'fact',
                    created_at TEXT NOT NULL,
                    source TEXT DEFAULT 'user'
                )
                """
            )
            self._conn.commit()

    def add(self, text: str, category: str = "fact", source: str = "user") -> dict[str, Any]:
        clean = (text or "").strip()
        if not clean:
            raise ValueError("記憶內容不可為空")
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            existing = self._conn.execute(
                "SELECT id FROM memories WHERE text = ? ORDER BY id DESC LIMIT 1",
                (clean,),
            ).fetchone()
            if existing is not None:
                rid = int(existing["id"])
                self._conn.execute(
                    "UPDATE memories SET category = ?, created_at = ?, source = ? WHERE id = ?",
                    (category, now, source, rid),
                )
                self._conn.commit()
                return {"id": rid, "text": clean, "category": category, "created_at": now, "source": source}
            cur = self._conn.execute(
                "INSERT INTO memories (text, category, created_at, source) VALUES (?, ?, ?, ?)",
                (clean, category, now, source),
            )
            self._conn.commit()
            rid = int(cur.lastrowid or 0)
        return {"id": rid, "text": clean, "category": category, "created_at": now, "source": source}

    def list(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, text, category, created_at, source FROM memories ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete(self, mem_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM memories WHERE id = ?", (int(mem_id),))
            self._conn.commit()
            return cur.rowcount > 0

    def forget_matching(self, query: str) -> int:
        q = (query or "").strip()
        if not q:
            return 0
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM memories WHERE text LIKE ? ESCAPE '\\'",
                (f"%{_escape_like(q)}%",),
            )
            self._conn.commit()
            return int(cur.rowcount)

    def search(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        q = (query or "").strip()
        if not q:
            return self.list(limit=limit)
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, text, category, created_at, source FROM memories WHERE text LIKE ? ESCAPE '\\' ORDER BY id DESC LIMIT ?",
                (f"%{_escape_like(q)}%", int(limit)),
            ).fetchall()
        return [dict(r) for r in rows]

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def count(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS c FROM memories").fetchone()
        return int(row["c"]) if row else 0

    def prune_older_than(self, cutoff_str: str) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM memories WHERE created_at < ?", (cutoff_str,))
            self._conn.commit()
            return int(cur.rowcount)

    def clear_all(self) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM memories")
            self._conn.commit()
            return int(cur.rowcount)

    def prompt_block(self, max_chars: int = 1200) -> str:
        items = self.list(limit=30)
        if not items:
            return ""
        lines: list[str] = ["已知用戶長期記憶（只作背景參考）："]
        total = len(lines[0])
        for it in items:
            line = f"- {it['text']}"
            if total + len(line) + 1 > max_chars:
                break
            lines.append(line)
            total += len(line) + 1
        return "\n".join(lines) if len(lines) > 1 else ""
