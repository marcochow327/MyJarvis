"""Unified local skill runtime for MyJarvis built on OpenUltron SkillManager."""

from __future__ import annotations

import json
import re
import threading
import uuid
from pathlib import Path
from typing import Any

from myjarvis.core.events import EventBus
from myjarvis.core.registry import ToolRegistry
from myjarvis.core.types import ToolResult
from myjarvis.jarvis_desktop.config import PROJECT_ROOT, load_config
from myjarvis.jarvis_desktop.constraints import collect_deployment_constraints, detect_blender
from myjarvis.jarvis_desktop.dataset_curator import validate_dataset_jsonl
from myjarvis.jarvis_desktop.dev_workspace import read_git_workspace
from myjarvis.jarvis_desktop.file_access import list_folder_rules
from myjarvis.jarvis_desktop.local_docs import LocalDocumentIndex, register_local_doc_tools
from myjarvis.jarvis_desktop.local_media_skill import register_local_media_tools
from myjarvis.jarvis_desktop.privacy import is_local_only
from myjarvis.jarvis_desktop.skill_selector import audit_installed_skills, compare_group, evaluate_candidate
from myjarvis.skills.loader import get_bundled_skills_dir
from myjarvis.skills.manager import SkillManager
from myjarvis.tools._stubs import BaseTool, ToolExecutor, ToolSpec
from myjarvis.tools.calculator import CalculatorTool
from myjarvis.tools.file_read import FileReadTool
from myjarvis.tools.think import ThinkTool

# Ensure Blender & MapBible tools are registered
import myjarvis.jarvis_desktop.blender_skill  # noqa: F401
import myjarvis.jarvis_desktop.blender_glb_skill  # noqa: F401
import myjarvis.jarvis_desktop.blender_character_skill  # noqa: F401
import myjarvis.jarvis_desktop.brag_skill  # noqa: F401
import myjarvis.jarvis_desktop.local_video_and_lora  # noqa: F401
import myjarvis.jarvis_desktop.mapbible_contract  # noqa: F401
import myjarvis.jarvis_desktop.mapbible_skills  # noqa: F401
import myjarvis.jarvis_desktop.offline_autonomy  # noqa: F401
import myjarvis.jarvis_desktop.screen_inspect_skill  # noqa: F401
import myjarvis.jarvis_desktop.video_cutting_skill  # noqa: F401

_CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")


def _register_desktop_tools(
    *,
    cfg: dict[str, Any],
    telemetry: Any = None,
    models: Any = None,
    outcomes: Any = None,
    memory: Any = None,
    gpu_lease: Any = None,
) -> None:
    if not ToolRegistry.contains("local_system_inspect"):

        @ToolRegistry.register("local_system_inspect")
        class LocalSystemInspectTool(BaseTool):
            tool_id = "local_system_inspect"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="local_system_inspect",
                    description="Inspect local CPU, RAM, GPU/VRAM, storage, models, and Blender availability (read-only).",
                    parameters={
                        "type": "object",
                        "properties": {
                            "mode": {
                                "type": "string",
                                "enum": ["summary", "constraints", "models", "blender"],
                            }
                        },
                    },
                    category="system",
                    safety_level="read_only",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                mode = str(params.get("mode", "summary"))
                if mode == "blender":
                    data = detect_blender(cfg)
                    text = (
                        f"Blender 已安裝：{data['version']}（{data['executable']}）"
                        if data.get("installed")
                        else f"未偵測到 Blender：{data.get('error', '')}"
                    )
                    return ToolResult(
                        tool_name="local_system_inspect",
                        content=text,
                        success=True,
                        metadata={"structured": data},
                    )
                data = collect_deployment_constraints(
                    cfg, telemetry=telemetry, models=models, probe_cli=True
                )
                if mode == "models":
                    sub = {"locmodel": data["locmodel"], "ollama": data["ollama"]}
                    text = f"本機 GGUF 模型：{len(sub['locmodel']['models'])} 個；Ollama 連線：{sub['ollama']['server_reachable']}"
                    return ToolResult(
                        tool_name="local_system_inspect",
                        content=text,
                        success=True,
                        metadata={"structured": sub},
                    )
                gpu = data["gpu"]
                text = (
                    f"OS: {data['os']['system']} {data['os']['release']} | "
                    f"RAM: {data['ram']['available_gb']}/{data['ram']['total_gb']} GB | "
                    f"GPU: {gpu.get('gpu_name', 'N/A')} ({gpu.get('vram_used_mib', 0)}/{gpu.get('vram_total_mib', 0)} MiB) | "
                    f"GGUF: {len(data['locmodel']['models'])} 個 | "
                    f"Blender: {data['blender'].get('version') or '未安裝'}"
                )
                return ToolResult(
                    tool_name="local_system_inspect",
                    content=text,
                    success=True,
                    metadata={"structured": data},
                )

    if not ToolRegistry.contains("local_skill_audit"):

        @ToolRegistry.register("local_skill_audit")
        class LocalSkillAuditTool(BaseTool):
            tool_id = "local_skill_audit"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="local_skill_audit",
                    description="Audit installed skills or evaluate/compare candidate tools against MyJarvis selection rules (read-only).",
                    parameters={
                        "type": "object",
                        "properties": {
                            "mode": {
                                "type": "string",
                                "enum": ["audit_installed", "evaluate", "compare"],
                            },
                            "group_name": {"type": "string"},
                            "candidate": {"type": "object"},
                            "candidates": {"type": "array", "items": {"type": "object"}},
                        },
                    },
                    category="system",
                    safety_level="read_only",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                mode = str(params.get("mode", "audit_installed"))
                if mode == "evaluate":
                    res = evaluate_candidate(dict(params.get("candidate") or {}))
                    return ToolResult(
                        tool_name="local_skill_audit",
                        content=f"{res['name']}: {res['decision']} ({res['score']} 分)",
                        success=True,
                        metadata={"structured": res},
                    )
                if mode == "compare":
                    res = compare_group(
                        str(params.get("group_name", "group")),
                        list(params.get("candidates") or []),
                    )
                    return ToolResult(
                        tool_name="local_skill_audit",
                        content=f"建議保留：{res['recommended'] or '無'}",
                        success=True,
                        metadata={"structured": res},
                    )
                res = audit_installed_skills()
                return ToolResult(
                    tool_name="local_skill_audit",
                    content=f"已審計 {res['total']} 個本機 Skill（通過 {res['valid']}，警告 {res['warnings']}）",
                    success=True,
                    metadata={"structured": res},
                )

    if not ToolRegistry.contains("local_text_analyze"):

        @ToolRegistry.register("local_text_analyze")
        class LocalTextAnalyzeTool(BaseTool):
            tool_id = "local_text_analyze"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="local_text_analyze",
                    description="Analyze local text offline (line/word/CJK counts, headings, TODOs).",
                    parameters={
                        "type": "object",
                        "properties": {"text": {"type": "string", "minLength": 1}},
                        "required": ["text"],
                    },
                    category="text",
                    safety_level="read_only",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                text = str(params.get("text", ""))
                lines = text.splitlines()
                words = re.findall(r"[A-Za-z0-9_]+", text)
                cjk_chars = _CJK_CHAR_RE.findall(text)
                headings = [ln.strip() for ln in lines if ln.lstrip().startswith("#")]
                todos = [
                    ln.strip()
                    for ln in lines
                    if re.search(r"\b(TODO|FIXME)\b|待辦", ln, re.I)
                ]
                lang = "zh-HK/CJK" if len(cjk_chars) >= len(words) else "en"
                structured = {
                    "language_hint": lang,
                    "char_count": len(text),
                    "line_count": len(lines),
                    "word_count": len(words),
                    "cjk_char_count": len(cjk_chars),
                    "headings": headings[:20],
                    "todos": todos[:20],
                }
                summary = (
                    f"語言傾向：{lang}｜字數：{len(text)}｜行數：{len(lines)}｜"
                    f"英文詞：{len(words)}｜中文字：{len(cjk_chars)}｜標題：{len(headings)}｜待辦：{len(todos)}"
                )
                return ToolResult(
                    tool_name="local_text_analyze",
                    content=summary,
                    success=True,
                    metadata={"structured": structured},
                )

    if not ToolRegistry.contains("local_workspace_status"):

        @ToolRegistry.register("local_workspace_status")
        class LocalWorkspaceStatusTool(BaseTool):
            tool_id = "local_workspace_status"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="local_workspace_status",
                    description="Read-only inspection of the local Git repository branch, changed files, and recent commits.",
                    parameters={"type": "object", "properties": {}},
                    category="workspace",
                    safety_level="read_only",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                data = read_git_workspace(PROJECT_ROOT)
                summary = (
                    f"分支：{data['branch']}｜變更檔案：{len(data['changed'])} 個｜"
                    f"最近提交：{data['recent_commits'][0] if data['recent_commits'] else '無'}"
                )
                return ToolResult(
                    tool_name="local_workspace_status",
                    content=summary,
                    success=True,
                    metadata={"structured": data},
                )

    if not ToolRegistry.contains("local_folder_organize_plan"):

        @ToolRegistry.register("local_folder_organize_plan")
        class LocalFolderOrganizePlanTool(BaseTool):
            tool_id = "local_folder_organize_plan"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="local_folder_organize_plan",
                    description="Build a reversible folder organization preview plan (requires user approval before execution).",
                    parameters={
                        "type": "object",
                        "properties": {"folder": {"type": "string", "minLength": 1}},
                        "required": ["folder"],
                    },
                    category="filesystem",
                    safety_level="approval_gated",
                    requires_confirmation=True,
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                if outcomes is None:
                    return ToolResult(
                        tool_name="local_folder_organize_plan",
                        content="OutcomeManager 未就緒。",
                        success=False,
                        metadata={"error_code": "unavailable"},
                    )
                plan = outcomes.build_organize_plan(params["folder"])
                return ToolResult(
                    tool_name="local_folder_organize_plan",
                    content=f"已建立整理預覽「{plan['title']}」，共 {len(plan['steps'])} 步。",
                    success=True,
                    metadata={"structured": plan},
                )

    if not ToolRegistry.contains("local_dataset_validate"):

        @ToolRegistry.register("local_dataset_validate")
        class LocalDatasetValidateTool(BaseTool):
            tool_id = "local_dataset_validate"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="local_dataset_validate",
                    description="Validate a local JSONL dataset against OFF-06 schema, leakage, and safety rules (read-only).",
                    parameters={
                        "type": "object",
                        "properties": {"path": {"type": "string", "minLength": 1}},
                        "required": ["path"],
                    },
                    category="dataset",
                    safety_level="read_only",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                report = validate_dataset_jsonl(params["path"])
                summary = (
                    f"資料集驗證{'通過' if report['ok'] else '未通過'}："
                    f"共 {report['total_lines']} 行，有效 {report['valid_count']} 筆，拒絕 {report['rejected_count']} 筆。"
                )
                return ToolResult(
                    tool_name="local_dataset_validate",
                    content=summary,
                    success=bool(report["ok"]),
                    metadata={"structured": report},
                )

    if not ToolRegistry.contains("local_memory_search"):

        @ToolRegistry.register("local_memory_search")
        class LocalMemorySearchTool(BaseTool):
            tool_id = "local_memory_search"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="local_memory_search",
                    description="Search MyJarvis long-term SQLite memory store offline.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "minLength": 1},
                            "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                        },
                        "required": ["query"],
                    },
                    category="memory",
                    safety_level="read_only",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                if memory is None:
                    return ToolResult(
                        tool_name="local_memory_search",
                        content="MemoryStore 未就緒。",
                        success=False,
                        metadata={"error_code": "unavailable"},
                    )
                q = str(params.get("query", "")).strip()
                limit = int(params.get("limit") or 5)
                hits = memory.search(q, limit=limit) if hasattr(memory, "search") else []
                summary = f"找到 {len(hits)} 條相關長期記憶。"
                return ToolResult(
                    tool_name="local_memory_search",
                    content=summary,
                    success=True,
                    metadata={"structured": {"query": q, "hits": hits}},
                )

    if not ToolRegistry.contains("local_agent_manage"):

        @ToolRegistry.register("local_agent_manage")
        class LocalAgentManageTool(BaseTool):
            tool_id = "local_agent_manage"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="local_agent_manage",
                    description="List, update, or reset MyJarvis local Agent task status.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "enum": ["list", "update", "reset"]},
                            "agent_id": {"type": "string"},
                            "status": {"type": "string"},
                            "task": {"type": "string"},
                        },
                    },
                    category="agents",
                    safety_level="reversible",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                if telemetry is None:
                    return ToolResult(
                        tool_name="local_agent_manage",
                        content="TelemetryHub 未就緒。",
                        success=False,
                        metadata={"error_code": "unavailable"},
                    )
                action = str(params.get("action") or "list")
                agent_id = str(params.get("agent_id") or "jarvis").strip() or "jarvis"
                if action == "reset":
                    data = telemetry.reset_agent(agent_id)
                    msg = f"已重置 Agent「{agent_id}」。"
                elif action == "update":
                    st = str(params.get("status") or "").strip() or None
                    tk = str(params.get("task") or "").strip() or None
                    data = telemetry.update_agent(agent_id, status=st, task=tk)
                    msg = f"已更新 Agent「{agent_id}」狀態。"
                else:
                    data = telemetry.read_agents()
                    msg = f"目前共有 {len(data.get('agents', []))} 個 Agent。"
                return ToolResult(
                    tool_name="local_agent_manage",
                    content=msg,
                    success=True,
                    metadata={"structured": data},
                )

    if not ToolRegistry.contains("local_benchmark_summary"):

        @ToolRegistry.register("local_benchmark_summary")
        class LocalBenchmarkSummaryTool(BaseTool):
            tool_id = "local_benchmark_summary"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="local_benchmark_summary",
                    description="Summarize the MyJarvis OFF-01 offline benchmark dataset.",
                    parameters={"type": "object", "properties": {}},
                    category="eval",
                    safety_level="read_only",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                bench_path = PROJECT_ROOT / "configs" / "benchmarks" / "offline_v1.json"
                if not bench_path.exists():
                    return ToolResult(
                        tool_name="local_benchmark_summary",
                        content="找不到 offline_v1.json。",
                        success=False,
                        metadata={"error_code": "not_found"},
                    )
                data = json.loads(bench_path.read_text(encoding="utf-8"))
                cases = data.get("cases", [])
                cats: dict[str, int] = {}
                langs: dict[str, int] = {}
                for c in cases:
                    cat = str(c.get("category", "unknown"))
                    lang = str(c.get("language", "unknown"))
                    cats[cat] = cats.get(cat, 0) + 1
                    langs[lang] = langs.get(lang, 0) + 1
                summary = f"OFF-01 基準測試共 {len(cases)} 題，涵蓋 {len(cats)} 個類別。"
                return ToolResult(
                    tool_name="local_benchmark_summary",
                    content=summary,
                    success=True,
                    metadata={"structured": {"total": len(cases), "categories": cats, "languages": langs}},
                )

    if not ToolRegistry.contains("local_gpu_status"):

        @ToolRegistry.register("local_gpu_status")
        class LocalGpuStatusTool(BaseTool):
            tool_id = "local_gpu_status"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="local_gpu_status",
                    description="Inspect GPU/VRAM telemetry and single-owner GPU lease status.",
                    parameters={"type": "object", "properties": {}},
                    category="system",
                    safety_level="read_only",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                if gpu_lease is not None:
                    st = gpu_lease.status()
                elif telemetry is not None:
                    st = {"busy": False, "active_lease": None, "gpu": telemetry.query_gpu()}
                else:
                    st = {"busy": False, "active_lease": None, "gpu": {}}
                gpu = st.get("gpu", {})
                msg = f"GPU: {gpu.get('gpu_name', '未偵測')} | VRAM: {gpu.get('vram_used_mib', 0)}/{gpu.get('vram_total_mib', 0)} MiB | 佔用中: {st.get('busy', False)}"
                return ToolResult(
                    tool_name="local_gpu_status",
                    content=msg,
                    success=True,
                    metadata={"structured": st},
                )


