"""MyJarvis 工具與 Skill 選型評估器、重疊組比較器及已安裝 Skill 審計器。"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any

from myjarvis.skills.loader import get_bundled_skills_dir

BLACKLISTED_TOOLS: dict[str, str] = {
    "wan2.2-a14b": "RTX 3060 單鏡約 8.2 小時，已列入唔好做清單",
    "wan2.2 a14b": "RTX 3060 單鏡約 8.2 小時，已列入唔好做清單",
    "ltx-2.5": "需約 24GB VRAM，超出 RTX 3060 12GB 硬紅線",
    "ltx 2.5": "需約 24GB VRAM，超出 RTX 3060 12GB 硬紅線",
    "hunyuan3d-2.1-full": "完整管線需約 29GB VRAM，超出 12GB 硬紅線（只考慮 2mini）",
    "freefall": "Mac 為主且與 MyJarvis 語音核心重疊，已判定唔用",
    "myriakin": "未公開且無下載／授權，已判定唔用",
    "facefusion": "歷史連結出錯，已統一改用 ReActor",
    "openfx": "與 pixelfx (MIT) 重疊且來源不明確，已判定唔用",
    "noca-runtime": "WSL2+Docker+雲端依賴過重，只借安全方法唔裝本體",
}

_PERMISSIVE_LICENSES = ("mit", "apache-2.0", "apache 2.0", "bsd", "isc", "unlicense")
_COMMUNITY_LICENSES = ("community", "research", "qwen", "tencent", "nc", "non-commercial")
_SUSPICIOUS_URL_RE = re.compile(r"https?://\S+", re.I)


def _normalize_name(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def _hardware_score(vram_gb: float) -> int:
    if vram_gb <= 0:
        return 100
    if vram_gb <= 6.0:
        return 90
    if vram_gb <= 10.0:
        return 75
    if vram_gb <= 12.0:
        return 60
    return 0


def _license_score(lic: str) -> int:
    low = (lic or "").strip().lower()
    if not low or low in ("unknown", "none", "unspecified"):
        return 0
    if any(k in low for k in _PERMISSIVE_LICENSES):
        return 100
    if any(k in low for k in _COMMUNITY_LICENSES):
        return 65
    if any(k in low for k in ("commercial", "proprietary", "paid", "api")):
        return 40
    return 50


def evaluate_candidate(spec: dict[str, Any]) -> dict[str, Any]:
    name = str(spec.get("name", "")).strip() or "unknown"
    norm = _normalize_name(name)
    vram_gb = float(spec.get("vram_gb", 0.0) or 0.0)
    lic = str(spec.get("license", "")).strip()
    source_verified = bool(spec.get("source_verified", False))
    conflicts_locked = bool(spec.get("conflicts_locked_assets", False))
    target_drive = str(spec.get("target_drive", "E:")).strip().upper()
    method_only = bool(spec.get("method_only", False))

    veto_reasons: list[str] = []
    if norm in BLACKLISTED_TOOLS:
        veto_reasons.append(f"已列入唔好做清單：{BLACKLISTED_TOOLS[norm]}")
    if target_drive.startswith("D:"):
        veto_reasons.append("禁止寫入 D: HDD（必須放 SSD）")
    if vram_gb > 12.0:
        veto_reasons.append(f"需要 {vram_gb:.1f}GB VRAM，超出 RTX 3060 12GB 硬紅線")
    if conflicts_locked:
        veto_reasons.append("與已鎖定專案資產衝突")
    if not source_verified:
        veto_reasons.append("未核實官方 Repo／授權，禁止盲裝")

    hw = _hardware_score(vram_gb)
    lic_s = _license_score(lic)
    compat = max(0, min(100, int(spec.get("asset_compat_score", 80))))
    maint = max(0, min(100, int(spec.get("maintenance_score", 80))))
    mod = max(0, min(100, int(spec.get("modularity_score", 80))))

    total = round(hw * 0.30 + lic_s * 0.20 + compat * 0.20 + maint * 0.15 + mod * 0.15, 1)

    if veto_reasons:
        decision = "reject"
    elif method_only:
        decision = "method_only"
    elif total >= 72.0:
        decision = "adopt"
    else:
        decision = "defer"

    return {
        "name": name,
        "decision": decision,
        "score": total,
        "veto_reasons": veto_reasons,
        "breakdown": {
            "hardware": hw,
            "license": lic_s,
            "asset_compat": compat,
            "maintenance": maint,
            "modularity": mod,
        },
    }


def compare_group(group_name: str, candidates: list[dict[str, Any]]) -> dict[str, Any]:
    evaluated = [evaluate_candidate(c) for c in candidates]
    ranked = sorted(
        evaluated,
        key=lambda item: (len(item["veto_reasons"]) == 0, item["score"]),
        reverse=True,
    )
    recommended = next((item["name"] for item in ranked if not item["veto_reasons"]), None)
    return {
        "group": group_name,
        "recommended": recommended,
        "ranked": ranked,
    }


def audit_installed_skills(skills_dir: Path | None = None) -> dict[str, Any]:
    root = skills_dir or get_bundled_skills_dir()
    items: list[dict[str, Any]] = []
    valid = 0
    warnings = 0

    if not root.is_dir():
        return {"total": 0, "valid": 0, "warnings": 0, "items": []}

    for path in sorted(root.glob("*.toml")):
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            warnings += 1
            items.append({"file": path.name, "ok": False, "warnings": [f"TOML 解析失敗：{exc}"]})
            continue

        skill_tbl = data.get("skill") if isinstance(data.get("skill"), dict) else data
        name = str(skill_tbl.get("name", "")).strip()
        desc = str(skill_tbl.get("description", "")).strip()
        safety = str(skill_tbl.get("safety_level", "")).strip()
        warns: list[str] = []
        if not name:
            warns.append("缺少 skill.name")
        if not desc:
            warns.append("缺少 skill.description")
        if safety not in ("read_only", "reversible", "approval_gated"):
            warns.append(f"未明確標註安全等級（safety_level={safety or 'missing'}）")
        raw_text = path.read_text(encoding="utf-8", errors="ignore")
        if _SUSPICIOUS_URL_RE.search(raw_text):
            warns.append("包含外部 URL，需人工覆核")

        if warns:
            warnings += 1
        else:
            valid += 1
        items.append(
            {
                "file": path.name,
                "name": name or path.stem,
                "safety_level": safety or "unspecified",
                "ok": len(warns) == 0,
                "warnings": warns,
            }
        )

    return {
        "total": len(items),
        "valid": valid,
        "warnings": warnings,
        "items": items,
    }
