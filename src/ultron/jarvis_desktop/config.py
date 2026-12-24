"""Jarvis 桌面 App 設定管理與 SSD 磁碟安全守衛。"""

from __future__ import annotations

import json
import os
import shutil
import tomllib
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG_TEMPLATE = PROJECT_ROOT / "configs" / "jarvis_desktop.toml"
USER_CONFIG_DIR = Path.home() / ".openjarvis"
USER_CONFIG_PATH = USER_CONFIG_DIR / "jarvis_desktop.toml"


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


def resolve_path(raw: str | Path, *, base: Path | None = None) -> Path:
    p = Path(os.path.expandvars(str(raw))).expanduser()
    if not p.is_absolute():
        p = (base or PROJECT_ROOT) / p
    return p.resolve()


def ensure_config_file() -> Path:
    env_path = os.environ.get("JARVIS_DESKTOP_CONFIG", "").strip()
    if env_path:
        p = resolve_path(env_path)
        if p.is_file():
            return p
    USER_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if not USER_CONFIG_PATH.is_file() and DEFAULT_CONFIG_TEMPLATE.is_file():
        shutil.copy2(DEFAULT_CONFIG_TEMPLATE, USER_CONFIG_PATH)
    return USER_CONFIG_PATH if USER_CONFIG_PATH.is_file() else DEFAULT_CONFIG_TEMPLATE


def load_config() -> dict[str, Any]:
    base: dict[str, Any] = {}
    if DEFAULT_CONFIG_TEMPLATE.is_file():
        with DEFAULT_CONFIG_TEMPLATE.open("rb") as f:
            base = tomllib.load(f)
    cfg_path = ensure_config_file()
    if cfg_path.is_file() and cfg_path.resolve() != DEFAULT_CONFIG_TEMPLATE.resolve():
        with cfg_path.open("rb") as f:
            override = tomllib.load(f)
        base = _deep_merge(base, override)
    return base


def assert_not_forbidden_drive(path: str | Path, cfg: dict[str, Any] | None = None) -> Path:
    """確保路徑不在禁止磁碟（例如 D: HDD）上。"""
    cfg = cfg or load_config()
    forbidden = [
        d.rstrip("\\/").upper()
        for d in cfg.get("locmodel", {}).get("forbidden_drives", ["D:"])
    ]
    resolved = resolve_path(path)
    drive = resolved.drive.upper()
    if drive in forbidden or any(str(resolved).upper().startswith(f) for f in forbidden):
        raise ValueError(f"拒絕寫入禁止磁碟 {drive or resolved}：模型必須存放於 SSD，不可下載至 D: HDD。")
    return resolved


def get_state_path(cfg: dict[str, Any] | None = None) -> Path:
    cfg = cfg or load_config()
    raw = cfg.get("app", {}).get("state_file", "~/.openjarvis/jarvis_desktop_state.json")
    return resolve_path(raw)


import threading

_STATE_LOCK = threading.Lock()


def load_state(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    path = get_state_path(cfg)
    with _STATE_LOCK:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}


def save_state(patch: dict[str, Any], cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    path = get_state_path(cfg)
    with _STATE_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            current = raw if isinstance(raw, dict) else {}
        except (OSError, ValueError):
            current = {}
        current.update(patch)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
        return current


def apply_local_only_env(cfg: dict[str, Any] | None = None) -> None:
    """強制啟用純本機離線環境變數，關閉 OpenUltron 雲端與遙測。"""
    cfg = cfg or load_config()
    app_cfg = cfg.get("app", {})
    host = app_cfg.get("host", "127.0.0.1")
    port = int(app_cfg.get("port", 8000))
    os.environ["POSTHOG_DISABLED"] = "1"
    os.environ["OPENJARVIS_LOCAL_ONLY"] = "1" if app_cfg.get("local_only", False) else "0"
    os.environ["ULTRON_PROVIDER"] = "custom"
    os.environ["ULTRON_API_BASE"] = f"http://{host}:{port}/api/jarvis/llm/v1"
    os.environ["ULTRON_API_KEY"] = "local-only"
    os.environ["ULTRON_PILOT_MODEL"] = "local-active-model"
    os.environ["ULTRON_CLOUD_MODEL"] = "local-active-model"
    os.environ["ULTRON_BRAIN_MODEL"] = "local-active-model"
