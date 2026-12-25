"""本機知識庫（SQLite FTS5 + 權限邊界檢查 + 增量索引），支援離線 RAG 檢索。"""

from __future__ import annotations

import os
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from myjarvis.jarvis_desktop.config import load_config, resolve_path
from myjarvis.jarvis_desktop.file_access import check_access

DEFAULT_KNOWLEDGE_DB_PATH = Path.home() / ".openjarvis" / "jarvis_knowledge.db"

_TEXT_EXTS = {
    ".md", ".txt", ".py", ".ts", ".tsx", ".js", ".jsx", ".json",
    ".toml", ".yaml", ".yml", ".csv", ".html", ".css", ".rst", ".sql", ".ps1", ".sh",
}
_SKIP_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__", "dist",
    "build", ".pytest_cache", ".ruff_cache", "target",
}
_MAX_FILE_BYTES = 2 * 1024 * 1024


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _chunk_text(text: str, size: int = 800, overlap: int = 120) -> list[str]:
    clean = (text or "").strip()
    if not clean:
        return []
    if len(clean) <= size:
        return [clean]
    chunks: list[str] = []
    step = max(100, size - overlap)
    start = 0
    while start < len(clean):
        part = clean[start : start + size].strip()
        if part:
            chunks.append(part)
        if start + size >= len(clean):
            break
        start += step
    return chunks


def _read_file_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        try:
            import pdfplumber  # type: ignore[import-not-found]

            with pdfplumber.open(str(path)) as pdf:
                return "\n".join((page.extract_text() or "") for page in pdf.pages)
        except Exception:
            return ""
    if ext in _TEXT_EXTS:
        try:
            return path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
    return ""


