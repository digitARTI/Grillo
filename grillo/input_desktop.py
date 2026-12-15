# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Which desktop receives the keys: the user's (Default) or the secure one (Winlogon) of a UAC prompt.

Standard library only: the copy started on the secure desktop (secure_desktop.py) imports it before anything else.
"""

import ctypes
import logging
import sys
import threading
from ctypes import wintypes
from typing import Callable

WINLOGON = "Winlogon"

log = logging.getLogger("grillo.input_desktop")

_DESKTOP_READOBJECTS = 0x0001
_UOI_NAME = 2
_ERROR_ACCESS_DENIED = 5

if sys.platform == "win32":
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _user32.OpenInputDesktop.restype = wintypes.HANDLE
    _user32.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                                  ctypes.POINTER(wintypes.DWORD)]
    _user32.CloseDesktop.argtypes = [wintypes.HANDLE]


def _input_desktop() -> tuple[str | None, int]:
    """The name of the input desktop and, when it cannot be read, the Windows error (0 when the name is there)."""
    if sys.platform != "win32":
        return None, 0
    handle = _user32.OpenInputDesktop(0, False, _DESKTOP_READOBJECTS)
    if not handle:
        return None, ctypes.get_last_error()
    try:
        buffer, needed = ctypes.create_unicode_buffer(256), wintypes.DWORD()
        if not _user32.GetUserObjectInformationW(handle, _UOI_NAME, buffer, ctypes.sizeof(buffer),
                                                 ctypes.byref(needed)):
            return None, ctypes.get_last_error()
        return buffer.value, 0
    finally:
        _user32.CloseDesktop(handle)


def input_desktop_name() -> str | None:
    """The name of the desktop that receives the keys ("Default", "Winlogon"); None if it cannot be read or off
    Windows."""
    return _input_desktop()[0]


def secure_in_front() -> bool:
    """Whether the secure desktop is in front: its name is Winlogon, or (what a process of the user sees) the input
    desktop cannot be opened, access denied. False off Windows."""
    name, error = _input_desktop()
    return name == WINLOGON or (name is None and error == _ERROR_ACCESS_DENIED)


class DesktopWatch:
    """Calls on_change(new value) when probe() changes, checking every `every` seconds in a daemon thread."""

    def __init__(self, on_change: Callable[[bool], None], every: float = 0.2,
                 probe: Callable[[], bool] = secure_in_front, on_end: Callable[[], None] | None = None):
        self.on_change, self.every, self.probe, self.on_end = on_change, every, probe, on_end
        self.value = probe()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def step(self) -> None:
        new = self.probe()
        if new != self.value:
            self.value = new
            self.on_change(new)

    def _loop(self) -> None:
        """Until stop(). An error in probe or on_change ends the watch, with only its class in the log: a thread
        that keeps going after a failure would look like a watch that works."""
        while not self._stop.wait(self.every):
            try:
                self.step()
            except Exception as error:
                log.error("Desktop watch stopped: %s", type(error).__name__)
                self._stop.set()
                if self.on_end is not None:   # the user's reader takes back what it handed over
                    try:
                        self.on_end()
                    except Exception as end_error:
                        log.error("Desktop watch end hook failed: %s", type(end_error).__name__)
                return

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="grillo-desktop-watch", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()