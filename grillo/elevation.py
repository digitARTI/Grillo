# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Who runs as administrator, and whether Grillo has uiAccess.

A normal program does not receive the keys of a window started as administrator (UIPI), unless it
has uiAccess. The ctypes part loads only on Windows, as in key_guard.py.
"""

import ctypes
import sys
from ctypes import wintypes

if sys.platform == "win32":
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                             ctypes.POINTER(wintypes.DWORD)]

_TOKEN_QUERY = 0x0008
_TOKEN_ELEVATION, _TOKEN_UI_ACCESS = 20, 26
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _token_flag(process, info_class: int) -> bool | None:
    """A DWORD flag of the process token (a handle); None if it cannot be read."""
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(process, _TOKEN_QUERY, ctypes.byref(token)):
        return None
    try:
        value, n = wintypes.DWORD(), wintypes.DWORD()
        if not advapi32.GetTokenInformation(token, info_class, ctypes.byref(value), 4, ctypes.byref(n)):
            return None
        return bool(value.value)
    finally:
        kernel32.CloseHandle(token)


def process_elevated(handle) -> bool | None:
    """Whether the process (a handle) runs as administrator; None if it cannot be known."""
    return _token_flag(handle, _TOKEN_ELEVATION)


_UI_ACCESS: list[bool] = []


def has_ui_access() -> bool:
    """Whether Grillo itself has uiAccess (TokenUIAccess): asked only once."""
    if not _UI_ACCESS:
        _UI_ACCESS.append(sys.platform == "win32" and bool(_token_flag(kernel32.GetCurrentProcess(), _TOKEN_UI_ACCESS)))
    return _UI_ACCESS[0]


def foreground_elevated() -> bool | None:
    """Whether the foreground window belongs to a process started as administrator; None if not known
    (no window, as on the secure desktop; a process that cannot be opened)."""
    if sys.platform != "win32":
        return None
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return None
    process = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not process:
        return None
    try:
        return process_elevated(process)
    finally:
        kernel32.CloseHandle(process)
