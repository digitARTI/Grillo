# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il nome del programma di un processo, in un posto solo: lo usano il registro dei moduli, la pagina web
(che browser è), le etichette imparate e le regole per programma della barra braille.

Si legge con QueryFullProcessImageNameW, che basta il permesso più basso (PROCESS_QUERY_LIMITED_INFORMATION):
niente psutil. Un processo che non si può aprire (protetto, già finito) non ha nome."""

import ctypes
import ntpath
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.restype = ctypes.c_void_p
kernel32.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]

TANTI = 200  # voci oltre le quali la cache si svuota: i pid si riusano, e i processi aperti non sono tanti

_cache: dict[int, str] = {}


def _leggi(pid: int) -> str:
    """Il nome del file eseguibile del processo, in minuscolo, o una stringa vuota."""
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


def eseguibile(pid: int) -> str:
    """Il nome del file eseguibile (msedge.exe, soffice.bin), in minuscolo; vuoto se non si sa."""
    if not pid:
        return ""
    if pid not in _cache:
        if len(_cache) >= TANTI:
            _cache.clear()
        _cache[pid] = _leggi(pid)
    return _cache[pid]


def nome(pid: int) -> str:
    """Il nome del programma senza «.exe» (msedge, soffice.bin): quello dei moduli e di braille.json."""
    return eseguibile(pid).removesuffix(".exe")


def cartella_della_finestra(hwnd: int) -> str:
    """La cartella dell'eseguibile a cui appartiene la finestra; vuota se non si sa (non tenuta in cache)."""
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


def della_finestra(hwnd: int) -> str:
    """Il nome del programma a cui appartiene la finestra; vuoto senza finestra."""
    if not hwnd:
        return ""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return nome(pid.value)


def classe_della_finestra(hwnd: int) -> str:
    """La classe della finestra (ConsoleWindowClass, Chrome_WidgetWin_1...); vuota senza finestra."""
    if not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value
