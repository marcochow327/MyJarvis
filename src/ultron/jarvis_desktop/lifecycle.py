from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
import threading
import time
from typing import Callable

import psutil

_JOB_HANDLE: int | None = None
_CTRL_HANDLER_REF = None


def enable_kill_children_on_exit() -> bool:
    """Attach the current process to a Windows Job Object with KILL_ON_JOB_CLOSE.

    When the parent process exits or is terminated (e.g. closing the .bat window),
    Windows automatically terminates all child processes (llama-server.exe,
    cosyvoice_worker.py, etc.), releasing GPU VRAM immediately.
    """
    global _JOB_HANDLE
    if os.name != "nt":
        return False
    if _JOB_HANDLE is not None:
        return True

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.DWORD,
    ]
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.GetCurrentProcess.argtypes = []
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
    JobObjectExtendedLimitInformation = 9

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_uint64),
            ("WriteOperationCount", ctypes.c_uint64),
            ("OtherOperationCount", ctypes.c_uint64),
            ("ReadTransferCount", ctypes.c_uint64),
            ("WriteTransferCount", ctypes.c_uint64),
            ("OtherTransferCount", ctypes.c_uint64),
        ]

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        return False

    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE

    ok = kernel32.SetInformationJobObject(
        job,
        JobObjectExtendedLimitInformation,
        ctypes.byref(info),
        ctypes.sizeof(info),
    )
    if not ok:
        kernel32.CloseHandle(job)
        return False

    if not kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess()):
        kernel32.CloseHandle(job)
        return False

    _JOB_HANDLE = job
    return True


def install_console_close_handler(on_shutdown: Callable[[], None]) -> bool:
    """Register a Windows console control handler for CTRL_C / CTRL_CLOSE / SHUTDOWN."""
    global _CTRL_HANDLER_REF
    if os.name != "nt":
        return False

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    HandlerRoutine = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)
    kernel32.SetConsoleCtrlHandler.argtypes = [HandlerRoutine, wintypes.BOOL]
    kernel32.SetConsoleCtrlHandler.restype = wintypes.BOOL

    def _handler(ctrl_type: int) -> bool:
        # 0=CTRL_C_EVENT, 1=CTRL_BREAK_EVENT, 2=CTRL_CLOSE_EVENT, 5=CTRL_LOGOFF_EVENT, 6=CTRL_SHUTDOWN_EVENT
        if ctrl_type in (0, 1, 2, 5, 6):
            try:
                on_shutdown()
            except Exception:
                pass
        return False

    _CTRL_HANDLER_REF = HandlerRoutine(_handler)
    return bool(kernel32.SetConsoleCtrlHandler(_CTRL_HANDLER_REF, True))


def start_parent_death_watcher(on_shutdown: Callable[[], None]) -> bool:
    """Exit immediately if the parent venv launcher or .bat cmd.exe is killed."""
    try:
        parent = psutil.Process(os.getppid())
        if parent.name().lower() not in ("python.exe", "pythonw.exe", "cmd.exe"):
            return False
    except Exception:
        return False

    def _watch() -> None:
        while True:
            time.sleep(0.5)
            try:
                if not parent.is_running():
                    break
            except Exception:
                break
        try:
            on_shutdown()
        except Exception:
            pass
        os._exit(0)

    threading.Thread(target=_watch, daemon=True, name="jarvis-parent-watcher").start()
    return True


def find_app_browser_pids(profile_dir: str) -> list[int]:
    """Return PIDs of Chrome/Edge processes running with the given --user-data-dir."""
    norm_target = os.path.normcase(os.path.abspath(profile_dir))
    pids: list[int] = []
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            name = (proc.info.get("name") or "").lower()
            if name not in ("chrome.exe", "msedge.exe"):
                continue
            cmdline = proc.info.get("cmdline") or []
            if any("--type=crashpad-handler" in arg for arg in cmdline):
                continue
            for arg in cmdline:
                if arg.startswith("--user-data-dir="):
                    val = arg.split("=", 1)[1].strip('"')
                    if os.path.normcase(os.path.abspath(val)) == norm_target:
                        pids.append(int(proc.info["pid"]))
                        break
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return pids
