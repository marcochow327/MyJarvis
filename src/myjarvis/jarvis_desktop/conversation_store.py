"""多會話 SQLite 持久化儲存（conversations + messages）。"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

DEFAULT_CONV_DB_PATH = Path.home() / ".openjarvis" / "jarvis_conversations.db"


class ConversationStore:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_CONV_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    text TEXT NOT NULL,
                    spoken_text TEXT DEFAULT '',
                    visual_json TEXT DEFAULT '',
                    model TEXT DEFAULT '',
                    elapsed_ms INTEGER DEFAULT 0,
                    plan_id TEXT DEFAULT '',
                    route_reason TEXT DEFAULT '',
                    thoughts TEXT DEFAULT '',
                    steps_json TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )
            for col_sql in (
                "ALTER TABLE messages ADD COLUMN thoughts TEXT DEFAULT ''",
                "ALTER TABLE messages ADD COLUMN steps_json TEXT DEFAULT ''",
            ):
                try:
                    self._conn.execute(col_sql)
                except sqlite3.OperationalError:
                    pass
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, created_at)"
            )
            self._conn.commit()

    def create_conversation(self, title: str = "新對話", conv_id: str | None = None) -> dict[str, Any]:
        cid = (conv_id or "").strip() or uuid.uuid4().hex[:12]
        clean_title = (title or "").strip()[:80] or "新對話"
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            self._conn.execute(
                "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (cid, clean_title, now, now),
            )
            self._conn.commit()
        return {
            "id": cid,
            "title": clean_title,
            "created_at": now,
            "updated_at": now,
            "message_count": 0,
            "preview": "",
        }

    def list_conversations(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT
                    c.id,
                    c.title,
                    c.created_at,
                    c.updated_at,
                    COUNT(m.id) AS message_count,
                    COALESCE(
                        (SELECT text FROM messages m2 WHERE m2.conversation_id = c.id ORDER BY m2.rowid DESC LIMIT 1),
                        ''
                    ) AS preview
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                GROUP BY c.id
                ORDER BY c.updated_at DESC, c.rowid DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "title": r["title"],
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
                "message_count": int(r["message_count"] or 0),
                "preview": str(r["preview"] or "")[:80],
            }
            for r in rows
        ]

    def get_conversation(self, conv_id: str) -> dict[str, Any] | None:
        with self._lock:
            crow = self._conn.execute(
                "SELECT id, title, created_at, updated_at FROM conversations WHERE id = ?",
                (conv_id,),
            ).fetchone()
            if crow is None:
                return None
            mrows = self._conn.execute(
                """
                SELECT id, role, text, spoken_text, visual_json, model, elapsed_ms, plan_id, route_reason, thoughts, steps_json, created_at
                FROM messages
                WHERE conversation_id = ?
                ORDER BY rowid ASC
                """,
                (conv_id,),
            ).fetchall()
        msgs: list[dict[str, Any]] = []
        for r in mrows:
            vis = None
            if r["visual_json"]:
                try:
                    vis = json.loads(r["visual_json"])
                except ValueError:
                    vis = None
            steps_val = None
            if r["steps_json"]:
                try:
                    steps_val = json.loads(r["steps_json"])
                except ValueError:
                    steps_val = None
            msgs.append(
                {
                    "id": r["id"],
                    "role": r["role"],
                    "text": r["text"],
                    "spoken_text": r["spoken_text"] or "",
                    "visual": vis,
                    "model": r["model"] or "",
                    "elapsed_ms": int(r["elapsed_ms"] or 0),
                    "plan_id": r["plan_id"] or "",
                    "route_reason": r["route_reason"] or "",
                    "thoughts": r["thoughts"] or "",
                    "steps": steps_val or [],
                    "created_at": r["created_at"],
                }
            )
        return {
            "id": crow["id"],
            "title": crow["title"],
            "created_at": crow["created_at"],
            "updated_at": crow["updated_at"],
            "messages": msgs,
        }

    def rename_conversation(self, conv_id: str, title: str) -> dict[str, Any] | None:
        clean = (title or "").strip()[:80]
        if not clean:
            raise ValueError("對話標題不可為空")
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            cur = self._conn.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                (clean, now, conv_id),
            )
            self._conn.commit()
            if cur.rowcount == 0:
                return None
        return {"id": conv_id, "title": clean, "updated_at": now}

    def delete_conversation(self, conv_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def append_message(
        self,
        conv_id: str,
        *,
        role: str,
        text: str,
        spoken_text: str = "",
        visual: dict[str, Any] | None = None,
        model: str = "",
        elapsed_ms: int = 0,
        plan_id: str = "",
        route_reason: str = "",
        thoughts: str = "",
        steps: list[dict[str, Any]] | None = None,
        msg_id: str | None = None,
    ) -> dict[str, Any]:
        mid = (msg_id or "").strip() or uuid.uuid4().hex[:12]
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        vis_json = json.dumps(visual, ensure_ascii=False) if visual else ""
        steps_json = json.dumps(steps, ensure_ascii=False) if steps else ""
        with self._lock:
            crow = self._conn.execute(
                "SELECT id, title FROM conversations WHERE id = ?",
                (conv_id,),
            ).fetchone()
            if crow is None:
                auto_title = (text.strip()[:28] if role == "user" and text.strip() else "新對話")
                self._conn.execute(
                    "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                    (conv_id, auto_title, now, now),
                )
            else:
                new_title = crow["title"]
                if role == "user" and crow["title"] == "新對話" and text.strip():
                    new_title = text.strip()[:28]
                self._conn.execute(
                    "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                    (new_title, now, conv_id),
                )

            self._conn.execute(
                """
                INSERT INTO messages (
                    id, conversation_id, role, text, spoken_text, visual_json,
                    model, elapsed_ms, plan_id, route_reason, thoughts, steps_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mid,
                    conv_id,
                    role,
                    text,
                    spoken_text,
                    vis_json,
                    model,
                    int(elapsed_ms or 0),
                    plan_id,
                    route_reason,
                    thoughts or "",
                    steps_json,
                    now,
                ),
            )
            self._conn.commit()
        return {
            "id": mid,
            "conversation_id": conv_id,
            "role": role,
            "text": text,
            "spoken_text": spoken_text,
            "visual": visual,
            "model": model,
            "elapsed_ms": int(elapsed_ms or 0),
            "plan_id": plan_id,
            "route_reason": route_reason,
            "thoughts": thoughts or "",
            "steps": steps or [],
            "created_at": now,
        }

    def export_markdown(self, conv_id: str) -> str | None:
        conv = self.get_conversation(conv_id)
        if conv is None:
            return None
        lines = [
            f"# {conv['title']}",
            "",
            f"- 建立時間：{conv['created_at']}",
            f"- 更新時間：{conv['updated_at']}",
            "",
            "---",
            "",
        ]
        for m in conv["messages"]:
            who = "你" if m["role"] == "user" else f"Jarvis ({m['model'] or 'local'})"
            lines.append(f"### {who} · {m['created_at']}")
            lines.append("")
            lines.append(m["text"])
            lines.append("")
        return "\n".join(lines)

    def prune_older_than(self, cutoff_str: str) -> int:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM conversations WHERE updated_at < ?",
                (cutoff_str,),
            )
            self._conn.commit()
            return int(cur.rowcount)

    def clear_all(self) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM conversations")
            self._conn.commit()
            return int(cur.rowcount)

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass
