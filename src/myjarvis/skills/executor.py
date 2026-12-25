"""SkillExecutor — runs skill steps sequentially through ToolExecutor."""

from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set

from myjarvis.core.events import EventBus, EventType
from myjarvis.core.types import ToolCall, ToolResult
from myjarvis.skills.security import validate_capabilities
from myjarvis.skills.types import SkillManifest
from myjarvis.tools._stubs import ToolExecutor, validate_json_schema

_REMOTE_CAPABILITY_PREFIXES = ("network:", "cloud:")


@dataclass(slots=True)
class SkillResult:
    skill_name: str = ""
    success: bool = True
    step_results: List[ToolResult] = field(default_factory=list)
    context: Dict[str, Any] = field(default_factory=dict)
    error_code: str = ""
    error_message: str = ""
    structured_output: Dict[str, Any] = field(default_factory=dict)
    elapsed_ms: int = 0
    safety_level: str = "read_only"


# Resolver callback: given a skill name and the current context, returns a SkillResult.
SkillResolver = Callable[[str, Dict[str, Any]], SkillResult]


class SkillExecutor:
    """Execute a skill manifest step-by-step.

    Each step's arguments_template supports ``{key}`` placeholders
    that are resolved from the context dict (populated by prior step outputs).
    """

    def __init__(
        self,
        tool_executor: ToolExecutor,
        *,
        bus: Optional[EventBus] = None,
        allowed_capabilities: Optional[Set[str]] = None,
        local_only: bool = False,
    ) -> None:
        self._tool_executor = tool_executor
        self._bus = bus
        self._skill_resolver: Optional[SkillResolver] = None
        # None means "no capability policy" — every skill runs, matching the
        # behavior before capability enforcement existed. Pass a set (even an
        # empty one) to enforce: skills whose required_capabilities are not a
        # subset of it are blocked before any step runs.
        self._allowed_capabilities: Optional[Set[str]] = allowed_capabilities
        self._local_only = bool(local_only)

    def set_skill_resolver(self, resolver: SkillResolver) -> None:
        """Register a callback used to delegate ``skill_name`` steps."""
        self._skill_resolver = resolver

    def run(
        self,
        manifest: SkillManifest,
        *,
        initial_context: Optional[Dict[str, Any]] = None,
        timeout_seconds: Optional[float] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> SkillResult:
        """Execute all steps in a skill manifest."""
        t0 = time.perf_counter()

        if self._local_only:
            has_remote_cap = any(
                str(c).startswith(_REMOTE_CAPABILITY_PREFIXES)
                for c in manifest.required_capabilities
            )
            if not manifest.offline_ready or has_remote_cap:
                msg = (
                    f"Blocked in local-only mode: skill '{manifest.name}' "
                    "requires network or cloud access."
                )
                if self._bus:
                    self._bus.publish(
                        EventType.SKILL_EXECUTE_START,
                        {"skill": manifest.name, "steps": len(manifest.steps)},
                    )
                    self._bus.publish(
                        EventType.SKILL_EXECUTE_END,
                        {"skill": manifest.name, "success": False},
                    )
                return SkillResult(
                    skill_name=manifest.name,
                    success=False,
                    error_code="local_only_blocked",
                    error_message=msg,
                    elapsed_ms=round((time.perf_counter() - t0) * 1000),
                    safety_level=manifest.safety_level,
                    step_results=[
                        ToolResult(
                            tool_name=manifest.name,
                            content=msg,
                            success=False,
                            metadata={"error_code": "local_only_blocked"},
                        )
                    ],
                    context=dict(initial_context or {}),
                )

        ctx: Dict[str, Any] = dict(initial_context or {})
        if manifest.input_schema:
            props = manifest.input_schema.get("properties") or {}
            if isinstance(props, dict):
                for key, prop_spec in props.items():
                    if isinstance(prop_spec, dict) and "default" in prop_spec:
                        if key not in ctx or ctx[key] is None:
                            ctx[key] = prop_spec["default"]
            schema_errors = validate_json_schema(
                ctx, manifest.input_schema
            )
            if schema_errors:
                msg = "Invalid skill input: " + "; ".join(schema_errors)
                return SkillResult(
                    skill_name=manifest.name,
                    success=False,
                    error_code="invalid_input",
                    error_message=msg,
                    elapsed_ms=round((time.perf_counter() - t0) * 1000),
                    safety_level=manifest.safety_level,
                    step_results=[
                        ToolResult(
                            tool_name=manifest.name,
                            content=msg,
                            success=False,
                            metadata={
                                "error_code": "invalid_input",
                                "validation_errors": schema_errors,
                            },
                        )
                    ],
                    context=dict(initial_context or {}),
                )
        missing = (
            validate_capabilities(manifest, self._allowed_capabilities)
            if self._allowed_capabilities is not None
            else []
        )
        if missing:
            if self._bus:
                self._bus.publish(
                    EventType.SKILL_EXECUTE_START,
                    {"skill": manifest.name, "steps": len(manifest.steps)},
                )
                self._bus.publish(
                    EventType.SKILL_EXECUTE_END,
                    {"skill": manifest.name, "success": False},
                )
            return SkillResult(
                skill_name=manifest.name,
                success=False,
                step_results=[
                    ToolResult(
                        tool_name=manifest.name,
                        content=(
                            f"Blocked: skill '{manifest.name}' requires "
                            f"capabilities {missing} that were not granted "
                            "for this session."
                        ),
                        success=False,
                    )
                ],
                context=dict(initial_context or {}),
            )

        all_results: List[ToolResult] = []
        budget = (
            timeout_seconds
            if timeout_seconds is not None
            else manifest.timeout_seconds
        )
        deadline = time.monotonic() + float(budget) if budget and budget > 0 else None
        error_code = ""
        error_message = ""

        if self._bus:
            self._bus.publish(
                EventType.SKILL_EXECUTE_START,
                {"skill": manifest.name, "steps": len(manifest.steps)},
            )

        for i, step in enumerate(manifest.steps):
            step_id = step.tool_name or step.skill_name

            if cancel_event is not None and cancel_event.is_set():
                error_code = "cancelled"
                error_message = f"Skill '{manifest.name}' was cancelled."
                all_results.append(
                    ToolResult(
                        tool_name=step_id,
                        content=error_message,
                        success=False,
                        metadata={"error_code": "cancelled"},
                    )
                )
                break

            remaining_timeout: Optional[float] = None
            if deadline is not None:
                remaining_timeout = deadline - time.monotonic()
                if remaining_timeout <= 0:
                    error_code = "timeout"
                    error_message = (
                        f"Skill '{manifest.name}' timed out after {budget:.1f}s."
                    )
                    all_results.append(
                        ToolResult(
                            tool_name=step_id,
                            content=error_message,
                            success=False,
                            metadata={"error_code": "timeout"},
                        )
                    )
                    break

            # Render template
            try:
                rendered = self._render_template(step.arguments_template, ctx)
            except Exception as exc:
                error_code = "template_error"
                error_message = f"Template rendering error: {exc}"
                result = ToolResult(
                    tool_name=step_id,
                    content=error_message,
                    success=False,
                    metadata={"error_code": "template_error"},
                )
                all_results.append(result)
                break

            if step.skill_name:
                # Delegate to sub-skill resolver
                result = self._run_sub_skill(
                    step.skill_name, rendered, ctx, manifest.name, i
                )
            else:
                # Execute via tool executor
                tool_call = ToolCall(
                    id=f"skill_{manifest.name}_{i}",
                    name=step.tool_name,
                    arguments=rendered,
                )
                result = self._tool_executor.execute(
                    tool_call,
                    cancel_event=cancel_event,
                    timeout_override=remaining_timeout,
                )

            all_results.append(result)

            if not result.success:
                error_code = str(
                    (result.metadata or {}).get("error_code") or "step_failed"
                )
                error_message = str(result.content or "Skill step failed.")
                break

            # Store output in context
            if step.output_key:
                ctx[step.output_key] = result.content

        success = all(r.success for r in all_results)
        structured_output: Dict[str, Any] = {}
        if success and all_results:
            last_res = all_results[-1]
            if isinstance((last_res.metadata or {}).get("structured"), dict):
                structured_output = dict(last_res.metadata["structured"])
            elif manifest.steps and manifest.steps[-1].output_key:
                key = manifest.steps[-1].output_key
                structured_output = {"output": ctx.get(key, last_res.content)}
            else:
                structured_output = {"output": last_res.content}

        if self._bus:
            self._bus.publish(
                EventType.SKILL_EXECUTE_END,
                {"skill": manifest.name, "success": success},
            )

        return SkillResult(
            skill_name=manifest.name,
            success=success,
            step_results=all_results,
            context=ctx,
            error_code="" if success else (error_code or "step_failed"),
            error_message="" if success else error_message,
            structured_output=structured_output,
            elapsed_ms=round((time.perf_counter() - t0) * 1000),
            safety_level=manifest.safety_level,
        )

    def _run_sub_skill(
        self,
        skill_name: str,
        rendered_args: str,
        parent_ctx: Dict[str, Any],
        parent_skill: str,
        step_index: int,
    ) -> ToolResult:
        """Invoke the skill resolver and convert its result to a ToolResult."""
        if self._skill_resolver is None:
            return ToolResult(
                tool_name=skill_name,
                content=f"No skill resolver registered for sub-skill '{skill_name}'",
                success=False,
            )

        # Parse rendered args and merge into a copy of the parent context
        try:
            args: Dict[str, Any] = json.loads(rendered_args)
        except json.JSONDecodeError:
            args = {}

        child_ctx = {**parent_ctx, **args}

        sub_result: SkillResult = self._skill_resolver(skill_name, child_ctx)

        # Expose the final context value under the first output_key, or the
        # last step's content, as the synthetic "content" of this ToolResult.
        content: Any = ""
        if sub_result.context:
            # Return the last stored value from the child's context that is
            # not already in the parent context (i.e. the output of the sub-skill).
            new_keys = [k for k in sub_result.context if k not in parent_ctx]
            if new_keys:
                content = sub_result.context[new_keys[-1]]
            else:
                content = (
                    list(sub_result.context.values())[-1] if sub_result.context else ""
                )
        elif sub_result.step_results:
            content = sub_result.step_results[-1].content

        return ToolResult(
            tool_name=skill_name,
            content=content,
            success=sub_result.success,
        )

    @staticmethod
    def _render_template(template: str, ctx: Dict[str, Any]) -> str:
        """JSON-safe ``{key}`` placeholder rendering.

        Escapes values substituted inside JSON double-quoted strings so Windows
        paths (``C:\\Users\\...``), quotes, and newlines never break ``json.loads``.
        """
        out: List[str] = []
        in_string = False
        escaped = False
        i = 0
        n = len(template)

        while i < n:
            ch = template[i]
            if in_string:
                if escaped:
                    out.append(ch)
                    escaped = False
                    i += 1
                    continue
                if ch == "\\":
                    out.append(ch)
                    escaped = True
                    i += 1
                    continue
                if ch == '"':
                    in_string = False
                    out.append(ch)
                    i += 1
                    continue
            else:
                if ch == '"':
                    in_string = True
                    out.append(ch)
                    i += 1
                    continue

            if ch == "{":
                m = re.match(r"\{(\w+)\}", template[i:])
                if m:
                    key = m.group(1)
                    if key in ctx:
                        val = ctx[key]
                        if in_string:
                            raw_str = (
                                val
                                if isinstance(val, str)
                                else json.dumps(val, ensure_ascii=False)
                            )
                            out.append(json.dumps(raw_str, ensure_ascii=False)[1:-1])
                        else:
                            out.append(json.dumps(val, ensure_ascii=False))
                    else:
                        out.append(m.group(0))
                    i += len(m.group(0))
                    continue

            out.append(ch)
            i += 1

        return "".join(out)


__all__ = ["SkillExecutor", "SkillResolver", "SkillResult"]
