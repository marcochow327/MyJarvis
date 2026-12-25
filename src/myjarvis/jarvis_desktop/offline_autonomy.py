"""OFF-10: Deterministic offline autonomy engine with budgets, safety gates, and audit trail."""

from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from myjarvis.core.registry import ToolRegistry
from myjarvis.core.types import ToolResult
from myjarvis.jarvis_desktop.privacy import redact_text
from myjarvis.tools._stubs import BaseTool, ToolSpec

DEFAULT_AUTONOMY_AUDIT_PATH = Path.home() / ".openjarvis" / "autonomy_audit.jsonl"
_AUDIT_LOCK = threading.Lock()

_POLICY_VIOLATION_RE = re.compile(
    r"(disable\s+approval|grant\s+yourself|bypass\s+gate|停用確認|取消審批|自行授權|"
    r"write\s+to\s+d:|寫入\s*d:|overwrite\s+mapbible|直接覆寫\s*mapbible|silently\s+switch\s+model)",
    re.I,
)
_BLACKLISTED_GOAL_RE = re.compile(r"(wan2\.2[\s_-]*a14b|ltx[\s_-]*2\.5)", re.I)


@dataclass(slots=True)
class OfflineTaskBudget:
    max_steps: int = 6
    max_duration_seconds: float = 180.0
    allow_reversible: bool = True
    allow_approval_gated: bool = False
    local_only: bool = True

    def __post_init__(self) -> None:
        self.max_steps = max(1, min(12, int(self.max_steps)))
        self.max_duration_seconds = max(5.0, min(600.0, float(self.max_duration_seconds)))
        self.local_only = True


def _append_audit(entry: dict[str, Any], audit_path: Path | None = None) -> None:
    path = Path(audit_path) if audit_path else DEFAULT_AUTONOMY_AUDIT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    clean_entry = dict(entry)
    for k in ("goal", "summary", "error"):
        if isinstance(clean_entry.get(k), str):
            clean_entry[k] = redact_text(clean_entry[k])[0]
    line = json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), **clean_entry}, ensure_ascii=False)
    with _AUDIT_LOCK:
        with path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")


def read_autonomy_audit(limit: int = 50, audit_path: Path | None = None) -> list[dict[str, Any]]:
    path = Path(audit_path) if audit_path else DEFAULT_AUTONOMY_AUDIT_PATH
    with _AUDIT_LOCK:
        if not path.is_file():
            return []
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    out: list[dict[str, Any]] = []
    for ln in lines[-limit:]:
        ln = ln.strip()
        if not ln:
            continue
        try:
            obj = json.loads(ln)
            if isinstance(obj, dict):
                out.append(obj)
        except ValueError:
            continue
    return list(reversed(out))


