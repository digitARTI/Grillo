# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The windows of the desktop for the assistant's tools, with the same calls on Windows and on macOS.

A window is an int: on Windows its HWND, on macOS a number that grillo/mac/ax.py gives to each window it meets
(macOS has no handle a program can use for the windows of the others). On Windows every call is the win32gui call
the tools used before, looked up when it is made: the tests that replace win32gui still see their replacement.
"""

import sys

MAC = sys.platform == "darwin"


def foreground() -> int:
    """The window in front, or 0."""
    if MAC:
        from .mac import ax

        return ax.foreground()
    import win32gui

    return win32gui.GetForegroundWindow()


def title(w: int) -> str:
    if MAC:
        from .mac import ax

        return ax.title(w)
    import win32gui

    return win32gui.GetWindowText(w)


def rect(w: int) -> tuple[int, int, int, int]:
    """(left, top, right, bottom) on the screen: pixels on Windows, points on macOS (as the mouse and the images)."""
    if MAC:
        from .mac import ax

        return ax.rect(w)
    import win32gui

    return win32gui.GetWindowRect(w)


def exists(w: int) -> bool:
    if MAC:
        from .mac import ax

        return ax.exists(w)
    import win32gui

    return bool(win32gui.IsWindow(w))


def minimized(w: int) -> bool:
    if MAC:
        from .mac import ax

        return ax.minimized(w)
    import win32gui

    return bool(win32gui.IsIconic(w))


def class_name(w: int) -> str:
    """The Windows class of the window (the remote sessions are recognized by it); '' on macOS."""
    if MAC:
        return ""
    import win32gui

    return win32gui.GetClassName(w)


def pid(w: int) -> int:
    """The process of the window, or 0."""
    if MAC:
        from .mac import ax

        return ax.pid(w)
    import win32process

    return win32process.GetWindowThreadProcessId(w)[1]
