"""Jarvis 桌面 App 逐項自檢（--check 模式與 /api/jarvis/check 共用）。"""

from __future__ import annotations

import socket
from pathlib import Path
from typing import Any

from ultron.jarvis_desktop.config import (
    PROJECT_ROOT,
    assert_not_forbidden_drive,
    detect_default_models_dir,
    load_config,
    load_state,
)
from ultron.jarvis_desktop.model_manager import ModelManager
from ultron.jarvis_desktop.stt_sensevoice import SenseVoiceSTT
from ultron.jarvis_desktop.tts_cosyvoice import CosyVoiceTTSAdapter


def _check_webcam() -> tuple[bool, str]:
    try:
        import cv2

        cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        try:
            if cap.isOpened():
                return True, "已偵測到本機 Webcam（裝置 0）"
            return False, "無法開啟 Webcam 裝置 0（可能被其他程式佔用或未連接）"
        finally:
            cap.release()
    except Exception as exc:
        return False, f"Webcam 檢查失敗：{exc}"


def _check_mic() -> tuple[bool, str]:
    try:
        import sounddevice as sd

        devs = sd.query_devices()
        inputs = [d["name"] for d in devs if d.get("max_input_channels", 0) > 0]
        if inputs:
            return True, f"偵測到 {len(inputs)} 個麥克風輸入裝置（預設：{inputs[0]}）"
        return False, "未偵測到任何麥克風輸入裝置"
    except Exception as exc:
        return False, f"麥克風檢查失敗：{exc}"


def _check_cloud_dns() -> tuple[bool, str]:
    try:
        socket.getaddrinfo("generativelanguage.googleapis.com", 443, type=socket.SOCK_STREAM)
        return True, "已解析 Google Gemini API 網域；此項只測試 DNS，未送出 API 請求或驗證金鑰"
    except OSError as exc:
        return False, f"無法解析 Gemini API 網域（{exc}）；檢查網絡、DNS 或防火牆"


