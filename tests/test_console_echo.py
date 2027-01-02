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

CLASSIC = {"tipo": 50030, "classe": ""}
TERMINAL = {"tipo": 50020, "classe": console.TERMINAL, "rid": (42, 7)}


@pytest.fixture(params=["classic", "terminal"])
def typing(monkeypatch, request):
    """The module on a fake console, followed as the reader makes it do: on_focus, and the turn of its thread."""
    now = [100.0]
    clock = SimpleNamespace(perf_counter=lambda: now[0], sleep=lambda s: None)
    monkeypatch.setattr(console, "time", clock)
    monkeypatch.setattr(console.ConsoleModule, "_start", lambda self: None)
    m = console.ConsoleModule(SimpleNamespace(_q=queue.Queue()))
    c = Conhost("C:\\> ")
    m.fails, m.subscribed = 0, []

    def subscribe(hwnd):
        m.subscribed.append(hwnd)
        return object()

    def text_pattern(element):
        assert (element is None) == (d is TERMINAL)
        if m.fails:
            m.fails -= 1
            raise ValueError("NULL COM pointer access")
        return c

    m._subscribe, m._remove, m._text_pattern = subscribe, lambda: None, text_pattern
    m._read_screen = lambda element: ([], None)
    d = TERMINAL if request.param == "terminal" else CLASSIC

    def focus(element=None, window=7):
        m.on_focus(element or d, window)
        m.turn(now[0])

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

    focus()
    look()
    return SimpleNamespace(m=m, c=c, look=look, press=press, now=now, focus=focus, d=d)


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


@pytest.mark.parametrize("width, typed", [(100, "x" * 70), (40, "x" * 90), (100, "dir ")])
def test_a_line_that_powershell_writes_again_at_each_letter(typing, width, typed):
    """PSReadLine: the cursor goes back to where the command starts, and the line is written from there."""
    c = typing.c
    c.__init__("PS C:\\> ", width)
    typing.m.released()
    typing.m.turn(typing.now[0])
    typing.focus()
    c.write(typed)
    typing.look(0.05)
    typing.look(0.05)
    for ch in "pqz":
        typing.press(ch)
        assert typing.look() == []
        row, col, c.row, c.col = c.row, c.col, 0, 8
        assert typing.look() == [], "half way"
        c.row, c.col = row, col
        c.write(ch)
        assert typing.look() == [ch]


def test_a_console_that_is_opening_is_tried_again(typing):
    m = typing.m
    m.released()
    m.turn(typing.now[0])
    m.fails = 3
    typing.focus()
    assert typing.press("p") and typing.look() == []    # not the echo of the reader: it could be a password
    for _i in range(20):
        typing.now[0] += console.TURN
        m.turn(typing.now[0])
    typing.look()
    typing.press("q")
    typing.c.write("q")
    assert typing.look() == ["q"]


def test_the_focus_again_on_a_console_not_followed_tries_at_once(typing):
    m = typing.m
    m.released()
    m.turn(typing.now[0])
    m.fails = 1
    typing.focus()
    typing.focus()
    typing.press("p")
    typing.c.write("p")
    assert typing.look() == ["p"]


def test_a_console_that_never_answers_is_asked_less_and_less(typing):
    m = typing.m
    m.released()
    m.turn(typing.now[0])
    m.fails = 1000
    typing.focus()
    for _i in range(400):    # 20 seconds
        typing.now[0] += console.TURN
        m.turn(typing.now[0])
    assert 8 <= 1000 - m.fails <= 16
    m.released()
    asked = m.fails
    for _i in range(100):
        typing.now[0] += console.TURN
        m.turn(typing.now[0])
    assert m.fails == asked   # the focus is elsewhere


def test_the_focus_said_again_on_the_same_element_keeps_what_is_waiting(typing):
    """After Tab, the arrows, Esc and Return the reader looks at the focus again."""
    typing.press("", 0x09)
    typing.press("p")
    typing.focus()
    typing.c.write("p")
    assert typing.look() == ["p"]


