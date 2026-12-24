"""Windows DPAPI 本機金鑰加密與解密（零外部相依，僅限目前 Windows 使用者帳戶解密）。"""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wt
import os

PREFIX = "dpapi:"
_CRYPTPROTECT_UI_FORBIDDEN = 0x01


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wt.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def protect_str(plain: str) -> str:
    if not plain or plain.startswith(PREFIX) or os.name != "nt":
        return plain
    raw = plain.encode("utf-8")
    buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
    blob_in = _DATA_BLOB(len(raw), buf)
    blob_out = _DATA_BLOB()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ok = crypt32.CryptProtectData(
        ctypes.byref(blob_in),
        "OpenJarvis",
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(blob_out),
    )
    if not ok:
        raise OSError(f"DPAPI CryptProtectData 失敗：{ctypes.get_last_error()}")
    try:
        cipher = ctypes.string_at(blob_out.pbData, blob_out.cbData)
        return PREFIX + base64.b64encode(cipher).decode("ascii")
    finally:
        kernel32.LocalFree(blob_out.pbData)


def unprotect_str(value: str) -> str:
    if not value or not value.startswith(PREFIX) or os.name != "nt":
        return value
    cipher = base64.b64decode(value[len(PREFIX) :].encode("ascii"))
    buf = (ctypes.c_ubyte * len(cipher)).from_buffer_copy(cipher)
    blob_in = _DATA_BLOB(len(cipher), buf)
    blob_out = _DATA_BLOB()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(blob_in),
        None,
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(blob_out),
    )
    if not ok:
        raise OSError(f"DPAPI CryptUnprotectData 失敗：{ctypes.get_last_error()}")
    try:
        plain = ctypes.string_at(blob_out.pbData, blob_out.cbData)
        return plain.decode("utf-8")
    finally:
        kernel32.LocalFree(blob_out.pbData)
