"""智慧自動路由：依問題複雜度與私隱模式選擇快速或強模型（絕不熱載入第二個本機模型）。"""

from __future__ import annotations

from typing import Any

_STRONG_KEYWORDS = (
    "分析", "比較", "對比", "詳細", "解釋點解", "寫程式", "code", "程式碼",
    "debug", "計劃", "規劃", "總結呢篇", "翻譯", "報告", "策略", "推理", "數學",
)


def classify(text: str) -> tuple[str, str]:
    q = (text or "").strip()
    low = q.lower()
    if len(q) > 80 or any(k in low for k in _STRONG_KEYWORDS):
        return "strong", "複雜推理 → 強模型"
    return "fast", "日常簡短指令 → 快速模型"


def pick_model(
    text: str,
    models_listing: dict[str, Any],
    state: dict[str, Any],
    privacy_mode: str,
    cfg: dict[str, Any] | None = None,
) -> tuple[str | None, str]:
    ar_cfg = (cfg or {}).get("auto_route", {}) if isinstance(cfg, dict) else {}
    enabled = state.get("auto_route_enabled")
    if enabled is None:
        enabled = bool(ar_cfg.get("enabled", False))
    if not enabled:
        return None, ""

    tier, reason = classify(text)
    state_key = "auto_route_strong_model_id" if tier == "strong" else "auto_route_fast_model_id"
    cfg_key = "strong_model_id" if tier == "strong" else "fast_model_id"
    target_id = str(state.get(state_key) or ar_cfg.get(cfg_key, "")).strip()
    if not target_id:
        return None, ""

    active = models_listing.get("active_model") or {}
    active_id = str(active.get("id", ""))
    is_remote = target_id.startswith("cloud:") or target_id.startswith("web-bridge:")

    if not is_remote:
        if target_id == active_id:
            return None, f"{reason}（本機模型已運行）"
        return None, "自動路由：目標本機模型未載入，沿用目前模型"

    if privacy_mode == "strict":
        return None, "純本機模式：自動路由已鎖定本機模型"

    available = {m["id"]: m for m in models_listing.get("models", []) if m.get("status") in ("downloaded", "running")}
    if target_id not in available:
        return None, "自動路由：目標網上模型未啟用或未設金鑰，沿用目前模型"

    if target_id == active_id:
        return None, reason
    return target_id, reason
