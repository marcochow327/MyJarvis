"""Persistent, redacted local action history."""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from myjarvis.jarvis_desktop.privacy import redact_text

DEFAULT_ACTION_LOG_PATH = Path.home() / ".openjarvis" / "actions.jsonl"
_LOCK = threading.Lock()
_FIELDS = ("ts", "kind", "title", "status", "detail")
_LIMIT = 200


def sanitize_action_log_entry(entry: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for field in _FIELDS:
        value = entry.get(field, "")
        text = str(value) if value is not None else ""
        cleaned[field] = redact_text(text)[0]
    if not cleaned["ts"]:
        cleaned["ts"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return cleaned


def load_action_log(path: str | Path = DEFAULT_ACTION_LOG_PATH, limit: int = _LIMIT) -> list[dict[str, Any]]:
    if limit <= 0:
        return []
    file_path = Path(path)
    with _LOCK:
        if not file_path.is_file():
            return []
        entries: list[dict[str, Any]] = []
        for line in file_path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict):
                entries.append(sanitize_action_log_entry(item))
        return entries[-max(0, limit):]


def append_action_log(
    entry: dict[str, Any],
    path: str | Path = DEFAULT_ACTION_LOG_PATH,
    limit: int = _LIMIT,
) -> None:
    file_path = Path(path)
    with _LOCK:
        file_path.parent.mkdir(parents=True, exist_ok=True)
        entries: list[dict[str, Any]] = []
        if file_path.is_file():
            for line in file_path.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if isinstance(item, dict):
                    entries.append(sanitize_action_log_entry(item))
        entries.append(sanitize_action_log_entry(entry))
        entries = entries[-limit:] if limit > 0 else []
        temporary = file_path.with_suffix(file_path.suffix + ".tmp")
        temporary.write_text(
            "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in entries),
            encoding="utf-8",
        )
        temporary.replace(file_path)


def clear_action_log(path: str | Path = DEFAULT_ACTION_LOG_PATH) -> int:
    file_path = Path(path)
    with _LOCK:
        if not file_path.is_file():
            return 0
        with file_path.open("r", encoding="utf-8", errors="replace") as stream:
            count = sum(1 for _ in stream)
        file_path.unlink()
        return count


def prune_action_log(cutoff: datetime, path: str | Path = DEFAULT_ACTION_LOG_PATH) -> int:
    file_path = Path(path)
    with _LOCK:
        if not file_path.is_file():
            return 0
        kept: list[dict[str, Any]] = []
        pruned = 0
        for line in file_path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                item = json.loads(line)
                timestamp = datetime.strptime(str(item["ts"]), "%Y-%m-%d %H:%M:%S")
            except (ValueError, KeyError, TypeError):
                continue
            if timestamp < cutoff:
                pruned += 1
            elif isinstance(item, dict):
                kept.append(sanitize_action_log_entry(item))
        if pruned:
            temporary = file_path.with_suffix(file_path.suffix + ".tmp")
            temporary.write_text(
                "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in kept),
                encoding="utf-8",
            )
            temporary.replace(file_path)
        return pruned
