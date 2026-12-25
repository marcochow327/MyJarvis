"""Offline local tool-calling loop for Qwen3 / Gemma 4 via llama-server (--jinja)."""

from __future__ import annotations

import asyncio
import json
import math
import re
from typing import Any, AsyncIterator
from urllib.parse import quote

_THINK_BLOCK_RE = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
_THINK_OPEN_RE = re.compile(r"<think>[\s\S]*$", re.IGNORECASE)
_EN_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_-]{1,}", re.IGNORECASE)

_DOMAIN_KEYWORD_TAGS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("3d", "blender", "glb", "lod", "mesh", "rig", "mapbible", "biome", "地圖", "角色", "模型", "場景", "碰撞", "匯出", "立體", "拼裝", "組裝", "擺放", "assemble"), ("3d", "blender", "glb", "lod", "map", "mapbible", "biome", "character", "rig", "assemble")),
    (("gpu", "vram", "顯存", "顯示卡", "cpu", "ram", "記憶體", "硬體", "系統", "狀態", "檢查", "電腦", "顯卡溫度", "熱唔熱", "慢唔慢"), ("system", "gpu", "inspect")),
    (("video", "ffmpeg", "剪片", "影片", "視頻", "片段", "幀", "合併", "短片", "動畫", "電影", "clip"), ("video", "ffmpeg")),
    (("doc", "docs", "pdf", "文件", "檔案", "搜尋", "搵", "閱讀", "總結", "摘要"), ("docs", "search", "pdf", "summarize")),
    (("memory", "記憶", "記住", "記得"), ("memory",)),
    (("git", "repo", "branch", "commit", "分支", "提交"), ("git", "workspace")),
    (("image", "texture", "lora", "圖片", "生圖", "材質", "貼圖", "訓練", "照片", "相片", "相", "圖像", "畫", "繪圖", "插畫", "海報", "壁紙", "桌布", "生成一張", "畫張圖", "photo", "picture", "draw", "render", "wallpaper"), ("media", "image", "texture", "lora")),
    (("storyboard", "分鏡", "故事板", "連環圖"), ("storyboard", "media", "image")),
    (("screen", "螢幕", "畫面", "截圖", "睇我個芒", "睇下我個芒", "睇我個螢幕"), ("screen", "vision")),
    (("benchmark", "基準", "測試", "評測"), ("benchmark", "eval")),
    (("skill", "audit", "技能", "審計"), ("audit", "skill")),
    (("brag", "launch", "宣傳片"), ("brag", "launch")),
)

_DIRECT_REPLY_SKILLS = frozenset(
    {
        "local-gpu-status",
        "local-git-summary",
        "local-system-inspect",
        "local-benchmark-summary",
        "blender-glb-export",
        "mapbible-biome-kit",
        "mapbible-scene-assemble",
        "local-screen-inspect",
        "local-storyboard-chain",
    }
)

_REFUSAL_RE = re.compile(
    r"(生成唔到|無法生成|不能生成|無法直接生成|沒辦法生成|文字同數據助理|文字助理|純文字助理|cannot generate|unable to generate|can't generate|can't create images|as a text)",
    re.IGNORECASE,
)


def looks_like_capability_refusal(reply: str) -> bool:
    """Return True if the LLM refused a request claiming it lacks local media/tool capabilities."""
    return bool(_REFUSAL_RE.search(reply or ""))


def build_fallback_skill_inputs(query: str, skill: dict[str, Any]) -> dict[str, Any]:
    """Build sensible default inputs for a skill when rescuing from a capability refusal."""
    props = (skill.get("input_schema") or {}).get("properties") or {}
    inputs: dict[str, Any] = {}
    if "prompt" in props:
        inputs["prompt"] = query
    if "preset" in props:
        q_low = query.lower()
        if any(k in q_low for k in ("照片", "相片", "photo", "寫實", "realistic")):
            inputs["preset"] = "photo_realistic"
        elif "default" in (props["preset"] or {}):
            inputs["preset"] = props["preset"]["default"]
    if "query" in props:
        inputs["query"] = query
    if "text" in props:
        inputs["text"] = query
    return inputs