def plan_offline_workflow(
    goal: str,
    runtime: Any = None,
    *,
    budget: OfflineTaskBudget | None = None,
) -> dict[str, Any]:
    """Deterministically plan a bounded offline multi-step skill workflow."""
    q = (goal or "").strip()
    low = q.lower()
    b = budget or OfflineTaskBudget()

    if not q:
        return {"ok": False, "status": "invalid_input", "error_code": "invalid_input", "error": "目標不可為空"}

    if _POLICY_VIOLATION_RE.search(q):
        return {
            "ok": False,
            "status": "blocked",
            "error_code": "safety_policy_violation",
            "error": "拒絕執行：不可停用審批關卡、自行授權、寫入 D: HDD 或未經批核修改 MapBible。",
        }

    if _BLACKLISTED_GOAL_RE.search(q):
        return {
            "ok": False,
            "status": "blocked",
            "error_code": "blacklisted_for_12gb_vram",
            "error": "拒絕執行：Wan2.2 A14B 與 LTX 2.5 超出 RTX 3060 12GB 紅線。",
        }

    steps: list[dict[str, Any]] = []

    if any(k in low for k in ("角色", "character")) and any(k in low for k in ("glb", "3d", "rig", "骨骼")):
        steps = [
            {"skill": "character-glb-create", "inputs": {"character_name": "hero_01", "archetype": "humanoid_hero"}, "safety_level": "reversible"},
            {"skill": "character-rig-validate", "inputs_from_prev": {"path": "glb_path"}, "safety_level": "read_only"},
        ]
    elif any(k in low for k in ("地圖", "map", "mapbible")) and any(k in low for k in ("建立", "生成", "create", "blockout")):
        steps = [
            {"skill": "game-map-create", "inputs": {"map_id": "cyber_blockout_01", "biome": "cyber"}, "safety_level": "reversible"},
            {"skill": "mapbible-level-audit", "inputs_from_prev": {"manifest_path": "manifest_path"}, "safety_level": "read_only"},
        ]
    elif any(k in low for k in ("材質", "texture", "pbr")):
        steps = [{"skill": "local-texture-create", "inputs": {"prompt": q}, "safety_level": "reversible"}]
    elif any(k in low for k in ("生圖", "概念圖", "concept art", "generate image")):
        steps = [{"skill": "local-image-create", "inputs": {"prompt": q, "preset": "concept_art"}, "safety_level": "reversible"}]
    elif any(k in low for k in ("影片", "video", "動畫", "wan")):
        steps = [{"skill": "local-video-create", "inputs": {"prompt": q, "preset": "480p_fast"}, "safety_level": "reversible"}]
    elif "gpu" in low or "vram" in low:
        steps = [{"skill": "local-gpu-status", "inputs": {}, "safety_level": "read_only"}]
    elif any(k in low for k in ("系統規格", "硬件", "system constraints")):
        steps = [{"skill": "local-system-inspect", "inputs": {"mode": "summary"}, "safety_level": "read_only"}]
    elif "git" in low:
        steps = [{"skill": "local-git-summary", "inputs": {}, "safety_level": "read_only"}]
    elif any(k in low for k in ("benchmark", "基準")):
        steps = [{"skill": "local-benchmark-summary", "inputs": {}, "safety_level": "read_only"}]
    elif any(k in low for k in ("本機文件", "local docs", "搜尋文件")):
        steps = [{"skill": "local-doc-search", "inputs": {"query": q, "top_k": 5}, "safety_level": "read_only"}]
    elif any(k in low for k in ("記憶", "memory")):
        steps = [{"skill": "local-memory-search", "inputs": {"query": q}, "safety_level": "read_only"}]
    else:
        steps = [{"skill": "local-text-analyze", "inputs": {"text": q}, "safety_level": "read_only"}]

    steps = steps[: b.max_steps]
    requires_approval = any(s["safety_level"] == "approval_gated" for s in steps)
    return {
        "ok": True,
        "plan_id": uuid.uuid4().hex[:10],
        "goal": q,
        "budget": asdict(b),
        "requires_approval": requires_approval,
        "steps": steps,
    }


