"""Jarvis 全螢幕桌面 App 入口（支援 --check 診斷模式、pythonw 無黑窗及單例喚起）。"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import httpx
import uvicorn

from .lifecycle import (
    apply_taskbar_branding,
    enable_kill_children_on_exit,
    find_app_browser_pids,
    install_console_close_handler,
    start_parent_death_watcher,
)

from myjarvis.jarvis_desktop.config import PROJECT_ROOT, apply_local_only_env, load_config, load_state


def _ensure_stdio_for_pythonw() -> None:
    """pythonw.exe 啟動時 stdout/stderr 為 None，重導向至 log 避免 uvicorn/print 崩潰。"""
    if sys.stdout is None or sys.stderr is None:
        log_path = Path.home() / ".openjarvis" / "jarvis_desktop.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_file = log_path.open("a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = log_file
        if sys.stderr is None:
            sys.stderr = log_file


def _is_server_running(host: str, port: int) -> bool:
    try:
        r = httpx.get(f"http://{host}:{port}/api/jarvis/ping", timeout=1.5)
        return r.status_code == 200
    except Exception:
        return False


def _port_open(host: str, port: int) -> bool:
    import socket

    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def _start_branding_thread(profile_dir: str) -> None:
    exe_path = str(PROJECT_ROOT / "MyJarvis.exe")
    if not Path(exe_path).exists():
        exe_path = str(PROJECT_ROOT / "JarvisDesktop.exe")
    ico_path = str(PROJECT_ROOT / "frontend" / "src-tauri" / "icons" / "icon.ico")

    def _run() -> None:
        branded = False
        for _ in range(30):
            if apply_taskbar_branding(profile_dir, exe_path=exe_path, ico_path=ico_path) > 0:
                branded = True
                break
            time.sleep(0.5)
        if branded:
            for delay in (1.5, 2.0, 2.5):
                time.sleep(delay)
                apply_taskbar_branding(profile_dir, exe_path=exe_path, ico_path=ico_path)

    threading.Thread(target=_run, daemon=True, name="jarvis-taskbar-brand").start()


def _open_fullscreen_browser(url: str, *, wait_host: str | None = None, wait_port: int | None = None) -> None:
    if wait_host and wait_port:
        for _ in range(40):
            if _is_server_running(wait_host, wait_port):
                break
            time.sleep(0.3)
    else:
        time.sleep(0.2)

    local_app = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.join(local_app, r"Google\Chrome\Application\chrome.exe") if local_app else "",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    profile_dir = str(Path.home() / ".openjarvis" / "app-profile")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    for exe in candidates:
        if exe and os.path.isfile(exe):
            subprocess.Popen(
                [
                    exe,
                    f"--app={url}",
                    "--window-size=1440,900",
                    "--autoplay-policy=no-user-gesture-required",
                    "--disable-background-mode",
                f"--user-data-dir={profile_dir}",
                    "--no-first-run",
                    "--no-default-browser-check",
                ],
                creationflags=flags,
            )  # noqa: S603
            _start_branding_thread(profile_dir)
            return
    webbrowser.open(url)


def _watch_app_window(
    profile_dir: str,
    server: uvicorn.Server,
    on_shutdown: object,
) -> None:
    """Poll for the app-profile browser window; when it closes, clean up and exit."""
    seen_browser = False
    for _ in range(120):
        if find_app_browser_pids(profile_dir):
            seen_browser = True
            break
        time.sleep(0.5)
    if not seen_browser:
        return
    while True:
        time.sleep(1.0)
        if not find_app_browser_pids(profile_dir):
            try:
                if callable(on_shutdown):
                    on_shutdown()
            except Exception:
                pass
            server.should_exit = True
            return


def main() -> int:
    _ensure_stdio_for_pythonw()

    parser = argparse.ArgumentParser(description="Jarvis 全螢幕廣東話本機桌面 App")
    parser.add_argument("--check", action="store_true", help="逐項檢查所有本機模組與硬體狀態")
    parser.add_argument("--no-browser", action="store_true", help="只啟動後端伺服器，不自動開啟視窗")
    args = parser.parse_args()

    cfg = load_config()
    apply_local_only_env(cfg)

    if args.check:
        from myjarvis.jarvis_desktop.check import run_all_checks

        report = run_all_checks(cfg)
        print("=== Jarvis 本機系統自檢 (--check) ===")
        for item in report["items"]:
            tag = "PASS" if item["ok"] else "FAIL"
            print(f"[{tag}] {item['name']}: {item['detail']}")
        return 0 if report["ok"] else 1

    host = str(cfg.get("app", {}).get("host", "127.0.0.1"))
    port = int(cfg.get("app", {}).get("port", 8000))
    url = f"http://{host}:{port}/jarvis"

    # 若伺服器已在運行，直接喚起獨立 App 視窗並結束，避免連接埠衝突
    if _is_server_running(host, port) or _port_open(host, port):
        if not args.no_browser:
            _open_fullscreen_browser(url)
        return 0

    from myjarvis.core.config import load_config as load_ultron_config
    from myjarvis.server.app import create_app
    from myjarvis.jarvis_desktop.router import _MODELS, _TTS, _cleanup_on_exit

    enable_kill_children_on_exit()
    install_console_close_handler(_cleanup_on_exit)
    start_parent_death_watcher(_cleanup_on_exit)

    tray_exe = PROJECT_ROOT / "scripts" / "launcher" / "MyJarvisTray.exe"
    if not tray_exe.exists():
        tray_exe = PROJECT_ROOT / "scripts" / "launcher" / "JarvisTray.exe"
    if tray_exe.is_file() and not args.no_browser:
        try:
            subprocess.Popen([str(tray_exe)], cwd=str(PROJECT_ROOT))
        except Exception:
            pass

    # 僅於使用者明確選擇 CosyVoice2 時於背景預熱，避免佔用 ~3GB 顯存
    if _TTS.get_mode() == "cosyvoice":
        threading.Thread(
            target=lambda: _TTS.ensure_started(timeout_s=120.0),
            daemon=True,
            name="jarvis-prewarm-tts",
        ).start()

    # 自動載入上次記憶的模型（若無紀錄則預設載入 auto_route.default_local_model_id）
    last_model_id = load_state(cfg).get("last_model_id", "") or str(
        cfg.get("auto_route", {}).get("default_local_model_id", "") or ""
    )
    if last_model_id:
        if last_model_id.startswith("web-bridge:") or last_model_id.startswith("cloud:"):
            try:
                _MODELS.load_model(last_model_id)
            except Exception:
                pass
        else:
            def _autoload() -> None:
                try:
                    _MODELS.load_model(last_model_id)
                except Exception as exc:
                    print(f"[Jarvis] 自動載入上次模型失敗：{exc}", file=sys.stderr)

            threading.Thread(target=_autoload, daemon=True, name="jarvis-autoload-model").start()

    u_cfg = load_ultron_config()
    app = create_app(engine=None, model="local-only", config=u_cfg)

    if not args.no_browser:
        threading.Thread(
            target=_open_fullscreen_browser,
            args=(url,),
            kwargs={"wait_host": host, "wait_port": port},
            daemon=True,
        ).start()

    server = uvicorn.Server(
        uvicorn.Config(app, host=host, port=port, log_level="info", log_config=None)
    )

    if not args.no_browser:
        profile_dir = str(Path.home() / ".openjarvis" / "app-profile")
        threading.Thread(
            target=_watch_app_window,
            args=(profile_dir, server, _cleanup_on_exit),
            daemon=True,
        ).start()

    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
