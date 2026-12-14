# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of reading a page after a navigation (grillo/page.py): which window is read, and when
the kept reading is answered again instead of read again. page.py loads web.py, which loads
user32, so Windows is required.

Run them on Windows (python -m pytest tests/test_page_windows.py); elsewhere they are skipped."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


@pytest.fixture
def page():
    return pytest.importorskip("grillo.page")


def _voice(page, name, kind):
    v = page.web.Entry()
    v.el, v.rid = object(), ()
    v.name, v.kind = name, kind
    v.level, v.ref, v.aria, v.tab = 0, 0, "", False
    return v


@pytest.fixture
def window(page, monkeypatch):
    """A window with a page whose title and reading can be moved: a navigation changes the title
    (the window keeps its handle), and web.build answers the index of the page that is there."""
    import win32gui
    from grillo import web

    state = {"title": "Pagina", "builds": 0}

    def build(hwnd):
        state["builds"] += 1
        index = web.Index(hwnd, state["title"])
        index.voices.append(_voice(page, "Contatti", web._LINK))
        index.complete = True
        return index

    monkeypatch.setattr(win32gui, "IsWindow", lambda h: h == 7)
    monkeypatch.setattr(win32gui, "GetWindowText", lambda h: state["title"])
    monkeypatch.setattr(web, "window_title", lambda h: state["title"])
    monkeypatch.setattr(web, "build", build)
    page._last.clear()
    page._current = 0
    yield state
    page._last.clear()
    page._current = 0


def test_the_reading_is_kept_while_the_window_shows_the_same_page(page, window):
    hwnd, kept = page.index(7)
    assert kept.title == "Pagina" and window["builds"] == 1
    assert page.index(7)[1] is kept  # the same page: answered again, not read again
    assert window["builds"] == 1


def test_after_a_navigation_the_new_page_is_read(page, window):
    """A link click navigates in the same window: the handle does not change but the page does,
    and the window's title is no longer the one that was read, so the page is read again."""
    page.index(7)
    window["title"] = "Pagina dopo il click"
    assert page.index(7)[1].title == "Pagina dopo il click"
    assert window["builds"] == 2


def test_force_reads_the_page_again(page, window):
    page.index(7)
    page.index(7, force=True)
    assert window["builds"] == 2


def test_after_a_navigating_click_the_window_read_before_is_read(page, monkeypatch):
    """The foreground is briefly no window after a click that navigated (GetForegroundWindow
    returns 0): the page is read from the window read before, which keeps its handle."""
    import win32gui

    monkeypatch.setattr(win32gui, "GetForegroundWindow", lambda: 0)
    monkeypatch.setattr(win32gui, "IsWindow", lambda h: h == 7)
    monkeypatch.setattr(page, "_current", 7)
    assert page._window_to_read() == 7


def test_the_window_in_front_is_the_one_read(page, monkeypatch):
    import win32gui

    monkeypatch.setattr(win32gui, "GetForegroundWindow", lambda: 8)
    monkeypatch.setattr(win32gui, "IsWindow", lambda h: h in (7, 8))
    monkeypatch.setattr(win32gui, "GetWindowText", lambda h: "Pagina")
    monkeypatch.setattr(page, "_current", 7)
    assert page._window_to_read() == 8


def test_grillo_s_own_window_in_front_reads_the_page_read_before(page, monkeypatch):
    """After a request typed in Grillo's window the foreground does not always go back to the
    browser (Windows may refuse it): Grillo's window is not a page, the one read before is."""
    import win32gui

    monkeypatch.setattr(win32gui, "GetForegroundWindow", lambda: 8)
    monkeypatch.setattr(win32gui, "IsWindow", lambda h: h in (7, 8))
    monkeypatch.setattr(win32gui, "GetWindowText", lambda h: "Grillo" if h == 8 else "Pagina")
    monkeypatch.setattr(page.screen, "is_own", lambda h: h == 8)
    monkeypatch.setattr(page, "_current", 7)
    assert page._window_to_read() == 7


def test_the_page_text_is_each_name_once(page):
    index = page.web.Index(1, "Pagina")
    index.voices = [_voice(page, "Uno", page.web._TEXT), _voice(page, "Due", page.web._TEXT),
                    _voice(page, "Uno", page.web._TEXT)]
    assert page._page_text(index) == "Uno\nDue"


def test_the_page_text_is_bounded(page):
    index = page.web.Index(1, "Pagina")
    index.voices = [_voice(page, f"Parola{i}", page.web._TEXT) for i in range(page.ASK_TEXT // 5)]
    text = page._page_text(index)
    assert len(text) <= page.ASK_TEXT and text.startswith("Parola0")