def test_another_tab_is_another_console(typing):
    typing.press("p")
    if typing.d is TERMINAL:
        typing.focus(dict(TERMINAL, rid=(42, 8)))
    else:
        typing.focus(window=8)
    typing.c.write("p")
    assert typing.look() == [] and not typing.m._echo.waiting


@pytest.mark.parametrize("element", [{"tipo": 50032, "classe": "ConsoleWindowClass"}, {"tipo": 50033}, {}])
def test_an_element_that_is_not_the_text_does_not_bring_back_the_echo_of_the_reader(typing, element):
    typing.m.on_focus(element, 7)
    assert typing.press("p") is True and typing.look() == []
    typing.m.on_focus({"tipo": 50004, "password": True}, 7)
    assert typing.press("p") is False    # the reader says a star


def test_a_return_in_a_console_not_followed_lets_the_thread_rest(typing):
    import time

    typing.m.released()
    typing.m.turn(typing.now[0])
    typing.m._in_text, typing.now[0] = True, time.perf_counter()    # the timer has the real clock
    typing.press("", 0x0D)
    assert typing.m._echo.waiting
    time.sleep(echo.LIMIT + 0.3)
    assert not typing.m._echo.waiting


def test_what_tab_does_is_seen_before_the_letter_that_follows():
    """The real thread. With a look every 50 ms the two came together, and the letter was not said."""
    import time

    jobs = queue.Queue()
    m, c = console.ConsoleModule(SimpleNamespace(_q=jobs)), Conhost("C:\\> ", 200)
    m._text_pattern = lambda element: c
    m.on_focus(TERMINAL, 7)
    time.sleep(0.15)
    for _i in range(6):
        m.typed(0x09, "", time.perf_counter())
        time.sleep(0.03)
        c.write("dir ")
        time.sleep(0.012)
        m.typed(0x5A, "z", time.perf_counter())
        c.write("z")
        assert [ch for _d, ch, _t in jobs.get(timeout=1)[2]] == ["z"]
        time.sleep(0.03)
    time.sleep(console.QUICK + 0.1)
    asked = c.questions
    time.sleep(0.3)
    assert c.questions - asked < 20
    m.released()


class Element:
    def __init__(self, rid=(), window=0, parent=None):
        self.rid, self.CurrentNativeWindowHandle, self.parent = rid, window, parent

    def GetRuntimeId(self):
        return self.rid


@pytest.mark.parametrize("request_, right, wrong", [
    (("cursore", (42, 7)), Element((42, 7)), Element((42, 8))),
    (("finestra", 7), Element(window=0, parent=Element(window=70)), Element(window=0, parent=Element(window=90))),
])
def test_only_the_console_that_was_asked_for_is_followed(monkeypatch, request_, right, wrong):
    """The focus may have gone to another text before it is tried again."""
    import grillo

    focus = [None]
    uia = SimpleNamespace(GetFocusedElement=lambda: focus[0],
                          RawViewWalker=SimpleNamespace(GetParentElement=lambda e: e.parent))
    fake = SimpleNamespace(uia=lambda: uia)
    monkeypatch.setitem(__import__("sys").modules, "grillo.events", fake)
    monkeypatch.setattr(grillo, "events", fake, raising=False)
    roots = {70: 7, 90: 9}
    monkeypatch.setattr(console.ctypes, "windll",
                        SimpleNamespace(user32=SimpleNamespace(GetAncestor=lambda h, what: roots[h])), raising=False)
    m = console.ConsoleModule(SimpleNamespace(_q=queue.Queue()))
    m._wanted = request_
    for focus[0] in (None, wrong):
        with pytest.raises(LookupError):
            m._focused_element()
    focus[0] = right
    assert m._focused_element() is right


def test_the_wrong_element_is_a_failed_attempt(typing, monkeypatch):
    m, c, other = typing.m, typing.c, Conhost("altro")
    focus = [other]
    m.released()
    m.turn(typing.now[0])

    def text_pattern(element):
        if focus[0] is not c:
            raise LookupError("the focus is elsewhere")
        return c

    monkeypatch.setattr(m, "_text_pattern", text_pattern)
    typing.focus()
    assert m._before is None and m._followed is None
    focus[0] = c
    typing.focus()
    typing.press("p")
    c.write("p")
    assert typing.look() == ["p"]
