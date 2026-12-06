# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""La guardia del gancio della tastiera (keys.py).

Windows toglie senza avvisare un gancio di tastiera a basso livello che ci mette troppo a rispondere
(LowLevelHooksTimeout). Succede quando il processo è sotto sforzo: da quel momento Grillo non sente
più nessun tasto, nemmeno quelli per chiuderlo.

Per accorgersene, la guardia riceve gli stessi tasti per un'altra strada, il «raw input», che non passa
dai ganci e non ha quel limite. Ogni secondo confronta: se la tastiera ha mandato dei tasti e il
gancio no, chiede a keys.py di rimetterlo.

Un'eccezione: quando in primo piano c'è un programma avviato come amministratore, Windows non manda i
tasti al gancio di un programma normale (UIPI). Lì il gancio non è staccato, e la guardia non fa
niente: per questo il primo piano si controlla prima di rimettere.
"""

import collections
import ctypes
import logging
import threading
import time
from ctypes import wintypes

log = logging.getLogger("grillo.keys")

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

_WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class _WNDCLASS(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", _WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", ctypes.c_void_p), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]


class _RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", wintypes.USHORT), ("usUsage", wintypes.USHORT), ("dwFlags", wintypes.DWORD),
                ("hwndTarget", wintypes.HWND)]


user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.RegisterClassW.argtypes = [ctypes.POINTER(_WNDCLASS)]
user32.RegisterClassW.restype = wintypes.ATOM
user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                                   wintypes.HINSTANCE, wintypes.LPVOID]
user32.CreateWindowExW.restype = wintypes.HWND
user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(_RAWINPUTDEVICE), wintypes.UINT, wintypes.UINT]
user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
user32.SetTimer.restype = ctypes.c_size_t
kernel32.GetModuleHandleW.restype = ctypes.c_void_p
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                         ctypes.POINTER(wintypes.DWORD)]

_WM_INPUT, _WM_TIMER = 0x00FF, 0x0113
_HWND_MESSAGE = wintypes.HWND(-3)
_RIDEV_INPUTSINK = 0x00000100  # anche quando la finestra (invisibile) non ha il focus
_EVERY_MS = 1000
_CLASS = "GrilloGuardiaTastiera"


def _elevated(process) -> bool | None:
    """Se il processo (un handle) gira come amministratore; None se non si può sapere."""
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(process, 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
        return None
    try:
        elevated, n = wintypes.DWORD(), wintypes.DWORD()
        if not advapi32.GetTokenInformation(token, 20, ctypes.byref(elevated), 4, ctypes.byref(n)):  # TokenElevation
            return None
        return bool(elevated.value)
    finally:
        kernel32.CloseHandle(token)


_IO: list[bool] = []


def _io_elevated() -> bool:
    """Se Grillo stesso gira come amministratore (allora vede tutti): si chiede una volta sola."""
    if not _IO:
        _IO.append(bool(_elevated(kernel32.GetCurrentProcess())))
    return _IO[0]


def normal_foreground() -> bool:
    """Vero se in primo piano c'è una finestra di un programma che manda i tasti al nostro gancio: non
    il desktop sicuro (nessuna finestra), non un programma avviato come amministratore (se noi non lo
    siamo). Nel dubbio falso: meglio non rimettere un gancio che non si era staccato."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return False
    if _io_elevated():
        return True
    process = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        return False
    try:
        return _elevated(process) is False
    finally:
        kernel32.CloseHandle(process)


class Guard:
    def __init__(self, keys):
        self.keys = keys
        self.raw_count = 0  # gli eventi della tastiera visti dal raw input
        # (grezzi, visti dal gancio) a ogni controllo: la finestra è tra il più vecchio e l'ultimo
        self._counts: collections.deque = collections.deque(maxlen=3)
        self.activate = False
        self._proc = _WNDPROC(self._window)  # tenuto in vita: Windows lo richiama
        threading.Thread(target=self._run, name="tasti-guardia", daemon=True).start()

    def _window(self, hwnd, msg, wparam, lparam):
        if msg == _WM_INPUT:
            self.raw_count += 1
        elif msg == _WM_TIMER:
            self.check()
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def check(self) -> bool:
        """Un controllo (uno al secondo): rimette il gancio se si è staccato; vero se l'ha chiesto."""
        try:
            self._counts.append((self.raw_count, self.keys.seen_ones))
            if len(self._counts) < self._counts.maxlen:
                return False
            (g0, v0), (g1, v1) = self._counts[0], self._counts[-1]
            if self.keys.detached(g1 - g0, v1 - v0, time.monotonic()) and normal_foreground():
                log.warning("The keyboard hook no longer hears the keys: installing it again")
                self.keys.restore()
                self._counts.clear()  # si ricomincia a contare col gancio nuovo
                return True
        except Exception:
            log.exception("Keyboard hook check failed")
        return False

    def _run(self) -> None:
        instance = kernel32.GetModuleHandleW(None)
        name = f"{_CLASS}{id(self)}"  # una classe per guardia: nelle prove ce n'è più d'una per processo
        class_name = _WNDCLASS(lpfnWndProc=self._proc, hInstance=instance, lpszClassName=name)
        user32.RegisterClassW(ctypes.byref(class_name))
        hwnd = user32.CreateWindowExW(0, name, "", 0, 0, 0, 0, 0, _HWND_MESSAGE, None, instance, None)
        if not hwnd:
            log.warning("Keyboard guard without a window (error %d)", ctypes.get_last_error())
            return
        keyboard = _RAWINPUTDEVICE(0x01, 0x06, _RIDEV_INPUTSINK, hwnd)  # desktop generico, tastiera
        if not user32.RegisterRawInputDevices(ctypes.byref(keyboard), 1, ctypes.sizeof(keyboard)):
            log.warning("Keyboard guard without raw input (error %d)", ctypes.get_last_error())
            return
        user32.SetTimer(hwnd, 1, _EVERY_MS, None)
        self.activate = True
        log.info("Keyboard guard on")
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))


def start(keys) -> Guard | None:
    try:
        keys.guard = Guard(keys)
        return keys.guard
    except Exception:
        log.exception("Keyboard guard did not start")
        return None