async def rescue_with_local_skill(
    query: str,
    skills_runtime: Any,
    *,
    local_only: bool = True,
) -> dict[str, Any] | None:
    """Try to fulfill a refused request using the best matching local offline skill."""
    if skills_runtime is None:
        return None
    hits = select_top_k_skills(query, skills_runtime.list_skills(), k=3, local_only=True)
    if not hits:
        return None
    top = hits[0]
    skill_name = str(top.get("name") or "")
    if not skill_name:
        return None
    inputs = build_fallback_skill_inputs(query, top)
    if top.get("safety_level") == "approval_gated":
        return {
            "kind": "confirm_required",
            "pending_skill": {
                "skill": skill_name,
                "inputs": inputs,
                "safety_level": "approval_gated",
            },
            "tool_trace": [],
        }
    res = await asyncio.to_thread(
        skills_runtime.run_skill,
        skill_name,
        inputs,
        local_only=local_only,
    )
    trace = [
        {
            "skill": skill_name,
            "inputs": inputs,
            "ok": bool(res.get("ok")),
            "elapsed_ms": res.get("elapsed_ms", 0),
            "structured": res.get("structured") or {},
        }
    ]
    if res.get("ok"):
        detail = str(res.get("content") or "").strip()
        reply = f"已自動改用本機技能「{skill_name}」為你執行：{detail}" if detail else f"已自動改用本機技能「{skill_name}」完成。"
    else:
        err = str(res.get("error") or res.get("content") or "執行失敗").strip()
        reply = f"已嘗試改用本機技能「{skill_name}」，但執行未成功：{err}"
    return {
        "kind": "rescued",
        "skill": skill_name,
        "result": res,
        "reply": reply,
        "tool_trace": trace,
        "visual": extract_tool_visual(trace),
    }


def strip_thinking_blocks(text: str) -> str:
    """Remove Qwen3 <think>...</think> blocks from visible assistant replies."""
    if not text:
        return ""
    cleaned = _THINK_BLOCK_RE.sub("", text)
    cleaned = _THINK_OPEN_RE.sub("", cleaned)
    return cleaned.strip()


def is_qwen3_model(model: dict[str, Any] | None) -> bool:
    """Return True if the active model is a Qwen3 variant supporting /no_think."""
    if not model:
        return False
    ident = f"{model.get('name', '')} {model.get('id', '')}".lower()
    return any(tok in ident for tok in ("qwen3", "qwen-3", "qwen_3"))


def select_top_k_skills(
    query: str,
    skills: list[dict[str, Any]],
    *,
    k: int = 6,
    local_only: bool = True,
) -> list[dict[str, Any]]:
    """Shortlist top-K relevant offline skills for a user query, or [] for casual chat."""
    q = (query or "").strip()
    if not q or not skills:
        return []
    q_low = q.lower()
    en_tokens = set(_EN_TOKEN_RE.findall(q_low))

    matched_domain_tags: set[str] = set()
    for triggers, tags in _DOMAIN_KEYWORD_TAGS:
        if any(t in q_low for t in triggers):
            matched_domain_tags.update(tags)

    candidates = [sk for sk in skills if not (local_only and not sk.get("offline_ready", True))]
    if not candidates:
        return []

    n_docs = len(candidates)
    df: dict[str, int] = {}
    doc_tokens: list[set[str]] = []
    for sk in candidates:
        toks = set(_EN_TOKEN_RE.findall(f"{sk.get('name', '')} {sk.get('description', '')} {' '.join(sk.get('tags') or [])}".lower()))
        doc_tokens.append(toks)
        for t in toks:
            df[t] = df.get(t, 0) + 1

    scored: list[tuple[float, dict[str, Any]]] = []
    for sk, toks in zip(candidates, doc_tokens):
        name = str(sk.get("name", "")).lower()
        desc = str(sk.get("description", "")).lower()
        tags = {str(t).lower() for t in (sk.get("tags") or [])}

        score = 0.0
        if name and name in q_low:
            score += 12.0
        for tok in en_tokens:
            idf = math.log(1.0 + (n_docs - df.get(tok, 0) + 0.5) / (df.get(tok, 0) + 0.5))
            if tok in name:
                score += 4.0 * max(1.0, idf)
            if tok in tags:
                score += 3.0 * max(1.0, idf)
            elif tok in desc:
                score += 1.0 * max(0.8, idf)
        for dtag in matched_domain_tags:
            if dtag in tags or dtag in name:
                score += 3.5

        if score >= 3.0:
            scored.append((score, sk))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [sk for _, sk in scored[: max(1, int(k))]]


