"""API Key 網上模型管理（API Key 只存於本機 ~/.openjarvis/cloud-keys.env，絕不回傳明文）。"""

from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import weakref
from pathlib import Path
from typing import Any, AsyncIterator

import httpx

from myjarvis.jarvis_desktop.config import load_state, save_state
from myjarvis.jarvis_desktop.dpapi import PREFIX as DPAPI_PREFIX, protect_str, unprotect_str

KEYS_PATH = Path.home() / ".openjarvis" / "cloud-keys.env"
_KEYS_LOCK = threading.Lock()
_KEYS_CACHE_SIG: tuple[int, int] | None = None
_KEYS_CACHE_DATA: dict[str, str] = {}
_CLOUD_HTTP_CLIENTS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient] = weakref.WeakKeyDictionary()


def _get_cloud_http_client(timeout: float = 60.0) -> tuple[httpx.AsyncClient, bool]:
    """Return a per-event-loop pooled AsyncClient (or a fresh one if mocked)."""
    if not isinstance(httpx.AsyncClient, type):
        return httpx.AsyncClient(timeout=timeout), True
    loop = asyncio.get_running_loop()
    client = _CLOUD_HTTP_CLIENTS.get(loop)
    if client is None or getattr(client, "is_closed", False):
        client = httpx.AsyncClient(
            timeout=timeout,
            limits=httpx.Limits(max_keepalive_connections=16, max_connections=32),
        )
        _CLOUD_HTTP_CLIENTS[loop] = client
    return client, False

DEFAULT_CLOUD_PROVIDERS: list[dict[str, Any]] = [
    {
        "id": "cloud:openrouter",
        "name": "OpenRouter (Gemini / Grok / Claude)",
        "base_url": "https://openrouter.ai/api/v1",
        "model": "google/gemini-3.5-flash-lite",
        "key_env": "OPENROUTER_API_KEY",
        "enabled": False,
    },
    {
        "id": "cloud:gemini",
        "name": "Google Gemini API",
        "base_url": "https://generativelanguage.googleapis.com/v1",
        "model": "gemini-3.5-flash-lite",
        "key_env": "GEMINI_API_KEY",
        "enabled": False,
    },
    {
        "id": "cloud:grok",
        "name": "xAI Grok API",
        "base_url": "https://api.x.ai/v1",
        "model": "grok-3-mini",
        "key_env": "XAI_API_KEY",
        "enabled": False,
    },
    {
        "id": "cloud:muse",
        "name": "Meta Muse API",
        "base_url": "https://api.meta.ai/v1",
        "model": "muse-spark-1.3",
        "key_env": "MODEL_API_KEY",
        "enabled": False,
    },
]


def _normalize_gemini_model(model: str) -> str:
    m = (model or "").strip()
    if not m or m.startswith(("gemini-2.5-", "gemini-2.0-", "gemini-1.5-")):
        return "gemini-3.5-flash-lite"
    return m


def _read_keys_file() -> dict[str, str]:
    global _KEYS_CACHE_SIG, _KEYS_CACHE_DATA
    with _KEYS_LOCK:
        if not KEYS_PATH.is_file():
            _KEYS_CACHE_SIG = None
            _KEYS_CACHE_DATA = {}
            return {}
        st = KEYS_PATH.stat()
        sig = (st.st_mtime_ns, st.st_size)
        if _KEYS_CACHE_SIG == sig:
            return dict(_KEYS_CACHE_DATA)
        keys: dict[str, str] = {}
        for line in KEYS_PATH.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                keys[k.strip()] = unprotect_str(v.strip())
        _KEYS_CACHE_SIG = sig
        _KEYS_CACHE_DATA = dict(keys)
        return keys


