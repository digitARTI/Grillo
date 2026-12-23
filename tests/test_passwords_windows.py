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


# --- the windows in front, and the pages that are not there yet ------------------------------------------------

@pytest.fixture
def others(monkeypatch):
    """The windows of the tests are of this process, that is left out: here they count as those of another."""
    from grillo import passwords_windows

    monkeypatch.setattr(passwords_windows.os, "getpid", lambda: 0)
    return passwords_windows


def _front(*children, title="Davanti"):
    """A second window, in front of the other: real_window puts both in the same place."""
    return real_window(*children, title=title)


def _raise(hwnd, move=(0, 0)):
    import win32con
    import win32gui

    x, y, *__ = win32gui.GetWindowRect(hwnd)
    win32gui.SetWindowPos(hwnd, win32con.HWND_TOPMOST, x + move[0], y + move[1], 0, 0,
                          win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE)


def test_a_password_in_a_window_in_front_is_covered(others):
    import win32con
    import win32gui

    from grillo import passwords

    field = ("EDIT", "segreta", win32con.WS_BORDER | win32con.ES_PASSWORD, (10, 50, 150, 25))
    with real_window() as (under,), _front(field) as (over, secret):
        _raise(over)
        assert passwords.fields(under) == [win32gui.GetWindowRect(secret)]
        assert passwords.fields(over) == [win32gui.GetWindowRect(secret)]
        _raise(over, move=(600, 300))  # beside it
        assert passwords.fields(under) == []


def test_a_window_in_front_that_does_not_answer_is_covered_whole(others, monkeypatch):
    from grillo import passwords

    with real_window() as (under,), _front() as (over,):
        _raise(over)
        ask = others._search

        def search(hwnd):
            if hwnd == over:
                raise OSError("timeout")
            return ask(hwnd)

        monkeypatch.setattr(others, "_search", search)
        assert passwords.fields(under) == [others._place(over)]


@pytest.mark.parametrize("times, taken", [(1, True), (2, True), (9, False)])
def test_an_element_that_goes_away_starts_the_search_again(others, monkeypatch, times, taken):
    from comtypes import COMError

    from grillo import passwords

    ask, left = others._search, [None] * times

    def search(hwnd):
        if left:
            left.pop()
            raise COMError(-2147220991, "gone", None)
        return ask(hwnd)

    monkeypatch.setattr(others, "_search", search)
    with _window() as (top, *__):
        if taken:
            assert len(passwords.fields(top)) == 1
        else:
            with pytest.raises(passwords.CannotTell):
                passwords.fields(top)


def test_a_browser_without_its_page_gives_no_picture(others, monkeypatch):
    """Edge just opened answers at once, with no fields and no page."""
    from grillo import page_wait, passwords

    monkeypatch.setattr(page_wait, "PAGE_SECONDS", 0.2)
    monkeypatch.setattr(page_wait, "PAUSE", 0.05)
    monkeypatch.setattr(others, "_BROWSERS", ("#32770",))  # the class of the test windows
    with _window() as (top, *__), pytest.raises(passwords.CannotTell):
        passwords.fields(top)


def _full(kind="BUTTON", style=0):
    return real_window((kind, "Ricorda", style, (0, 0, 2000, 2000)))


def test_a_window_of_a_browser_that_never_has_a_page_is_pictured_at_once(others, monkeypatch):
    """The menus and the bubbles of Edge say what is in them."""
    from grillo import page_wait, passwords

    monkeypatch.setattr(others, "_BROWSERS", ("#32770",))
    monkeypatch.setattr(page_wait.time, "sleep", lambda s: pytest.fail("waited"))
    with _full() as (top, *__):
        assert others.secure_fields(top) == [] and others.browser_shown(top)
    with real_window() as (under,), _full() as (over, *__):
        monkeypatch.setattr(others, "_shows_pages", lambda h: {"x"} if h == over else set())
        _raise(over)
        assert passwords.fields(under) == []


def test_a_browser_that_has_made_the_window_of_the_page_is_waited_for(others, monkeypatch):
    from grillo import page_wait, passwords

    monkeypatch.setattr(page_wait, "PAGE_SECONDS", 0.2)
    monkeypatch.setattr(page_wait, "PAUSE", 0.05)
    monkeypatch.setattr(others, "_shows_pages", lambda h: {others._PAGE})
    with _full() as (top, *__), pytest.raises(passwords.CannotTell):
        passwords.fields(top)


def test_a_browser_in_front_without_its_page_is_covered_at_once(others, monkeypatch):
    from grillo import page_wait, passwords

    monkeypatch.setattr(page_wait.time, "sleep", lambda s: pytest.fail("waited"))
    with real_window() as (under,), _front() as (over,):
        monkeypatch.setattr(others, "_shows_pages", lambda h: {others._PAGE} if h == over else set())
        _raise(over)
        assert passwords.fields(under) == [others._place(over)]


def test_a_browser_is_followed_for_longer_also_when_it_is_in_front(others, monkeypatch):
    with real_window() as (under,), _front() as (over,):
        _raise(over)
        assert not others.browser_shown(under)
        monkeypatch.setattr(others, "_shows_pages", lambda h: h == over)
        assert others.browser_shown(under)


def test_a_hidden_window_gives_no_picture(others):
    import win32gui

    from grillo import passwords

    with _window() as (top, *__):
        win32gui.ShowWindow(top, 0)
        with pytest.raises(passwords.CannotTell):
            passwords.fields(top)
