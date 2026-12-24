"""CosyVoice 廣東話本機 TTS Adapter（支援 RTX 3060 CUDA + 本機即時粵語 zh-HK SAPI5 雙引擎）。"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from ultron.jarvis_desktop.config import load_config, load_state, resolve_path, save_state

_SAPI_LOCK = threading.Lock()
_SAPI_CACHE: tuple[bool, str] | None = None


def _prepare_spoken_text(text: str, max_chars: int = 180) -> str:
    """清理 Markdown、網址與 Google 標籤，並精簡為適合粵語朗讀的短句。"""
    t = re.sub(r"```[\s\S]*?```", " ", text or "")
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"(?:^|\s)Google(?:\s*天氣|\s*天气)?\s*$", " ", t, flags=re.IGNORECASE | re.MULTILINE)
    t = re.sub(r"[#*_`~>|]", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= max_chars:
        return t
    cut = t[:max_chars]
    for sep in ("。", "！", "？", "!", "?", "；", ";"):
        idx = cut.rfind(sep)
        if idx >= 30:
            return cut[: idx + 1].strip()
    return cut.strip() + "。"


def _has_local_hk_sapi() -> tuple[bool, str]:
    """檢查 Windows 本機是否安裝香港粵語 (Language == C04) SAPI5 語音（絕不用普通話冒充）。"""
    global _SAPI_CACHE
    if _SAPI_CACHE is not None:
        return _SAPI_CACHE
    if os.name != "nt":
        _SAPI_CACHE = (False, "")
        return _SAPI_CACHE
    try:
        import comtypes
        import comtypes.client

        comtypes.CoInitialize()
        try:
            voice = comtypes.client.CreateObject("SAPI.SpVoice")
            tokens = voice.GetVoices()
            for i in range(tokens.Count):
                tok = tokens.Item(i)
                desc = str(tok.GetDescription() or "")
                lang = str(tok.GetAttribute("Language") or "").upper()
                if lang == "C04" or "HongKong" in desc or "Hong Kong" in desc or "Tracy" in desc or "Danny" in desc:
                    _SAPI_CACHE = (True, desc)
                    return _SAPI_CACHE
        finally:
            comtypes.CoUninitialize()
    except Exception:
        pass
    _SAPI_CACHE = (False, "")
    return _SAPI_CACHE


def _synthesize_local_hk_sapi(text: str) -> bytes:
    """使用 Windows 本機離線香港粵語 SAPI5 (C04) 合成 WAV。"""
    import comtypes
    import comtypes.client

    with _SAPI_LOCK:
        comtypes.CoInitialize()
        tmp_path = ""
        try:
            voice = comtypes.client.CreateObject("SAPI.SpVoice")
            tokens = voice.GetVoices()
            hk_tok = None
            for i in range(tokens.Count):
                tok = tokens.Item(i)
                desc = str(tok.GetDescription() or "")
                lang = str(tok.GetAttribute("Language") or "").upper()
                if lang == "C04" or "HongKong" in desc or "Hong Kong" in desc or "Tracy" in desc or "Danny" in desc:
                    hk_tok = tok
                    break
            if hk_tok is None:
                raise RuntimeError("找不到本機香港粵語 (zh-HK / C04) SAPI 語音")

            voice.Voice = hk_tok
            voice.Rate = 1
            stream = comtypes.client.CreateObject("SAPI.SpFileStream")
            fd, tmp_path = tempfile.mkstemp(suffix=".wav")
            os.close(fd)
            stream.Open(tmp_path, 3)
            voice.AudioOutputStream = stream
            voice.Speak(text)
            stream.Close()
            return Path(tmp_path).read_bytes()
        finally:
            if tmp_path and os.path.isfile(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            comtypes.CoUninitialize()


class CosyVoiceTTSAdapter:
    def __init__(self, cfg: dict[str, Any] | None = None) -> None:
        self._cfg = cfg or load_config()
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._last_error: str = ""

    def _tts_cfg(self) -> dict[str, Any]:
        return self._cfg.get("tts", {})

    def _worker_url(self) -> str:
        t = self._tts_cfg()
        host = t.get("worker_host", "127.0.0.1")
        port = int(t.get("worker_port", 8788))
        return f"http://{host}:{port}"

    def _paths(self) -> tuple[Path, Path, Path, Path]:
        t = self._tts_cfg()
        py = resolve_path(t.get("python_exe", "E:/AI-Models/speech/cosyvoice-venv/Scripts/python.exe"))
        repo = resolve_path(t.get("repo_dir", "E:/AI-Models/speech/CosyVoice"))
        model = resolve_path(t.get("model_dir", "E:/AI-Models/speech/CosyVoice2-0.5B"))
        prompt = resolve_path(
            t.get(
                "prompt_wav",
                "E:/AI-Models/speech/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09/test_wavs/yue.wav",
            )
        )
        return py, repo, model, prompt

    def get_mode(self) -> str:
        mode = str(load_state(self._cfg).get("tts_mode", "auto")).lower()
        return mode if mode in ("auto", "sapi_hk", "cosyvoice") else "auto"

    def set_mode(self, mode: str) -> str:
        clean = mode if mode in ("auto", "sapi_hk", "cosyvoice") else "auto"
        save_state({"tts_mode": clean}, self._cfg)
        return clean

    def _worker_health(self) -> dict[str, Any] | None:
        try:
            r = httpx.get(f"{self._worker_url()}/health", timeout=1.2)
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
        return None

    def status(self) -> dict[str, Any]:
        mode = self.get_mode()
        sapi_ok, sapi_name = _has_local_hk_sapi()
        py, repo, model, prompt = self._paths()
        cosy_files_ok = py.is_file() and repo.is_dir() and model.is_dir() and any(model.iterdir()) and prompt.is_file()

        health = self._worker_health() if cosy_files_ok else None
        cosy_ready = bool(health and health.get("ready"))
        cosy_loading = bool(health and health.get("loading", False))
        cosy_device = str((health or {}).get("device", ""))
        cosy_err = str((health or {}).get("error", "") or self._last_error)

        if mode == "sapi_hk":
            return {
                "ready": sapi_ok,
                "loading": False,
                "mode": "voice" if sapi_ok else "text_only",
                "engine": "sapi_hk",
                "tts_mode": mode,
                "cantonese_supported": True,
                "worker_running": health is not None,
                "device": "local-zh-HK",
                "sapi_hk_available": sapi_ok,
                "sapi_hk_voice": sapi_name,
                "cosyvoice_ready": cosy_ready,
                "cosyvoice_device": cosy_device,
                "error": "" if sapi_ok else "找不到本機香港粵語 (zh-HK) SAPI 語音",
            }

        if mode == "cosyvoice":
            return {
                "ready": cosy_ready,
                "loading": cosy_loading,
                "mode": "voice" if cosy_ready else "text_only",
                "engine": "cosyvoice",
                "tts_mode": mode,
                "cantonese_supported": True,
                "worker_running": health is not None,
                "device": cosy_device,
                "sapi_hk_available": sapi_ok,
                "sapi_hk_voice": sapi_name,
                "cosyvoice_ready": cosy_ready,
                "cosyvoice_device": cosy_device,
                "error": "" if cosy_ready else (cosy_err or ("CosyVoice2 載入中..." if cosy_loading else "CosyVoice2 尚未就緒")),
            }

        # mode == "auto": CosyVoice2 GPU 優先，載入中或 CPU 過慢時無縫使用本機即時粵語
        if cosy_ready and cosy_device == "cuda":
            return {
                "ready": True,
                "loading": False,
                "mode": "voice",
                "engine": "cosyvoice",
                "tts_mode": mode,
                "cantonese_supported": True,
                "worker_running": True,
                "device": "cuda",
                "sapi_hk_available": sapi_ok,
                "sapi_hk_voice": sapi_name,
                "cosyvoice_ready": True,
                "cosyvoice_device": "cuda",
                "error": "",
            }

        if sapi_ok:
            return {
                "ready": True,
                "loading": cosy_loading,
                "mode": "voice",
                "engine": "sapi_hk",
                "tts_mode": mode,
                "cantonese_supported": True,
                "worker_running": health is not None,
                "device": "local-zh-HK",
                "sapi_hk_available": True,
                "sapi_hk_voice": sapi_name,
                "cosyvoice_ready": cosy_ready,
                "cosyvoice_device": cosy_device,
                "error": "",
            }

        return {
            "ready": cosy_ready,
            "loading": cosy_loading,
            "mode": "voice" if cosy_ready else "text_only",
            "engine": "cosyvoice",
            "tts_mode": mode,
            "cantonese_supported": True,
            "worker_running": health is not None,
            "device": cosy_device,
            "sapi_hk_available": False,
            "sapi_hk_voice": "",
            "cosyvoice_ready": cosy_ready,
            "cosyvoice_device": cosy_device,
            "error": cosy_err or "CosyVoice 語音服務尚未啟動（文字模式）",
        }

    def ensure_started(self, timeout_s: float = 90.0) -> dict[str, Any]:
        st = self.status()
        if st.get("worker_running"):
            return st

        py, repo, model, prompt = self._paths()
        if not (py.is_file() and repo.is_dir() and model.is_dir() and prompt.is_file()):
            return st

        with self._lock:
            if self._worker_health() is not None:
                return self.status()

            t = self._tts_cfg()
            worker_script = Path(__file__).resolve().with_name("cosyvoice_worker.py")
            cmd = [
                str(py),
                str(worker_script),
                "--host",
                str(t.get("worker_host", "127.0.0.1")),
                "--port",
                str(int(t.get("worker_port", 8788))),
                "--repo-dir",
                str(repo),
                "--model-dir",
                str(model),
                "--prompt-wav",
                str(prompt),
                "--prompt-text",
                str(t.get("prompt_text", "")),
                "--instruct-text",
                str(t.get("instruct_text", "用粵語說這句話")),
                "--device",
                str(t.get("device", "auto")),
            ]
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                creationflags=flags,
            )

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._proc and self._proc.poll() is not None:
                err = (self._proc.stderr.read() if self._proc.stderr else "").strip()
                self._last_error = f"CosyVoice worker 啟動失敗：{err[-400:]}" if err else "CosyVoice worker 異常結束"
                return self.status()
            data = self._worker_health()
            if data is not None and not data.get("loading", False):
                if data.get("error"):
                    self._last_error = data["error"]
                return self.status()
            time.sleep(0.8)

        self._last_error = "CosyVoice worker 啟動逾時"
        return self.status()

    def synthesize(self, text: str) -> tuple[bytes | None, dict[str, Any]]:
        clean = _prepare_spoken_text(text, max_chars=180)
        if not clean:
            return None, self.status()

        mode = self.get_mode()
        sapi_ok, _ = _has_local_hk_sapi()

        if mode == "sapi_hk":
            if not sapi_ok:
                return None, self.status()
            wav = _synthesize_local_hk_sapi(clean)
            return wav, {"ready": True, "mode": "voice", "engine": "sapi_hk", "device": "local-zh-HK", "error": ""}

        health = self._worker_health()
        cosy_ready = bool(health and health.get("ready"))
        cosy_device = str((health or {}).get("device", ""))

        if cosy_ready and (cosy_device == "cuda" or mode == "cosyvoice"):
            try:
                r = httpx.post(
                    f"{self._worker_url()}/synthesize",
                    json={"text": clean},
                    timeout=20.0,
                )
                if r.status_code == 200 and len(r.content) > 100:
                    return r.content, {
                        "ready": True,
                        "mode": "voice",
                        "engine": "cosyvoice",
                        "device": cosy_device,
                        "error": "",
                    }
            except Exception as exc:
                self._last_error = str(exc)

        if mode == "auto" and sapi_ok:
            wav = _synthesize_local_hk_sapi(clean)
            return wav, {"ready": True, "mode": "voice", "engine": "sapi_hk", "device": "local-zh-HK", "error": ""}

        return None, self.status()

    def stop(self) -> None:
        with self._lock:
            if self._proc and self._proc.poll() is None:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
            self._proc = None
