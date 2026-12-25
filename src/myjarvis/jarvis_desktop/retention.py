"""本機資料保留期限管理與過期紀錄清理（記憶庫、操作日誌、雲端呼叫紀錄）。"""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Any

from myjarvis.jarvis_desktop.config import load_state, save_state
from myjarvis.jarvis_desktop.action_log_store import prune_action_log
from myjarvis.jarvis_desktop.conversation_store import ConversationStore
from myjarvis.jarvis_desktop.memory_store import MemoryStore
from myjarvis.jarvis_desktop.outcomes import OutcomeManager
from myjarvis.jarvis_desktop.privacy import prune_cloud_log


def get_retention_days(cfg: dict[str, Any] | None = None) -> int:
    val = load_state(cfg).get("retention_days", 90)
    try:
        return max(0, min(3650, int(val)))
    except (TypeError, ValueError):
        return 90


def set_retention_days(days: int, cfg: dict[str, Any] | None = None) -> int:
    clamped = max(0, min(3650, int(days)))
    save_state({"retention_days": clamped}, cfg)
    return clamped


def prune_all(
    memory: MemoryStore,
    outcomes: OutcomeManager,
    cfg: dict[str, Any] | None = None,
    conversations: ConversationStore | None = None,
) -> dict[str, int]:
    days = get_retention_days(cfg)
    if days <= 0:
        return {
            "memories_pruned": 0,
            "plans_pruned": 0,
            "cloud_log_pruned": 0,
            "actions_pruned": 0,
            "conversations_pruned": 0,
        }

    cutoff_dt = datetime.now() - timedelta(days=days)
    cutoff_str = cutoff_dt.strftime("%Y-%m-%d %H:%M:%S")
    cutoff_ts = time.time() - days * 86400

    mem_pruned = memory.prune_older_than(cutoff_str)
    conv_pruned = conversations.prune_older_than(cutoff_str) if conversations is not None else 0

    plans_pruned = 0
    for f in outcomes.journal_dir.glob("*.json"):
        try:
            if f.stat().st_mtime < cutoff_ts:
                f.unlink()
                plans_pruned += 1
        except OSError:
            continue

    cloud_pruned = prune_cloud_log(cutoff_str)
    actions_pruned = prune_action_log(cutoff_dt)

    return {
        "memories_pruned": mem_pruned,
        "plans_pruned": plans_pruned,
        "cloud_log_pruned": cloud_pruned,
        "actions_pruned": actions_pruned,
        "conversations_pruned": conv_pruned,
    }
