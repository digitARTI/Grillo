# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the IAccessible2 base with a fake text object (grillo/ia2.py). They need Windows."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


class FakeText:
    """Just enough IAccessibleText for a paragraph "Seconda parola qui" with the cursor on "c"."""

    def __init__(self, text="Seconda parola qui", cursor=2, selezioni=()):
        self.t, self.caretOffset, self.sel = text, cursor, list(selezioni)
        self.nCharacters = len(text)

    @property
    def nSelections(self):
        return len(self.sel)

    def selection(self, i):
        return self.sel[i]

    def text(self, a, b):
        return self.t[a:b]

    def textAtOffset(self, off, boundary):
        if boundary == 0:
            return off, off + 1, self.t[off:off + 1]
        if boundary == 1:
            begin = self.t.rfind(" ", 0, off) + 1
            end = self.t.find(" ", off)
            end = len(self.t) if end < 0 else end
            return begin, end, self.t[begin:end]
        if boundary == 4:
            return 0, len(self.t), self.t
        raise ValueError(boundary)


class Broken:
    def __getattr__(self, name):
        raise OSError("oggetto sparito")


@pytest.fixture
def ia2(monkeypatch):
    from grillo import ia2

    monkeypatch.setattr(ia2, "_text", lambda object: object)  # the fake is already its own IAccessibleText
    return ia2


def test_character_word_and_line_at_the_caret(ia2):
    t = FakeText()
    assert ia2.text_at_cursor(t, 0) == "c"
    assert ia2.text_at_cursor(t, 2) == "Seconda"
    assert ia2.text_at_cursor(t, 3) == "Seconda parola qui"


def test_line_and_position_of_the_caret(ia2):
    assert ia2.line_and_position(FakeText()) == ("Seconda parola qui", 2)


def test_selection(ia2):
    assert ia2.selection(FakeText(selezioni=[(8, 14)])) == "parola"
    assert ia2.selection(FakeText()) == ""


def test_there_is_a_caret_only_with_a_valid_offset(ia2):
    assert ia2.has_caret(FakeText()) and not ia2.has_caret(FakeText(cursor=-1))


def test_an_object_that_raises_stops_nothing(ia2):
    broken = Broken()
    assert ia2.text_at_cursor(broken, 0) is None and ia2.line_and_position(broken) is None
    assert ia2.selection(broken) == "" and ia2.has_caret(broken) is False


def test_without_the_libreoffice_library_there_is_no_ia2(ia2, monkeypatch):
    monkeypatch.setattr(ia2, "_FOLDERS", [r"C:\\non\\esiste"])
    monkeypatch.setattr(ia2, "_types", [])
    assert ia2.types() is None and ia2.from_event(1, -4, 0) is None


def test_a_selection_made_backwards_is_read_anyway(ia2):
    # Shift+Home: LibreOffice gives the ends from the end to the start.
    assert ia2.selection(FakeText(text="Prima riga del documento", selezioni=[(24, 0)])) == "Prima riga del documento"



def test_at_the_end_of_the_text_the_character_is_empty(ia2):
    # LibreOffice may raise when asked for the character after the last one: the reader will say "end".
    class AtTheEnd(FakeText):
        def textAtOffset(self, off, boundary):
            if off >= self.nCharacters:
                raise ValueError("oltre la fine")
            return super().textAtOffset(off, boundary)

    assert ia2.text_at_cursor(AtTheEnd(text="abc", cursor=3), 0) == ""
