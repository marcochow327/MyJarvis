"""廣東話多引擎 TTS Adapter（Edge Neural 粵語 + Gemini 3.8 TTS + CosyVoice2 GPU + 本機 SAPI5 zh-HK）。"""

from __future__ import annotations

import asyncio
import base64
import concurrent.futures
import os
import re
import subprocess
import tempfile
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

import httpx

from myjarvis.jarvis_desktop.config import detect_default_models_dir, load_config, load_state, resolve_path, save_state

_SAPI_LOCK = threading.Lock()
_SAPI_CACHE: tuple[bool, str] | None = None
_EDGE_CACHE: bool | None = None

_VALID_MODES = ("auto", "edge_hk", "gemini_tts", "cosyvoice", "sapi_hk")
_KEYS_PATH = Path.home() / ".openjarvis" / "cloud-keys.env"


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


def _has_edge_tts() -> bool:
    global _EDGE_CACHE
    if _EDGE_CACHE is not None:
        return _EDGE_CACHE
    try:
        import edge_tts  # noqa: F401

        _EDGE_CACHE = True
    except Exception:
        _EDGE_CACHE = False
    return _EDGE_CACHE


def _synthesize_edge_hk(text: str, voice: str = "zh-HK-WanLungNeural") -> bytes:
    import edge_tts

    async def _run() -> bytes:
        comm = edge_tts.Communicate(text, voice=voice)
        buf = bytearray()
        async for ch in comm.stream():
            if ch.get("type") == "audio" and ch.get("data"):
                buf.extend(ch["data"])
        return bytes(buf)

    try:
        asyncio.get_running_loop()
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(lambda: asyncio.run(_run())).result(timeout=15.0)
    except RuntimeError:
        return asyncio.run(_run())


def _read_gemini_key() -> str:
    from myjarvis.jarvis_desktop.cloud_models import get_api_key

    return get_api_key("GEMINI_API_KEY")


