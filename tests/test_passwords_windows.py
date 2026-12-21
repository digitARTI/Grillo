# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The password fields of a real window, asked to UI Automation (grillo/passwords.py). Only on Windows."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


@pytest.fixture
def window():
    import win32con
    import win32gui

    top = win32gui.CreateWindow("STATIC", "Grillo passwords", win32con.WS_OVERLAPPEDWINDOW | win32con.WS_VISIBLE,
                                50, 50, 300, 200, 0, 0, 0, None)
    style = win32con.WS_CHILD | win32con.WS_VISIBLE | win32con.WS_BORDER
    win32gui.CreateWindow("EDIT", "anna", style, 10, 10, 150, 25, top, 0, 0, None)
    secret = win32gui.CreateWindow("EDIT", "segreta", style | win32con.ES_PASSWORD, 10, 50, 150, 25, top, 0, 0, None)
    yield top, secret
    win32gui.DestroyWindow(top)


def test_only_the_password_field_is_found(window):
    import win32gui

    from grillo import passwords

    top, secret = window
    assert passwords.fields(top) == [win32gui.GetWindowRect(secret)]


def test_a_window_that_is_gone_gives_no_picture(window):
    import win32gui

    from grillo import passwords

    top, __ = window
    win32gui.DestroyWindow(top)
    with pytest.raises(passwords.CannotTell):
        passwords.fields(top)
