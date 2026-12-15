# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The name of a process's program, in one place: used by the module registry, the web page
(which browser it is), the learned labels and the per-program rules of the braille display.

It is read with QueryFullProcessImageNameW, which needs only the lowest permission (PROCESS_QUERY_LIMITED_INFORMATION):
no psutil. A process that cannot be opened (protected, already finished) has no name. On macOS the name is the app's
executable (textedit, finder, safari), read with psutil, and a window has no class."""

import ctypes
import ntpath
import os
import sys
from ctypes import wintypes

WINDOWS = sys.platform == "win32"

# On macOS these Windows libraries do not exist: the functions that use them are not called there.
user32 = ctypes.WinDLL("user32", use_last_error=True) if WINDOWS else None
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True) if WINDOWS else None
if WINDOWS:
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]

MAX_ENTRIES = 200  # entries beyond which the cache is emptied: pids are reused, and the open processes are not many

_cache: dict[int, str] = {}


def _read(pid: int) -> str:
    """The process's executable file name, in lowercase, or an empty string."""
    if not WINDOWS:
        import psutil

        try:
            return os.path.basename(psutil.Process(pid).exe()).lower()
        except (psutil.Error, OSError):
            return ""
    h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return ntpath.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def executable(pid: int) -> str:
    """The executable file name (msedge.exe, soffice.bin), in lowercase; empty if not known."""
    if not pid:
        return ""
    if pid not in _cache:
        if len(_cache) >= MAX_ENTRIES:
            _cache.clear()
        _cache[pid] = _read(pid)
    return _cache[pid]


def name(pid: int) -> str:
    """The program name without ".exe" (msedge, soffice.bin): the one of the modules and of braille.json."""
    return executable(pid).removesuffix(".exe")


def folder_of_window(hwnd: int) -> str:
    """The folder of the executable the window belongs to; empty if unknown (not cached)."""
    if not hwnd:
        return ""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        return ntpath.dirname(buf.value) if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
    finally:
        kernel32.CloseHandle(h)


def for_window(hwnd: int) -> str:
    """The name of the program the window belongs to; empty without a window."""
    if not hwnd:
        return ""
    if not WINDOWS:  # macOS: the window number of grillo/mac/ax.py, whose app is known
        from ..mac import ax

        return name(ax.pid(hwnd))
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return name(pid.value)


def window_class_of(hwnd: int) -> str:
    """The window's class (ConsoleWindowClass, Chrome_WidgetWin_1...); empty without a window."""
    if not hwnd or not WINDOWS:
        return ""  # macOS windows have no class
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value
