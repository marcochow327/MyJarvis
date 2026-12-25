"""本機資料夾讀寫權限控制（read / write / deny），保護敏感專案與系統目錄。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from myjarvis.jarvis_desktop.config import (
    PROJECT_ROOT,
    detect_default_models_dir,
    load_state,
    resolve_path,
    save_state,
)


def default_folder_rules(cfg: dict[str, Any] | None = None) -> list[dict[str, str]]:
    return [
        {"path": str(PROJECT_ROOT), "access": "read"},
        {"path": str(detect_default_models_dir(cfg)), "access": "read"},
        {"path": r"C:\Windows", "access": "deny"},
    ]


def list_folder_rules(cfg: dict[str, Any] | None = None) -> list[dict[str, str]]:
    st = load_state(cfg)
    rules = st.get("folder_permissions")
    if isinstance(rules, list) and rules:
        return [
            {"path": str(r.get("path", "")), "access": str(r.get("access", "read"))}
            for r in rules
            if r.get("path")
        ]
    return default_folder_rules(cfg)


def save_folder_rules(rules: list[dict[str, str]], cfg: dict[str, Any] | None = None) -> list[dict[str, str]]:
    cleaned = []
    for r in rules:
        p = str(r.get("path", "")).strip()
        acc = str(r.get("access", "read")).strip().lower()
        if p and acc in ("read", "write", "deny"):
            cleaned.append({"path": p, "access": acc})
    save_state({"folder_permissions": cleaned}, cfg)
    return cleaned


def check_access(target_path: str | Path, mode: str, cfg: dict[str, Any] | None = None) -> tuple[bool, str]:
    """檢查目標路徑是否允許 mode ('read' 或 'write')。最長前綴規則優先。"""
    target = resolve_path(target_path)
    rules = list_folder_rules(cfg)
    matched: tuple[int, str, str] | None = None
    for r in rules:
        rule_path = resolve_path(r["path"])
        try:
            target.relative_to(rule_path)
            depth = len(str(rule_path))
            if matched is None or depth > matched[0]:
                matched = (depth, r["access"], str(rule_path))
        except ValueError:
            continue

    if matched is None:
        return False, f"路徑 {target} 未在「本機資料夾權限」允許清單內，已拒絕存取。"

    _, access, rule_str = matched
    if access == "deny":
        return False, f"路徑 {target} 屬於禁止存取目錄（{rule_str}）。"
    if mode == "write" and access != "write":
        return False, f"路徑 {target} 目前只設為「只讀」（{rule_str}），不允許寫入或修改。"
    return True, f"允許 {mode}（規則：{rule_str} -> {access}）"
