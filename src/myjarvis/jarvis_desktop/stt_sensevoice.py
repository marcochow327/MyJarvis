"""SenseVoiceSmall 本機廣東話聽寫（sherpa-onnx CPU 離線推論 + OpenCC 繁體轉換）。"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import numpy as np

from myjarvis.jarvis_desktop.config import detect_default_models_dir, load_config, resolve_path


class SenseVoiceSTT:
    """以 sherpa-onnx 執行 SenseVoiceSmall，預設強制語言為廣東話 (yue) 並輸出繁體中文。"""

    def __init__(self, cfg: dict[str, Any] | None = None) -> None:
        self._cfg = cfg or load_config()
        self._lock = threading.Lock()
        self._recognizer: Any = None
        self._converter: Any = None
        self._last_error: str = ""

    def _model_files(self) -> tuple[Path, Path]:
        stt_cfg = self._cfg.get("stt", {})
        default_dir = detect_default_models_dir(self._cfg) / "speech" / "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09"
        model_dir = resolve_path(stt_cfg.get("model_dir", str(default_dir)))
        model_path = model_dir / "model.int8.onnx"
        if not model_path.is_file():
            model_path = model_dir / "model.onnx"
        tokens_path = model_dir / "tokens.txt"
        return model_path, tokens_path

    def status(self) -> dict[str, Any]:
        model_path, tokens_path = self._model_files()
        ready = model_path.is_file() and tokens_path.is_file()
        err = ""
        if not ready:
            err = f"找不到 SenseVoiceSmall 模型檔：{model_path}"
        elif self._last_error:
            err = self._last_error
        return {
            "ready": ready and not self._last_error,
            "engine": "sensevoice-onnx",
            "language": self._cfg.get("stt", {}).get("language", "yue"),
            "model_path": str(model_path),
            "tokens_path": str(tokens_path),
            "error": err,
        }

    def _ensure_loaded(self) -> None:
        if self._recognizer is not None:
            return
        with self._lock:
            if self._recognizer is not None:
                return
            import opencc
            import sherpa_onnx

            model_path, tokens_path = self._model_files()
            if not model_path.is_file() or not tokens_path.is_file():
                raise FileNotFoundError(
                    f"SenseVoiceSmall 模型未就緒：缺少 {model_path} 或 {tokens_path}"
                )
            stt_cfg = self._cfg.get("stt", {})
            self._recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                model=str(model_path),
                tokens=str(tokens_path),
                num_threads=int(stt_cfg.get("num_threads", 4)),
                use_itn=bool(stt_cfg.get("use_itn", True)),
                language=str(stt_cfg.get("language", "yue")),
                debug=False,
                provider="cpu",
            )
            self._converter = opencc.OpenCC("s2hk")
            self._last_error = ""

    def transcribe_samples(self, samples: np.ndarray, sample_rate: int = 16000) -> dict[str, Any]:
        self._ensure_loaded()
        audio = np.asarray(samples, dtype=np.float32)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        if sample_rate != 16000 and len(audio) > 0:
            ratio = 16000.0 / float(sample_rate)
            new_len = max(1, int(round(len(audio) * ratio)))
            x_old = np.linspace(0.0, 1.0, num=len(audio), endpoint=False)
            x_new = np.linspace(0.0, 1.0, num=new_len, endpoint=False)
            audio = np.interp(x_new, x_old, audio).astype(np.float32)
            sample_rate = 16000

        with self._lock:
            stream = self._recognizer.create_stream()
            stream.accept_waveform(sample_rate, audio)
            self._recognizer.decode_stream(stream)
            raw_text = (stream.result.text or "").strip()
            lang = getattr(stream.result, "lang", "") or ""

        text_hk = self._converter.convert(raw_text) if raw_text else ""
        return {
            "text": text_hk,
            "raw_text": raw_text,
            "language": lang or self._cfg.get("stt", {}).get("language", "yue"),
        }

    def transcribe_wav_bytes(self, wav_bytes: bytes) -> dict[str, Any]:
        import io
        import soundfile as sf

        data, sr = sf.read(io.BytesIO(wav_bytes), dtype="float32")
        return self.transcribe_samples(data, sr)
