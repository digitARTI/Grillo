# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The echo in the console of Windows: a key is said only when its letter has appeared. The console here is a fake one
that answers as conhost of Windows 10 does (measured): the rows come without their trailing blanks, and the cursor is
the cell it is on, known from its rectangle. The letters are made up."""

import queue
from types import SimpleNamespace

import pytest

from grillo import echo
from grillo.app_modules import console

CELL, HEIGHT, LEFT, TOP = 8, 16, 190, 100
START, END = 0, 1


class Conhost:
    """A buffer of rows of `width` cells. write() puts what a program writes at the cursor."""

    def __init__(self, text="", width=20):
        self.width, self.rows, self.row, self.col = width, [""], 0, 0
        self.selected, self.questions, self.broken = False, 0, False
        self.write(text)

    def write(self, text):
        for c in text:
            if c == "\n":
                self._down()
            elif c == "\b":
                if self.col == 0 and self.row:
                    self.row, self.col = self.row - 1, self.width
                self.col = max(0, self.col - 1)
            else:
                line = self.rows[self.row].ljust(self.width)
                self.rows[self.row] = line[:self.col] + c + line[self.col + 1:]
                self.col += 1
                if self.col == self.width:
                    self._down()

    def _down(self):
        self.row, self.col = self.row + 1, 0
        while len(self.rows) <= self.row:
            self.rows.append("")

    def backspace(self):
        self.write("\b \b")

    # IUIAutomationTextPattern
    def GetSelection(self):
        self.questions += 1
        if self.broken:
            raise OSError("closed")
        at = (self.row, self.col)
        r = Span(self, (self.row, 0) if self.selected else at, (self.row, self.col + 1))
        return SimpleNamespace(Length=1, GetElement=lambda i: r)


class Span:
    def __init__(self, c, start, end):
        self.c, self.ends = c, [start, end]

    def Clone(self):
        return Span(self.c, *self.ends)

    def CompareEndpoints(self, mine, other, its):
        a, b = self.ends[mine], other.ends[its]
        return (a > b) - (a < b)

    def MoveEndpointByRange(self, mine, other, its):
        self.ends[mine] = other.ends[its]

    def MoveEndpointByUnit(self, mine, unit, n):
        assert unit == 3
        row, col = self.ends[mine]
        if n < 0:
            row = max(0, row + n + (1 if col else 0))
        else:
            row += n
        self.ends[mine] = (row, 0)

    def GetText(self, most):
        (r1, c1), (r2, c2) = self.ends
        rows = []
        for r in range(r1, r2 + 1):
            line = self.c.rows[r] if r < len(self.c.rows) else ""
            rows.append(line[c1 if r == r1 else 0:c2 if r == r2 else None].rstrip())
        text = "\r\n".join(rows)
        return text if most < 0 else text[:most]

    def GetBoundingRectangles(self):
        (r1, c1), (r2, c2) = self.ends
        out = []
        for r in range(r1, r2 + 1):
            a = c1 if r == r1 else 0
            b = c2 if r == r2 else self.c.width
            if b > a:
                out += [LEFT + a * CELL, TOP + r * HEIGHT, (b - a) * CELL, HEIGHT]
        return out


@pytest.fixture
def screen():
    c = Conhost("C:\\> ")
    return c, console.BeforeCursor(c)


def text_of(c, view, keep=False):
    begin, text = view.read(keep)
    return text


def test_the_text_before_the_cursor_has_its_blanks(screen):
    c, view = screen
    assert text_of(c, view) == "C:\\> "
    c.write("dir ")
    assert text_of(c, view) == "C:\\> dir "
    c.write("  ")
    assert text_of(c, view) == "C:\\> dir   "


def test_a_row_that_wraps_goes_on_and_a_line_that_ends_does_not(screen):
    c, view = screen
    c.write("x" * 17)   # 5 + 17: two cells on the next row
    assert text_of(c, view) == "C:\\> " + "x" * 17
    c.write("\nC:\\> ")
    assert text_of(c, view).endswith("x" * 2 + "\nC:\\> ")


def test_a_blank_in_the_last_cell_of_a_row_is_kept(screen):
    c, view = screen
    c.write("x" * 14)
    c.write(" ")
    assert c.col == 0
    assert text_of(c, view) == "C:\\> " + "x" * 14 + " "


def test_a_selection_is_not_where_one_types(screen):
    c, view = screen
    c.selected = True
    assert view.read(False) is None


def test_the_line_for_the_braille_display(screen):
    c, view = screen
    c.write("dir abc")
    c.col -= 3
    assert view.read(False) is not None
    assert view.line() == ("C:\\> dir abc", 9)


# --- the module -------------------------------------------------------------------------------

@pytest.fixture
def typing(monkeypatch):
    now = [100.0]
    clock = SimpleNamespace(perf_counter=lambda: now[0], sleep=lambda s: None)
    monkeypatch.setattr(console, "time", clock)
    monkeypatch.setattr(console.ConsoleModule, "_start", lambda self: None)
    m = console.ConsoleModule(SimpleNamespace(_q=queue.Queue()))
    c = Conhost("C:\\> ")
    m._before = console.BeforeCursor(c)
    m._in_text, m._moved_at = True, now[0]

    def look(seconds=0.004):
        now[0] += seconds
        m._look_for_letters(now[0])
        out = []
        while not m.l._q.empty():
            job = m.l._q.get()
            assert job[0] == "eco_apparsa" and job[1] is m
            out += [("-" if deleted else "") + ch for deleted, ch, _t in job[2]]
        return out

    def press(ch, vk=0x41):
        now[0] += 0.001
        m.key(vk)
        return m.typed(vk, ch, now[0])

    look()
    return SimpleNamespace(m=m, c=c, look=look, press=press, now=now)


def test_a_letter_is_said_when_it_appears(typing):
    assert typing.press("p") and typing.look() == []
    typing.c.write("p")
    assert typing.look() == ["p"]


def test_a_letter_that_does_not_appear_is_never_said(typing):
    for ch in "pqz":
        assert typing.press(ch)
    assert [x for _i in range(200) for x in typing.look()] == []
    assert typing.press("", 0x0D) is False
    typing.c.write("\nC:\\> ")
    assert typing.look() == [] and not typing.m._echo.waiting
    assert not any(ch in repr(vars(typing.m._echo)) for ch in "pqz") and typing.m._key[0] == 0x0D


def test_the_key_of_a_letter_is_not_kept(typing):
    typing.press("p", 0x50)
    assert typing.m._key[0] == 0


def test_a_space_ends_the_word_and_backspace_says_what_goes(typing):
    for ch in "p ":
        typing.press(ch)
        typing.c.write(ch)
        assert typing.look() == [ch]
    typing.press("", 0x08)
    typing.c.backspace()
    assert typing.look() == ["- "]


def test_letters_that_wrap_and_go_back(typing):
    said = []
    for ch in "abcdefghilmnopqrstuv":
        typing.press(ch)
        typing.c.write(ch)
        said += typing.look()
    assert said == list("abcdefghilmnopqrstuv")
    for _i in range(8):
        typing.press("", 0x08)
        typing.c.backspace()
        said = typing.look()
        assert len(said) == 1 and said[0][0] == "-"


def test_a_question_without_echo_after_many_lines(typing):
    """The screen goes on: the next line is another place."""
    for _i in range(40):
        typing.press("x")
        typing.c.write("x")
        assert typing.look() == ["x"]
        typing.press("", 0x0D)
        typing.c.write("\nuna riga\nDomanda: ")
        typing.look()
        typing.press("p")
        assert typing.look(0.3) == typing.look(0.3) == []
        typing.press("", 0x0D)
        typing.c.write("\nC:\\> ")
        typing.look()
        typing.look()


def test_the_stars_of_powershell_are_said_as_stars(typing):
    typing.press("p")
    typing.c.write("*")
    assert typing.look() == ["*"]


def test_an_arrow_and_a_modifier_are_left_to_the_reader(typing):
    assert typing.press("", 0x25) is False
    typing.press("p")
    assert typing.press("", 0xA0) is False   # Shift, between a letter and the screen
    typing.c.write("p")
    assert typing.look() == ["p"]


def test_a_console_that_closes_says_nothing_and_forgets(typing):
    typing.press("p")
    typing.c.broken = True
    assert typing.look() == [] and not typing.m._echo.waiting


def test_it_asks_nothing_when_nothing_happens(typing):
    for _i in range(40):
        typing.look(0.05)
    asked = typing.c.questions
    for _i in range(100):
        typing.look(0.05)
    assert typing.c.questions == asked


def test_out_of_the_text_the_keys_are_the_readers(typing):
    typing.m._in_text = False
    assert typing.press("p") is False


def test_waiting_is_only_as_long_as_the_limit():
    assert echo.LIMIT <= 0.5


def test_a_command_and_return_typed_before_it_is_looked_at(typing):
    for ch in "dir ":
        typing.press(ch)
    typing.press("", 0x0D)
    typing.press("p")
    typing.c.write("dir \nC:\\> p")
    assert typing.look() == list("dir")   # not the blank, nor the letter typed before the new prompt: it cannot be known
    assert typing.look(0.6) == [] and not typing.m._echo.waiting


@pytest.mark.parametrize("keys", [[(" ", 0x20)], [("", 0x08)], [("p", 0x50), (" ", 0x20)]])
def test_a_blank_typed_at_a_hidden_question_is_not_told_with_return(typing, keys):
    """Seen live with getpass: the blank after the question is not in the text once the line is over."""
    typing.press("x")
    typing.c.write("x\nDomanda: ")
    typing.look(0.6)
    typing.look()
    for ch, vk in keys:
        typing.press(ch, vk)
        assert typing.look() == []
    typing.press("", 0x0D)
    typing.c.write("\nNome: ")
    assert [x for _i in range(20) for x in typing.look()] == []


def test_a_letter_seen_before_its_key_is_heard_is_told_on_any_row(typing):
    """Seen live: the key that changed row was heard after the turn that saw the new row."""
    told = []
    for i in range(90):
        typing.now[0] += 0.002
        t = typing.now[0]
        typing.c.write("x")
        assert typing.look(0.003) == []       # the turn comes first
        typing.m.key(0x58)
        typing.m.typed(0x58, "x", t)
        told += typing.look(0.003)
        typing.look(0.05)
    assert told == ["x"] * 90
    for i in range(80):
        typing.now[0] += 0.002
        t = typing.now[0]
        typing.c.backspace()
        typing.look(0.003)
        typing.m.key(0x08)
        typing.m.typed(0x08, "", t)
        assert typing.look(0.003) == ["-x"], i
        typing.look(0.05)


def test_after_the_screen_is_cleared_the_letters_are_told(typing):
    typing.c.write("\n" * 6 + "C:\\> ")
    typing.look(0.05)
    typing.look(0.05)
    typing.c.rows, typing.c.row, typing.c.col = [""], 0, 0
    typing.c.write("C:\\> ")
    typing.look(0.05)
    typing.look(0.05)
    typing.press("p")
    typing.c.write("p")
    assert typing.look() == ["p"]


def test_a_blank_deleted_before_return_whatever_the_screen_shows_meanwhile(typing):
    """The line break alone comes first: it is not a row that goes on."""
    typing.c.write("\nDomanda: ")
    typing.look(0.05)
    typing.press("", 0x08)
    typing.press("", 0x0D)
    typing.c.write("\n")
    assert typing.look() == []
    typing.c.write("Nome: ")
    assert [x for _i in range(20) for x in typing.look()] == []