def _write_keys_file(keys: dict[str, str]) -> None:
    global _KEYS_CACHE_SIG, _KEYS_CACHE_DATA
    with _KEYS_LOCK:
        KEYS_PATH.parent.mkdir(parents=True, exist_ok=True)
        lines = [f"{k}={protect_str(v)}" for k, v in sorted(keys.items()) if v]
        tmp = KEYS_PATH.with_name(f"{KEYS_PATH.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        os.replace(tmp, KEYS_PATH)
        _KEYS_CACHE_SIG = None
        _KEYS_CACHE_DATA = {}


def get_api_key(env_name: str) -> str:
    return _read_keys_file().get(env_name, "")


def migrate_keys_to_dpapi() -> int:
    if not KEYS_PATH.is_file():
        return 0
    migrated = 0
    raw_lines = KEYS_PATH.read_text(encoding="utf-8-sig").splitlines()
    for line in raw_lines:
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            _, v = s.split("=", 1)
            v = v.strip()
            if v and not v.startswith(DPAPI_PREFIX):
                migrated += 1
    if migrated > 0:
        _write_keys_file(_read_keys_file())
    return migrated


def list_cloud_providers(cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    st = load_state(cfg)
    saved = st.get("online_providers")
    providers = saved if isinstance(saved, list) and saved else [dict(p) for p in DEFAULT_CLOUD_PROVIDERS]
    keys = _read_keys_file()
    out = []
    for p in providers:
        item = dict(p)
        if item.get("id") == "cloud:gemini":
            item["model"] = _normalize_gemini_model(str(item.get("model", "")))
            if "/v1beta/openai" in str(item.get("base_url", "")):
                item["base_url"] = "https://generativelanguage.googleapis.com/v1"
        kname = str(item.get("key_env", ""))
        has_key = bool(keys.get(kname))
        if not (isinstance(saved, list) and saved):
            item["enabled"] = has_key
        out.append({**item, "has_key": has_key})
    return out


def save_cloud_provider(
    provider_id: str,
    *,
    base_url: str | None = None,
    model: str | None = None,
    enabled: bool | None = None,
    api_key: str | None = None,
    cfg: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    providers = list_cloud_providers(cfg)
    keys = _read_keys_file()
    for p in providers:
        if p["id"] == provider_id:
            if base_url is not None:
                p["base_url"] = base_url.strip().rstrip("/")
            if model is not None:
                m = model.strip()
                p["model"] = _normalize_gemini_model(m) if provider_id == "cloud:gemini" else m
            if enabled is not None:
                p["enabled"] = bool(enabled)
            if api_key is not None and api_key.strip():
                keys[p["key_env"]] = api_key.strip()
                p["enabled"] = True
            break
    _write_keys_file(keys)
    clean = [{k: v for k, v in p.items() if k != "has_key"} for p in providers]
    save_state({"online_providers": clean}, cfg)
    return list_cloud_providers(cfg)


def _to_gemini_parts(content: Any) -> list[dict[str, Any]]:
    if isinstance(content, str):
        s = content.strip()
        return [{"type": "text", "text": s}] if s else []
    if isinstance(content, list):
        parts: list[dict[str, Any]] = []
        for item in content:
            if not isinstance(item, dict):
                continue
            itype = item.get("type")
            if itype == "text" and item.get("text"):
                parts.append({"type": "text", "text": str(item["text"])})
            elif itype == "image_url":
                url = str((item.get("image_url") or {}).get("url", ""))
                m = re.match(r"^data:(image/[a-zA-Z0-9.+-]+);base64,(.+)$", url, re.S)
                if m:
                    parts.append({"type": "image", "data": m.group(2), "mime_type": m.group(1)})
        return parts
    return []


def _build_gemini_interactions_body(
    model: str,
    messages: list[dict[str, Any]],
    *,
    stream: bool = False,
) -> dict[str, Any]:
    sys_parts: list[str] = []
    step_list: list[dict[str, Any]] = []
    for m in messages:
        role = m.get("role", "user")
        parts = _to_gemini_parts(m.get("content"))
        if not parts:
            continue
        if role == "system":
            sys_parts.extend(p["text"] for p in parts if p.get("type") == "text")
        elif role == "assistant":
            step_list.append({"type": "model_output", "content": parts})
        else:
            step_list.append({"type": "user_input", "content": parts})

    body: dict[str, Any] = {
        "model": _normalize_gemini_model(model),
        "input": step_list,
        "generation_config": {"temperature": 0.4, "max_output_tokens": 4096},
        "store": False,
    }
    if stream:
        body["stream"] = True
    if sys_parts:
        body["system_instruction"] = "\n".join(sys_parts)
    return body


def _extract_gemini_interaction_text(obj: dict[str, Any]) -> str:
    texts: list[str] = []
    for step in obj.get("steps") or []:
        if isinstance(step, dict) and step.get("type") == "model_output":
            for c in step.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "text" and c.get("text"):
                    texts.append(str(c["text"]))
    for out in obj.get("outputs") or []:
        if isinstance(out, dict):
            if out.get("type") == "text" and out.get("text"):
                texts.append(str(out["text"]))
            for c in out.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "text" and c.get("text"):
                    texts.append(str(c["text"]))
    nested = obj.get("interaction")
    if isinstance(nested, dict) and not texts:
        nested_txt = _extract_gemini_interaction_text(nested)
        if nested_txt:
            texts.append(nested_txt)
    return "\n".join(texts).strip()


async def _chat_gemini_interactions(
    key: str,
    model: str,
    messages: list[dict[str, Any]],
) -> str:
    body = _build_gemini_interactions_body(model, messages, stream=False)

    client, should_close = _get_cloud_http_client(60.0)
    try:
        r = await client.post(
            "https://generativelanguage.googleapis.com/v1/interactions",
            headers={"x-goog-api-key": key, "Content-Type": "application/json"},
            json=body,
        )
        if r.status_code != 200:
            raise RuntimeError(f"Google Gemini API 回應失敗（HTTP {r.status_code}）：{r.text[:300]}")
        data = r.json()
    finally:
        if should_close:
            await client.aclose()

    return _extract_gemini_interaction_text(data)


async def _stream_gemini_interactions_events(
    key: str,
    model: str,
    messages: list[dict[str, Any]],
) -> AsyncIterator[dict[str, str]]:
    body = _build_gemini_interactions_body(model, messages, stream=True)
    headers = {
        "x-goog-api-key": key,
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }
    yielded_any = False
    client, should_close = _get_cloud_http_client(60.0)
    try:
        async with client.stream(
            "POST",
            "https://generativelanguage.googleapis.com/v1/interactions",
            headers=headers,
            json=body,
        ) as r:
            if r.status_code != 200:
                err_bytes = await r.aread()
                raise RuntimeError(
                    f"Google Gemini API 回應失敗（HTTP {r.status_code}）：{err_bytes.decode('utf-8', 'ignore')[:300]}"
                )
            async for line in r.aiter_lines():
                s = line.strip()
                if not s.startswith("data:"):
                    continue
                payload = s[5:].strip()
                if not payload or payload == "[DONE]":
                    if payload == "[DONE]":
                        break
                    continue
                try:
                    obj = json.loads(payload)
                except ValueError:
                    continue
                ev_type = obj.get("event_type", "")
                if ev_type in ("interaction.completed", "interaction.complete"):
                    if not yielded_any:
                        final_txt = _extract_gemini_interaction_text(obj)
                        if final_txt:
                            yielded_any = True
                            yield {"type": "delta", "text": final_txt}
                    break
                if ev_type == "step.start":
                    step = obj.get("step") or {}
                    if step.get("type") == "model_output":
                        for c in step.get("content") or []:
                            if not isinstance(c, dict):
                                continue
                            ctype = c.get("type")
                            if ctype == "thought" and c.get("thought"):
                                yield {"type": "thought", "text": str(c["thought"])}
                            elif ctype == "thought" and c.get("text"):
                                yield {"type": "thought", "text": str(c["text"])}
                            elif ctype == "text" and c.get("text"):
                                yielded_any = True
                                yield {"type": "delta", "text": str(c["text"])}
                elif ev_type in ("step.delta", "content.delta"):
                    delta = obj.get("delta") or {}
                    dtype = delta.get("type")
                    if dtype == "thought" and (delta.get("thought") or delta.get("text")):
                        yield {"type": "thought", "text": str(delta.get("thought") or delta.get("text"))}
                    elif dtype == "text" and delta.get("text"):
                        yielded_any = True
                        yield {"type": "delta", "text": str(delta["text"])}
    finally:
        if should_close:
            await client.aclose()

    if not yielded_any:
        fallback_txt = await _chat_gemini_interactions(key, model, messages)
        if fallback_txt:
            yield {"type": "delta", "text": fallback_txt}


async def _stream_gemini_interactions(
    key: str,
    model: str,
    messages: list[dict[str, Any]],
) -> AsyncIterator[str]:
    async for ev in _stream_gemini_interactions_events(key, model, messages):
        if ev.get("type") == "delta" and ev.get("text"):
            yield ev["text"]


async def stream_cloud_provider_openai(
    provider_id: str,
    messages: list[dict[str, Any]],
    cfg: dict[str, Any] | None = None,
    *,
    tools: list[dict[str, Any]] | None = None,
    tool_choice: str | dict[str, Any] | None = None,
) -> AsyncIterator[str]:
    """Stream OpenAI-compatible chat/completions (including Gemini /v1beta/openai) for keep-alive reuse."""
    providers = list_cloud_providers(cfg)
    target = next((p for p in providers if p["id"] == provider_id), None)
    if not target:
        raise ValueError(f"找不到網上模型設定：{provider_id}")
    key = get_api_key(target["key_env"])
    if not key:
        raise RuntimeError(f"尚未設定 {target['name']} 的 API Key，請於「設定 -> 網上模型」填入或改用 Chrome 橋接。")

    if provider_id == "cloud:gemini" or "generativelanguage.googleapis.com" in target.get("base_url", ""):
        url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
        model_name = _normalize_gemini_model(target["model"])
    else:
        url = target["base_url"].rstrip("/") + "/chat/completions"
        model_name = target["model"]

    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body: dict[str, Any] = {
        "model": model_name,
        "messages": messages,
        "temperature": 0.4,
        "max_tokens": 4096,
        "stream": True,
    }
    if tools is not None:
        body["tools"] = tools
        if tool_choice is not None:
            body["tool_choice"] = tool_choice

    client, should_close = _get_cloud_http_client(60.0)
    try:
        async with client.stream("POST", url, headers=headers, json=body) as r:
            if r.status_code != 200:
                err_bytes = await r.aread()
                raise RuntimeError(f"{target['name']} 回應失敗（HTTP {r.status_code}）：{err_bytes.decode('utf-8', 'ignore')[:300]}")
            async for line in r.aiter_lines():
                s = line.strip()
                if not s.startswith("data:"):
                    continue
                payload = s[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    obj = json.loads(payload)
                    delta = ((obj.get("choices") or [{}])[0].get("delta") or {}).get("content")
                    if delta:
                        yield str(delta)
                except Exception:
                    continue
    finally:
        if should_close:
            await client.aclose()


async def chat_with_cloud_provider_tools(
    provider_id: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    cfg: dict[str, Any] | None = None,
    *,
    tool_choice: str | dict[str, Any] = "auto",
) -> dict[str, Any]:
    """Call cloud provider's OpenAI-compatible chat/completions endpoint with tools."""
    providers = list_cloud_providers(cfg)
    target = next((p for p in providers if p["id"] == provider_id), None)
    if not target:
        raise ValueError(f"找不到網上模型設定：{provider_id}")
    keys = _read_keys_file()
    key = keys.get(target["key_env"], "")
    if not key:
        raise RuntimeError(f"尚未設定 {target['name']} 的 API Key，請於「設定 -> 網上模型」填入或改用 Chrome 橋接。")

    if provider_id == "cloud:gemini" or "generativelanguage.googleapis.com" in target.get("base_url", ""):
        url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
        model_name = _normalize_gemini_model(target["model"])
    else:
        url = target["base_url"].rstrip("/") + "/chat/completions"
        model_name = target["model"]

    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body: dict[str, Any] = {
        "model": model_name,
        "messages": messages,
        "tools": tools,
        "tool_choice": tool_choice,
        "temperature": 0.4,
        "max_tokens": 4096,
    }
    client, should_close = _get_cloud_http_client(60.0)
    try:
        r = await client.post(url, headers=headers, json=body)
        if r.status_code != 200:
            raise RuntimeError(f"{target['name']} 回應失敗（HTTP {r.status_code}）：{r.text[:300]}")
        return r.json()
    finally:
        if should_close:
            await client.aclose()


async def chat_with_cloud_provider(
    provider_id: str,
    messages: list[dict[str, Any]],
    cfg: dict[str, Any] | None = None,
) -> str:
    providers = list_cloud_providers(cfg)
    target = next((p for p in providers if p["id"] == provider_id), None)
    if not target:
        raise ValueError(f"找不到網上模型設定：{provider_id}")
    keys = _read_keys_file()
    key = keys.get(target["key_env"], "")
    if not key:
        raise RuntimeError(f"尚未設定 {target['name']} 的 API Key，請於「設定 -> 網上模型」填入或改用 Chrome 橋接。")

    if provider_id == "cloud:gemini" or "generativelanguage.googleapis.com" in target.get("base_url", ""):
        return await _chat_gemini_interactions(key, target["model"], messages)

    url = target["base_url"].rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body = {"model": target["model"], "messages": messages, "temperature": 0.4, "max_tokens": 1024}
    client, should_close = _get_cloud_http_client(60.0)
    try:
        r = await client.post(url, headers=headers, json=body)
        if r.status_code != 200:
            raise RuntimeError(f"{target['name']} 回應失敗（HTTP {r.status_code}）：{r.text[:300]}")
        data = r.json()
    finally:
        if should_close:
            await client.aclose()
    return ((data.get("choices") or [{}])[0].get("message") or {}).get("content", "")


async def stream_cloud_provider_events(
    provider_id: str,
    messages: list[dict[str, Any]],
    cfg: dict[str, Any] | None = None,
) -> AsyncIterator[dict[str, str]]:
    """Stream cloud provider events with separated `thought` and `delta` channels."""
    providers = list_cloud_providers(cfg)
    target = next((p for p in providers if p["id"] == provider_id), None)
    if not target:
        raise ValueError(f"找不到網上模型設定：{provider_id}")
    key = get_api_key(target["key_env"])
    if not key:
        raise RuntimeError(f"尚未設定 {target['name']} 的 API Key，請於「設定 -> 網上模型」填入或改用 Chrome 橋接。")

    if provider_id == "cloud:gemini" or "generativelanguage.googleapis.com" in target.get("base_url", ""):
        async for ev in _stream_gemini_interactions_events(key, target["model"], messages):
            yield ev
        return

    url = target["base_url"].rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body = {"model": target["model"], "messages": messages, "temperature": 0.4, "max_tokens": 4096, "stream": True}
    client, should_close = _get_cloud_http_client(60.0)
    try:
        async with client.stream("POST", url, headers=headers, json=body) as r:
            if r.status_code != 200:
                err_bytes = await r.aread()
                raise RuntimeError(f"{target['name']} 回應失敗（HTTP {r.status_code}）：{err_bytes.decode('utf-8', 'ignore')[:300]}")
            async for line in r.aiter_lines():
                s = line.strip()
                if not s.startswith("data:"):
                    continue
                payload = s[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    obj = json.loads(payload)
                    delta_obj = (obj.get("choices") or [{}])[0].get("delta") or {}
                    thought = delta_obj.get("reasoning_content") or delta_obj.get("reasoning")
                    if thought:
                        yield {"type": "thought", "text": str(thought)}
                    delta = delta_obj.get("content")
                    if delta:
                        yield {"type": "delta", "text": str(delta)}
                except Exception:
                    continue
    finally:
        if should_close:
            await client.aclose()


async def stream_cloud_provider(
    provider_id: str,
    messages: list[dict[str, Any]],
    cfg: dict[str, Any] | None = None,
) -> AsyncIterator[str]:
    providers = list_cloud_providers(cfg)
    target = next((p for p in providers if p["id"] == provider_id), None)
    if not target:
        raise ValueError(f"找不到網上模型設定：{provider_id}")
    key = get_api_key(target["key_env"])
    if not key:
        raise RuntimeError(f"尚未設定 {target['name']} 的 API Key，請於「設定 -> 網上模型」填入或改用 Chrome 橋接。")

    if provider_id == "cloud:gemini" or "generativelanguage.googleapis.com" in target.get("base_url", ""):
        async for chunk in _stream_gemini_interactions(key, target["model"], messages):
            yield chunk
        return

    url = target["base_url"].rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body = {"model": target["model"], "messages": messages, "temperature": 0.4, "max_tokens": 1024, "stream": True}
    client, should_close = _get_cloud_http_client(60.0)
    try:
        async with client.stream("POST", url, headers=headers, json=body) as r:
            if r.status_code != 200:
                err_bytes = await r.aread()
                raise RuntimeError(f"{target['name']} 回應失敗（HTTP {r.status_code}）：{err_bytes.decode('utf-8', 'ignore')[:300]}")
            async for line in r.aiter_lines():
                s = line.strip()
                if not s.startswith("data:"):
                    continue
                payload = s[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    import json

                    obj = json.loads(payload)
                    delta = ((obj.get("choices") or [{}])[0].get("delta") or {}).get("content")
                    if delta:
                        yield str(delta)
                except Exception:
                    continue
    finally:
        if should_close:
            await client.aclose()