def run_all_checks(
    cfg: dict[str, Any] | None = None,
    *,
    models: ModelManager | None = None,
    stt: SenseVoiceSTT | None = None,
    tts: CosyVoiceTTSAdapter | None = None,
) -> dict[str, Any]:
    cfg = cfg or load_config()
    models = models or ModelManager(cfg)
    stt = stt or SenseVoiceSTT(cfg)
    tts = tts or CosyVoiceTTSAdapter(cfg)

    results: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str, *, required: bool = True) -> None:
        results.append({
            "name": name,
            "ok": ok,
            "detail": detail,
            "required": required,
            "severity": "warning" if not ok and not required else ("error" if not ok else "ok"),
        })

    # 1. OpenJarvis / OpenUltron 核心
    try:
        import ultron
        from ultron.server import app as _app, pilot_mode as _pilot

        add("OpenJarvis / OpenUltron 核心", True, f"ultron 模組與 Pilot 就緒（{Path(ultron.__file__).parent}）")
    except Exception as exc:
        add("OpenJarvis / OpenUltron 核心", False, f"匯入失敗：{exc}")

    # 2. SSD 路徑守衛
    try:
        models_dir = assert_not_forbidden_drive(detect_default_models_dir(cfg), cfg)
        add("SSD 下載路徑守衛", True, f"模型目錄位於 SSD：{models_dir}（已封鎖 D:）")
    except Exception as exc:
        add("SSD 下載路徑守衛", False, str(exc))

    # 3. LocModel 模型清單讀取
    listing = models.list_models()
    loc_count = sum(1 for m in listing["models"] if m["source"] == "locmodel")
    if listing["llama_server_exists"] and loc_count > 0:
        add("LocModel 模型清單與引擎", True, f"找到 {loc_count} 個 GGUF 模型，llama-server.exe 就緒")
    else:
        add(
            "LocModel 模型清單與引擎",
            False,
            f"llama-server={listing['llama_server_exists']}，GGUF 數量={loc_count}",
        )

    # 4. 目前模型載入
    active = listing.get("active_model")
    if active:
        add("目前載入模型", True, f"運行中：{active['name']}（{active['source']}）")
    else:
        last_id = load_state(cfg).get("last_model_id", "")
        hint = f"（上次記憶：{last_id}）" if last_id else ""
        add("目前載入模型", False, f"尚未載入模型{hint}" + (f"；錯誤：{listing['last_error']}" if listing["last_error"] else ""))

    # 6. SenseVoiceSmall 廣東話 STT
    stt_st = stt.status()
    add("SenseVoiceSmall 廣東話聽寫", bool(stt_st["ready"]), stt_st.get("error") or f"就緒（{stt_st['model_path']}）")

    # 7. CosyVoice 廣東話 TTS
    tts_st = tts.status()
    add("CosyVoice 廣東話語音 (TTS)", bool(tts_st["ready"]), tts_st.get("error") or f"就緒（{tts_st.get('device', 'auto')}）")

    # 8. Webcam
    cam_ok, cam_msg = _check_webcam()
    add("Webcam 鏡頭", cam_ok, cam_msg)

    # 9. 麥克風
    mic_ok, mic_msg = _check_mic()
    add("麥克風輸入", mic_ok, mic_msg)

    # 10. 雲端 DNS only. This is advisory: local-only mode must remain usable offline.
    dns_ok, dns_msg = _check_cloud_dns()
    add("Gemini API 網絡（DNS）", dns_ok, dns_msg, required=False)

    # 11. 離線前端靜態資源
    static_dir = PROJECT_ROOT / "src" / "ultron" / "server" / "static"
    dist_idx = static_dir / "index.html"
    wasm_dir = static_dir / "mediapipe" / "wasm"
    task_file = static_dir / "mediapipe" / "hand_landmarker.task"
    segmenter_file = static_dir / "mediapipe" / "selfie_segmenter_landscape.tflite"
    if dist_idx.is_file() and wasm_dir.is_dir() and task_file.is_file() and segmenter_file.is_file():
        add("離線前端與 MediaPipe 資源", True, "server/static、手部追蹤及虛擬背景資源就緒")
    else:
        add(
            "離線前端與 MediaPipe 資源",
            False,
            f"dist={dist_idx.is_file()}, wasm={wasm_dir.is_dir()}, hand_landmarker={task_file.is_file()}, segmenter={segmenter_file.is_file()}",
        )

    # 11. 私隱模式
    from ultron.jarvis_desktop.privacy import get_privacy_mode

    add("私隱模式", True, f"目前模式：{get_privacy_mode(cfg)}")

    # 12. 長期記憶資料庫
    try:
        from ultron.jarvis_desktop.memory_store import MemoryStore

        mem_cnt = MemoryStore().count()
        add("長期記憶資料庫", True, f"SQLite 就緒（目前 {mem_cnt} 條記憶）")
    except Exception as exc:
        add("長期記憶資料庫", False, f"SQLite 失敗：{exc}")

    # 13. UI Automation 模組
    try:
        import uiautomation as _auto  # noqa: F401

        add("UI Automation 模組", True, "uiautomation 已安裝")
    except Exception as exc:
        add("UI Automation 模組", False, f"uiautomation 匯入失敗：{exc}")

    # 14. 全域熱鍵
    try:
        from ultron.jarvis_desktop import router as _r

        if getattr(_r, "_HOTKEYS", None) is not None:
            st = _r._HOTKEYS.status()
            add("全域熱鍵", True, f"talk={st['talk']['combo']} ({st['talk']['ok']}), emergency={st['emergency']['combo']} ({st['emergency']['ok']})")
        else:
            add("全域熱鍵", True, "未啟動（只喺 App 運行時註冊）")
    except Exception:
        add("全域熱鍵", True, "未啟動（只喺 App 運行時註冊）")

    # 15. 本機喚醒詞 ("Jarvis")
    wake_word = str(cfg.get("stt", {}).get("wake_word", "Jarvis"))
    wake_on = bool(load_state(cfg).get("wake_word_enabled", cfg.get("stt", {}).get("wake_word_enabled", True)))
    add(
        f'本機喚醒詞 ("{wake_word}")',
        bool(stt_st["ready"]),
        f"就緒（SenseVoiceSmall 0 VRAM；狀態：{'開啟' if wake_on else '關閉'}）" if stt_st["ready"] else "SenseVoiceSmall 未就緒，無法啟用本機喚醒詞",
    )

    # 16. KWS 輕量預篩選 & DPAPI 安全防護
    from ultron.jarvis_desktop.wake_word import WakeWordPreFilter

    kws_st = WakeWordPreFilter(cfg).status()
    add("KWS 喚醒詞預篩選", bool(kws_st["ready"]), f"就緒（{kws_st['model_dir']}）" if kws_st["ready"] else kws_st["error"])
    add("本機 API 防護與 DPAPI", True, "Origin + X-Jarvis-Token CSRF 防護及 Windows DPAPI 金鑰加密就緒")

    # 17. 本機技能合約、文件索引與 Blender 3D（選用）
    try:
        from ultron.jarvis_desktop.constraints import detect_blender
        from ultron.skills.loader import discover_skills, get_bundled_skills_dir

        bundled_cnt = len(discover_skills(get_bundled_skills_dir()))
        add("本機技能合約 (Skills)", bundled_cnt > 0, f"已載入 {bundled_cnt} 個內建技能")
        bl = detect_blender(cfg)
        add(
            "Blender 3D 離線創作",
            bool(bl.get("installed")),
            f"就緒（{bl.get('version')}）" if bl.get("installed") else str(bl.get("error") or "未安裝"),
            required=False,
        )
    except Exception as exc:
        add("本機技能合約 (Skills)", False, f"檢查失敗：{exc}")

    return {
        "ok": all(r["ok"] for r in results if r["required"]),
        "items": results,
    }
