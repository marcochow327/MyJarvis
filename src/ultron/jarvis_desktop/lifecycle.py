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


APP_USER_MODEL_ID = "OpenJarvis.JarvisDesktop"
_ICON_HANDLES: list[int] = []


def find_app_browser_hwnds(profile_dir: str) -> list[int]:
    """Return top-level visible Chrome_WidgetWin_* HWNDs belonging to the app-profile browser."""
    if os.name != "nt":
        return []
    pids = set(find_app_browser_pids(profile_dir))
    if not pids:
        return []

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    hwnds: list[int] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        if user32.GetWindow(hwnd, 4):  # GW_OWNER != 0
            return True
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value not in pids:
            return True
        buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, buf, 64)
        if buf.value.startswith("Chrome_WidgetWin_"):
            hwnds.append(int(hwnd))
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return hwnds


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [
        ("fmtid", _GUID),
        ("pid", ctypes.c_uint32),
    ]


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [
        ("vt", ctypes.c_ushort),
        ("wReserved1", ctypes.c_ushort),
        ("wReserved2", ctypes.c_ushort),
        ("wReserved3", ctypes.c_ushort),
        ("pwszVal", ctypes.c_wchar_p),
        ("_pad", ctypes.c_uint64),
    ]


def _set_hwnd_app_properties(
    hwnd: int,
    app_id: str,
    exe_path: str,
    icon_resource: str,
    display_name: str,
) -> bool:
    ole32 = ctypes.WinDLL("ole32")
    shell32 = ctypes.WinDLL("shell32")
    ole32.CoInitializeEx(None, 2)

    iid_store = _GUID(
        0x886D8EEB, 0x8CF2, 0x4446, (ctypes.c_ubyte * 8)(0x8D, 0x02, 0xCD, 0xBA, 0x1D, 0xBD, 0xCF, 0x99)
    )
    fmtid_app = _GUID(
        0x9F4C2855, 0x9F79, 0x4B39, (ctypes.c_ubyte * 8)(0xA8, 0xD0, 0xE1, 0xD4, 0x2D, 0xE1, 0xD5, 0xF3)
    )

    store_ptr = ctypes.c_void_p()
    hr = shell32.SHGetPropertyStoreForWindow(
        wintypes.HWND(hwnd), ctypes.byref(iid_store), ctypes.byref(store_ptr)
    )
    if hr != 0 or not store_ptr.value:
        return False

    vtbl = ctypes.cast(ctypes.cast(store_ptr, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    set_value = ctypes.WINFUNCTYPE(
        ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_PROPERTYKEY), ctypes.POINTER(_PROPVARIANT)
    )(vtbl[6])
    commit = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtbl[7])
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])

    try:
        props = [
            (5, app_id),
            (2, f'"{exe_path}"'),
            (3, icon_resource),
            (4, display_name),
        ]
        for pid, val in props:
            pk = _PROPERTYKEY(fmtid_app, pid)
            pv = _PROPVARIANT(31, 0, 0, 0, val, 0)  # VT_LPWSTR = 31
            set_value(store_ptr, ctypes.byref(pk), ctypes.byref(pv))
        return commit(store_ptr) == 0
    finally:
        release(store_ptr)


def _load_ultron_icons(ico_path: str) -> tuple[int, int]:
    if len(_ICON_HANDLES) >= 2:
        return _ICON_HANDLES[0], _ICON_HANDLES[1]
    if not os.path.isfile(ico_path):
        return 0, 0
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    h_big = int(user32.LoadImageW(None, ico_path, 1, 48, 48, 0x0010) or 0)
    h_small = int(user32.LoadImageW(None, ico_path, 1, 16, 16, 0x0010) or 0)
    if h_big:
        _ICON_HANDLES.append(h_big)
    if h_small:
        _ICON_HANDLES.append(h_small)
    return h_big, h_small


def apply_taskbar_branding(
    profile_dir: str,
    *,
    exe_path: str,
    ico_path: str,
    app_id: str = APP_USER_MODEL_ID,
    display_name: str = "Jarvis Desktop",
) -> int:
    """Set Ultron icon and AppUserModelID on the running Chrome --app window."""
    hwnds = find_app_browser_hwnds(profile_dir)
    if not hwnds:
        return 0
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    h_big, h_small = _load_ultron_icons(ico_path)
    icon_res = f"{exe_path},0" if os.path.isfile(exe_path) else ico_path
    count = 0
    for hwnd in hwnds:
        _set_hwnd_app_properties(hwnd, app_id, exe_path, icon_res, display_name)
        res = ctypes.c_size_t(0)
        if h_big:
            user32.SendMessageTimeoutW(wintypes.HWND(hwnd), 0x0080, 1, h_big, 2, 1000, ctypes.byref(res))
        if h_small:
            user32.SendMessageTimeoutW(wintypes.HWND(hwnd), 0x0080, 0, h_small, 2, 1000, ctypes.byref(res))
        count += 1
    return count
