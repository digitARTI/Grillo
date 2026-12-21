# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The password fields of a real window, asked to UI Automation (grillo/passwords.py). Only on Windows."""

import pytest

from real_window import real_window, with_screen

pytestmark = pytest.mark.skipif(not with_screen(), reason="serve Windows, con lo schermo")


def _window():
    import win32con

    return real_window(("EDIT", "anna", win32con.WS_BORDER, (10, 10, 150, 25)),
                       ("EDIT", "segreta", win32con.WS_BORDER | win32con.ES_PASSWORD, (10, 50, 150, 25)))


def test_only_the_password_field_is_found():
    import win32gui

    from grillo import passwords

    with _window() as (top, __, secret):
        assert passwords.fields(top) == [win32gui.GetWindowRect(secret)]


def test_a_window_that_is_gone_gives_no_picture():
    from grillo import passwords

    with _window() as (top, *__):
        pass
    with pytest.raises(passwords.CannotTell):
        passwords.fields(top)
