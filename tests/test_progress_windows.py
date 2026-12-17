# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The progress bars of real windows (events.progress_bars): Windows is required, elsewhere they are skipped.

The window lives in another process, like those of real programs, and never takes the foreground."""

import subprocess
import sys
import time

import pytest



def _desktop() -> bool:
    """A session with a screen: over SSH (session 0) every element is off the screen for UI Automation."""
    import ctypes

    session = ctypes.c_ulong()
    k = ctypes.windll.kernel32
    return bool(k.ProcessIdToSessionId(k.GetCurrentProcessId(), ctypes.byref(session)) and session.value)


pytestmark = pytest.mark.skipif(sys.platform != "win32" or not _desktop(), reason="serve Windows, con lo schermo")

CHILD = r"""
import ctypes, sys, win32con, win32gui
ctypes.windll.comctl32.InitCommonControls()
c = win32gui.WNDCLASS()
c.lpszClassName, c.lpfnWndProc = "GrilloTestProgress", win32gui.DefWindowProc
win32gui.RegisterClass(c)
w = win32gui.CreateWindowEx(0x08000000, c.lpszClassName, "x", win32con.WS_POPUP, 50, 50, 400, 120, 0, 0, 0, None)
shown = win32con.WS_CHILD | win32con.WS_VISIBLE
win32gui.CreateWindow("Static", "Copying files", shown, 10, 5, 300, 20, w, 0, 0, None)
bar = win32gui.CreateWindow("msctls_progress32", "", shown | int(sys.argv[1]), 10, 40, 300, 20, w, 0, 0, None)
win32gui.SendMessage(bar, 0x402, 30, 0)
win32gui.ShowWindow(w, win32con.SW_SHOWNOACTIVATE)
print(w, bar, flush=True)
win32gui.PumpMessages()
"""
MARQUEE = 0x08


@pytest.fixture
def window():
    children = []

    def open_one(style=0):
        p = subprocess.Popen([sys.executable, "-c", CHILD, str(style)], stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        children.append(p)
        return tuple(map(int, p.stdout.readline().split()))

    yield open_one
    for p in children:
        p.kill()


def post(hwnd, message, wparam=0):
    import win32gui

    win32gui.SendMessage(hwnd, message, wparam, 0)


def test_the_percentage_of_a_classic_bar(window):
    from grillo import events

    w, bar = window()
    (one,) = events.progress_bars(w)
    assert one.percent == 30.0 and one.area > 0
    post(bar, 0x402, 55)
    (again,) = events.progress_bars(w)   # read again from its element, without searching
    assert again.percent == 55.0 and again.key == one.key


def test_a_bar_that_goes_away_is_noticed(window):
    from grillo import events

    w, bar = window()
    assert events.progress_bars(w)
    post(bar, 0x10)                      # WM_CLOSE: the control is destroyed
    assert events.progress_bars(w) == []


def test_a_marquee_has_no_percentage(window):
    from grillo import events

    w, _bar = window(MARQUEE)
    (one,) = events.progress_bars(w)
    assert one.percent is None


def test_the_texts_of_the_window(window):
    from grillo import events

    w, _bar = window()
    assert "Copying files" in events.window_texts(w)


def test_a_moving_bar_is_told(window):
    from grillo import events

    got = []
    w, bar = window()
    signals = events.Signals(lambda kind, t: None, on_change=lambda kind, hwnd: got.append((kind, hwnd)))
    assert signals.ready_flag.wait(5)
    post(bar, 0x402, 40)
    end = time.monotonic() + 3
    while (0x800E, bar) not in got and time.monotonic() < end:
        time.sleep(0.02)
    assert (0x800E, bar) in got
