"""API Key 網上模型管理（API Key 只存於本機 ~/.openjarvis/cloud-keys.env，絕不回傳明文）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, AsyncIterator

import httpx

from ultron.jarvis_desktop.config import load_state, save_state
from ultron.jarvis_desktop.dpapi import PREFIX as DPAPI_PREFIX, protect_str, unprotect_str

KEYS_PATH = Path.home() / ".openjarvis" / "cloud-keys.env"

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
    keys: dict[str, str] = {}
    if not KEYS_PATH.is_file():
        return keys
    for line in KEYS_PATH.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            keys[k.strip()] = unprotect_str(v.strip())
    return keys


def _write_keys_file(keys: dict[str, str]) -> None:
    KEYS_PATH.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{k}={protect_str(v)}" for k, v in sorted(keys.items()) if v]
    KEYS_PATH.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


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


async def _chat_gemini_interactions(
    key: str,
    model: str,
    messages: list[dict[str, Any]],
) -> str:
    sys_parts: list[str] = []
    step_list: list[dict[str, Any]] = []
    for m in messages:
        role = m.get("role", "user")
        content = str(m.get("content", "")).strip()
        if not content:
            continue
        if role == "system":
            sys_parts.append(content)
        elif role == "assistant":
            step_list.append({"type": "model_output", "content": [{"type": "text", "text": content}]})
        else:
            step_list.append({"type": "user_input", "content": [{"type": "text", "text": content}]})

    body: dict[str, Any] = {
        "model": _normalize_gemini_model(model),
        "input": step_list,
        "generation_config": {"temperature": 0.4, "max_output_tokens": 1024},
        "store": False,
    }
    if sys_parts:
        body["system_instruction"] = "\n".join(sys_parts)

    async with httpx.AsyncClient(timeout=60.0) as client:
        r = await client.post(
            "https://generativelanguage.googleapis.com/v1/interactions",
            headers={"x-goog-api-key": key, "Content-Type": "application/json"},
            json=body,
        )
        if r.status_code != 200:
            raise RuntimeError(f"Google Gemini API 回應失敗（HTTP {r.status_code}）：{r.text[:300]}")
        data = r.json()

    texts: list[str] = []
    for step in data.get("steps") or []:
        if step.get("type") == "model_output":
            for c in step.get("content") or []:
                if c.get("type") == "text" and c.get("text"):
                    texts.append(str(c["text"]))
    return "\n".join(texts).strip()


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
    async with httpx.AsyncClient(timeout=60.0) as client:
        r = await client.post(url, headers=headers, json=body)
        if r.status_code != 200:
            raise RuntimeError(f"{target['name']} 回應失敗（HTTP {r.status_code}）：{r.text[:300]}")
        data = r.json()
    return ((data.get("choices") or [{}])[0].get("message") or {}).get("content", "")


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
        txt = await _chat_gemini_interactions(key, target["model"], messages)
        if txt:
            yield txt
        return

    url = target["base_url"].rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body = {"model": target["model"], "messages": messages, "temperature": 0.4, "max_tokens": 1024, "stream": True}
    async with httpx.AsyncClient(timeout=60.0) as client:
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
