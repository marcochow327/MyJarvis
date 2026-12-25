"""本機喚醒詞「Jarvis」比對模組（基於 SenseVoiceSmall 離線聽寫，0 VRAM）。"""

from __future__ import annotations

import re
from typing import Any

DEFAULT_WAKE_WORD = "Jarvis"

_ASCII_VARIANTS = {
    "jarvis", "javis", "jevis", "jervis", "jerviis", "jervus",
    "jarvus", "javus", "jvus", "jarves", "jarviz", "jarvs",
    "garvis", "charvis", "chavis", "jabis", "jabvis", "jarv",
    "javes", "gevis", "gervis",
}
_CJK_VARIANTS = (
    "賈維斯",
    "查維斯",
    "渣維斯",
    "嘉維斯",
    "加維斯",
    "炸維斯",
    "扎維斯",
    "賈偉斯",
    "啟動",
    "我想問",
    "開咪",
    "開麥",
)
_CJK_RE = re.compile(
    r"(?:^|[\s，,。！？!?])(?:喂|哎|嗨|哈囉|你好|hey|hi|ok|okay)?"
    r"\s*(賈維斯|查維斯|渣維斯|嘉維斯|加維斯|炸維斯|扎維斯|賈偉斯|啟動|我想問|開咪|開麥)",
    re.I,
)
_GREETING_RE = re.compile(
    r"[\s，,。！？!?]*(?:hey|hi|he|h|ok|okay|yo|hello|喂|哎|嗨|哈囉|你好)[\s，,。！？!?]*",
    re.I,
)
_FILLER_CHARS = {"", "啊", "呀", "呢", "嗯", "哦", "欸", "喂", "哎"}


def _levenshtein(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a):
        curr = [i + 1]
        for j, cb in enumerate(b):
            curr.append(min(prev[j + 1] + 1, curr[j] + 1, prev[j] + (ca != cb)))
        prev = curr
    return prev[-1]


def _is_wake_token(token: str, target: str) -> bool:
    tok = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff]", "", token).lower()
    if not tok:
        return False
    if tok == target.lower() or tok in _ASCII_VARIANTS or tok in _CJK_VARIANTS:
        return True
    if target.lower() == "jarvis":
        if (
            re.fullmatch(r"[jg][a-z]{3,8}", tok)
            and "v" in tok
            and _levenshtein(tok, "jarvis") <= 2
        ):
            return True
    return False


def _clean_command(raw: str) -> str:
    cmd = re.sub(r"^[\s，,。！？!?:：、\-]+|[\s，,。！？!?:：、\-]+$", "", raw).strip()
    if len(cmd) <= 1 and cmd in _FILLER_CHARS:
        return ""
    return cmd


def match_wake_word(text: str, wake_word: str = DEFAULT_WAKE_WORD) -> dict[str, Any]:
    raw = (text or "").strip()
    if not raw:
        return {"matched": False, "command": "", "matched_token": "", "raw_text": text}

    m_cjk = _CJK_RE.search(raw)
    if m_cjk:
        remainder = raw[: m_cjk.start()] + " " + raw[m_cjk.end() :]
        return {
            "matched": True,
            "command": _clean_command(remainder),
            "matched_token": m_cjk.group(1),
            "raw_text": text,
        }

    for m in re.finditer(r"[A-Za-z]+", raw):
        tok = m.group(0)
        if _is_wake_token(tok, wake_word):
            prefix = raw[: m.start()]
            if _GREETING_RE.fullmatch(prefix):
                remainder = raw[m.end() :]
            else:
                remainder = prefix + " " + raw[m.end() :]
            return {
                "matched": True,
                "command": _clean_command(remainder),
                "matched_token": tok,
                "raw_text": text,
            }

    return {"matched": False, "command": "", "matched_token": "", "raw_text": text}


def check_audio_gate(samples: Any, sample_rate: int = 16000) -> tuple[bool, float]:
    """快速能量與時長閘門（<1ms），過濾靜音或極短雜訊。"""
    import numpy as np

    arr = np.asarray(samples, dtype=np.float32)
    if arr.ndim > 1:
        arr = arr.mean(axis=1)
    dur_s = len(arr) / float(max(1, sample_rate))
    if dur_s < 0.15:
        return False, dur_s
    rms = float(np.sqrt(np.mean(arr * arr))) if len(arr) > 0 else 0.0
    if rms < 0.004:
        return False, dur_s
    return True, dur_s


class WakeWordPreFilter:
    """sherpa-onnx KeywordSpotter 輕量 KWS 預篩選（0 VRAM、CPU ~15ms）。"""

    def __init__(self, cfg: dict[str, Any] | None = None) -> None:
        from myjarvis.jarvis_desktop.config import detect_default_models_dir, load_config, resolve_path

        self._cfg = cfg or load_config()
        default_kws = detect_default_models_dir(self._cfg) / "speech" / "sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01"
        raw_dir = self._cfg.get("stt", {}).get("kws_model_dir", str(default_kws))
        self.model_dir = resolve_path(raw_dir)
        self._lock = __import__("threading").Lock()
        self._kws: Any = None
        self._last_error: str = ""

    def _paths(self) -> tuple[Any, Any, Any, Any, Any]:
        d = self.model_dir
        return (
            d / "tokens.txt",
            d / "encoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx",
            d / "decoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx",
            d / "joiner-epoch-12-avg-2-chunk-16-left-64.int8.onnx",
            d / "jarvis_keywords.txt",
        )

    def status(self) -> dict[str, Any]:
        tok, enc, dec, joi, kw = self._paths()
        ready = all(p.is_file() for p in (tok, enc, dec, joi, kw))
        return {
            "ready": ready and not self._last_error,
            "model_dir": str(self.model_dir),
            "error": self._last_error or ("" if ready else f"缺少 KWS 模型檔：{self.model_dir}"),
        }

    def _ensure_loaded(self) -> None:
        if self._kws is not None:
            return
        with self._lock:
            if self._kws is not None:
                return
            import sherpa_onnx

            tok, enc, dec, joi, kw = self._paths()
            if not all(p.is_file() for p in (tok, enc, dec, joi, kw)):
                raise FileNotFoundError(f"KWS 模型未就緒：{self.model_dir}")
            self._kws = sherpa_onnx.KeywordSpotter(
                tokens=str(tok),
                encoder=str(enc),
                decoder=str(dec),
                joiner=str(joi),
                num_threads=2,
                keywords_file=str(kw),
                provider="cpu",
            )
            self._last_error = ""

    def spot_jarvis(self, samples: Any, sample_rate: int = 16000) -> str:
        self._ensure_loaded()
        import numpy as np

        arr = np.asarray(samples, dtype=np.float32)
        if arr.ndim > 1:
            arr = arr.mean(axis=1)
        with self._lock:
            st = self._kws.create_stream()
            st.accept_waveform(sample_rate, arr)
            st.input_finished()
            while self._kws.is_ready(st):
                self._kws.decode_stream(st)
                res = self._kws.get_result(st)
                if res:
                    return str(res).strip()
        return ""
