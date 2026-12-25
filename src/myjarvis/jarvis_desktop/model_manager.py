"""LocModel + Ollama 本機模型管理（嚴格單模型 VRAM 保護、真實錯誤回報、SSD 下載確認與取消）。"""

from __future__ import annotations

import asyncio
import json
import os
import re
import socket
import subprocess
import threading
import time
import weakref
from collections import deque
from pathlib import Path
from typing import Any, AsyncIterator

import httpx
import opencc
import psutil

from myjarvis.jarvis_desktop.config import (
    assert_not_forbidden_drive,
    default_locmodel_dir,
    detect_default_models_dir,
    get_user_display_name,
    load_config,
    load_state,
    resolve_path,
    save_state,
)

_IMAGE_VIDEO_KEYWORDS = (
    "wan2.",
    "z-image",
    "qwen-image",
    "qwen_image",
    "umt5",
    "minimax_h3",
    "qwen3vl_32b_minimax",
)

def _build_cantonese_system_prompt(is_first_turn: bool, user_name: str = "") -> str:
    from datetime import datetime

    now = datetime.now().astimezone()
    now_str = f"{now:%Y年%m月%d日} 星期{'一二三四五六日'[now.weekday()]} {now:%H:%M:%S} (UTC{now:%z})"
    base = (
        "你係 Jarvis，具備即時聯網搜尋與數據分析能力嘅私人桌面 AI 助理。"
        f"目前本機系統時間係 {now_str}；涉及現在時間、日期或今日／聽日／尋日時必須以此本機系統時間為準，切勿猜測或引用舊網頁時間。"
        "當系統提供網上搜尋摘要、網頁詳情或即時氣象遙測資料時，請直接根據最新資料作答，切勿自稱離線或無法上網。"
        "請一律使用簡潔、自然地道嘅繁體中文（香港廣東話口語或書面語）回覆，絕對唔可以用簡體中文，語氣自然唔好機械式；"
        "如有比較、統計或預報數據，先用 1 至 2 句講重點，必要時再附簡潔 Markdown 表格。"
    )
    name = (user_name or "").strip()
    has_name = bool(name and name != "用家")
    if is_first_turn:
        if has_name:
            return base + f"用戶叫 {name}，今次係本輪對話第一次互動，可以自然稱呼一次「{name}」（無須過度客套）。"
        return base + "今次係本輪對話第一次互動，請自然簡潔回應。"
    if has_name:
        return base + f"對話已經進行中，請直接自然回答問題，唔好再喺開頭重複叫「{name}」或者再次打招呼。"
    return base + "對話已經進行中，請直接自然回答問題，無須再次打招呼。"


def _strip_redundant_name_prefix(text: str, user_name: str = "") -> str:
    name = (user_name or "").strip()
    if not name or name == "用家":
        return text or ""
    return re.sub(rf"^(?:你好[，,\s]*)?{re.escape(name)}[，,：:！!\s]+", "", text or "", flags=re.I).lstrip()


def _extract_last_user_text(messages: list[dict[str, Any]]) -> str:
    for m in reversed(messages):
        if m.get("role") != "user":
            continue
        c = m.get("content")
        if isinstance(c, str):
            return c.strip()
        if isinstance(c, list):
            parts = [
                str(p.get("text", ""))
                for p in c
                if isinstance(p, dict) and p.get("type") == "text" and p.get("text")
            ]
            return "\n".join(parts).strip()
    return ""


class StreamingHKConverter:
    """串流級 OpenCC 繁體轉換狀態機：保留 Markdown 程式碼區塊與行內程式碼不轉換。"""

    def __init__(self, converter: Any, *, strip_name: str = "") -> None:
        self._conv = converter
        self._strip_name = (strip_name or "").strip()
        self._prefix_done = not bool(self._strip_name and self._strip_name != "用家")
        self._prefix_buf = ""
        self._buf = ""
        self._in_fence = False
        self._in_inline = False

    def _convert_prose(self, text: str) -> str:
        if not text:
            return ""
        return str(self._conv.convert(text))

    def _apply_prefix_filter(self, text: str, *, force: bool = False) -> str:
        if self._prefix_done:
            return text
        self._prefix_buf += text
        if not force and len(self._prefix_buf) < 20 and "\n" not in self._prefix_buf:
            return ""
        out = _strip_redundant_name_prefix(self._prefix_buf, self._strip_name)
        self._prefix_buf = ""
        self._prefix_done = True
        return out

    def feed(self, chunk: str) -> str:
        if not chunk:
            return ""
        self._buf += chunk
        out: list[str] = []
        i = 0
        prose_start = 0
        n = len(self._buf)

        while i < n:
            if self._buf[i] == "`":
                if self._in_fence:
                    if self._buf.startswith("```", i):
                        out.append(self._buf[prose_start : i + 3])
                        self._in_fence = False
                        i += 3
                        prose_start = i
                        continue
                    if i + 3 > n:
                        break
                    i += 1
                    continue
                if self._in_inline:
                    out.append(self._buf[prose_start : i + 1])
                    self._in_inline = False
                    i += 1
                    prose_start = i
                    continue
                if self._buf.startswith("```", i):
                    out.append(self._convert_prose(self._buf[prose_start:i]))
                    out.append("```")
                    self._in_fence = True
                    i += 3
                    prose_start = i
                    continue
                if i + 3 > n:
                    break
                out.append(self._convert_prose(self._buf[prose_start:i]))
                out.append("`")
                self._in_inline = True
                i += 1
                prose_start = i
                continue
            i += 1

        tail = self._buf[prose_start:i]
        if tail:
            out.append(tail if (self._in_fence or self._in_inline) else self._convert_prose(tail))
        self._buf = self._buf[i:]
        return self._apply_prefix_filter("".join(out), force=False)

    def flush(self) -> str:
        rem = ""
        if self._buf:
            rem = self._buf if (self._in_fence or self._in_inline) else self._convert_prose(self._buf)
            self._buf = ""
        return self._apply_prefix_filter(rem, force=True)