class MyJarvisSkillRuntime:
    """Connects OpenUltron SkillManager + ToolRegistry to MyJarvis desktop."""

    def __init__(
        self,
        *,
        cfg: dict[str, Any] | None = None,
        telemetry: Any = None,
        models: Any = None,
        outcomes: Any = None,
        local_docs: LocalDocumentIndex | None = None,
        memory: Any = None,
        gpu_lease: Any = None,
    ) -> None:
        self._cfg = cfg or load_config()
        self._bus = EventBus(record_history=False)
        self._local_docs = local_docs or LocalDocumentIndex(cfg=self._cfg)
        self._jobs_lock = threading.Lock()
        self._active_jobs: dict[str, threading.Event] = {}

        register_local_doc_tools(self._local_docs)
        register_local_media_tools(cfg=self._cfg, gpu_lease=gpu_lease)
        _register_desktop_tools(
            cfg=self._cfg,
            telemetry=telemetry,
            models=models,
            outcomes=outcomes,
            memory=memory,
            gpu_lease=gpu_lease,
        )

        allowed_read_dirs = [
            r["path"]
            for r in list_folder_rules(self._cfg)
            if r.get("access") in ("read", "write")
        ]
        tools: list[BaseTool] = [
            CalculatorTool(),
            ThinkTool(),
            FileReadTool(allowed_dirs=allowed_read_dirs or [str(PROJECT_ROOT)]),
        ]
        for key in (
            "local_system_inspect",
            "local_skill_audit",
            "local_text_analyze",
            "local_workspace_status",
            "local_folder_organize_plan",
            "local_doc_index",
            "local_doc_search",
            "local_doc_manage",
            "blender_scene_create",
            "local_dataset_validate",
            "local_memory_search",
            "local_agent_manage",
            "local_benchmark_summary",
            "local_gpu_status",
            "local_screen_inspect",
            "glb_inspect",
            "blender_glb_export",
            "character_glb_create",
            "character_rig_validate",
            "glb_lod_bake",
            "character_sheet_to_blender",
            "mapbible_contract_validate",
            "mapbible_biome_kit",
            "mapbible_scene_assemble",
            "game_map_create",
            "mapbible_level_audit",
            "character_in_map_scale_check",
            "mapbible_staging_export",
            "local_lora_list",
            "local_image_create",
            "local_texture_create",
            "local_video_create",
            "local_storyboard_chain",
            "lora_dataset_prepare",
            "lora_train_plan",
            "lora_train_run",
            "offline_workflow_plan",
            "offline_audit_history",
            "video_probe",
            "video_trim",
            "video_concat",
            "video_extract_frames",
            "brag_env_check",
            "brag_launch_plan",
        ):
            if ToolRegistry.contains(key):
                tools.append(ToolRegistry.create(key))

        self._tool_executor = ToolExecutor(
            tools,
            bus=self._bus,
            local_only=is_local_only(self._cfg),
        )
        self._manager = SkillManager(
            bus=self._bus,
            local_only=is_local_only(self._cfg),
        )
        self._manager.set_tool_executor(self._tool_executor)

        skill_dirs = [
            Path.home() / ".openjarvis" / "skills",
            get_bundled_skills_dir(),
        ]
        self._manager.discover(paths=skill_dirs)

    def list_skills(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in self._manager.list_manifests():
            out.append(
                {
                    "name": m.name,
                    "description": m.description,
                    "version": m.version,
                    "safety_level": m.safety_level,
                    "offline_ready": m.offline_ready,
                    "timeout_seconds": m.timeout_seconds,
                    "input_schema": m.input_schema,
                    "tags": list(m.tags),
                    "required_capabilities": list(m.required_capabilities),
                }
            )
        return out

    def run_skill(
        self,
        name: str,
        inputs: dict[str, Any] | None = None,
        *,
        timeout_seconds: float | None = None,
        local_only: bool | None = None,
        approved: bool = False,
        job_id: str | None = None,
    ) -> dict[str, Any]:
        try:
            manifest = self._manager.resolve(name)
        except KeyError:
            return {
                "ok": False,
                "skill": name,
                "error_code": "skill_not_found",
                "error": f"找不到技能：{name}",
            }

        eff_local_only = is_local_only(self._cfg) if local_only is None else bool(local_only)
        if manifest.safety_level == "approval_gated" and not approved:
            return {
                "ok": False,
                "status": "confirm_required",
                "skill": name,
                "safety_level": manifest.safety_level,
                "inputs": dict(inputs or {}),
                "error_code": "approval_required",
                "error": f"技能「{name}」屬於需要確認的操作，執行前必須由你批核。",
            }

        jid = job_id or uuid.uuid4().hex[:10]
        cancel_ev = threading.Event()
        with self._jobs_lock:
            self._active_jobs[jid] = cancel_ev

        try:
            res = self._manager.execute(
                name,
                context=dict(inputs or {}),
                timeout_seconds=timeout_seconds,
                cancel_event=cancel_ev,
                local_only=eff_local_only,
            )
        finally:
            with self._jobs_lock:
                self._active_jobs.pop(jid, None)

        last_content = (
            res.step_results[-1].content if res.step_results else ""
        )
        return {
            "ok": res.success,
            "job_id": jid,
            "skill": name,
            "safety_level": res.safety_level,
            "local_only": eff_local_only,
            "elapsed_ms": res.elapsed_ms,
            "content": last_content if res.success else "",
            "structured": res.structured_output,
            "error_code": res.error_code,
            "error": res.error_message,
        }

    def cancel_job(self, job_id: str) -> bool:
        with self._jobs_lock:
            ev = self._active_jobs.get(job_id)
            if ev is None:
                return False
            ev.set()
            return True

    def cancel_all(self) -> int:
        with self._jobs_lock:
            for ev in self._active_jobs.values():
                ev.set()
            return len(self._active_jobs)


__all__ = ["MyJarvisSkillRuntime"]
