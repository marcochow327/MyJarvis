"""語音聽寫（STT）、喚醒詞（KWS）、TTS 朗讀與使用者偏好設定路由。"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from myjarvis.jarvis_desktop import perf_tracker
from myjarvis.jarvis_desktop.config import load_state, save_state
from myjarvis.jarvis_desktop.hide_me import set_hide_me_preferences
from myjarvis.jarvis_desktop.wake_word import DEFAULT_WAKE_WORD, check_audio_gate, match_wake_word

router = APIRouter()


class TTSReq(BaseModel):
    text: str


class PreferencesReq(BaseModel):
    selected_mic_id: str | None = None
    selected_mic_label: str | None = None
    mic_on: bool | None = None
    camera_on: bool | None = None
    tts_auto_play: bool | None = None
    tts_muted: bool | None = None
    tts_device: str | None = None
    tts_mode: str | None = None
    tts_edge_voice: str | None = None
    tts_gemini_voice: str | None = None
    tts_sapi_voice: str | None = None
    performance_mode: bool | None = None
    workspace: str | None = None
    web_search_enabled: bool | None = None
    knowledge_rag_enabled: bool | None = None
    user_display_name: str | None = None
    continuous_mode: bool | None = None
    barge_in: bool | None = None
    vad_sensitivity: float | None = None
    wake_word_enabled: bool | None = None
    kws_strict_mode: bool | None = None
    vpn_enabled: bool | None = None
    vpn_region: str | None = None


@router.post("/preferences")
def update_preferences(req: PreferencesReq) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    patch = {k: v for k, v in req.model_dump().items() if v is not None}
    saved = save_state(patch, hub._CFG)
    if req.vpn_enabled is not None or req.vpn_region is not None:
        vpn_status = set_hide_me_preferences(
            req.vpn_enabled if req.vpn_enabled is not None else bool(saved.get("vpn_enabled", False)),
            req.vpn_region,
            hub._CFG,
        )
        patch["vpn_status"] = vpn_status
    if req.tts_edge_voice is not None or req.tts_gemini_voice is not None or req.tts_sapi_voice is not None:
        hub._TTS.set_voices(
            edge_voice=req.tts_edge_voice,
            gemini_voice=req.tts_gemini_voice,
            sapi_voice=req.tts_sapi_voice,
        )
    if req.tts_mode is not None:
        hub._TTS.set_mode(req.tts_mode)
        if req.tts_mode == "cosyvoice":
            threading.Thread(target=lambda: hub._TTS.ensure_started(timeout_s=90.0), daemon=True).start()
    if req.tts_mode is not None or req.tts_edge_voice is not None or req.tts_gemini_voice is not None or req.tts_sapi_voice is not None:
        hub._broadcast("tts", hub._TTS.status())
    return {"ok": True, "persisted": saved}


@router.post("/stt/transcribe")
async def transcribe_audio(file: UploadFile = File(...), partial: bool = False) -> dict[str, Any]:
    from myjarvis.jarvis_desktop import router as hub

    t0 = time.monotonic()
    try:
        wav_bytes = await file.read()
        res = await asyncio.to_thread(hub._STT.transcribe_wav_bytes, wav_bytes)
        if not partial:
            perf_tracker.record("stt", round((time.monotonic() - t0) * 1000), model="SenseVoiceSmall")
        return {"ok": True, **res}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"SenseVoice 聽寫失敗：{exc}") from exc


@router.post("/wake/check")
async def check_wake_word(file: UploadFile = File(...)) -> dict[str, Any]:
    import io
    import soundfile as sf
    from myjarvis.jarvis_desktop import router as hub

    wav_bytes = await file.read()
    wake_word = str(hub._CFG.get("stt", {}).get("wake_word", DEFAULT_WAKE_WORD))
    if not wav_bytes or len(wav_bytes) < 200:
        return {"ok": True, "matched": False, "command": "", "text": "", "matched_token": "", "wake_word": wake_word, "engine": "gate"}
    try:
        samples, sr = await asyncio.to_thread(lambda: sf.read(io.BytesIO(wav_bytes), dtype="float32"))
        gate_ok, dur_s = check_audio_gate(samples, sr)
        if not gate_ok:
            return {"ok": True, "matched": False, "command": "", "text": "", "matched_token": "", "wake_word": wake_word, "engine": "gate"}

        st = load_state(hub._CFG)
        kws_strict = bool(st.get("kws_strict_mode", hub._CFG.get("stt", {}).get("kws_strict_mode", False)))
        if hub._KWS.status().get("ready"):
            kws_hit = await asyncio.to_thread(hub._KWS.spot_jarvis, samples, sr)
            if kws_hit and dur_s <= 1.4:
                hub._COMMANDS._record({  # noqa: SLF001
                    "kind": "whitelist",
                    "title": f"本機喚醒詞 ({wake_word})",
                    "status": "done",
                    "detail": f"KWS 命中「{kws_hit}」",
                })
                hub._broadcast("actions", hub._COMMANDS.list_log())
                return {"ok": True, "text": kws_hit, "wake_word": wake_word, "matched": True, "command": "", "matched_token": kws_hit, "engine": "kws"}
            if not kws_hit and kws_strict:
                return {"ok": True, "matched": False, "command": "", "text": "", "matched_token": "", "wake_word": wake_word, "engine": "kws"}

        res = await asyncio.to_thread(hub._STT.transcribe_samples, samples, sr)
        text = (res.get("text") or "").strip()
        m = match_wake_word(text, wake_word)
        if m["matched"]:
            hub._COMMANDS._record({  # noqa: SLF001
                "kind": "whitelist",
                "title": f"本機喚醒詞 ({wake_word})",
                "status": "done",
                "detail": m["command"] or f"命中「{m['matched_token']}」",
            })
            hub._broadcast("actions", hub._COMMANDS.list_log())
        return {"ok": True, "text": text, "wake_word": wake_word, **m}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"喚醒詞辨識失敗：{exc}") from exc


@router.post("/tts/speak")
def speak_cantonese(req: TTSReq) -> Response:
    from myjarvis.jarvis_desktop import router as hub

    t0 = time.monotonic()
    audio_bytes, media_type, st = hub._TTS.synthesize(req.text)
    if audio_bytes is None:
        return Response(
            content=json.dumps({"ok": False, **st}, ensure_ascii=False),
            status_code=503,
            media_type="application/json; charset=utf-8",
        )
    vram = int(hub._TELEMETRY.query_gpu().get("vram_used_mib", 0) or 0)
    perf_tracker.record("tts", round((time.monotonic() - t0) * 1000), model=str(st.get("engine", "tts")), vram_mib=vram)
    return Response(content=audio_bytes, media_type=media_type)