def skills_to_openai_tools(
    skills: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Convert shortlisted skill manifests into OpenAI function-calling tool specs."""
    tools: list[dict[str, Any]] = []
    fn_to_skill: dict[str, str] = {}
    for sk in skills:
        skill_name = str(sk.get("name", "")).strip()
        if not skill_name:
            continue
        fn_name = re.sub(r"[^a-zA-Z0-9_]", "_", skill_name)
        schema = sk.get("input_schema") or {"type": "object", "properties": {}}
        if not isinstance(schema, dict):
            schema = {"type": "object", "properties": {}}
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": fn_name,
                    "description": str(sk.get("description", ""))[:512],
                    "parameters": schema,
                },
            }
        )
        fn_to_skill[fn_name] = skill_name
    return tools, fn_to_skill


_COMPACT_STRUCTURED_KEYS = (
    "engine",
    "glb_path",
    "manifest_path",
    "branch",
    "changed_count",
    "gpu_name",
    "vram_used_mib",
    "vram_total_mib",
    "elapsed_ms",
    "passed",
    "ok",
)


def _compact_tool_payload(skill_name: str, res: dict[str, Any], *, max_chars: int = 650) -> str:
    """Build a compact JSON tool result for LLM context while keeping key summary fields."""
    payload: dict[str, Any] = {
        "ok": bool(res.get("ok")),
        "skill": skill_name,
        "content": str(res.get("content") or "")[:300],
    }
    err = str(res.get("error") or "").strip()
    if err:
        payload["error"] = err[:200]
    structured = res.get("structured")
    if isinstance(structured, dict) and structured:
        summary: dict[str, Any] = {}
        for k in _COMPACT_STRUCTURED_KEYS:
            if k in structured:
                summary[k] = structured[k]
        if summary:
            payload["summary"] = summary
    encoded = json.dumps(payload, ensure_ascii=False)
    if len(encoded) <= max_chars:
        return encoded
    payload.pop("summary", None)
    encoded = json.dumps(payload, ensure_ascii=False)
    if len(encoded) <= max_chars:
        return encoded
    payload["content"] = payload["content"][: max(60, max_chars - 120)]
    return json.dumps(payload, ensure_ascii=False)[:max_chars]


def extract_tool_visual(tool_trace: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Build a HoloVisual payload (model3d or image) from the latest successful tool output."""
    for entry in reversed(tool_trace or []):
        if not entry.get("ok"):
            continue
        skill = str(entry.get("skill") or "skill")
        structured = entry.get("structured")
        if not isinstance(structured, dict):
            continue
        glb_path = str(structured.get("glb_path") or "").strip()
        if glb_path and glb_path.lower().endswith((".glb", ".gltf")):
            preview_path = str(
                structured.get("eyelevel_path")
                or structured.get("minimap_path")
                or structured.get("preview_path")
                or structured.get("render_path")
                or ""
            ).strip()
            return {
                "kind": "model3d",
                "title": f"3D 模型預覽 · {skill}",
                "glb_url": f"/api/jarvis/media/file?path={quote(glb_path)}",
                "preview_src": f"/api/jarvis/media/file?path={quote(preview_path)}" if preview_path else "",
                "file_path": glb_path,
                "skill": skill,
                "engine": str(structured.get("engine") or ""),
            }
        for key in ("image_path", "output_path", "render_path", "minimap_path", "preview_path"):
            img_path = str(structured.get(key) or "").strip()
            if img_path and img_path.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                return {
                    "kind": "image",
                    "title": f"本機生成圖像 · {skill}",
                    "src": f"/api/jarvis/media/file?path={quote(img_path)}",
                    "file_path": img_path,
                    "skill": skill,
                }
    return None


def _parse_tool_args(raw_args: Any) -> dict[str, Any]:
    if isinstance(raw_args, dict):
        return dict(raw_args)
    if isinstance(raw_args, str) and raw_args.strip():
        try:
            parsed = json.loads(raw_args)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return {}


async def run_local_tool_loop(
    query: str,
    history: list[dict[str, Any]],
    *,
    models: Any,
    skills_runtime: Any,
    cfg: dict[str, Any],
    memory_block: str = "",
    max_steps: int = 3,
    local_only: bool = True,
    fast_mode: bool | None = None,
    override_model_id: str | None = None,
) -> dict[str, Any]:
    """Run a bounded offline tool-calling ReAct loop against the active local model."""
    loc = cfg.get("locmodel", {}) if isinstance(cfg, dict) else {}
    top_k = int(loc.get("tool_top_k", 6))
    all_skills = skills_runtime.list_skills() if skills_runtime is not None else []
    shortlisted = select_top_k_skills(query, all_skills, k=top_k, local_only=local_only)
    if not shortlisted:
        return {"kind": "skip", "used_tools": False}

    tools, fn_to_skill = skills_to_openai_tools(shortlisted)
    if not tools:
        return {"kind": "skip", "used_tools": False}

    skill_by_name = {str(s.get("name", "")): s for s in shortlisted}
    active_model = getattr(models, "_active_model", None)
    use_fast = bool(loc.get("qwen_fast_no_think", True)) if fast_mode is None else bool(fast_mode)

    user_text = query.strip()
    if (
        override_model_id is None
        and use_fast
        and is_qwen3_model(active_model)
        and "/no_think" not in user_text
        and "/think" not in user_text
    ):
        user_text = f"{user_text} /no_think"

    tool_sys = (
        "你擁有本機工具（tools）可以直接生圖（local_image_create）、剪片、生成 3D 模型、查系統狀態同搜尋本機文件。"
        "千萬唔好話自己係純文字助理或者話生成唔到圖片；只要有合適工具，請立即直接呼叫！"
        "取得工具結果後，用自然簡潔的繁體中文（香港廣東話）總結回覆。"
    )
    loop_msgs: list[dict[str, Any]] = [
        {"role": "system", "content": tool_sys},
        *history[-6:],
        {"role": "user", "content": user_text},
    ]

    tool_trace: list[dict[str, Any]] = []
    model_name = (active_model or {}).get("name", "local")

    for _ in range(max(1, int(max_steps))):
        try:
            resp = await models.chat_completion(
                loop_msgs,
                max_tokens=256,
                tools=tools,
                tool_choice="auto",
                override_model_id=override_model_id,
                memory_block=memory_block,
                local_only=local_only,
            )
        except Exception as exc:
            return {"kind": "fallback", "used_tools": False, "error": str(exc)}

        model_name = resp.get("model_name") or model_name
        choices = resp.get("choices") or []
        msg = choices[0].get("message", {}) if choices else {}
        if msg.get("reasoning_content"):
            yield {"type": "thought", "text": str(msg["reasoning_content"])}
        tool_calls = msg.get("tool_calls") or []

        if not tool_calls:
            reply = strip_thinking_blocks(str(msg.get("content") or ""))
            if not reply and not tool_trace:
                return {"kind": "fallback", "used_tools": False, "error": "empty_reply"}
            if not tool_trace and looks_like_capability_refusal(reply):
                rescued = await rescue_with_local_skill(query, skills_runtime, local_only=local_only)
                if rescued is not None:
                    if rescued["kind"] == "confirm_required":
                        return {
                            "kind": "confirm_required",
                            "used_tools": True,
                            "pending_skill": rescued["pending_skill"],
                            "tool_trace": [],
                            "model_name": model_name,
                        }
                    return {
                        "kind": "chat",
                        "used_tools": True,
                        "reply": rescued["reply"],
                        "tool_trace": rescued["tool_trace"],
                        "visual": rescued.get("visual"),
                        "model_name": model_name,
                    }
            return {
                "kind": "chat",
                "used_tools": bool(tool_trace),
                "reply": reply,
                "tool_trace": tool_trace,
                "visual": extract_tool_visual(tool_trace),
                "model_name": model_name,
            }

        loop_msgs.append(
            {
                "role": "assistant",
                "content": msg.get("content") or "",
                "tool_calls": tool_calls,
            }
        )

        parsed_calls: list[tuple[str, str, str, dict[str, Any]]] = []
        for tc in tool_calls:
            call_id = str(tc.get("id") or f"call_{len(tool_trace) + len(parsed_calls)}")
            fn_obj = tc.get("function") or {}
            fn_name = str(fn_obj.get("name") or "")
            skill_name = fn_to_skill.get(fn_name, fn_name)
            args = _parse_tool_args(fn_obj.get("arguments"))
            manifest = skill_by_name.get(skill_name) or {}
            if manifest.get("safety_level") == "approval_gated":
                return {
                    "kind": "confirm_required",
                    "used_tools": True,
                    "pending_skill": {
                        "skill": skill_name,
                        "inputs": args,
                        "safety_level": "approval_gated",
                    },
                    "tool_trace": tool_trace,
                    "model_name": model_name,
                }
            parsed_calls.append((call_id, fn_name, skill_name, args))

        results = await asyncio.gather(
            *[
                asyncio.to_thread(skills_runtime.run_skill, skill_name, args, local_only=local_only)
                for _, _, skill_name, args in parsed_calls
            ]
        )
        turn_summaries: list[str] = []
        turn_ok = True
        for (call_id, fn_name, skill_name, args), res in zip(parsed_calls, results):
            ok_flag = bool(res.get("ok"))
            turn_ok = turn_ok and ok_flag
            content_str = str(res.get("content") or "").strip()
            if content_str:
                turn_summaries.append(content_str)
            tool_trace.append(
                {
                    "skill": skill_name,
                    "inputs": args,
                    "ok": ok_flag,
                    "elapsed_ms": res.get("elapsed_ms", 0),
                    "structured": res.get("structured") or {},
                }
            )
            loop_msgs.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "name": fn_name,
                    "content": _compact_tool_payload(skill_name, res),
                }
            )
        if (
            bool(loc.get("fast_direct_reply", True))
            and turn_ok
            and turn_summaries
            and all(s in _DIRECT_REPLY_SKILLS for _, _, s, _ in parsed_calls)
        ):
            return {
                "kind": "chat",
                "used_tools": True,
                "reply": "\n".join(turn_summaries),
                "tool_trace": tool_trace,
                "visual": extract_tool_visual(tool_trace),
                "model_name": model_name,
            }

    # Final summary turn with tools+tool_choice="none" to preserve KV prefix cache
    try:
        final_resp = await models.chat_completion(
            loop_msgs,
            tools=tools,
            tool_choice="none",
            override_model_id=override_model_id,
            memory_block=memory_block,
            local_only=local_only,
        )
        final_msg = ((final_resp.get("choices") or [{}])[0].get("message") or {})
        reply = strip_thinking_blocks(str(final_msg.get("content") or ""))
    except Exception:
        reply = ""

    return {
        "kind": "chat",
        "used_tools": bool(tool_trace),
        "reply": reply or "已完成本機工具執行。",
        "tool_trace": tool_trace,
        "visual": extract_tool_visual(tool_trace),
        "model_name": model_name,
    }


