# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The keyboard hook's guard (keys.py).

Windows silently removes a low-level keyboard hook that takes too long to answer
(LowLevelHooksTimeout). It happens when the process is under strain: from then on Grillo hears
no key at all, not even the ones to close it.

To notice, the guard receives the same keys another way, "raw input", which does not go through
hooks and has no such limit. Every second it compares: if the keyboard sent keys and the
hook did not, it asks keys.py to put it back.

One exception: when a program started as administrator is in front, Windows does not send keys
to a normal program's hook (UIPI). There the hook is not detached, and the guard does
nothing: that is why the foreground is checked before putting it back.

The guard also looks at which desktop is in front: when Windows switches to the secure one, the hook
does not hear the release of the keys held then, so it is told to forget them.
"""

import collections
import ctypes
import logging
import sys
import threading
import time
from ctypes import wintypes

from . import elevation, input_desktop

log = logging.getLogger("grillo.keys")

WINDOWS = sys.platform == "win32"

# On macOS these Windows libraries do not exist: the functions that use them are not called there.
user32 = ctypes.WinDLL("user32", use_last_error=True) if WINDOWS else None
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True) if WINDOWS else None

if WINDOWS:
    _WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class _WNDCLASS(ctypes.Structure):
        _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", _WNDPROC), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                    ("hCursor", ctypes.c_void_p), ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]


class _RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", wintypes.USHORT), ("usUsage", wintypes.USHORT), ("dwFlags", wintypes.DWORD),
                ("hwndTarget", wintypes.HWND)]


if WINDOWS:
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
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]

_WM_INPUT, _WM_TIMER = 0x00FF, 0x0113
_HWND_MESSAGE = wintypes.HWND(-3)
_RIDEV_INPUTSINK = 0x00000100  # even when the (invisible) window does not have the focus
_CHECK_TIMER, _DESKTOP_TIMER = 1, 2
_EVERY_MS = 1000
_DESKTOP_EVERY_MS = 200  # more often: Ctrl+Alt+Del and Esc at once last less than a second
_CLASS = "GrilloGuardiaTastiera"


_IO: list[bool] = []


def _io_elevated() -> bool:
    """Whether Grillo itself runs as administrator (then it sees everyone): asked only once."""
    if not _IO:
        _IO.append(bool(elevation.process_elevated(kernel32.GetCurrentProcess())))
    return _IO[0]


def protection(hwnd: int) -> str | None:
    """Why Windows protects the window's program from Grillo (UIPI), when Grillo has neither uiAccess nor
    administrator rights: "administrator" (started as administrator) or "ui_access" (a program with uiAccess,
    such as Magnifier and Quick Assist). There Grillo hears no key and UI Automation sees almost nothing.
    With uiAccess (Grillo installed, see elevation.py) or as administrator Grillo reads them, so None.
    When in doubt None: the warning must not be said for a normal window. macOS has no such
    protection: never there."""
    if not WINDOWS or not hwnd or _io_elevated() or elevation.has_ui_access():
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return None
    process = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        return None
    try:
        if elevation.process_elevated(process):
            return "administrator"
        return "ui_access" if elevation.process_ui_access(process) else None
    finally:
        kernel32.CloseHandle(process)


def protected(hwnd: int) -> bool:
    """True if Windows protects the window's program from Grillo (see protection)."""
    return protection(hwnd) is not None


def normal_foreground() -> bool:
    """True if in front there is a window of a program that sends keys to our hook: not
    the secure desktop (no window), not a program started as administrator (unless we are
    administrator too, or have uiAccess). When in doubt false: better not to put back a hook
    that was not detached."""
    if _io_elevated() or elevation.has_ui_access():
        hwnd = user32.GetForegroundWindow()
        pid = wintypes.DWORD()
        if not hwnd or not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)) or not pid.value:
            return False
        return True
    return elevation.foreground_elevated() is False


class Guard:
    # Whether the secure desktop was in front at the last look (None: not looked yet)
    _was_secure: bool | None = None

    def __init__(self, keys):
        self.keys = keys
        self.raw_count = 0  # the keyboard events seen by raw input
        # (raw, seen by the hook) at every check: the window is between the oldest and the last
        self._counts: collections.deque = collections.deque(maxlen=3)
        self.activate = False
        self._proc = _WNDPROC(self._window)  # kept alive: Windows calls it back
        threading.Thread(target=self._run, name="tasti-guardia", daemon=True).start()

    def _window(self, hwnd, msg, wparam, lparam):
        if msg == _WM_INPUT:
            self.raw_count += 1
        elif msg == _WM_TIMER:
            if wparam == _DESKTOP_TIMER:
                self.watch_desktop()
            else:
                self.check()
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def watch_desktop(self) -> bool:
        """Whether the secure desktop is in front; when it has just come, the keys held are forgotten. Only at the
        change: for the copy of Grillo that reads the UAC prompt that desktop is the normal state, and its keys stay."""
        try:
            secure = input_desktop.secure_in_front()
            if secure and self._was_secure is False:
                self.keys.forget_held()
            self._was_secure = secure
            return secure
        except Exception:
            log.exception("Desktop check failed")
            return False

    def check(self) -> bool:
        """One check (one per second): puts the hook back if it was detached; true if it did."""
        try:
            if self.watch_desktop():   # a Windows prompt: no key reaches any hook, nothing to put back
                self._counts.clear()
                return False
            self._counts.append((self.raw_count, self.keys.seen_ones))
            if len(self._counts) < self._counts.maxlen:
                return False
            (g0, v0), (g1, v1) = self._counts[0], self._counts[-1]
            if self.keys.detached(g1 - g0, v1 - v0, time.monotonic()) and normal_foreground():
                log.warning("The keyboard hook no longer hears the keys: installing it again")
                self.keys.restore()
                self._counts.clear()  # counting starts again with the new hook
                return True
        except Exception:
            log.exception("Keyboard hook check failed")
        return False

    def _run(self) -> None:
        instance = kernel32.GetModuleHandleW(None)
        name = f"{_CLASS}{id(self)}"  # one class per guard: in tests there is more than one per process
        class_name = _WNDCLASS(lpfnWndProc=self._proc, hInstance=instance, lpszClassName=name)
        user32.RegisterClassW(ctypes.byref(class_name))
        hwnd = user32.CreateWindowExW(0, name, "", 0, 0, 0, 0, 0, _HWND_MESSAGE, None, instance, None)
        if not hwnd:
            log.warning("Keyboard guard without a window (error %d)", ctypes.get_last_error())
            return
        keyboard = _RAWINPUTDEVICE(0x01, 0x06, _RIDEV_INPUTSINK, hwnd)  # generic desktop, keyboard
        if not user32.RegisterRawInputDevices(ctypes.byref(keyboard), 1, ctypes.sizeof(keyboard)):
            log.warning("Keyboard guard without raw input (error %d)", ctypes.get_last_error())
            return
        user32.SetTimer(hwnd, _CHECK_TIMER, _EVERY_MS, None)
        user32.SetTimer(hwnd, _DESKTOP_TIMER, _DESKTOP_EVERY_MS, None)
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
