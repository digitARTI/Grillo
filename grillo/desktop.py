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


def is_dialog(w: int) -> bool:
    """A dialog that asks something (a message box, a sheet): its OK answers the question. On Windows only the
    standard ones (class #32770): not yet those of WPF, WinForms and the Store apps."""
    if MAC:
        from .mac import ax

        return ax.is_dialog(w)
    return class_name(w) == "#32770"


def blocked(w: int) -> bool:
    """The window does not take clicks until its own dialog is answered: what is behind that dialog must not be
    pressed, even where the program would do it when asked (Qt does)."""
    if MAC:
        from .mac import ax

        return ax.blocked(w)
    import win32gui

    return bool(win32gui.IsWindow(w)) and not win32gui.IsWindowEnabled(w)


def dialog_over(w: int) -> bool:
    """A dialog of the window w is in front of it: one that blocks it, or a window that belongs to it."""
    if MAC:
        from .mac import ax

        return ax.dialog_over(w)
    if blocked(w):
        return True
    import win32con
    import win32gui

    owner = win32gui.GetForegroundWindow()
    for __ in range(10):  # a dialog can have opened another
        owner = win32gui.GetWindow(owner, win32con.GW_OWNER) if owner else 0
        if owner == w and w:
            return True
    return False


def pid(w: int) -> int:
    """The process of the window, or 0."""
    if MAC:
        from .mac import ax

        return ax.pid(w)
    import win32process

    return win32process.GetWindowThreadProcessId(w)[1]


def idle_ms() -> int:
    """Milliseconds since the last key, click or mouse movement of the user (anyone's: the system keeps one)."""
    if MAC:
        import Quartz as Q

        seconds = Q.CGEventSourceSecondsSinceLastEventType(Q.kCGEventSourceStateCombinedSessionState,
                                                           Q.kCGAnyInputEventType)
        return int(seconds * 1000)
    import win32api

    return (win32api.GetTickCount() - win32api.GetLastInputInfo()) & 0xFFFFFFFF


def primary_button_down() -> bool:
    """The main mouse button is held (the right one for a mouse set for the left hand)."""
    if MAC:
        import Quartz as Q

        # The button Quartz calls left (whether a left-hand setting is seen here is not verified).
        return bool(Q.CGEventSourceButtonState(Q.kCGEventSourceStateCombinedSessionState, Q.kCGMouseButtonLeft))
    import win32api

    return bool(win32api.GetAsyncKeyState(0x02 if win32api.GetSystemMetrics(23) else 0x01) & 0x8000)


def move_mouse(x: int, y: int) -> None:
    """The mouse pointer to (x, y) on the screen, without clicking: what is under it sees the mouse over."""
    if MAC:
        import Quartz as Q

        # A real movement event, not a warp: the pages and the apps show their hover only for an event.
        event = Q.CGEventCreateMouseEvent(None, Q.kCGEventMouseMoved, (x, y), Q.kCGMouseButtonLeft)
        Q.CGEventPost(Q.kCGHIDEventTap, event)
        return
    import win32api

    win32api.SetCursorPos((x, y))