async def stream_local_tool_loop(
    query: str,
    history: list[dict[str, Any]],
    *,
    models: Any,
    skills_runtime: Any,
    cfg: dict[str, Any],
    memory_block: str = "",
    max_steps: int = 3,
    local_only: bool = True,
    fast_mode: bool | None = None,
    override_model_id: str | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Run tool-calling steps then stream the final summary turn token-by-token."""
    loc = cfg.get("locmodel", {}) if isinstance(cfg, dict) else {}
    top_k = int(loc.get("tool_top_k", 6))
    all_skills = skills_runtime.list_skills() if skills_runtime is not None else []
    shortlisted = select_top_k_skills(query, all_skills, k=top_k, local_only=local_only)
    if not shortlisted:
        yield {"type": "skip"}
        return

    tools, fn_to_skill = skills_to_openai_tools(shortlisted)
    if not tools:
        yield {"type": "skip"}
        return

    skill_by_name = {str(s.get("name", "")): s for s in shortlisted}
    active_model = getattr(models, "_active_model", None)
    use_fast = bool(loc.get("qwen_fast_no_think", True)) if fast_mode is None else bool(fast_mode)

    user_text = query.strip()
    if (
        override_model_id is None
        and use_fast
        and is_qwen3_model(active_model)
        and "/no_think" not in user_text
        and "/think" not in user_text
    ):
        user_text = f"{user_text} /no_think"

    tool_sys = (
        "你擁有本機工具（tools）可以直接生圖（local_image_create）、剪片、生成 3D 模型、查系統狀態同搜尋本機文件。"
        "千萬唔好話自己係純文字助理或者話生成唔到圖片；只要有合適工具，請立即直接呼叫！"
        "取得工具結果後，用自然簡潔的繁體中文（香港廣東話）總結回覆。"
    )
    loop_msgs: list[dict[str, Any]] = [
        {"role": "system", "content": tool_sys},
        *history[-6:],
        {"role": "user", "content": user_text},
    ]

    tool_trace: list[dict[str, Any]] = []
    model_name = (active_model or {}).get("name", "local")

    for _ in range(max(1, int(max_steps))):
        try:
            resp = await models.chat_completion(
                loop_msgs,
                max_tokens=256,
                tools=tools,
                tool_choice="auto",
                override_model_id=override_model_id,
                memory_block=memory_block,
                local_only=local_only,
            )
        except Exception as exc:
            yield {"type": "fallback", "error": str(exc)}
            return

        model_name = resp.get("model_name") or model_name
        choices = resp.get("choices") or []
        msg = choices[0].get("message", {}) if choices else {}
        if msg.get("reasoning_content"):
            yield {"type": "thought", "text": str(msg["reasoning_content"])}
        tool_calls = msg.get("tool_calls") or []

        if not tool_calls:
            reply = strip_thinking_blocks(str(msg.get("content") or ""))
            if not reply and not tool_trace:
                yield {"type": "fallback", "error": "empty_reply"}
                return
            if not tool_trace and looks_like_capability_refusal(reply):
                rescued = await rescue_with_local_skill(query, skills_runtime, local_only=local_only)
                if rescued is not None:
                    if rescued["kind"] == "confirm_required":
                        yield {
                            "type": "confirm_required",
                            "pending_skill": rescued["pending_skill"],
                            "tool_trace": [],
                            "model_name": model_name,
                        }
                        return
                    yield {"type": "delta", "text": rescued["reply"]}
                    yield {
                        "type": "complete",
                        "reply": rescued["reply"],
                        "tool_trace": rescued["tool_trace"],
                        "visual": rescued.get("visual"),
                        "model_name": model_name,
                    }
                    return
            if reply:
                yield {"type": "delta", "text": reply}
            yield {
                "type": "complete",
                "reply": reply,
                "tool_trace": tool_trace,
                "visual": extract_tool_visual(tool_trace),
                "model_name": model_name,
            }
            return

        loop_msgs.append(
            {
                "role": "assistant",
                "content": msg.get("content") or "",
                "tool_calls": tool_calls,
            }
        )

        parsed_calls_s: list[tuple[str, str, str, dict[str, Any]]] = []
        for tc in tool_calls:
            call_id = str(tc.get("id") or f"call_{len(tool_trace) + len(parsed_calls_s)}")
            fn_obj = tc.get("function") or {}
            fn_name = str(fn_obj.get("name") or "")
            skill_name = fn_to_skill.get(fn_name, fn_name)
            args = _parse_tool_args(fn_obj.get("arguments"))
            manifest = skill_by_name.get(skill_name) or {}
            if manifest.get("safety_level") == "approval_gated":
                yield {
                    "type": "confirm_required",
                    "pending_skill": {
                        "skill": skill_name,
                        "inputs": args,
                        "safety_level": "approval_gated",
                    },
                    "tool_trace": tool_trace,
                    "model_name": model_name,
                }
                return
            parsed_calls_s.append((call_id, fn_name, skill_name, args))

        yield {"type": "tool_start", "skills": [s for _, _, s, _ in parsed_calls_s]}
        results_s = await asyncio.gather(
            *[
                asyncio.to_thread(skills_runtime.run_skill, skill_name, args, local_only=local_only)
                for _, _, skill_name, args in parsed_calls_s
            ]
        )
        turn_summaries_s: list[str] = []
        turn_ok_s = True
        for (call_id, fn_name, skill_name, args), res in zip(parsed_calls_s, results_s):
            ok_flag = bool(res.get("ok"))
            turn_ok_s = turn_ok_s and ok_flag
            content_str = str(res.get("content") or "").strip()
            if content_str:
                turn_summaries_s.append(content_str)
            tool_trace.append(
                {
                    "skill": skill_name,
                    "inputs": args,
                    "ok": ok_flag,
                    "elapsed_ms": res.get("elapsed_ms", 0),
                    "structured": res.get("structured") or {},
                }
            )
            loop_msgs.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "name": fn_name,
                    "content": _compact_tool_payload(skill_name, res),
                }
            )
        yield {"type": "tool_done", "tool_trace": tool_trace}

        if (
            bool(loc.get("fast_direct_reply", True))
            and turn_ok_s
            and turn_summaries_s
            and all(s in _DIRECT_REPLY_SKILLS for _, _, s, _ in parsed_calls_s)
        ):
            direct_reply = "\n".join(turn_summaries_s)
            yield {"type": "delta", "text": direct_reply}
            yield {
                "type": "complete",
                "reply": direct_reply,
                "tool_trace": tool_trace,
                "visual": extract_tool_visual(tool_trace),
                "model_name": model_name,
            }
            return

        # Stream the final summary turn with tools+tool_choice="none" to preserve KV prefix cache
        if hasattr(models, "stream_chat_completion"):
            full_reply = ""
            in_think = False
            async for item in models.stream_chat_completion(
                loop_msgs,
                tools=tools,
                tool_choice="none",
                override_model_id=override_model_id,
                memory_block=memory_block,
                local_only=local_only,
            ):
                if item.get("type") == "meta":
                    model_name = item.get("model_name") or model_name
                    continue
                if item.get("type") == "thought":
                    th = str(item.get("text") or "")
                    if th:
                        yield {"type": "thought", "text": th}
                    continue
                if item.get("type") != "delta":
                    continue
                chunk = str(item.get("text") or "")
                if not chunk:
                    continue
                if "<think>" in chunk:
                    in_think = True
                    before, after = chunk.split("<think>", 1)
                    if after:
                        yield {"type": "thought", "text": after}
                    chunk = before
                if in_think:
                    if "</think>" in chunk:
                        in_think = False
                        th_part, chunk = chunk.split("</think>", 1)
                        if th_part:
                            yield {"type": "thought", "text": th_part}
                    else:
                        if chunk:
                            yield {"type": "thought", "text": chunk}
                        continue
                if chunk:
                    full_reply += chunk
                    yield {"type": "delta", "text": chunk}
            final_clean = strip_thinking_blocks(full_reply) or "已完成本機工具執行。"
            yield {
                "type": "complete",
                "reply": final_clean,
                "tool_trace": tool_trace,
                "visual": extract_tool_visual(tool_trace),
                "model_name": model_name,
            }
            return

    yield {
        "type": "complete",
        "reply": "已完成本機工具執行。",
        "tool_trace": tool_trace,
        "visual": extract_tool_visual(tool_trace),
        "model_name": model_name,
    }


__all__ = [
    "build_fallback_skill_inputs",
    "extract_tool_visual",
    "is_qwen3_model",
    "looks_like_capability_refusal",
    "rescue_with_local_skill",
    "run_local_tool_loop",
    "select_top_k_skills",
    "skills_to_openai_tools",
    "stream_local_tool_loop",
    "strip_thinking_blocks",
]