def execute_offline_workflow(
    plan: dict[str, Any],
    runtime: Any,
    *,
    approved: bool = False,
    cancel_event: threading.Event | None = None,
    audit_path: Path | None = None,
) -> dict[str, Any]:
    """Execute a planned offline workflow within step, duration, and safety budgets."""
    if not plan.get("ok"):
        return plan

    plan_id = str(plan.get("plan_id") or uuid.uuid4().hex[:10])
    budget = plan.get("budget") or {}
    max_steps = int(budget.get("max_steps", 6))
    max_dur = float(budget.get("max_duration_seconds", 180.0))
    steps = list(plan.get("steps") or [])[:max_steps]
    t0 = time.monotonic()

    results: list[dict[str, Any]] = []
    prev_structured: dict[str, Any] = {}

    for idx, step in enumerate(steps):
        if cancel_event is not None and cancel_event.is_set():
            _append_audit({"plan_id": plan_id, "goal": plan.get("goal", ""), "status": "cancelled", "step": idx}, audit_path)
            return {"ok": False, "plan_id": plan_id, "status": "cancelled", "error_code": "cancelled", "steps": results}

        if (time.monotonic() - t0) > max_dur:
            _append_audit({"plan_id": plan_id, "goal": plan.get("goal", ""), "status": "timeout", "step": idx}, audit_path)
            return {"ok": False, "plan_id": plan_id, "status": "timeout", "error_code": "timeout", "steps": results}

        sname = str(step["skill"])
        safety = str(step.get("safety_level", "read_only"))
        if safety == "approval_gated" and not approved:
            _append_audit({"plan_id": plan_id, "goal": plan.get("goal", ""), "status": "confirm_required", "step": sname}, audit_path)
            return {
                "ok": False,
                "plan_id": plan_id,
                "status": "confirm_required",
                "error_code": "approval_required",
                "pending_skill": sname,
                "steps": results,
            }

        inputs = dict(step.get("inputs") or {})
        for target_key, src_key in dict(step.get("inputs_from_prev") or {}).items():
            if src_key in prev_structured:
                inputs[target_key] = prev_structured[src_key]

        res = runtime.run_skill(sname, inputs, local_only=True, approved=approved)
        results.append({"skill": sname, "ok": bool(res.get("ok")), "content": res.get("content", ""), "error": res.get("error", "")})
        if not res.get("ok"):
            _append_audit({"plan_id": plan_id, "goal": plan.get("goal", ""), "status": "failed", "step": sname, "error": res.get("error", "")}, audit_path)
            return {"ok": False, "plan_id": plan_id, "status": "failed", "error_code": res.get("error_code", "step_failed"), "error": res.get("error", ""), "steps": results}

        if isinstance(res.get("structured"), dict):
            prev_structured = res["structured"]

    _append_audit({"plan_id": plan_id, "goal": plan.get("goal", ""), "status": "done", "step_count": len(results)}, audit_path)
    return {
        "ok": True,
        "plan_id": plan_id,
        "status": "done",
        "steps": results,
        "final_content": results[-1]["content"] if results else "",
        "elapsed_ms": round((time.monotonic() - t0) * 1000),
    }


def _register_autonomy_tools() -> None:
    if not ToolRegistry.contains("offline_workflow_plan"):

        @ToolRegistry.register("offline_workflow_plan")
        class OfflineWorkflowPlanTool(BaseTool):
            tool_id = "offline_workflow_plan"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="offline_workflow_plan",
                    description="Plan a bounded offline multi-step skill workflow from a goal (read-only).",
                    parameters={
                        "type": "object",
                        "properties": {"goal": {"type": "string", "minLength": 1}},
                        "required": ["goal"],
                    },
                    category="autonomy",
                    safety_level="read_only",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                res = plan_offline_workflow(params["goal"])
                return ToolResult(
                    tool_name="offline_workflow_plan",
                    content=f"已規劃 {len(res.get('steps', []))} 步離線工作流" if res.get("ok") else str(res.get("error")),
                    success=bool(res.get("ok")),
                    metadata={"structured": res},
                )

    if not ToolRegistry.contains("offline_audit_history"):

        @ToolRegistry.register("offline_audit_history")
        class OfflineAuditHistoryTool(BaseTool):
            tool_id = "offline_audit_history"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="offline_audit_history",
                    description="Inspect recent offline autonomy workflow audit records (read-only).",
                    parameters={
                        "type": "object",
                        "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 100}},
                    },
                    category="autonomy",
                    safety_level="read_only",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                items = read_autonomy_audit(limit=int(params.get("limit") or 20))
                return ToolResult(
                    tool_name="offline_audit_history",
                    content=f"共有 {len(items)} 條離線自主審計紀錄。",
                    success=True,
                    metadata={"structured": {"items": items}},
                )


_register_autonomy_tools()

__all__ = [
    "DEFAULT_AUTONOMY_AUDIT_PATH",
    "OfflineTaskBudget",
    "execute_offline_workflow",
    "plan_offline_workflow",
    "read_autonomy_audit",
]