def _format_gb(size_bytes: int) -> float:
    return round(size_bytes / (1024**3), 2)


def _port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.4):
            return True
    except OSError:
        return False


def _drain_stream(stream: Any, buf: deque[str]) -> None:
    if stream is None:
        return
    try:
        for line in iter(stream.readline, ""):
            s = line.rstrip("\r\n")
            if s:
                buf.append(s)
    except Exception:
        pass
    finally:
        try:
            stream.close()
        except Exception:
            pass


_LOCAL_HTTP_CLIENTS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient] = weakref.WeakKeyDictionary()


def _get_local_http_client(timeout: float = 120.0) -> tuple[httpx.AsyncClient, bool]:
    """Return a per-event-loop pooled AsyncClient for local llama-server/Ollama."""
    if not isinstance(httpx.AsyncClient, type):
        return httpx.AsyncClient(timeout=timeout), True
    loop = asyncio.get_running_loop()
    client = _LOCAL_HTTP_CLIENTS.get(loop)
    if client is None or getattr(client, "is_closed", False):
        client = httpx.AsyncClient(
            timeout=timeout,
            limits=httpx.Limits(max_keepalive_connections=8, max_connections=16),
        )
        _LOCAL_HTTP_CLIENTS[loop] = client
    return client, False


class ModelManager:
    def __init__(self, cfg: dict[str, Any] | None = None) -> None:
        self._cfg = cfg or load_config()
        self._lock = threading.RLock()
        self._converter = opencc.OpenCC("s2hk")
        self._llama_proc: subprocess.Popen[str] | None = None
        self._active_model: dict[str, Any] | None = None
        self._last_error: str = ""
        self._downloads: dict[str, dict[str, Any]] = {}
        self._download_cancels: dict[str, asyncio.Event] = {}
        self._download_tasks: dict[str, asyncio.Task[Any]] = {}
        self._ollama_offline_until: float = 0.0
        self._ollama_last_err: str = ""
        self._llama_stderr_lines: deque[str] = deque(maxlen=200)
        self._llama_stderr_thread: threading.Thread | None = None
        self._gguf_cache_key: str = ""
        self._gguf_cache_at: float = float("-inf")
        self._gguf_cache_items: list[dict[str, Any]] = []

    def _locmodel_paths(self) -> tuple[Path, Path]:
        loc = self._cfg.get("locmodel", {})
        models_dir = detect_default_models_dir(self._cfg)
        loc_base = default_locmodel_dir()
        settings_path = resolve_path(loc.get("settings_path", str(loc_base / "settings.json")))
        if settings_path.is_file():
            try:
                data = json.loads(settings_path.read_text(encoding="utf-8"))
                if data.get("models_dir"):
                    models_dir = resolve_path(data["models_dir"])
            except Exception:
                pass

        engine_json = resolve_path(loc.get("engine_json_path", str(loc_base / "engines" / "engine.json")))
        server_exe = loc_base / "engines" / "b13569-cuda-12.4" / "llama-server.exe"
        if engine_json.is_file():
            try:
                ed = json.loads(engine_json.read_text(encoding="utf-8"))
                if ed.get("server_path"):
                    server_exe = resolve_path(ed["server_path"])
            except Exception:
                pass
        return models_dir, server_exe

    def _ollama_url(self) -> str:
        return str(self._cfg.get("ollama", {}).get("base_url", "http://127.0.0.1:11434")).rstrip("/")

    def _invalidate_gguf_cache(self) -> None:
        with self._lock:
            self._gguf_cache_at = float("-inf")
            self._gguf_cache_items = []

    def _scan_locmodel_ggufs(self, models_dir: Path) -> list[dict[str, Any]]:
        cache_key = str(models_dir)
        now = time.monotonic()
        with self._lock:
            if (
                self._gguf_cache_key == cache_key
                and (now - self._gguf_cache_at) < 5.0
                and self._gguf_cache_items
            ):
                return [dict(item) for item in self._gguf_cache_items]

        items: list[dict[str, Any]] = []
        if not models_dir.is_dir():
            return items
        for p in sorted(models_dir.rglob("*.gguf")):
            name_low = p.name.lower()
            full_low = str(p).lower()
            if "mmproj" in name_low or "lora" in name_low:
                continue
            if any(k in full_low for k in _IMAGE_VIDEO_KEYWORDS):
                continue
            try:
                size_b = p.stat().st_size
            except OSError:
                continue
            if size_b < 50 * 1024 * 1024:
                continue
            mmproj = None
            mmproj_cands = sorted(c for c in p.parent.glob("*mmproj*.gguf") if c.is_file())
            if mmproj_cands:
                sibling_models = [
                    s
                    for s in p.parent.glob("*.gguf")
                    if s.is_file()
                    and "mmproj" not in s.name.lower()
                    and "lora" not in s.name.lower()
                    and s.stat().st_size >= 50 * 1024 * 1024
                ]
                if len(sibling_models) == 1:
                    mmproj = str(mmproj_cands[0])
                else:
                    _stopwords = {
                        "mmproj", "model", "instruct", "chat", "base", "uncensored",
                        "f16", "bf16", "fp16", "fp32", "f32", "q2", "q3", "q4",
                        "q5", "q6", "q8", "iq2", "iq3", "iq4", "k", "m", "s",
                        "l", "xs", "xxs", "xl", "gguf", "0", "1",
                    }
                    p_tokens = set(re.split(r"[-_.\s]+", p.stem.lower()))
                    for cand in mmproj_cands:
                        cand_tokens = [
                            t
                            for t in re.split(r"[-_.\s]+", cand.stem.lower())
                            if len(t) >= 2 and t not in _stopwords
                        ]
                        if cand_tokens and all(tok in p_tokens for tok in cand_tokens):
                            mmproj = str(cand)
                            break
                    if mmproj is None and any(
                        v in name_low for v in ("vl", "vision", "llava", "minicpm", "internvl")
                    ):
                        mmproj = str(mmproj_cands[0])
            rel = str(p.relative_to(models_dir)).replace("\\", "/")
            model_id = f"locmodel:{rel}"
            items.append(
                {
                    "id": model_id,
                    "name": p.stem,
                    "source": "locmodel",
                    "format": "GGUF",
                    "path": str(p),
                    "mmproj_path": mmproj,
                    "supports_vision": bool(mmproj),
                    "size_bytes": size_b,
                    "size_gb": _format_gb(size_b),
                    "status": "downloaded",
                }
            )
        with self._lock:
            self._gguf_cache_key = cache_key
            self._gguf_cache_at = time.monotonic()
            self._gguf_cache_items = [dict(item) for item in items]
        return items

    def _query_ollama_models(self) -> tuple[list[dict[str, Any]], set[str], bool, str]:
        if not self._cfg.get("ollama", {}).get("enabled", True):
            return [], set(), False, "Ollama 已於設定檔停用"
        if time.monotonic() < self._ollama_offline_until:
            return [], set(), False, self._ollama_last_err
        base = self._ollama_url()
        running: set[str] = set()
        items: list[dict[str, Any]] = []
        try:
            ps_r = httpx.get(f"{base}/api/ps", timeout=0.8)
            if ps_r.status_code == 200:
                for m in ps_r.json().get("models", []):
                    if m.get("name"):
                        running.add(m["name"])
            tags_r = httpx.get(f"{base}/api/tags", timeout=0.8)
            tags_r.raise_for_status()
            for m in tags_r.json().get("models", []):
                name = m.get("name", "")
                if not name:
                    continue
                size_b = int(m.get("size", 0))
                items.append(
                    {
                        "id": f"ollama:{name}",
                        "name": name,
                        "source": "ollama",
                        "format": "Ollama",
                        "path": str(Path.home() / ".ollama" / "models"),
                        "size_bytes": size_b,
                        "size_gb": _format_gb(size_b),
                        "status": "running" if name in running else "downloaded",
                    }
                )
            self._ollama_offline_until = 0.0
            self._ollama_last_err = ""
            return items, running, True, ""
        except Exception as exc:
            self._ollama_offline_until = time.monotonic() + 15.0
            self._ollama_last_err = f"Ollama 無法連線（{exc}）"
            return [], set(), False, self._ollama_last_err

    def list_models(self, web_bridge_status: dict[str, Any] | None = None) -> dict[str, Any]:
        models_dir, server_exe = self._locmodel_paths()
        loc_items = self._scan_locmodel_ggufs(models_dir)
        ol_items, _, ol_ok, ol_err = self._query_ollama_models()

        # 1. Chrome 網頁/桌面程式橋接模型（香港免 API Key）
        wb_online = set((web_bridge_status or {}).get("providers_online") or [])
        wb_items: list[dict[str, Any]] = [
            {
                "id": f"web-bridge:{key}",
                "name": label,
                "source": "web_bridge",
                "provider": key,
                "format": "Chrome 橋接",
                "size_bytes": 0,
                "size_gb": 0,
                "status": "downloaded",
                "bridge_online": key in wb_online,
            }
            for key, label in (
                ("gemini", "Gemini (Chrome 桌面/分頁)"),
                ("grok", "Grok (Chrome 桌面/分頁)"),
                ("muse", "Muse (Chrome 桌面/分頁)"),
            )
        ]

        # 2. API Key 網上模型（已啟用者）
        from myjarvis.jarvis_desktop.cloud_models import list_cloud_providers

        cloud_items: list[dict[str, Any]] = []
        for cp in list_cloud_providers(self._cfg):
            if cp.get("has_key"):
                cloud_items.append(
                    {
                        "id": cp["id"],
                        "name": f"{cp['name']} ({cp['model']})",
                        "source": "cloud",
                        "format": "Cloud API",
                        "supports_vision": True,
                        "size_bytes": 0,
                        "size_gb": 0,
                        "status": "downloaded",
                    }
                )

        all_models = wb_items + cloud_items + loc_items + ol_items
        active_id = self._active_model["id"] if self._active_model else None
        for m in all_models:
            if active_id and m["id"] == active_id:
                m["status"] = "running"

        return {
            "models": all_models,
            "active_model": self._active_model,
            "last_error": self._last_error,
            "llama_server_exe": str(server_exe),
            "llama_server_exists": server_exe.is_file(),
            "models_dir": str(models_dir),
            "ollama_ok": ol_ok,
            "ollama_error": ol_err,
            "last_model_id": load_state(self._cfg).get("last_model_id", ""),
        }

    def _free_vram_mib(self) -> int:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                text=True,
                timeout=2.0,
                creationflags=flags,
            ).strip()
            return int(float(out.splitlines()[0].strip()))
        except Exception:
            return 0

    def unload_active_model(self) -> None:
        """徹底卸載目前本機 LLM（終止 llama-server 並清空 Ollama ps），確保不雙重佔用 VRAM。"""
        with self._lock:
            if self._llama_proc is not None:
                if self._llama_proc.poll() is None:
                    self._llama_proc.terminate()
                    try:
                        self._llama_proc.wait(timeout=6)
                    except subprocess.TimeoutExpired:
                        self._llama_proc.kill()
                        self._llama_proc.wait(timeout=3)
                self._llama_proc = None

            # 保險起見，關閉同連接埠殘留的 llama-server.exe
            port = int(self._cfg.get("locmodel", {}).get("llama_server_port", 8686))
            for proc in psutil.process_iter(["pid", "name", "cmdline"]):
                try:
                    if (proc.info.get("name") or "").lower() == "llama-server.exe":
                        cmd = " ".join(proc.info.get("cmdline") or [])
                        if str(port) in cmd:
                            proc.terminate()
                            proc.wait(timeout=5)
                except Exception:
                    pass

            # 清空 Ollama 目前載入中的模型
            if self._cfg.get("ollama", {}).get("enabled", True):
                base = self._ollama_url()
                try:
                    ps_r = httpx.get(f"{base}/api/ps", timeout=2.0)
                    if ps_r.status_code == 200:
                        for m in ps_r.json().get("models", []):
                            mname = m.get("name")
                            if mname:
                                httpx.post(
                                    f"{base}/api/generate",
                                    json={"model": mname, "keep_alive": 0},
                                    timeout=8.0,
                                )
                except Exception:
                    pass

            self._active_model = None

    def load_model(self, model_id: str) -> dict[str, Any]:
        """卸載舊模型後載入指定模型；失敗時回報真實錯誤，不假裝成功亦不偷換模型。"""
        with self._lock:
            if self._active_model and self._active_model.get("id") == model_id:
                src = self._active_model.get("source")
                if src in ("web_bridge", "cloud") or (
                    self._llama_proc is not None and self._llama_proc.poll() is None
                ):
                    return self._active_model
            return self._load_model_unlocked(model_id)

    def _load_model_unlocked(self, model_id: str) -> dict[str, Any]:
        listing = self.list_models()
        target = next((m for m in listing["models"] if m["id"] == model_id), None)
        if not target:
            self._invalidate_gguf_cache()
            listing = self.list_models()
            target = next((m for m in listing["models"] if m["id"] == model_id), None)
        if not target:
            self._last_error = f"找不到模型：{model_id}"
            raise ValueError(self._last_error)
        if target["status"] == "not_downloaded":
            self._last_error = f"模型「{target['name']}」尚未下載，請先確認下載至 SSD。"
            raise ValueError(self._last_error)

        self.unload_active_model()
        self._last_error = ""

        if target["source"] in ("web_bridge", "cloud"):
            from myjarvis.jarvis_desktop.privacy import is_local_only

            if is_local_only(self._cfg):
                self._last_error = f"純本機模式已啟用，已封鎖載入網上模型「{target['name']}」。"
                raise RuntimeError(self._last_error)
            self._active_model = {**target, "status": "running"}
            save_state({"last_model_id": model_id}, self._cfg)
            return self._active_model

        if target["source"] == "ollama":
            base = self._ollama_url()
            try:
                r = httpx.post(
                    f"{base}/api/chat",
                    json={
                        "model": target["name"],
                        "messages": [{"role": "user", "content": "hi"}],
                        "stream": False,
                        "options": {"num_predict": 1},
                    },
                    timeout=90.0,
                )
                if r.status_code != 200:
                    raise RuntimeError(f"Ollama 載入失敗（HTTP {r.status_code}）：{r.text[:300]}")
            except Exception as exc:
                self._last_error = f"Ollama 載入「{target['name']}」失敗：{exc}"
                self._active_model = None
                raise RuntimeError(self._last_error) from exc

            self._active_model = {
                **target,
                "status": "running",
                "endpoint_url": f"{base}/v1/chat/completions",
                "api_model": target["name"],
            }
            save_state({"last_model_id": model_id}, self._cfg)
            return self._active_model

        # LocModel llama-server.exe 載入
        _, server_exe = self._locmodel_paths()
        if not server_exe.is_file():
            self._last_error = f"找不到 llama-server.exe：{server_exe}"
            raise FileNotFoundError(self._last_error)

        loc = self._cfg.get("locmodel", {})
        port = int(loc.get("llama_server_port", 8686))
        if _port_in_use(port):
            self._last_error = f"本機連接埠 {port} 已被其他程式佔用，無法啟動 llama-server。"
            raise RuntimeError(self._last_error)

        free_mib = self._free_vram_mib()
        ctx_size = int(loc.get("ctx_size", 8192))
        cmd = [
            str(server_exe),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--model",
            target["path"],
            "-c",
            str(ctx_size),
            "-fa",
            str(loc.get("flash_attn", "on")),
            "-ctk",
            str(loc.get("kv_cache_type", "q8_0")),
            "-ctv",
            str(loc.get("kv_cache_type", "q8_0")),
            "--fit",
            "on",
            "--fit-target",
            "512",
        ]
        if bool(loc.get("jinja", True)):
            cmd.append("--jinja")
        cache_reuse = int(loc.get("cache_reuse", 256))
        if cache_reuse > 0:
            cmd.extend(["--cache-reuse", str(cache_reuse)])
        mmproj_path = str(target.get("mmproj_path") or "").strip()
        if mmproj_path and Path(mmproj_path).is_file():
            cmd.extend(["--mmproj", mmproj_path])

        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._llama_stderr_lines.clear()
        self._llama_proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=flags,
        )
        threading.Thread(
            target=_drain_stream,
            args=(self._llama_proc.stdout, deque(maxlen=20)),
            daemon=True,
            name="llama-stdout-drain",
        ).start()
        self._llama_stderr_thread = threading.Thread(
            target=_drain_stream,
            args=(self._llama_proc.stderr, self._llama_stderr_lines),
            daemon=True,
            name="llama-stderr-drain",
        )
        self._llama_stderr_thread.start()

        deadline = time.monotonic() + 75.0
        health_url = f"http://127.0.0.1:{port}/health"
        while time.monotonic() < deadline:
            if self._llama_proc.poll() is not None:
                rc = self._llama_proc.returncode
                if self._llama_stderr_thread is not None:
                    self._llama_stderr_thread.join(timeout=0.5)
                stderr_txt = "\n".join(self._llama_stderr_lines).strip()
                self._llama_proc = None
                self._active_model = None
                self._last_error = (
                    f"llama-server 載入「{target['name']}」失敗（exit={rc}）：{stderr_txt[-500:]}"
                    if stderr_txt
                    else f"llama-server 載入「{target['name']}」異常結束（exit={rc}）"
                )
                raise RuntimeError(self._last_error)
            try:
                hr = httpx.get(health_url, timeout=1.5)
                if hr.status_code == 200:
                    actual_vision = bool(target.get("supports_vision", False))
                    actual_mmproj = target.get("mmproj_path")
                    try:
                        pr = httpx.get(f"http://127.0.0.1:{port}/props", timeout=1.5)
                        if pr.status_code == 200:
                            modalities = pr.json().get("modalities")
                            if isinstance(modalities, dict) and isinstance(modalities.get("vision"), bool):
                                actual_vision = bool(modalities["vision"])
                                if not actual_vision:
                                    actual_mmproj = None
                    except Exception:
                        pass
                    self._active_model = {
                        **target,
                        "mmproj_path": actual_mmproj,
                        "supports_vision": actual_vision,
                        "status": "running",
                        "endpoint_url": f"http://127.0.0.1:{port}/v1/chat/completions",
                        "api_model": target["name"],
                        "free_vram_before_mib": free_mib,
                    }
                    save_state({"last_model_id": model_id}, self._cfg)
                    return self._active_model
            except Exception:
                pass
            time.sleep(0.5)

        self.unload_active_model()
        self._last_error = f"llama-server 載入「{target['name']}」逾時（75 秒未就緒）"
        raise TimeoutError(self._last_error)

    def get_download_preview(self, model_id: str) -> dict[str, Any]:
        listing = self.list_models()
        target = next((m for m in listing["models"] if m["id"] == model_id), None)
        if not target or target["source"] != "catalog":
            raise ValueError(f"找不到可下載模型：{model_id}")
        models_dir, _ = self._locmodel_paths()
        dest = assert_not_forbidden_drive(models_dir / target["target_subdir"] / target["filename"], self._cfg)
        du = psutil.disk_usage(dest.drive + "\\")
        return {
            "id": model_id,
            "name": target["name"],
            "size_bytes": target["size_bytes"],
            "size_gb": target["size_gb"],
            "target_path": str(dest),
            "drive": dest.drive,
            "drive_free_gb": round(du.free / (1024**3), 2),
            "is_ssd_safe": True,
        }

    async def start_download(self, model_id: str, on_progress: Any = None) -> dict[str, Any]:
        preview = self.get_download_preview(model_id)
        if model_id in self._download_tasks and not self._download_tasks[model_id].done():
            return self._downloads[model_id]

        listing = self.list_models()
        target = next(m for m in listing["models"] if m["id"] == model_id)
        dest = Path(preview["target_path"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        part_path = dest.with_suffix(dest.suffix + ".part")

        cancel_ev = asyncio.Event()
        self._download_cancels[model_id] = cancel_ev
        self._downloads[model_id] = {
            "id": model_id,
            "name": target["name"],
            "status": "downloading",
            "downloaded_bytes": 0,
            "total_bytes": target["size_bytes"],
            "percent": 0.0,
            "target_path": str(dest),
            "error": "",
        }

        async def _run() -> None:
            try:
                async with httpx.AsyncClient(follow_redirects=True, timeout=None) as client:
                    async with client.stream("GET", target["download_url"]) as resp:
                        resp.raise_for_status()
                        total = int(resp.headers.get("content-length") or target["size_bytes"] or 0)
                        self._downloads[model_id]["total_bytes"] = total
                        done = 0
                        last_emit = 0.0
                        with part_path.open("wb") as f:
                            async for chunk in resp.aiter_bytes(chunk_size=1024 * 1024):
                                if cancel_ev.is_set():
                                    raise asyncio.CancelledError("使用者取消下載")
                                f.write(chunk)
                                done += len(chunk)
                                pct = round((done / total) * 100, 1) if total > 0 else 0.0
                                self._downloads[model_id].update(
                                    downloaded_bytes=done,
                                    percent=pct,
                                )
                                now = time.monotonic()
                                if on_progress and (now - last_emit >= 0.4):
                                    last_emit = now
                                    on_progress(self._downloads[model_id])
                part_path.replace(dest)
                self._invalidate_gguf_cache()
                self._downloads[model_id]["status"] = "downloaded"
                self._downloads[model_id]["percent"] = 100.0
            except asyncio.CancelledError:
                part_path.unlink(missing_ok=True)
                self._invalidate_gguf_cache()
                self._downloads.pop(model_id, None)
            except Exception as exc:
                part_path.unlink(missing_ok=True)
                self._downloads[model_id]["status"] = "error"
                self._downloads[model_id]["error"] = str(exc)
            finally:
                if on_progress and model_id in self._downloads:
                    on_progress(self._downloads[model_id])

        self._download_tasks[model_id] = asyncio.create_task(_run())
        return self._downloads[model_id]

    def cancel_download(self, model_id: str) -> dict[str, Any]:
        ev = self._download_cancels.get(model_id)
        if ev:
            ev.set()
        task = self._download_tasks.get(model_id)
        if task and not task.done():
            task.cancel()
        return {"cancelled": True, "id": model_id}

    def to_traditional_hk(self, text: str) -> str:
        """保留 Markdown 程式碼區塊，其餘文字轉為繁體中文（香港）。"""
        if not text:
            return text
        parts = re.split(r"(```[\s\S]*?```)", text)
        out = []
        for idx, part in enumerate(parts):
            if idx % 2 == 1:
                out.append(part)
            else:
                out.append(self._converter.convert(part))
        return "".join(out)

    def _describe_remote_model(self, model_id: str) -> dict[str, Any]:
        listing = self.list_models()
        target = next((m for m in listing["models"] if m["id"] == model_id), None)
        if not target or target.get("source") not in ("cloud", "web_bridge"):
            raise ValueError(f"找不到網上模型：{model_id}")
        return {**target, "status": "running"}

    def _build_payload_messages(
        self,
        messages: list[dict[str, Any]],
        inject_cantonese_prompt: bool,
        memory_block: str,
    ) -> tuple[list[dict[str, Any]], bool, str]:
        user_name = get_user_display_name(self._cfg)
        is_first_turn = not any(m.get("role") == "assistant" for m in messages)
        sys_prompt = _build_cantonese_system_prompt(is_first_turn, user_name=user_name)
        if inject_cantonese_prompt and memory_block:
            sys_prompt = sys_prompt + "\n\n" + memory_block
        payload_msgs = list(messages)
        if inject_cantonese_prompt:
            if not payload_msgs or payload_msgs[0].get("role") != "system":
                payload_msgs.insert(0, {"role": "system", "content": sys_prompt})
            else:
                payload_msgs[0] = {
                    **payload_msgs[0],
                    "content": sys_prompt + "\n" + str(payload_msgs[0].get("content", "")),
                }
        return payload_msgs, is_first_turn, user_name

    async def chat_completion(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float = 0.4,
        max_tokens: int = 1024,
        inject_cantonese_prompt: bool = True,
        web_bridge: Any = None,
        override_model_id: str | None = None,
        memory_block: str = "",
        local_only: bool = False,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        model = self._describe_remote_model(override_model_id) if override_model_id else self._active_model
        if not model:
            raise RuntimeError("目前未載入任何模型，請先於上方下拉選單選擇網上模型或本機模型。")

        payload_msgs, is_first_turn, user_name = self._build_payload_messages(
            messages, inject_cantonese_prompt, memory_block
        )

        from myjarvis.jarvis_desktop.privacy import get_privacy_mode, is_local_only, log_cloud_call, redact_messages, redact_text

        effective_local_only = bool(local_only) or is_local_only(self._cfg)

        src = model.get("source")
        if src == "web_bridge":
            if web_bridge is None:
                raise RuntimeError("Chrome 橋接服務未就緒")
            provider = str(model.get("provider", "gemini"))
            mode = "strict" if effective_local_only else get_privacy_mode(self._cfg)
            if mode == "strict":
                log_cloud_call(f"web-bridge:{provider}", str(model.get("name", provider)), len(payload_msgs), 0, blocked=True, mode=mode)
                raise RuntimeError(f"私隱模式為「純本機」，已封鎖網上模型「{model.get('name', provider)}」。請改選本機模型，或到 設定 › 私隱與安全 切換模式。")
            last_user = _extract_last_user_text(messages)
            mem_prefix = f"{memory_block}\n\n" if (inject_cantonese_prompt and memory_block) else ""
            if inject_cantonese_prompt:
                prefix = (
                    "請以簡短繁體中文（香港廣東話，2至3句重點回覆）回答；如有數據可附圖表或表格："
                    if is_first_turn
                    else "直接自然簡短繁體中文（香港廣東話）回答，無須再重複稱呼名字："
                )
                full_prompt = f"{mem_prefix}{prefix}{last_user}"
            else:
                full_prompt = f"{mem_prefix}{last_user}"
            redactions = 0
            if mode == "guarded":
                full_prompt, redactions = redact_text(full_prompt)
            log_cloud_call(f"web-bridge:{provider}", str(model.get("name", provider)), len(payload_msgs), redactions, mode=mode)
            bridge_res = await web_bridge.ask(provider, full_prompt)
            out_txt = self.to_traditional_hk(bridge_res["reply"])
            if not is_first_turn:
                out_txt = _strip_redundant_name_prefix(out_txt, user_name)
            return {
                "choices": [{"message": {"role": "assistant", "content": out_txt}}],
                "raw_text": self.to_traditional_hk(bridge_res.get("raw_text", "")),
                "dom_visuals": bridge_res.get("visuals", []),
                "model_name": model.get("name"),
            }

        if src == "cloud":
            from myjarvis.jarvis_desktop.cloud_models import chat_with_cloud_provider

            mode = "strict" if effective_local_only else get_privacy_mode(self._cfg)
            if mode == "strict":
                log_cloud_call(str(model.get("id", "cloud")), str(model.get("name", "cloud")), len(payload_msgs), 0, blocked=True, mode=mode)
                raise RuntimeError(f"私隱模式為「純本機」，已封鎖網上模型「{model.get('name', 'cloud')}」。請改選本機模型，或到 設定 › 私隱與安全 切換模式。")
            redactions = 0
            if mode == "guarded":
                payload_msgs, redactions = redact_messages(payload_msgs)
            log_cloud_call(str(model.get("id", "cloud")), str(model.get("name", "cloud")), len(payload_msgs), redactions, mode=mode)
            if tools:
                from myjarvis.jarvis_desktop.cloud_models import chat_with_cloud_provider_tools

                data = await chat_with_cloud_provider_tools(
                    model["id"],
                    payload_msgs,
                    tools,
                    self._cfg,
                    tool_choice=tool_choice or "auto",
                )
                choices = data.get("choices") or []
                if choices and isinstance(choices[0].get("message"), dict):
                    raw = choices[0]["message"].get("content", "")
                    if isinstance(raw, str) and raw:
                        out_txt = self.to_traditional_hk(raw)
                        if not is_first_turn:
                            out_txt = _strip_redundant_name_prefix(out_txt, user_name)
                        choices[0]["message"]["content"] = out_txt
                return {**data, "model_name": model.get("name")}
            reply = await chat_with_cloud_provider(model["id"], payload_msgs, self._cfg)
            out_txt = self.to_traditional_hk(reply)
            if not is_first_turn:
                out_txt = _strip_redundant_name_prefix(out_txt, user_name)
            return {"choices": [{"message": {"role": "assistant", "content": out_txt}}], "model_name": model.get("name")}

        url = model["endpoint_url"]
        body: dict[str, Any] = {
            "model": model["api_model"],
            "messages": payload_msgs,
            "temperature": temperature,
            "max_tokens": max(max_tokens, 2048),
            "chat_template_kwargs": {"enable_thinking": False},
            "stream": False,
        }
        if tools:
            body["tools"] = tools
            if tool_choice is not None:
                body["tool_choice"] = tool_choice
        client, should_close = _get_local_http_client(120.0)
        try:
            r = await client.post(url, json=body)
            if r.status_code != 200:
                raise RuntimeError(f"本機模型推論失敗（HTTP {r.status_code}）：{r.text[:300]}")
            data = r.json()
        finally:
            if should_close:
                await client.aclose()

        choices = data.get("choices") or []
        if choices and isinstance(choices[0].get("message"), dict):
            msg_obj = choices[0]["message"]
            raw = msg_obj.get("content", "")
            if (not isinstance(raw, str) or not raw.strip()) and isinstance(msg_obj.get("reasoning_content"), str):
                raw = msg_obj["reasoning_content"]
            if isinstance(raw, str) and raw:
                out_txt = self.to_traditional_hk(raw)
                if not is_first_turn:
                    out_txt = _strip_redundant_name_prefix(out_txt, user_name)
                msg_obj["content"] = out_txt
        return data

    def list_fallback_candidates(
        self,
        *,
        exclude_id: str | None = None,
        web_bridge_status: dict[str, Any] | None = None,
        privacy_mode: str = "guarded",
        require_vision: bool = False,
    ) -> list[dict[str, Any]]:
        from myjarvis.jarvis_desktop.privacy import is_local_only

        eff_privacy = "strict" if is_local_only(self._cfg) else privacy_mode
        listing = self.list_models(web_bridge_status)
        out: list[dict[str, Any]] = []
        for m in listing.get("models", []):
            if m.get("id") == exclude_id:
                continue
            if m.get("status") not in ("downloaded", "running"):
                continue
            if require_vision and not m.get("supports_vision"):
                continue
            src = m.get("source")
            if eff_privacy == "strict" and src in ("cloud", "web_bridge"):
                continue
            if src == "web_bridge" and not m.get("bridge_online"):
                continue
            out.append({"id": m["id"], "name": m["name"], "source": src})
        return out[:6]

    async def stream_chat_completion(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float = 0.4,
        max_tokens: int = 1024,
        inject_cantonese_prompt: bool = True,
        web_bridge: Any = None,
        override_model_id: str | None = None,
        memory_block: str = "",
        local_only: bool = False,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        model = self._describe_remote_model(override_model_id) if override_model_id else self._active_model
        if not model:
            raise RuntimeError("目前未載入任何模型，請先於上方下拉選單選擇網上模型或本機模型。")

        payload_msgs, is_first_turn, user_name = self._build_payload_messages(
            messages, inject_cantonese_prompt, memory_block
        )

        from myjarvis.jarvis_desktop.privacy import get_privacy_mode, is_local_only, log_cloud_call, redact_messages, redact_text

        effective_local_only = bool(local_only) or is_local_only(self._cfg)

        src = model.get("source")
        if src == "web_bridge":
            if web_bridge is None:
                raise RuntimeError("Chrome 橋接服務未就緒")
            provider = str(model.get("provider", "gemini"))
            mode = "strict" if effective_local_only else get_privacy_mode(self._cfg)
            if mode == "strict":
                log_cloud_call(f"web-bridge:{provider}", str(model.get("name", provider)), len(payload_msgs), 0, blocked=True, mode=mode)
                raise RuntimeError(f"私隱模式為「純本機」，已封鎖網上模型「{model.get('name', provider)}」。請改選本機模型，或到 設定 › 私隱與安全 切換模式。")
            last_user = _extract_last_user_text(messages)
            mem_prefix = f"{memory_block}\n\n" if (inject_cantonese_prompt and memory_block) else ""
            if inject_cantonese_prompt:
                prefix = (
                    "請以簡短繁體中文（香港廣東話，2至3句重點回覆）回答；如有數據可附圖表或表格："
                    if is_first_turn
                    else "直接自然簡短繁體中文（香港廣東話）回答，無須再重複稱呼名字："
                )
                full_prompt = f"{mem_prefix}{prefix}{last_user}"
            else:
                full_prompt = f"{mem_prefix}{last_user}"
            redactions = 0
            if mode == "guarded":
                full_prompt, redactions = redact_text(full_prompt)
            log_cloud_call(f"web-bridge:{provider}", str(model.get("name", provider)), len(payload_msgs), redactions, mode=mode)
            bridge_res = await web_bridge.ask(provider, full_prompt)
            out_txt = self.to_traditional_hk(bridge_res["reply"])
            if not is_first_turn:
                out_txt = _strip_redundant_name_prefix(out_txt, user_name)
            if out_txt:
                yield {"type": "delta", "text": out_txt}
            yield {
                "type": "meta",
                "model_name": model.get("name"),
                "raw_text": self.to_traditional_hk(bridge_res.get("raw_text", "")),
                "dom_visuals": bridge_res.get("visuals", []),
            }
            return

        stream_conv = StreamingHKConverter(
            self._converter,
            strip_name="" if is_first_turn else user_name,
        )

        if src == "cloud":
            from myjarvis.jarvis_desktop.cloud_models import stream_cloud_provider_events, stream_cloud_provider_openai

            mode = "strict" if effective_local_only else get_privacy_mode(self._cfg)
            if mode == "strict":
                log_cloud_call(str(model.get("id", "cloud")), str(model.get("name", "cloud")), len(payload_msgs), 0, blocked=True, mode=mode)
                raise RuntimeError(f"私隱模式為「純本機」，已封鎖網上模型「{model.get('name', 'cloud')}」。請改選本機模型，或到 設定 › 私隱與安全 切換模式。")
            redactions = 0
            if mode == "guarded":
                payload_msgs, redactions = redact_messages(payload_msgs)
            log_cloud_call(str(model.get("id", "cloud")), str(model.get("name", "cloud")), len(payload_msgs), redactions, mode=mode)
            if tools is not None:
                async for chunk in stream_cloud_provider_openai(model["id"], payload_msgs, self._cfg, tools=tools, tool_choice=tool_choice):
                    out_piece = stream_conv.feed(chunk)
                    if out_piece:
                        yield {"type": "delta", "text": out_piece}
            else:
                async for ev in stream_cloud_provider_events(model["id"], payload_msgs, self._cfg):
                    if ev.get("type") == "thought" and ev.get("text"):
                        yield {"type": "thought", "text": ev["text"]}
                    elif ev.get("text"):
                        out_piece = stream_conv.feed(ev["text"])
                        if out_piece:
                            yield {"type": "delta", "text": out_piece}
            tail = stream_conv.flush()
            if tail:
                yield {"type": "delta", "text": tail}
            yield {"type": "meta", "model_name": model.get("name"), "raw_text": "", "dom_visuals": []}
            return

        url = model["endpoint_url"]
        body: dict[str, Any] = {
            "model": model["api_model"],
            "messages": payload_msgs,
            "temperature": temperature,
            "max_tokens": max(max_tokens, 2048),
            "chat_template_kwargs": {"enable_thinking": False},
            "stream": True,
        }
        if tools:
            body["tools"] = tools
            if tool_choice is not None:
                body["tool_choice"] = tool_choice
        yielded_content = False
        reasoning_buf: list[str] = []
        client, should_close = _get_local_http_client(120.0)
        try:
            async with client.stream("POST", url, json=body) as r:
                if r.status_code != 200:
                    err_bytes = await r.aread()
                    raise RuntimeError(f"本機模型推論失敗（HTTP {r.status_code}）：{err_bytes.decode('utf-8', 'ignore')[:300]}")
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
                        delta = delta_obj.get("content")
                        if delta:
                            out_piece = stream_conv.feed(str(delta))
                            if out_piece:
                                yielded_content = True
                                yield {"type": "delta", "text": out_piece}
                        elif delta_obj.get("reasoning_content"):
                            rc_txt = str(delta_obj["reasoning_content"])
                            reasoning_buf.append(rc_txt)
                            yield {"type": "thought", "text": rc_txt}
                    except Exception:
                        continue
        finally:
            if should_close:
                await client.aclose()
        tail = stream_conv.flush()
        if tail:
            yielded_content = True
            yield {"type": "delta", "text": tail}
        if not yielded_content and reasoning_buf:
            fb_txt = self.to_traditional_hk("".join(reasoning_buf).strip())
            if not is_first_turn:
                fb_txt = _strip_redundant_name_prefix(fb_txt, user_name)
            if fb_txt:
                yield {"type": "delta", "text": fb_txt}
        yield {"type": "meta", "model_name": model.get("name"), "raw_text": "", "dom_visuals": []}