def _synthesize_gemini_tts(text: str, voice: str = "Charon") -> tuple[bytes, str]:
    key = _read_gemini_key()
    if not key:
        raise RuntimeError("尚未設定 GEMINI_API_KEY")
    r = httpx.post(
        "https://generativelanguage.googleapis.com/v1beta/interactions",
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        json={
            "model": "gemini-3.8-flash-lite-tts",
            "input": [
                {
                    "type": "user_input",
                    "content": [
                        {
                            "type": "text",
                            "text": text,
                            "annotations": [
                                {
                                    "type": "speech_metadata",
                                    "style": "calm, intelligent Hong Kong Cantonese Jarvis assistant, natural conversational Cantonese",
                                }
                            ],
                        }
                    ],
                }
            ],
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": voice}]},
            "store": False,
        },
        timeout=25.0,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Gemini TTS 失敗（HTTP {r.status_code}）：{r.text[:250]}")
    data = r.json()
    for step in data.get("steps") or []:
        if step.get("type") == "model_output":
            for c in step.get("content") or []:
                if c.get("type") == "audio" and c.get("data"):
                    return base64.b64decode(c["data"]), str(c.get("mime_type") or "audio/wav")
    raise RuntimeError("Gemini TTS 未回傳音訊資料")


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


def _synthesize_local_hk_sapi(text: str, voice_pref: str = "Danny") -> bytes:
    """使用 Windows 本機離線香港粵語 OneCore/SAPI5 (C04) 合成 WAV。"""
    import comtypes
    import comtypes.client

    with _SAPI_LOCK:
        comtypes.CoInitialize()
        tmp_path = ""
        try:
            voice = comtypes.client.CreateObject("SAPI.SpVoice")
            hk_tokens = []
            try:
                cat = comtypes.client.CreateObject("SAPI.SpObjectTokenCategory")
                cat.SetId(r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices", False)
                oc_tokens = cat.EnumerateTokens()
                for i in range(oc_tokens.Count):
                    tok = oc_tokens.Item(i)
                    desc = str(tok.GetDescription() or "")
                    lang = str(tok.GetAttribute("Language") or "").upper()
                    if lang == "C04" or "HongKong" in desc or "Hong Kong" in desc:
                        hk_tokens.append((desc, tok))
            except Exception:
                pass

            sapi_tokens = voice.GetVoices()
            for i in range(sapi_tokens.Count):
                tok = sapi_tokens.Item(i)
                desc = str(tok.GetDescription() or "")
                lang = str(tok.GetAttribute("Language") or "").upper()
                if lang == "C04" or "HongKong" in desc or "Hong Kong" in desc or "Tracy" in desc or "Danny" in desc:
                    hk_tokens.append((desc, tok))

            if not hk_tokens:
                raise RuntimeError("找不到本機香港粵語 (zh-HK / C04) SAPI 語音")

            pref = (voice_pref or "Danny").lower()
            hk_tok = hk_tokens[0][1]
            for desc, tok in hk_tokens:
                if pref in desc.lower():
                    hk_tok = tok
                    break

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


def _drain_pipe(stream: Any, buf: deque[str]) -> None:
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


class CosyVoiceTTSAdapter:
    def __init__(self, cfg: dict[str, Any] | None = None) -> None:
        self._cfg = cfg or load_config()
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._last_error: str = ""
        self._stderr_lines: deque[str] = deque(maxlen=200)
        self._stderr_thread: threading.Thread | None = None

    def _tts_cfg(self) -> dict[str, Any]:
        return self._cfg.get("tts", {})

    def _worker_url(self) -> str:
        t = self._tts_cfg()
        host = t.get("worker_host", "127.0.0.1")
        port = int(t.get("worker_port", 8788))
        return f"http://{host}:{port}"

    def _paths(self) -> tuple[Path, Path, Path, Path]:
        t = self._tts_cfg()
        models_root = detect_default_models_dir(self._cfg) / "speech"
        py = resolve_path(t.get("python_exe", str(models_root / "cosyvoice-venv" / "Scripts" / "python.exe")))
        repo = resolve_path(t.get("repo_dir", str(models_root / "CosyVoice")))
        model = resolve_path(t.get("model_dir", str(models_root / "CosyVoice2-0.5B")))
        prompt = resolve_path(
            t.get(
                "prompt_wav",
                str(models_root / "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09" / "test_wavs" / "yue.wav"),
            )
        )
        return py, repo, model, prompt

    def get_mode(self) -> str:
        mode = str(load_state(self._cfg).get("tts_mode", "sapi_hk")).lower()
        return mode if mode in _VALID_MODES else "sapi_hk"

    def set_mode(self, mode: str) -> str:
        clean = mode if mode in _VALID_MODES else "auto"
        save_state({"tts_mode": clean}, self._cfg)
        return clean

    def get_edge_voice(self) -> str:
        return str(load_state(self._cfg).get("tts_edge_voice", "zh-HK-WanLungNeural"))

    def get_gemini_voice(self) -> str:
        return str(load_state(self._cfg).get("tts_gemini_voice", "Charon"))

    def get_sapi_voice(self) -> str:
        return str(load_state(self._cfg).get("tts_sapi_voice", "Danny"))

    def set_voices(
        self,
        *,
        edge_voice: str | None = None,
        gemini_voice: str | None = None,
        sapi_voice: str | None = None,
    ) -> None:
        patch: dict[str, Any] = {}
        if edge_voice:
            patch["tts_edge_voice"] = edge_voice.strip()
        if gemini_voice:
            patch["tts_gemini_voice"] = gemini_voice.strip()
        if sapi_voice:
            patch["tts_sapi_voice"] = sapi_voice.strip()
        if patch:
            save_state(patch, self._cfg)

    def _worker_health(self) -> dict[str, Any] | None:
        try:
            r = httpx.get(f"{self._worker_url()}/health", timeout=1.0)
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
        return None

    def status(self) -> dict[str, Any]:
        mode = self.get_mode()
        edge_ok = _has_edge_tts()
        edge_voice = self.get_edge_voice()
        gemini_ok = bool(_read_gemini_key())
        gemini_voice = self.get_gemini_voice()
        sapi_ok, sapi_name = _has_local_hk_sapi()

        py, repo, model, prompt = self._paths()
        cosy_files_ok = py.is_file() and repo.is_dir() and model.is_dir() and any(model.iterdir()) and prompt.is_file()
        health = self._worker_health() if cosy_files_ok else None
        cosy_ready = bool(health and health.get("ready"))
        cosy_loading = bool(health and health.get("loading", False))
        cosy_device = str((health or {}).get("device", ""))
        cosy_err = str((health or {}).get("error", "") or self._last_error)

        base = {
            "tts_mode": mode,
            "cantonese_supported": True,
            "worker_running": health is not None,
            "edge_hk_available": edge_ok,
            "edge_voice": edge_voice,
            "gemini_tts_available": gemini_ok,
            "gemini_voice": gemini_voice,
            "sapi_hk_available": sapi_ok,
            "sapi_hk_voice": sapi_name,
            "sapi_voice": self.get_sapi_voice(),
            "cosyvoice_ready": cosy_ready,
            "cosyvoice_device": cosy_device,
        }

        if mode == "edge_hk":
            return {
                **base,
                "ready": edge_ok,
                "loading": False,
                "mode": "voice" if edge_ok else "text_only",
                "engine": "edge_hk",
                "device": edge_voice,
                "error": "" if edge_ok else "未安裝 edge-tts",
            }
        if mode == "gemini_tts":
            return {
                **base,
                "ready": gemini_ok,
                "loading": False,
                "mode": "voice" if gemini_ok else "text_only",
                "engine": "gemini_tts",
                "device": gemini_voice,
                "error": "" if gemini_ok else "尚未設定 GEMINI_API_KEY",
            }
        if mode == "sapi_hk":
            return {
                **base,
                "ready": sapi_ok,
                "loading": False,
                "mode": "voice" if sapi_ok else "text_only",
                "engine": "sapi_hk",
                "device": "local-zh-HK",
                "error": "" if sapi_ok else "找不到本機香港粵語 (zh-HK) SAPI 語音",
            }
        if mode == "cosyvoice":
            return {
                **base,
                "ready": cosy_ready,
                "loading": cosy_loading,
                "mode": "voice" if cosy_ready else "text_only",
                "engine": "cosyvoice",
                "device": cosy_device,
                "error": "" if cosy_ready else (cosy_err or ("CosyVoice2 載入中..." if cosy_loading else "CosyVoice2 尚未就緒")),
            }

        # mode == "auto"
        if edge_ok:
            return {**base, "ready": True, "loading": False, "mode": "voice", "engine": "edge_hk", "device": edge_voice, "error": ""}
        if gemini_ok:
            return {**base, "ready": True, "loading": False, "mode": "voice", "engine": "gemini_tts", "device": gemini_voice, "error": ""}
        if cosy_ready:
            return {**base, "ready": True, "loading": False, "mode": "voice", "engine": "cosyvoice", "device": cosy_device, "error": ""}
        if sapi_ok:
            return {**base, "ready": True, "loading": cosy_loading, "mode": "voice", "engine": "sapi_hk", "device": "local-zh-HK", "error": ""}
        return {**base, "ready": False, "loading": cosy_loading, "mode": "text_only", "engine": "cosyvoice", "device": cosy_device, "error": cosy_err or "TTS 未就緒"}

    def ensure_started(self, timeout_s: float = 90.0) -> dict[str, Any]:
        if self._worker_health() is not None:
            return self.status()

        py, repo, model, prompt = self._paths()
        if not (py.is_file() and repo.is_dir() and model.is_dir() and prompt.is_file()):
            return self.status()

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
            self._stderr_lines.clear()
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                creationflags=flags,
            )
            threading.Thread(
                target=_drain_pipe,
                args=(self._proc.stdout, deque(maxlen=20)),
                daemon=True,
                name="cosyvoice-stdout-drain",
            ).start()
            self._stderr_thread = threading.Thread(
                target=_drain_pipe,
                args=(self._proc.stderr, self._stderr_lines),
                daemon=True,
                name="cosyvoice-stderr-drain",
            )
            self._stderr_thread.start()

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._proc and self._proc.poll() is not None:
                if self._stderr_thread is not None:
                    self._stderr_thread.join(timeout=0.5)
                err = "\n".join(self._stderr_lines).strip()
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

    def synthesize(self, text: str) -> tuple[bytes | None, str, dict[str, Any]]:
        clean = _prepare_spoken_text(text, max_chars=180)
        if not clean:
            return None, "audio/wav", self.status()

        from myjarvis.jarvis_desktop.privacy import get_privacy_mode

        privacy_mode = get_privacy_mode(self._cfg)
        mode = self.get_mode()
        edge_voice = self.get_edge_voice()
        gemini_voice = self.get_gemini_voice()

        if privacy_mode == "strict" and mode in ("edge_hk", "gemini_tts"):
            return None, "audio/wav", {
                **self.status(),
                "ready": False,
                "error": "純本機模式已封鎖網上語音引擎（Edge／Gemini），請改用 Windows 本機粵語或 CosyVoice2。",
            }

        try:
            if mode == "edge_hk":
                audio = _synthesize_edge_hk(clean, edge_voice)
                return audio, "audio/mpeg", self.status()

            if mode == "gemini_tts":
                audio, mime = _synthesize_gemini_tts(clean, gemini_voice)
                return audio, mime, self.status()

            if mode == "sapi_hk":
                audio = _synthesize_local_hk_sapi(clean, self.get_sapi_voice())
                return audio, "audio/wav", self.status()

            if mode == "cosyvoice":
                if self._worker_health() is None:
                    self.ensure_started(timeout_s=45.0)
                health = self._worker_health()
                if health and health.get("ready"):
                    r = httpx.post(f"{self._worker_url()}/synthesize", json={"text": clean}, timeout=25.0)
                    if r.status_code == 200 and len(r.content) > 100:
                        return r.content, "audio/wav", self.status()
                return None, "audio/wav", self.status()
        except Exception as exc:
            self._last_error = str(exc)
            return None, "audio/wav", {**self.status(), "ready": False, "error": str(exc)}

        # mode == "auto": Edge 粵語優先 -> Gemini 3.8 TTS -> CosyVoice2 GPU -> 本機 SAPI zh-HK
        if privacy_mode != "strict" and _has_edge_tts():
            try:
                audio = _synthesize_edge_hk(clean, edge_voice)
                if len(audio) > 1000:
                    return audio, "audio/mpeg", self.status()
            except Exception as exc:
                self._last_error = str(exc)

        if privacy_mode != "strict" and _read_gemini_key():
            try:
                audio, mime = _synthesize_gemini_tts(clean, gemini_voice)
                if len(audio) > 1000:
                    return audio, mime, self.status()
            except Exception as exc:
                self._last_error = str(exc)

        health = self._worker_health()
        if health and health.get("ready") and health.get("device") == "cuda":
            try:
                r = httpx.post(f"{self._worker_url()}/synthesize", json={"text": clean}, timeout=20.0)
                if r.status_code == 200 and len(r.content) > 100:
                    return r.content, "audio/wav", self.status()
            except Exception as exc:
                self._last_error = str(exc)

        sapi_ok, _ = _has_local_hk_sapi()
        if sapi_ok:
            audio = _synthesize_local_hk_sapi(clean, self.get_sapi_voice())
            return audio, "audio/wav", self.status()

        return None, "audio/wav", self.status()

    def stop(self) -> None:
        with self._lock:
            if self._proc and self._proc.poll() is None:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
            self._proc = None
