"""CosyVoice 獨立本機廣東話 TTS Worker（127.0.0.1:8788）。

運行於 E:/AI-Models/speech/cosyvoice-venv (Python 3.10)，避免與主程式 Python 3.13 衝突。
"""

from __future__ import annotations

import argparse
import io
import os
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

app = FastAPI(title="Jarvis CosyVoice Cantonese Worker")

_LOCK = threading.Lock()
_MODEL: Any = None
_STATE: dict[str, Any] = {
    "repo_dir": "",
    "model_dir": "",
    "prompt_wav": "",
    "prompt_text": "",
    "instruct_text": "用粵語說這句話",
    "device": "cpu",
    "loading": True,
    "ready": False,
    "error": "",
}


class SynthRequest(BaseModel):
    text: str
    instruct: str | None = None


def _pick_device(requested: str) -> str:
    if requested == "cpu":
        os.environ["CUDA_VISIBLE_DEVICES"] = ""
        return "cpu"
    if requested == "cuda":
        return "cuda"
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            text=True,
            timeout=2.0,
        ).strip()
        free_mib = int(float(out.splitlines()[0].strip()))
        if free_mib >= 3000:
            return "cuda"
    except Exception:
        pass
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    return "cpu"


def _load_model() -> None:
    global _MODEL
    with _LOCK:
        if _MODEL is not None:
            _STATE["loading"] = False
            _STATE["ready"] = True
            return
        _STATE["loading"] = True
        try:
            repo_dir = Path(_STATE["repo_dir"])
            model_dir = Path(_STATE["model_dir"])
            prompt_wav = Path(_STATE["prompt_wav"])
            if not repo_dir.is_dir():
                raise FileNotFoundError(f"找不到 CosyVoice repo：{repo_dir}")
            if not model_dir.is_dir():
                raise FileNotFoundError(f"找不到 CosyVoice 模型：{model_dir}")
            if not prompt_wav.is_file():
                raise FileNotFoundError(f"找不到粵語參考音訊：{prompt_wav}")

            matcha_dir = repo_dir / "third_party" / "Matcha-TTS"
            for p in (str(repo_dir), str(matcha_dir)):
                if p not in sys.path:
                    sys.path.insert(0, p)

            device = _pick_device(_STATE["device"])
            _STATE["device"] = device

            # 避免 wetext 首次執行向 modelscope.cn 連網下載 FST 造成 110 秒卡頓
            sys.modules["wetext"] = None  # type: ignore[assignment]
            from cosyvoice.cli.cosyvoice import CosyVoice2

            use_fp16 = device == "cuda"
            _MODEL = CosyVoice2(str(model_dir), load_jit=False, load_trt=False, fp16=use_fp16)
            _STATE["ready"] = True
            _STATE["error"] = ""
        except Exception as exc:
            _STATE["ready"] = False
            _STATE["error"] = str(exc)
            raise
        finally:
            _STATE["loading"] = False


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "ready": _STATE["ready"],
        "loading": _STATE["loading"],
        "device": _STATE["device"],
        "model_dir": _STATE["model_dir"],
        "error": _STATE["error"],
    }


def _clean_tts_text(text: str) -> str:
    t = re.sub(r"```[\s\S]*?```", " ", text)
    t = re.sub(r"[#*_`~>|]", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


@app.post("/synthesize")
def synthesize(req: SynthRequest) -> Response:
    text = _clean_tts_text(req.text or "")
    if not text:
        raise HTTPException(status_code=400, detail="文字內容不可為空")
    if _MODEL is None:
        try:
            _load_model()
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"CosyVoice 未就緒：{exc}") from exc

    with _LOCK:
        try:
            import soundfile as sf
            import torch

            if _STATE["device"] == "cpu":
                torch.set_num_threads(8)
            chunks = []
            instruct = (req.instruct or _STATE["instruct_text"] or "用粵語說這句話").strip()
            for out in _MODEL.inference_instruct2(text, instruct, str(_STATE["prompt_wav"]), stream=False):
                chunks.append(out["tts_speech"].cpu())
            if not chunks:
                raise RuntimeError("CosyVoice 未產生音訊")
            audio = torch.cat(chunks, dim=1).squeeze(0).numpy()
            if _STATE["device"] == "cuda" and torch.cuda.is_available():
                torch.cuda.empty_cache()
            buf = io.BytesIO()
            sf.write(buf, audio, _MODEL.sample_rate, format="WAV")
            return Response(content=buf.getvalue(), media_type="audio/wav")
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"CosyVoice 合成失敗：{exc}") from exc


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument("--repo-dir", required=True)
    parser.add_argument("--model-dir", required=True)
    parser.add_argument("--prompt-wav", required=True)
    parser.add_argument("--prompt-text", default="")
    parser.add_argument("--instruct-text", default="用粵語說這句話")
    parser.add_argument("--device", default="auto")
    args = parser.parse_args()

    _STATE.update(
        repo_dir=args.repo_dir,
        model_dir=args.model_dir,
        prompt_wav=args.prompt_wav,
        prompt_text=args.prompt_text,
        instruct_text=args.instruct_text,
        device=args.device,
        loading=True,
    )
    threading.Thread(target=lambda: _load_model() if False else None)

    def _bg_load() -> None:
        try:
            _load_model()
        except Exception:
            pass

    threading.Thread(target=_bg_load, daemon=True, name="cosyvoice-bg-load").start()

    import uvicorn

    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