class KnowledgeStore:
    def __init__(self, db_path: str | Path | None = None, cfg: dict[str, Any] | None = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_KNOWLEDGE_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._cfg = cfg or load_config()
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sources (
                    folder TEXT PRIMARY KEY,
                    indexed_at TEXT NOT NULL,
                    file_count INTEGER DEFAULT 0,
                    chunk_count INTEGER DEFAULT 0
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS indexed_files (
                    path TEXT PRIMARY KEY,
                    folder TEXT NOT NULL,
                    mtime_ns INTEGER NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    chunk_count INTEGER DEFAULT 0,
                    indexed_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path TEXT NOT NULL,
                    folder TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    content TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    content,
                    path UNINDEXED,
                    folder UNINDEXED,
                    content='chunks',
                    content_rowid='id',
                    tokenize='unicode61'
                )
                """
            )
            self._conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
                    INSERT INTO chunks_fts(rowid, content, path, folder)
                    VALUES (new.id, new.content, new.path, new.folder);
                END
                """
            )
            self._conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
                    INSERT INTO chunks_fts(chunks_fts, rowid, content, path, folder)
                    VALUES ('delete', old.id, old.content, old.path, old.folder);
                END
                """
            )
            self._conn.commit()

    def index_folder(self, folder: str) -> dict[str, Any]:
        target = resolve_path(folder)
        ok, msg = check_access(target, "read", self._cfg)
        if not ok:
            raise PermissionError(msg)
        if not target.exists() or not target.is_dir():
            raise ValueError(f"找不到資料夾：{target}")

        folder_str = str(target)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        disk_files: dict[str, tuple[int, int]] = {}

        for root, dirs, files in os.walk(target):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
            for fn in files:
                p = Path(root) / fn
                ext = p.suffix.lower()
                if ext not in _TEXT_EXTS and ext != ".pdf":
                    continue
                try:
                    st = p.stat()
                except OSError:
                    continue
                if st.st_size <= 0 or st.st_size > _MAX_FILE_BYTES:
                    continue
                disk_files[str(p)] = (st.st_mtime_ns, st.st_size)

        added = 0
        updated = 0
        skipped = 0
        removed = 0

        with self._lock:
            existing_rows = self._conn.execute(
                "SELECT path, mtime_ns, size_bytes FROM indexed_files WHERE folder = ?",
                (folder_str,),
            ).fetchall()
            existing = {r["path"]: (int(r["mtime_ns"]), int(r["size_bytes"])) for r in existing_rows}

            for old_path in set(existing.keys()) - set(disk_files.keys()):
                self._conn.execute("DELETE FROM chunks WHERE path = ?", (old_path,))
                self._conn.execute("DELETE FROM indexed_files WHERE path = ?", (old_path,))
                removed += 1

            for fpath, (mtime_ns, size_b) in disk_files.items():
                prev = existing.get(fpath)
                if prev == (mtime_ns, size_b):
                    skipped += 1
                    continue
                text = _read_file_text(Path(fpath))
                chunks = _chunk_text(text)
                if prev is not None:
                    self._conn.execute("DELETE FROM chunks WHERE path = ?", (fpath,))
                    updated += 1
                else:
                    added += 1
                for idx, ch in enumerate(chunks):
                    self._conn.execute(
                        "INSERT INTO chunks (path, folder, chunk_index, content) VALUES (?, ?, ?, ?)",
                        (fpath, folder_str, idx, ch),
                    )
                self._conn.execute(
                    """
                    INSERT OR REPLACE INTO indexed_files (path, folder, mtime_ns, size_bytes, chunk_count, indexed_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (fpath, folder_str, mtime_ns, size_b, len(chunks), now),
                )

            counts = self._conn.execute(
                "SELECT COUNT(*) AS fc, COALESCE(SUM(chunk_count), 0) AS cc FROM indexed_files WHERE folder = ?",
                (folder_str,),
            ).fetchone()
            file_count = int(counts["fc"] or 0) if counts else 0
            chunk_count = int(counts["cc"] or 0) if counts else 0
            self._conn.execute(
                "INSERT OR REPLACE INTO sources (folder, indexed_at, file_count, chunk_count) VALUES (?, ?, ?, ?)",
                (folder_str, now, file_count, chunk_count),
            )
            self._conn.commit()

        return {
            "folder": folder_str,
            "file_count": file_count,
            "chunk_count": chunk_count,
            "added": added,
            "updated": updated,
            "skipped": skipped,
            "removed": removed,
        }

    def list_sources(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT folder, indexed_at, file_count, chunk_count FROM sources ORDER BY indexed_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def remove_source(self, folder: str) -> int:
        folder_str = str(resolve_path(folder))
        with self._lock:
            self._conn.execute("DELETE FROM chunks WHERE folder = ?", (folder_str,))
            self._conn.execute("DELETE FROM indexed_files WHERE folder = ?", (folder_str,))
            cur = self._conn.execute("DELETE FROM sources WHERE folder = ?", (folder_str,))
            self._conn.commit()
            return int(cur.rowcount)

    def clear_all(self) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM sources")
            self._conn.execute("DELETE FROM indexed_files")
            self._conn.execute("DELETE FROM chunks")
            self._conn.commit()
            return int(cur.rowcount)

    def stats(self) -> dict[str, int]:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS sc, COALESCE(SUM(file_count), 0) AS fc, COALESCE(SUM(chunk_count), 0) AS cc FROM sources"
            ).fetchone()
        if not row:
            return {"sources": 0, "files": 0, "chunks": 0}
        return {
            "sources": int(row["sc"] or 0),
            "files": int(row["fc"] or 0),
            "chunks": int(row["cc"] or 0),
        }

    def search(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        q = (query or "").strip()
        if not q or limit <= 0:
            return []

        tokens = [t for t in re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]{2,6}", q) if t]
        seen: set[tuple[str, int]] = set()
        hits: list[dict[str, Any]] = []

        with self._lock:
            if tokens:
                fts_query = " OR ".join(f'"{t.replace(chr(34), "")}"' for t in tokens[:8])
                try:
                    rows = self._conn.execute(
                        """
                        SELECT c.path, c.folder, c.chunk_index, c.content, bm25(chunks_fts) AS rank
                        FROM chunks_fts
                        JOIN chunks c ON c.id = chunks_fts.rowid
                        WHERE chunks_fts MATCH ?
                        ORDER BY rank ASC
                        LIMIT ?
                        """,
                        (fts_query, int(limit)),
                    ).fetchall()
                    for r in rows:
                        key = (str(r["path"]), int(r["chunk_index"]))
                        if key in seen:
                            continue
                        seen.add(key)
                        hits.append(
                            {
                                "path": str(r["path"]),
                                "folder": str(r["folder"]),
                                "chunk_index": int(r["chunk_index"]),
                                "snippet": str(r["content"])[:400],
                                "score": float(-r["rank"]),
                            }
                        )
                except sqlite3.OperationalError:
                    pass

            if len(hits) < limit:
                sub_terms = tokens[:4] or [q[:24]]
                for term in sub_terms:
                    if len(hits) >= limit:
                        break
                    rows = self._conn.execute(
                        """
                        SELECT path, folder, chunk_index, content
                        FROM chunks
                        WHERE content LIKE ? ESCAPE '\\'
                        LIMIT ?
                        """,
                        (f"%{_escape_like(term)}%", int(limit - len(hits))),
                    ).fetchall()
                    for r in rows:
                        key = (str(r["path"]), int(r["chunk_index"]))
                        if key in seen:
                            continue
                        seen.add(key)
                        hits.append(
                            {
                                "path": str(r["path"]),
                                "folder": str(r["folder"]),
                                "chunk_index": int(r["chunk_index"]),
                                "snippet": str(r["content"])[:400],
                                "score": 0.5,
                            }
                        )

        return hits[:limit]

    def prompt_block(self, query: str, max_chars: int = 1800) -> str:
        if self.stats()["chunks"] == 0:
            return ""
        hits = self.search(query, limit=4)
        if not hits:
            return ""
        lines = ["以下係本機知識庫檢索到嘅相關參考內容（請優先根據事實引用）："]
        total = len(lines[0])
        for h in hits:
            name = Path(h["path"]).name
            entry = f"- [{name}] {h['snippet'].replace(chr(10), ' ')}"
            if total + len(entry) + 1 > max_chars:
                break
            lines.append(entry)
            total += len(entry) + 1
        return "\n".join(lines) if len(lines) > 1 else ""

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass
