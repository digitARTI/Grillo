# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The text of a classic Edit control read with its own messages (grillo/edit_text.py), for the fields that do not
give their text to UI Automation, such as the WinForms TextBox. Here the window is faked, so they run everywhere."""

from types import SimpleNamespace

import pytest

from grillo import edit_text
from grillo.i18n import _

CHARACTER, WORD, LINE = 0, 2, 3


class FakeEdit:
    """An Edit control: positions in UTF-16 units, lines given by where they start, as Windows does."""

    def __init__(self, text: str, start: int, end: int | None = None, wraps: tuple[int, ...] = ()):
        self.raw = text.encode("utf-16-le", "surrogatepass")
        self.sel = (start, start if end is None else end)
        units = len(self.raw) // 2
        hard = [i + 2 for i in range(units) if self.raw[2 * i:2 * i + 4] == "\r\n".encode("utf-16-le")]
        self.starts = sorted({0, *hard, *wraps})

    def _bounds(self, line: int) -> tuple[int, int]:
        start = self.starts[line]
        end = self.starts[line + 1] if line + 1 < len(self.starts) else len(self.raw) // 2
        if self.raw[2 * end - 4:2 * end] == "\r\n".encode("utf-16-le") and end > start:
            end -= 2
        return start, end

    def selected(self):
        return self.sel

    def send(self, message: int, w: int = 0, l: int = 0) -> int:
        if message == edit_text.EM_LINEFROMCHAR:
            return max(i for i, s in enumerate(self.starts) if s <= w)
        if message == edit_text.EM_LINEINDEX:
            return self.starts[w]
        if message == edit_text.EM_LINELENGTH:
            start, end = self._bounds(self.send(edit_text.EM_LINEFROMCHAR, w))
            return end - start
        if message == edit_text.EM_GETLINECOUNT:
            return len(self.starts)
        raise AssertionError(hex(message))

    def line(self, number: int, units: int) -> bytes:
        start, end = self._bounds(number)
        return self.raw[2 * start:2 * min(end, start + units)]

    def text(self, units: int) -> bytes:
        return self.raw[:2 * units]


def field(*args, **more) -> edit_text.Field:
    return edit_text.Field(FakeEdit(*args, **more))


def test_the_line_and_the_characters_before_the_cursor():
    assert field("one\r\ntwo three\r\nfour", 9).line_and_position() == ("two three", 4)
    assert field("", 0).line_and_position() == ("", 0)


def test_a_line_wrapped_on_the_screen_is_only_its_piece():
    f = field("alfa beta gamma", 6, wraps=(5, 10))
    assert f.at_cursor(LINE) == "beta " and f.line_and_position() == ("beta ", 1)


@pytest.mark.parametrize("at, text", [(0, "a"), (1, " "), (2, "\U0001f600"), (4, "b"), (5, "\r\n"), (7, "c"), (8, "")])
def test_the_character_at_the_cursor(at, text):
    assert field("a \U0001f600b\r\nc", at).at_cursor(CHARACTER) == text


@pytest.mark.parametrize("at, text", [(0, "ciao "), (2, "ciao "), (5, "mondo"), (10, ", "), (12, "ok"), (14, "")])
def test_the_word_at_the_cursor(at, text):
    assert field("ciao mondo, ok", at).at_cursor(WORD) == text


def test_far_in_a_very_long_line_the_cursor_is_not_at_the_end():
    f = field("x" * 5000 + "y" * 10, 5000)
    assert f.at_cursor(CHARACTER) == "y" and f.line_and_position()[1] == 5000
    assert len(f.at_cursor(LINE)) == edit_text.LINE_SAID
    with pytest.raises(OSError):
        field("x" * 70_000, 69_000).at_cursor(CHARACTER)


def test_the_selection_as_it_is():
    assert field("one two\r\nthree", 3, 4).selection(100) == " "
    assert field("one two\r\nthree", 4, 11).selection(100) == "two\r\nth"
    assert field("one", 1).selection(100) == ""
    assert field("x" * 500, 0, 500).selection(100) == "x" * 100


def test_the_selected_part_of_the_line():
    assert field("one\r\ntwo three", 9, 14).line_with_selection() == ("two three", 4, (4, 9))
    assert field("one\r\ntwo", 1, 8).line_with_selection() == ("one", 1, (1, 3))   # it goes on in the next line
    assert field("one", 1).line_with_selection() == ("one", 1, None)


def test_from_the_cursor_on_and_all_the_text():
    f = field("one\r\ntwo", 5)
    assert f.from_cursor(100) == "two" and f.from_cursor(2) == "tw"
    assert f.document(100) == "one\r\ntwo" and f.document(2) == "on"


@pytest.mark.parametrize("name, real, edit", [
    ("Edit", "Edit", True), ("WindowsForms10.EDIT.app.0.2dc4f4e_r10_ad1", "WindowsForms10.EDIT.app.0.2", True),
    ("TEdit", "Edit", True), ("WindowsForms10.RichEdit20W.app.0.2", "WindowsForms10.RichEdit20W.app.0.2", False),
    ("RICHEDIT50W", "RICHEDIT50W", False), ("Scintilla", "Scintilla", False), ("", "", False)])
def test_which_windows_are_edit_controls(name, real, edit):
    assert edit_text.is_edit(name, real) is edit


# --- in events: only where UI Automation has no text ------------------------------------------------------------

@pytest.fixture
def events(monkeypatch):
    from grillo import events

    el = SimpleNamespace(GetCurrentPattern=lambda pid: None, CurrentNativeWindowHandle=7, CurrentControlType=50030)
    monkeypatch.setattr(events, "_col_focus", lambda: el)
    monkeypatch.setattr(events, "_text_pattern", lambda el: None)
    return events


def test_a_field_without_the_text_pattern_is_read_with_its_messages(events, monkeypatch):
    monkeypatch.setattr(edit_text, "of", lambda hwnd: field("ciao mondo\r\nfine", 0, 5) if hwnd == 7 else None)
    assert events.text_at_cursor(LINE) == "ciao mondo"
    assert events.line_and_position() == ("ciao mondo", 0)
    assert events.line_with_selection() == ("ciao mondo", 0, (0, 5))
    assert events.selection() == "ciao "
    assert events.text_from_here() == events.document_text() == "ciao mondo\r\nfine"
    assert events.more_lines() is True


def test_where_the_text_cannot_be_read_nothing_is_claimed(events, monkeypatch):
    monkeypatch.setattr(edit_text, "of", lambda hwnd: None)
    assert events.selection() is None and events.text_at_cursor(LINE) is None


def test_an_unreadable_selection_is_not_said_to_be_empty(fake_reader, monkeypatch, language):
    l = fake_reader
    monkeypatch.setattr(l.module, "selection", lambda d: None)
    import grillo.reader as reader
    l._read, l._vk = (reader._SELECTION, 0.0), 0x27
    l._cursor(1.0)
    l.read_selection()
    assert l.voice.spoken == [_("The selection cannot be read here")] * 2
    assert l._selected == ""
