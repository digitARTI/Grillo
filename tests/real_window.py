# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""A real window for the tests on Windows, on a thread of its own that handles its messages: UI Automation asks the
window's thread, and one busy with the test would never answer."""

import contextlib
import sys
import threading


def with_screen() -> bool:
    """A session with a screen: over SSH (session 0) every element is off the screen for UI Automation."""
    if sys.platform != "win32":
        return False
    import ctypes

    session, k = ctypes.c_ulong(), ctypes.windll.kernel32
    return bool(k.ProcessIdToSessionId(k.GetCurrentProcessId(), ctypes.byref(session)) and session.value)


@contextlib.contextmanager
def real_window(*children, title="Grillo test"):
    """children: (class, text, style, (x, y, width, height)). Gives the handles: [window, child, child...]."""
    import win32con
    import win32gui

    handles, ready = [], threading.Event()

    def run():
        try:
            handles.append(win32gui.CreateWindow("#32770", title, win32con.WS_OVERLAPPEDWINDOW | win32con.WS_VISIBLE,
                                                 50, 50, 300, 200, 0, 0, 0, None))
            for name, text, style, place in children:
                handles.append(win32gui.CreateWindow(name, text, win32con.WS_CHILD | win32con.WS_VISIBLE | style,
                                                     *place, handles[0], 0, 0, None))
        finally:
            ready.set()
        win32gui.PumpMessages()
        win32gui.DestroyWindow(handles[0])  # only its own thread can

    t = threading.Thread(target=run, daemon=True)
    t.start()
    ready.wait(5)
    assert len(handles) == len(children) + 1, "the test window was not made"
    try:
        yield handles
    finally:
        import win32api

        win32api.PostThreadMessage(t.ident, win32con.WM_QUIT, 0, 0)
        t.join(3)
        assert not win32gui.IsWindow(handles[0]), "the test window is still open"
