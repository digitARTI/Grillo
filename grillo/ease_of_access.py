# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Tells Windows that Grillo is the screen reader of this user, so that it starts the copy on the secure desktop.

Windows keeps a list of assistive technologies (HKLM\...\Accessibility\ATs\<name>, written by the all-users
installer: StartExe is python\grillo_protetto.exe). When the user's Grillo writes 3 in
HKCU\...\AccessibilityTemp\<name> and presses Win+U, Windows starts the registered program, as SYSTEM, on the
secure desktop (UAC prompt, sign-in) as well; 2 and Win+U at exit tell it the reader is gone. It is what NVDA does
(easeOfAccess.notify). Windows also starts the program in the user's session, on the normal desktop: that copy
exits silently (grillo_protetto.exe).

Only with the all-users install, with the key of this install, and with no other screen reader running.
"""

import logging
import os
from pathlib import Path
from typing import Callable

from . import install_mode

log = logging.getLogger("grillo.ease_of_access")

AT_NAME = "grillo"
ATS_KEY = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo"
TEMP_KEY = r"Software\Microsoft\Windows NT\CurrentVersion\AccessibilityTemp"
ON = 3
OFF = 2
LAUNCHER = "grillo_protetto.exe"
_READERS = {"nvda.exe": "NVDA", "jfw.exe": "JAWS"}   # Narrator does not count: it steps aside by itself


def _start_exe() -> str | None:
    """StartExe of the ATs key (64-bit view), None if the key or the value is not there."""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, ATS_KEY, 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            value, kind = winreg.QueryValueEx(key, "StartExe")
    except OSError:
        return None
    return value if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) and isinstance(value, str) else None


def _process_names() -> set[str]:
    from . import receivers

    return receivers.open_processes()


def registered(root: Path, read_start_exe: Callable[[], str | None] = _start_exe) -> bool:
    """The ATs key points at the launcher of this install (not at another folder's)."""
    start = read_start_exe()
    return bool(start) and os.path.normcase(os.path.normpath(start)) == os.path.normcase(
        os.path.normpath(root / "python" / LAUNCHER))


def other_reader(names: Callable[[], set[str]] = _process_names) -> str | None:
    """"NVDA" or "JAWS" if it is running in this session (two readers would speak together), else None."""
    open_ones = names()
    return next((name for exe, name in _READERS.items() if exe in open_ones), None)


def registered_here(root: Path, registered=registered, all_users=install_mode.all_users) -> bool:
    """All-users install and the ATs key is this install's: Windows may start the copy of this Grillo. Outside an
    all-users install the registry is not even read."""
    return bool(all_users(root) and registered(root))


def wanted(root: Path, enabled: bool, registered=registered, other_reader=other_reader,
           all_users=install_mode.all_users) -> bool:
    """Whether to tell Windows: all-users install, the user wants it (and the reader runs), the key is this
    install's, no other reader. In this order: outside an all-users install the registry is not even read."""
    return bool(all_users(root) and enabled and registered(root) and other_reader() is None)


def _write_temp(value: int, name: str = AT_NAME) -> None:
    import winreg

    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, TEMP_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, value)


def _press_win_u() -> None:
    """Win+U with SendInput (down Win, down U, up U, up Win): Windows reads it as the Ease of Access request."""
    import ctypes
    from ctypes import wintypes

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class MOUSEINPUT(ctypes.Structure):   # the union is as big as its biggest member
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _Union(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _Union)]

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT
    KEYUP, VK_LWIN, VK_U = 2, 0x5B, 0x55
    events = (INPUT * 4)()
    for item, (vk, flags) in zip(events, ((VK_LWIN, 0), (VK_U, 0), (VK_U, KEYUP), (VK_LWIN, KEYUP))):
        item.type = 1   # INPUT_KEYBOARD
        item.u.ki = KEYBDINPUT(vk, 0, flags, 0, 0)
    if user32.SendInput(4, events, ctypes.sizeof(INPUT)) != 4:
        raise OSError(ctypes.get_last_error(), "SendInput")


def notify(on: bool, write: Callable[[int], None] = _write_temp, press: Callable[[], None] = _press_win_u) -> None:
    """Tells Windows this Grillo is (on) or is no longer (off) the reader: the value, then Win+U. An error goes in
    the log and nothing else: the reader does not depend on this."""
    try:
        write(ON if on else OFF)
        press()
    except Exception as e:   # the registry or SendInput refused: nothing to do for the user
        log.warning("Windows was not told (%s): %s", "on" if on else "off", e)
