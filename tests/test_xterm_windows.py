# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What is typed in the terminal of VS Code is in its field, a password too: on Windows nothing that reads an element
gives it. The elements are fake ones; the letters are made up."""

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("only on Windows", allow_module_level=True)

from grillo import diagnosis, events, reader, screen, xterm, xterm_windows

TYPED = "pkz"


class El:
    """A text field of a page, for UI Automation."""
    CurrentControlType, CurrentProcessId, CurrentIsPassword, CurrentName = 50004, 5, False, "Terminal 1"
    CachedName = CurrentName

    def __init__(self, rid, place=(770, 713, 7, 18)):
        self.rid, self.place = rid, place

    @property
    def CurrentBoundingRectangle(self):
        left, top, width, height = self.place
        return SimpleNamespace(left=left, top=top, right=left + width, bottom=top + height)

    def GetRuntimeId(self):
        return self.rid

    def GetCurrentPropertyValue(self, pid):
        return {events.PROPERTIES["ha_valore"]: True, events.PROPERTIES["valore"]: TYPED,
                events.PROPERTIES["nome"]: self.CurrentName, events.PROPERTIES["tipo"]: 50004,
                events.PROPERTIES["rect"]: self.place, events.PROPERTIES["pid"]: 5,
                events.PROPERTIES["rid"]: self.rid}.get(pid)

    GetCachedPropertyValue = GetCurrentPropertyValue


@pytest.fixture
def page(monkeypatch):
    """page.focus: the field with the focus; page.terminal: what its surroundings tell."""
    p = SimpleNamespace(focus=El((42, 1)), terminal=True)

    def parts(found):
        if isinstance(p.terminal, Exception):
            raise p.terminal
        if not p.terminal:
            raise LookupError("not a terminal")

    monkeypatch.setattr(xterm_windows, "_known", {})
    monkeypatch.setattr(xterm_windows, "_focus", lambda window: p.focus)
    monkeypatch.setattr(xterm_windows, "_Parts", parts)
    monkeypatch.setattr(events, "uia", lambda: SimpleNamespace(GetFocusedElement=lambda: p.focus))
    monkeypatch.setattr(events, "_col_focus", lambda: p.focus)
    monkeypatch.setattr(events, "_in_front", lambda: 1)
    monkeypatch.setattr(events, "hung", lambda *a: False)
    monkeypatch.setattr(events, "_text_pattern", lambda el: pytest.fail("the field was asked"))
    return p


def test_object_navigation(page):
    d = events.describe(page.focus)
    assert d["classe"] == xterm.CLASS and TYPED not in repr(d) and TYPED not in reader.phrase(d)
    page.terminal, page.focus = False, El((42, 2))
    assert TYPED in reader.phrase(events.describe(page.focus))


def test_in_doubt_it_is_taken_as_a_terminal(page):
    page.terminal = OSError("no answer")
    d = events.describe(page.focus)
    assert d["in_arrivo"] and d["classe"] == xterm.CLASS and TYPED not in repr(d)


def test_another_small_field_is_not_the_one_with_the_focus(page):
    """Object navigation goes to it while the focus is in the terminal."""
    other = events.describe(El((42, 9)))
    assert other["valore"] == TYPED
    events.describe(page.focus)
    assert events.describe(El((42, 9)))["valore"] == TYPED


def test_a_field_that_grows_while_a_character_is_composed(page):
    events.describe(page.focus)
    page.focus.place = (770, 713, 90, 18)
    assert TYPED not in repr(events.describe(page.focus))


def test_reading_the_window(page, monkeypatch):
    monkeypatch.setattr(reader.events, "descendants", lambda window: [events.describe(page.focus)])
    assert reader._window_phrases(1) and TYPED not in repr(reader._window_phrases(1))


def test_the_assistant(page):
    label = screen._focused(SimpleNamespace(GetFocusedElement=lambda: page.focus))
    assert "Terminal 1" in label and TYPED not in label
    assert screen._value(SimpleNamespace(element=page.focus)) == ""
    page.terminal, page.focus = False, El((42, 2))
    assert TYPED in screen._focused(SimpleNamespace(GetFocusedElement=lambda: page.focus))
    assert screen._value(SimpleNamespace(element=page.focus)) == TYPED


@pytest.mark.parametrize("name, args", [("selection", ()), ("text_at_cursor", (3,)), ("line_and_position", ()),
                                        ("line_with_selection", ()), ("text_from_here", ()), ("document_text", ())])
def test_the_text_with_the_focus(page, monkeypatch, name, args):
    monkeypatch.setattr(events, "_ask", lambda fn, default=None, *more: fn())
    assert getattr(events, name)(*args) is None


def test_what_is_watched(page):
    assert events._value_or_name(page.focus) == "Terminal 1"


def test_the_report_of_a_problem(page):
    for texts in (False, True):
        assert TYPED not in diagnosis.element_line(events.describe(page.focus), reader, texts)


def test_the_rows_are_those_of_the_field_asked(page, monkeypatch):
    monkeypatch.setattr(xterm_windows, "screen", lambda window: "rows")
    assert events.xterm_screen((42, 1)) == "rows"
    with pytest.raises(LookupError):
        events.xterm_screen((42, 7))


def test_a_field_that_does_not_answer_gives_nothing(page, monkeypatch):
    monkeypatch.setattr(El, "GetRuntimeId", lambda self: (_ for _ in ()).throw(OSError("no answer")))
    assert events.holds_keys(page.focus) and events._value_or_name(page.focus) == "Terminal 1"


def test_a_program_that_hangs_does_not_hold_the_reader(page, monkeypatch):
    """Object navigation describes elements on the reader's thread: every key waits for it."""
    import threading
    import time

    go = threading.Event()
    monkeypatch.setattr(xterm_windows, "_focus", lambda window: go.wait(20))
    monkeypatch.setattr(events, "FOCUS_WAIT", 0.2)
    try:
        began = time.perf_counter()
        d = events.describe(page.focus)
        assert time.perf_counter() - began < 2 and d["in_arrivo"] and TYPED not in repr(d)
    finally:
        go.set()
    monkeypatch.setattr(events, "hung", lambda *a: True)        # known as hung: not asked at all
    monkeypatch.setattr(xterm_windows, "_focus", lambda window: pytest.fail("asked"))
    assert TYPED not in repr(events.describe(page.focus))


@pytest.mark.parametrize("chromium", [False, True])
def test_a_field_without_a_place_is_hidden_only_in_a_page(page, monkeypatch, chromium):
    page.terminal, page.focus = False, El((42, 3), (0, 0, 0, 0))
    monkeypatch.setattr(xterm_windows, "draws_pages", lambda window: chromium, raising=False)
    d = events._focus_now_here()
    assert (TYPED in repr(d)) is not chromium and bool(d.get("in_arrivo")) is chromium


def test_the_windows_of_chromium():
    import ctypes

    assert not xterm_windows.draws_pages(ctypes.windll.user32.GetDesktopWindow())
