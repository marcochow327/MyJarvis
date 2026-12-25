"""Local document retrieval with citations (OFF-05).

Reuses ``KnowledgeStore`` (pure-Python SQLite + FTS5), ``ultron.tools.storage.ingest``
helpers, and ``ultron.security.file_policy.is_sensitive_file`` while adding
CJK/Cantonese bigram tokenization and line-level source citations.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from myjarvis.connectors.store import KnowledgeStore
from myjarvis.core.registry import ToolRegistry
from myjarvis.core.types import ToolResult
from myjarvis.jarvis_desktop.config import load_config, resolve_path
from myjarvis.jarvis_desktop.file_access import check_access
from myjarvis.security.file_policy import is_sensitive_file
from myjarvis.tools._stubs import BaseTool, ToolSpec
from myjarvis.tools.storage.ingest import _looks_binary, _read_docx, _read_text, _should_skip_dir

DEFAULT_LOCAL_DOCS_DB = Path.home() / ".openjarvis" / "local_docs.db"
LOCAL_DOCS_SOURCE = "local_docs"

SUPPORTED_TEXT_EXTS = frozenset(
    {
        ".txt", ".md", ".markdown", ".mdx", ".rst", ".csv", ".tsv",
        ".json", ".toml", ".yaml", ".yml", ".py", ".js", ".ts", ".tsx",
        ".jsx", ".html", ".xml", ".css", ".sql", ".sh", ".ps1",
    }
)
SUPPORTED_DOCX_EXTS = frozenset({".docx"})
_SECRET_NAME_RE = re.compile(r"(secret|credential|private[_-]?key|session\.token|cloud-keys\.env)", re.I)
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
_ALNUM_RE = re.compile(r"[a-z0-9_]+")


def _pdf_supported() -> bool:
    try:
        import pdfplumber  # noqa: F401
        return True
    except ImportError:
        return False


def _is_excluded_secret(path: Path) -> bool:
    if is_sensitive_file(path):
        return True
    name = path.name.lower()
    if name.endswith(".token") or _SECRET_NAME_RE.search(name):
        return True
    return False


def _tokenize_for_search(text: str) -> list[str]:
    """Extract lowercase English/alnum tokens plus CJK unigrams & bigrams."""
    low = (text or "").lower()
    tokens: list[str] = _ALNUM_RE.findall(low)
    for run in _CJK_RUN_RE.findall(low):
        if len(run) == 1:
            tokens.append(run)
        else:
            for ch in run:
                tokens.append(ch)
            for i in range(len(run) - 1):
                tokens.append(run[i : i + 2])
    return tokens


def _chunk_with_lines(
    text: str,
    *,
    max_chars: int = 900,
    overlap_lines: int = 2,
) -> list[tuple[str, int, int, int]]:
    """Split *text* into ``(chunk_text, chunk_index, start_line, end_line)``."""
    lines = text.splitlines()
    if not lines:
        return []
    chunks: list[tuple[str, int, int, int]] = []
    idx = 0
    n = len(lines)
    while idx < n:
        buf: list[str] = []
        chars = 0
        start_idx = idx
        while idx < n:
            line = lines[idx]
            add_len = len(line) + (1 if buf else 0)
            if buf and chars + add_len > max_chars:
                break
            buf.append(line)
            chars += add_len
            idx += 1
        chunk_str = "\n".join(buf).strip()
        if chunk_str:
            chunks.append((chunk_str, len(chunks), start_idx + 1, idx))
        if idx >= n:
            break
        idx = max(start_idx + 1, idx - overlap_lines)
    return chunks


def _read_supported_file(path: Path) -> tuple[str | None, str]:
    """Return ``(text, skip_reason)`` for *path*."""
    suf = path.suffix.lower()
    if suf in SUPPORTED_TEXT_EXTS:
        return _read_text(path), ""
    if suf in SUPPORTED_DOCX_EXTS:
        return _read_docx(path), ""
    if suf == ".pdf":
        if not _pdf_supported():
            return None, "pdfplumber not installed"
        from myjarvis.tools.storage.ingest import _read_pdf

        return _read_pdf(path), ""
    return None, f"unsupported extension: {suf or '(none)'}"


class LocalDocumentIndex:
    """User-approved local document index with line-level source citations."""

    def __init__(
        self,
        db_path: str | Path | None = None,
        cfg: dict[str, Any] | None = None,
    ) -> None:
        self._cfg = cfg or load_config()
        if db_path is None:
            raw = self._cfg.get("local_docs", {}).get("db_path", str(DEFAULT_LOCAL_DOCS_DB))
            db_path = resolve_path(raw)
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._store = KnowledgeStore(self.db_path)
        self._conn: sqlite3.Connection = self._store._conn  # noqa: SLF001
        self._init_tables()

    def _init_tables(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS local_doc_roots (
                    root_path TEXT PRIMARY KEY,
                    added_at REAL NOT NULL,
                    last_indexed_at REAL NOT NULL,
                    file_count INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS local_doc_files (
                    file_path TEXT PRIMARY KEY,
                    root_path TEXT NOT NULL,
                    doc_id TEXT NOT NULL,
                    mtime_ns INTEGER NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    content_hash TEXT NOT NULL,
                    chunk_count INTEGER NOT NULL,
                    indexed_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS local_doc_cjk (
                    chunk_id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    root_path TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    start_line INTEGER NOT NULL,
                    end_line INTEGER NOT NULL,
                    raw_content TEXT NOT NULL,
                    search_tokens TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_ldf_root ON local_doc_files(root_path);
                CREATE INDEX IF NOT EXISTS idx_ldc_doc ON local_doc_cjk(doc_id);
                CREATE INDEX IF NOT EXISTS idx_ldc_root ON local_doc_cjk(root_path);
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._store.close()

    def _delete_doc_unlocked(self, doc_id: str) -> None:
        self._store.delete(doc_id)
        self._conn.execute("DELETE FROM local_doc_cjk WHERE doc_id = ?", (doc_id,))
        self._conn.execute("DELETE FROM local_doc_files WHERE doc_id = ?", (doc_id,))

    def index_root(
        self,
        root_path: str | Path,
        *,
        enforce_permissions: bool = True,
    ) -> dict[str, Any]:
        root = resolve_path(root_path)
        if enforce_permissions:
            ok, msg = check_access(root, "read", self._cfg)
            if not ok:
                raise PermissionError(msg)
        if not root.exists():
            raise FileNotFoundError(f"找不到路徑：{root}")

        max_mb = int(self._cfg.get("local_docs", {}).get("max_file_mb", 5))
        max_bytes = max_mb * 1024 * 1024

        candidates: list[Path] = []
        if root.is_file():
            candidates = [root]
        else:
            for item in sorted(root.rglob("*")):
                if item.is_dir():
                    continue
                rel_parts = item.relative_to(root).parts[:-1]
                if any(_should_skip_dir(p) for p in rel_parts):
                    continue
                try:
                    resolved_item = item.resolve()
                    resolved_item.relative_to(root)
                except Exception:
                    continue
                candidates.append(item)

        indexed_files = 0
        unchanged_files = 0
        total_chunks = 0
        skipped_secrets: list[str] = []
        skipped_unsupported: list[dict[str, str]] = []
        skipped_binary: list[str] = []
        errors: list[str] = []
        seen_paths: set[str] = set()
        root_str = str(root)

        with self._lock:
            existing_rows = self._conn.execute(
                "SELECT file_path, doc_id, mtime_ns, size_bytes, content_hash, chunk_count "
                "FROM local_doc_files WHERE root_path = ?",
                (root_str,),
            ).fetchall()
            existing_by_path = {r["file_path"]: dict(r) for r in existing_rows}

            for fpath in candidates:
                fstr = str(fpath.resolve())
                if _is_excluded_secret(fpath):
                    skipped_secrets.append(fstr)
                    continue
                try:
                    st = fpath.stat()
                except OSError as exc:
                    errors.append(f"{fstr}: {exc}")
                    continue
                if st.st_size > max_bytes:
                    skipped_unsupported.append({"path": fstr, "reason": f"exceeds {max_mb}MB"})
                    continue
                if fpath.suffix.lower() not in SUPPORTED_DOCX_EXTS and fpath.suffix.lower() != ".pdf":
                    if _looks_binary(fpath):
                        skipped_binary.append(fstr)
                        continue
                try:
                    text, skip_reason = _read_supported_file(fpath)
                except Exception as exc:
                    errors.append(f"{fstr}: {exc}")
                    continue
                if text is None:
                    skipped_unsupported.append({"path": fstr, "reason": skip_reason})
                    continue

                seen_paths.add(fstr)
                content_hash = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
                prev = existing_by_path.get(fstr)
                if (
                    prev is not None
                    and prev["mtime_ns"] == st.st_mtime_ns
                    and prev["size_bytes"] == st.st_size
                    and prev["content_hash"] == content_hash
                ):
                    unchanged_files += 1
                    total_chunks += int(prev["chunk_count"])
                    continue

                if prev is not None:
                    self._delete_doc_unlocked(prev["doc_id"])

                doc_id = hashlib.sha1(fstr.encode("utf-8")).hexdigest()
                chunks = _chunk_with_lines(text)
                for chunk_text_val, cidx, sline, eline in chunks:
                    cid = self._store.store(
                        chunk_text_val,
                        source=LOCAL_DOCS_SOURCE,
                        doc_type="local_file",
                        doc_id=doc_id,
                        title=fpath.name,
                        source_id=f"{fstr}#L{sline}-{eline}",
                        url=fstr,
                        chunk_index=cidx,
                        content_hash=content_hash,
                        metadata={
                            "file_path": fstr,
                            "root_path": root_str,
                            "start_line": sline,
                            "end_line": eline,
                        },
                    )
                    tokens_str = " ".join(_tokenize_for_search(chunk_text_val))
                    self._conn.execute(
                        "INSERT OR REPLACE INTO local_doc_cjk "
                        "(chunk_id, doc_id, file_path, root_path, chunk_index, start_line, end_line, raw_content, search_tokens) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (cid, doc_id, fstr, root_str, cidx, sline, eline, chunk_text_val, tokens_str),
                    )

                self._conn.execute(
                    "INSERT OR REPLACE INTO local_doc_files "
                    "(file_path, root_path, doc_id, mtime_ns, size_bytes, content_hash, chunk_count, indexed_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (fstr, root_str, doc_id, st.st_mtime_ns, st.st_size, content_hash, len(chunks), time.time()),
                )
                indexed_files += 1
                total_chunks += len(chunks)

            removed_files = 0
            for old_path, prev in existing_by_path.items():
                if old_path not in seen_paths:
                    self._delete_doc_unlocked(prev["doc_id"])
                    removed_files += 1

            now_ts = time.time()
            self._conn.execute(
                "INSERT OR REPLACE INTO local_doc_roots (root_path, added_at, last_indexed_at, file_count) "
                "VALUES (?, COALESCE((SELECT added_at FROM local_doc_roots WHERE root_path = ?), ?), ?, ?)",
                (root_str, root_str, now_ts, now_ts, len(seen_paths)),
            )
            self._conn.commit()

        return {
            "ok": True,
            "root": root_str,
            "indexed_files": indexed_files,
            "unchanged_files": unchanged_files,
            "removed_files": removed_files,
            "total_chunks": total_chunks,
            "skipped_secrets": skipped_secrets,
            "skipped_unsupported": skipped_unsupported,
            "skipped_binary": skipped_binary,
            "errors": errors,
        }

    def reindex_all(self, *, enforce_permissions: bool = True) -> dict[str, Any]:
        roots = [r["root_path"] for r in self.list_roots()]
        results: list[dict[str, Any]] = []
        for root in roots:
            if not Path(root).exists():
                self.remove_source(root)
                results.append({"root": root, "removed_missing_root": True})
            else:
                results.append(self.index_root(root, enforce_permissions=enforce_permissions))
        return {"ok": True, "roots_processed": len(results), "results": results}

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        root_filter: str | None = None,
    ) -> dict[str, Any]:
        q = (query or "").strip()
        if not q:
            return {"ok": True, "query": q, "hits": [], "count": 0}

        q_tokens = set(_tokenize_for_search(q))
        hits_by_id: dict[str, dict[str, Any]] = {}

        with self._lock:
            fts_results = self._store.retrieve(q, top_k=max(top_k * 2, 10), source=LOCAL_DOCS_SOURCE)
            for res in fts_results:
                meta = res.metadata or {}
                fpath = str(meta.get("file_path") or meta.get("url") or "")
                rpath = str(meta.get("root_path") or "")
                if root_filter and rpath != str(resolve_path(root_filter)):
                    continue
                cid = str(meta.get("chunk_id") or "")
                sline = int(meta.get("start_line") or 1)
                eline = int(meta.get("end_line") or 1)
                hits_by_id[cid] = {
                    "chunk_id": cid,
                    "citation": f"{fpath}:L{sline}-{eline}",
                    "source_path": fpath,
                    "root_path": rpath,
                    "chunk_index": int(meta.get("chunk_index") or 0),
                    "start_line": sline,
                    "end_line": eline,
                    "score": round(float(res.score), 4),
                    "excerpt": res.content[:400],
                }

            if q_tokens:
                sql = (
                    "SELECT chunk_id, file_path, root_path, chunk_index, start_line, end_line, raw_content, search_tokens "
                    "FROM local_doc_cjk"
                )
                params: list[Any] = []
                if root_filter:
                    sql += " WHERE root_path = ?"
                    params.append(str(resolve_path(root_filter)))
                for row in self._conn.execute(sql, params).fetchall():
                    doc_tokens = set(str(row["search_tokens"]).split())
                    overlap = len(q_tokens & doc_tokens)
                    if overlap == 0:
                        continue
                    cjk_score = overlap / max(1.0, len(q_tokens) ** 0.5)
                    cid = str(row["chunk_id"])
                    if cid in hits_by_id:
                        hits_by_id[cid]["score"] = round(hits_by_id[cid]["score"] + cjk_score, 4)
                    else:
                        fpath = str(row["file_path"])
                        sline = int(row["start_line"])
                        eline = int(row["end_line"])
                        hits_by_id[cid] = {
                            "chunk_id": cid,
                            "citation": f"{fpath}:L{sline}-{eline}",
                            "source_path": fpath,
                            "root_path": str(row["root_path"]),
                            "chunk_index": int(row["chunk_index"]),
                            "start_line": sline,
                            "end_line": eline,
                            "score": round(float(cjk_score), 4),
                            "excerpt": str(row["raw_content"])[:400],
                        }

        ranked = sorted(hits_by_id.values(), key=lambda x: x["score"], reverse=True)[:top_k]
        return {"ok": True, "query": q, "hits": ranked, "count": len(ranked)}

    def remove_source(self, source_path: str | Path) -> dict[str, Any]:
        target = str(resolve_path(source_path))
        removed_docs = 0
        with self._lock:
            rows = self._conn.execute(
                "SELECT doc_id FROM local_doc_files WHERE root_path = ? OR file_path = ?",
                (target, target),
            ).fetchall()
            for r in rows:
                self._delete_doc_unlocked(r["doc_id"])
                removed_docs += 1
            self._conn.execute("DELETE FROM local_doc_roots WHERE root_path = ?", (target,))
            self._conn.commit()
        return {"ok": True, "source": target, "removed_files": removed_docs}

    def clear_index(self) -> dict[str, Any]:
        with self._lock:
            removed_chunks = self._store.delete_by_source(LOCAL_DOCS_SOURCE)
            self._conn.execute("DELETE FROM local_doc_cjk")
            self._conn.execute("DELETE FROM local_doc_files")
            self._conn.execute("DELETE FROM local_doc_roots")
            self._conn.commit()
        return {"ok": True, "removed_chunks": removed_chunks}

    def list_roots(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT root_path, added_at, last_indexed_at, file_count FROM local_doc_roots ORDER BY added_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def stats(self) -> dict[str, Any]:
        with self._lock:
            roots_cnt = self._conn.execute("SELECT COUNT(*) FROM local_doc_roots").fetchone()[0]
            files_cnt = self._conn.execute("SELECT COUNT(*) FROM local_doc_files").fetchone()[0]
            chunks_cnt = self._conn.execute("SELECT COUNT(*) FROM local_doc_cjk").fetchone()[0]
        return {"roots": int(roots_cnt), "files": int(files_cnt), "total_chunks": int(chunks_cnt)}

    @staticmethod
    def format_citations_block(hits: list[dict[str, Any]]) -> str:
        if not hits:
            return ""
        lines = ["以下係本機文件檢索結果（回答時請附上來源引用）："]
        for i, h in enumerate(hits, 1):
            lines.append(f"[{i}] {h['citation']}\n{h['excerpt']}")
        return "\n\n".join(lines)


def register_local_doc_tools(index: LocalDocumentIndex) -> None:
    """Register local_doc_* tools in ToolRegistry if not already registered."""
    if not ToolRegistry.contains("local_doc_index"):

        @ToolRegistry.register("local_doc_index")
        class LocalDocIndexTool(BaseTool):
            tool_id = "local_doc_index"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="local_doc_index",
                    description="Index an approved local file or folder into the offline document store.",
                    parameters={
                        "type": "object",
                        "properties": {"path": {"type": "string", "minLength": 1}},
                        "required": ["path"],
                    },
                    category="knowledge",
                    safety_level="reversible",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                res = index.index_root(params["path"])
                return ToolResult(
                    tool_name="local_doc_index",
                    content=f"已索引 {res['indexed_files']} 個檔案（共 {res['total_chunks']} 個片段）。",
                    success=True,
                    metadata={"structured": res},
                )

    if not ToolRegistry.contains("local_doc_search"):

        @ToolRegistry.register("local_doc_search")
        class LocalDocSearchTool(BaseTool):
            tool_id = "local_doc_search"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="local_doc_search",
                    description="Search indexed local documents and return cited passages.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "minLength": 1},
                            "top_k": {"type": "integer", "minimum": 1, "maximum": 20},
                        },
                        "required": ["query"],
                    },
                    category="knowledge",
                    safety_level="read_only",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                res = index.search(params["query"], top_k=int(params.get("top_k", 5)))
                formatted = index.format_citations_block(res["hits"]) or "本機文件庫搵唔到相關內容。"
                return ToolResult(
                    tool_name="local_doc_search",
                    content=formatted,
                    success=True,
                    metadata={"structured": res},
                )

    if not ToolRegistry.contains("local_doc_manage"):

        @ToolRegistry.register("local_doc_manage")
        class LocalDocManageTool(BaseTool):
            tool_id = "local_doc_manage"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="local_doc_manage",
                    description="Re-index, remove a source, or clear the local document index.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "enum": ["reindex", "remove_source", "clear", "list_roots"]},
                            "source_path": {"type": "string"},
                        },
                        "required": ["action"],
                    },
                    category="knowledge",
                    safety_level="reversible",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                action = params["action"]
                if action == "reindex":
                    res = index.reindex_all()
                elif action == "remove_source":
                    res = index.remove_source(params.get("source_path", ""))
                elif action == "clear":
                    res = index.clear_index()
                else:
                    res = {"ok": True, "roots": index.list_roots()}
                return ToolResult(
                    tool_name="local_doc_manage",
                    content=str(res),
                    success=True,
                    metadata={"structured": res},
                )


__all__ = ["LocalDocumentIndex", "register_local_doc_tools"]
