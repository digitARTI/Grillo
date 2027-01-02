# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The terminal inside VS Code (xterm.js): a key is said only when its letter has appeared. The terminal here is a fake
one that answers as the real one does (measured): the cursor moves at once, the rows are written again at most once a
second, and the field with the focus holds what is typed, a password too. The letters are made up."""

import queue
from types import SimpleNamespace

import pytest

from grillo import echo, xterm
from grillo.app_modules import Registry, console
from grillo.app_modules import xterm as module

CELL, HEIGHT, LEFT, TOP = 7, 14, 20, 100


class Terminal:
    """A screen of `height` rows; write() is what a program writes, refresh() what the accessibility then shows."""

    def __init__(self, text="", width=30, height=8):
        self.width, self.height, self.rows, self.row, self.col = width, height, [""] * height, 0, 0
        self.cell, self.broken, self.looks = (CELL, HEIGHT), False, 0
        self.write(text)
        self.refresh()

    def write(self, text):
        for c in text:
            if c == "\n":
                self._down()
                self.col = 0
            elif c == "\b":
                self.col = max(0, self.col - 1)
            else:
                if self.col == self.width:
                    self._down()
                    self.col = 0
                line = self.rows[self.row].ljust(self.col)
                self.rows[self.row] = line[:self.col] + c + line[self.col + 1:]
                self.col += 1

    def _down(self):
        self.row += 1
        if self.row == self.height:
            self.rows, self.row = self.rows[1:] + [""], self.height - 1

    def refresh(self):
        self.shown = list(self.rows)

    def look(self):
        self.looks += 1
        if self.broken:
            raise OSError("closed")
        field = LEFT + min(self.col, self.width - 1) * CELL, TOP + self.row * HEIGHT, *self.cell
        return xterm.look(field, (LEFT, TOP, self.width * CELL, self.height * HEIGHT), self.height,
                          lambda i: self.shown[i] or "\xa0")


def text_of(t, before=None):
    return (before or xterm.BeforeCursor(t)).read(True)[1]


def test_the_text_up_to_the_cursor():
    t = Terminal("uno\nprova$ dir")
    assert text_of(t) == "uno\nprova$ dir"
    t.col -= 2
    assert text_of(t) == "uno\nprova$ d"


def test_a_row_not_written_again_yet_is_taken_as_it_is():
    t = Terminal("prova$ ")
    t.write("ab")
    assert text_of(t) == "prova$ "


def test_an_empty_row_has_no_characters():
    assert text_of(Terminal("")) == ""


def test_a_wide_character_takes_two_cells():
    t = Terminal("漢字a")
    t.col = 4                     # the fake one counts characters: here the cells of the two wide ones
    assert text_of(t) == "漢字"


def test_a_full_row_goes_on_in_the_next_one():
    t = Terminal("x" * 30 + "yy")
    assert text_of(t) == "x" * 30 + "yy"


def test_the_places_hold_when_the_screen_goes_up():
    t = Terminal("\n".join(f"riga {i}" for i in range(8)))
    before = xterm.BeforeCursor(t)
    begin, text = before.read(True)
    t.write("\nnuova")
    t.refresh()
    begin2, text2 = before.read(True)
    assert text2[begin + len(text) - begin2:] == "\nnuova"


def test_cells_that_are_not_whole_leave_the_row_whole():
    """Without the graphics card a cell may be 7.2 points, said as 7: at the end of a long row it would be another one."""
    t = Terminal("prova$ abcdef")
    t.cell = 8, HEIGHT
    assert text_of(t) == "prova$ abcdef"


def test_the_line_for_the_braille_display():
    t = Terminal("prova$ dir abc")
    t.col -= 3
    before = xterm.BeforeCursor(t)
    before.read(True)
    assert before.line() == ("prova$ dir abc", 11)


# --- the module -------------------------------------------------------------------------------

FIELD = {"tipo": 50004, "classe": xterm.CLASS, "rid": 7, "nome": "Terminal 1"}


@pytest.fixture
def typing(monkeypatch):
    now = [100.0]
    clock = SimpleNamespace(perf_counter=lambda: now[0], sleep=lambda s: None)
    monkeypatch.setattr(console, "time", clock)
    monkeypatch.setattr(module, "time", clock)
    monkeypatch.setattr(module.XtermModule, "_start", lambda self: None)
    m, t = module.XtermModule(SimpleNamespace(_q=queue.Queue())), Terminal("prova$ ")
    monkeypatch.setattr(m, "_screen", lambda rid: t)

    def look(seconds=0.03):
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

    def wait(seconds):
        return [x for _i in range(round(seconds / 0.03)) for x in look()]

    m.on_focus(dict(FIELD), 1)
    m.turn(now[0])
    look()
    return SimpleNamespace(m=m, t=t, look=look, press=press, wait=wait, now=now)


def test_a_letter_is_said_when_its_row_is_written_again(typing):
    assert typing.press("p") and typing.look() == []
    typing.t.write("p")
    assert typing.wait(0.9) == []          # the cursor has moved, the row is still the old one
    typing.t.refresh()
    assert typing.look() == ["p"]


def test_letters_typed_in_a_hurry_come_together(typing):
    for ch in "dir":
        typing.press(ch)
        typing.t.write(ch)
        typing.look()
    typing.wait(0.6)
    typing.t.refresh()
    assert typing.look() == list("dir")


def test_a_password_is_never_said(typing):
    typing.t.write("x\nPassword: ")
    typing.t.refresh()
    typing.wait(2)
    for ch in "QJZ":
        assert typing.press(ch)
        assert typing.wait(0.3) == []
    assert typing.press("", 0x0D) is False
    typing.t.write("\nprova$ ")
    typing.t.refresh()
    assert typing.wait(3) == [] and not typing.m._echo.waiting
    assert not any(ch in repr(vars(typing.m._echo)) for ch in "QJZ")


def test_stars_are_said_as_stars(typing):
    typing.press("p")
    typing.t.write("*")
    typing.t.refresh()
    assert typing.look() == ["*"]


def test_backspace_says_what_goes(typing):
    for ch in "ab":
        typing.press(ch)
        typing.t.write(ch)
        typing.t.refresh()
        typing.look()
    typing.press("", 0x08)
    typing.t.write("\b \b")
    assert typing.look() == ["-b"]        # the cursor is enough: the row is cut there


def test_the_letter_after_backspace_waits_for_its_row(typing):
    for ch in "ab":
        typing.press(ch)
        typing.t.write(ch)
    typing.t.refresh()
    typing.look()
    typing.press("", 0x08)
    typing.t.write("\b \b")
    typing.t.refresh()
    assert typing.look() == ["-b"]
    typing.press("c")
    typing.t.write("c")
    assert typing.wait(0.9) == []
    typing.t.refresh()
    assert typing.look() == ["c"]


def test_it_looks_seldom_when_nobody_types(typing):
    typing.wait(3)
    before = typing.t.looks
    typing.wait(3)
    assert typing.t.looks - before <= 3 / module.IDLE + 1


def test_a_terminal_that_closes_says_nothing(typing):
    typing.press("p")
    typing.t.broken = True
    assert typing.wait(0.1) == [] and not typing.m._echo.waiting
    typing.t.broken = False               # drawn again: its rows are looked for again
    typing.now[0] += console.NO_ANSWER
    typing.m.turn(typing.now[0])
    typing.press("a")
    typing.t.write("a")
    typing.t.refresh()
    assert typing.look() == ["a"]


def test_what_the_field_holds_is_never_given(typing, monkeypatch):
    """The field with the focus holds the keys typed, a password too: the text of the reader comes from the rows."""
    from grillo.platform import events

    for name in ("text_at_cursor", "line_and_position", "line_with_selection", "selection"):
        monkeypatch.setattr(events, name, lambda *a: pytest.fail("the field was asked"))
    typing.t.write("dir")
    typing.t.refresh()
    typing.look(1)
    m = typing.m
    assert m.line_and_position(FIELD) == ("prova$ dir", 10)
    assert m.line_with_selection(FIELD) == ("prova$ dir", 10, None)
    assert m.text_at_cursor(FIELD, events.LINE) == "prova$ dir"
    assert m.selection(FIELD) is None


def test_only_the_terminal_has_this_module():
    r = Registry.stock(SimpleNamespace(web=None, keys=None, java=None), window_name=lambda h: "code")
    assert r.for_device(dict(FIELD), 1).name == "xterm"
    for class_name in ("AXTextField", "inputarea", ""):
        assert r.for_device({"tipo": 50004, "classe": class_name}, 1).name != "xterm"


def test_the_card_of_the_terminal_says_nothing_of_what_is_typed():
    d = {"classe": "AXTextField", "ha_valore": True, "valore": "pkz", "nome": "Terminal 1", "tipo": 50004}
    xterm.hide(d)
    assert "pkz" not in repr(d) and not d["ha_valore"] and d["classe"] == xterm.CLASS


def test_the_rows_come_late_so_a_letter_is_awaited_longer():
    assert module.LIMIT > 1.0 + 0.3 and module.STILL > 1.0 and echo.LIMIT <= 0.5


# --- the elements of each system ---------------------------------------------------------------

class Element:
    """An element as the classic accessibility of Windows gives it."""

    def __init__(self, role, place, *children, name=None):
        self.role, self.place, self.children, self.name, self.accParent = role, place, children, name, None
        for c in children:
            c.accParent = self

    accChildCount = property(lambda self: len(self.children))

    def accChild(self, i):
        return self.children[i - 1]

    def accRole(self, _child):
        return self.role

    def accLocation(self, _child):
        return self.place

    def accName(self, _child):
        return self.name


def vs_code(rows=True):
    """The terminal of VS Code 1.100 on Windows, as measured; rows: with its support for screen readers on."""
    field = Element(42, (770, 713, 7, 18), name="Terminal 1, cmd")
    texts = ["uno", "prova>", "\xa0"]
    listed = [Element(20, (708, 696, 812, 51), Element(33, (708, 696, 812, 51), *[
        Element(34, (708, 696 + 17 * i, 42, 18), Element(41, (708, 696 + 17 * i, 42, 18), name=t))
        for i, t in enumerate(texts)]), Element(20, (-9291, 917, 1, 2)))] if rows else []
    Element(20, (708, 696, 838, 51), *listed, Element(40, (1546, 696, 14, 51)), Element(20, (708, 696, 838, 51)),
            Element(20, (728, 696, 812, 51), Element(20, (770, 713, 7, 18), field), Element(20, (728, 696, 812, 51)),
                    Element(40, (728, 696, 812, 51))))
    return field


@pytest.fixture
def classic(monkeypatch):
    from grillo import xterm_windows

    monkeypatch.setattr(xterm_windows, "_object", lambda found: found)
    monkeypatch.setattr(xterm_windows, "_known", {})
    return xterm_windows


def test_windows_reads_the_rows(classic):
    seen = classic.Screen(classic._Parts(vs_code())).look()
    assert seen == xterm.Look(["uno", "prova>"], 6, 116)


def test_windows_knows_the_terminal_also_without_its_rows(classic, monkeypatch):
    field = vs_code(rows=False)
    monkeypatch.setattr(classic, "_focus", lambda window: field)
    d = {"tipo": 50004, "rect": (770, 713, 7, 18), "pid": 5, "rid": (42, 1, 4, -7)}
    assert classic.is_field(1, d)
    monkeypatch.setattr(classic, "_focus", lambda window: pytest.fail("asked again"))
    assert classic.is_field(1, d)          # met once, it is known: its value is never read, whatever it answers then
    monkeypatch.setattr(classic, "_focus", lambda window: field)
    with pytest.raises(LookupError):
        classic.screen(1)


def test_windows_does_not_take_a_small_field_for_a_terminal(classic, monkeypatch):
    field = Element(42, (770, 713, 20, 18))
    Element(20, (700, 600, 400, 400), Element(20, (760, 700, 300, 40), Element(20, (770, 713, 20, 18), field)))
    monkeypatch.setattr(classic, "_focus", lambda window: field)
    assert not classic.is_field(1, {"tipo": 50004, "rect": (770, 713, 20, 18), "pid": 5, "rid": (1,)})


def test_windows_knows_a_terminal_that_is_opening(classic, monkeypatch):
    """Its field has no place yet: without this the first letter would be said."""
    field = vs_code()
    field.place = field.accParent.place = (-9291, 696, 0, 0)
    monkeypatch.setattr(classic, "_focus", lambda window: field)
    assert classic.is_field(1, {"tipo": 50004, "rect": (0, 0, 0, 0), "pid": 5, "rid": (3,)})


def test_windows_asks_again_when_the_page_is_being_drawn(classic, monkeypatch):
    answers = [OSError("gone"), vs_code()]

    def focus(window):
        found = answers.pop(0)
        if isinstance(found, Exception):
            raise found
        return found

    monkeypatch.setattr(classic, "_focus", focus)
    assert classic.is_field(1, {"tipo": 50004, "rect": (770, 713, 7, 18), "pid": 5, "rid": (2,)})


def test_windows_in_doubt_says_so(classic, monkeypatch):
    def nothing(window):
        raise OSError("no answer")

    monkeypatch.setattr(classic, "_focus", nothing)
    assert classic.is_field(1, {"tipo": 50004, "rect": (770, 713, 7, 18), "pid": 5, "rid": (2,)}) is None
    lonely = Element(42, (770, 713, 7, 18))          # its parent is not given yet
    monkeypatch.setattr(classic, "_focus", lambda window: lonely)
    assert classic.is_field(1, {"tipo": 50004, "rect": (770, 713, 7, 18), "pid": 5, "rid": (2,)}) is None


def test_windows_knows_a_field_that_has_grown(classic, monkeypatch):
    """While a Chinese or Japanese character is composed the field is as wide as the text."""
    field = vs_code()
    monkeypatch.setattr(classic, "_focus", lambda window: field)
    d = {"tipo": 50004, "rect": (770, 713, 7, 18), "pid": 5, "rid": (2,)}
    assert classic.is_field(1, d) and classic.is_field(1, {**d, "rect": (770, 713, 90, 18)})
    assert not classic.is_field(1, {**d, "rid": (3,), "rect": (770, 713, 90, 18)})


@pytest.mark.parametrize("rect, kind, expected", [
    ((770, 713, 7, 18), 50004, True), ((776, 210, 1, 19), 50004, False),      # the editor: a field one pixel wide
    ((0, 0, 0, 0), 50004, True), ((10, 10, 300, 18), 50004, False), ((770, 713, 7, 18), 50000, False), ((), 50004, False)])
def test_windows_asks_only_for_fields_as_large_as_a_cell(classic, rect, kind, expected):
    assert classic.may_be({"rect": rect, "tipo": kind}) is expected


@pytest.mark.skipif(__import__("sys").platform != "darwin", reason="macOS only")
def test_the_mac_reads_the_rows(monkeypatch):
    from grillo.mac import ax
    from grillo.mac import xterm as mac

    def el(role, place, *children, css=(), value=None):
        e = {"AXRole": role, "AXPosition": place[:2], "AXSize": place[2:], "AXChildren": list(children),
             "AXDOMClassList": list(css), "AXValue": value}
        for c in children:
            c["AXParent"] = e
        return e

    monkeypatch.setattr(ax, "attr", lambda e, name: e.get(name))
    monkeypatch.setattr(ax, "answer", lambda e, name: e.get(name))
    monkeypatch.setattr(ax, "attrs", lambda e, names, strict=False: [e.get(n) for n in names])
    monkeypatch.setattr(ax, "point", lambda v: v)
    monkeypatch.setattr(ax, "size", lambda v: v)
    field = el("AXTextField", (821, 706, 7, 14), css=[xterm.CLASS], value="pkz")
    rows = [el("AXGroup", (752, 692 + 14 * i, 49, 14), el("AXStaticText", (752, 692, 49, 14), value=t))
            for i, t in enumerate(["uno", "prova$ ", "\xa0"])]
    el("AXGroup", (752, 692, 720, 42),
       el("AXGroup", (752, 692, 658, 42), el("AXList", (752, 692, 658, 42), *rows, css=["xterm-accessibility-tree"])),
       el("AXGroup", (772, 692, 700, 42), el("AXGroup", (821, 706, 7, 14), field)), css=["xterm"])
    assert mac.Screen(field).look() == xterm.Look(["uno", "prova$ "], 7, 100)
    field["AXParent"]["AXParent"]["AXParent"]["AXChildren"] = []
    with pytest.raises(LookupError):
        mac.Screen(field)


def test_a_terminal_that_is_opening_is_looked_at_until_it_is_known():
    from grillo import reader

    r = SimpleNamespace(_last_element={"in_arrivo": True}, _arriving=0, _verify=0.0)
    reader.Reader._still_arriving(r)
    assert r._verify
    for _i in range(reader.ARRIVING_MOST):
        r._verify = 0.0
        reader.Reader._still_arriving(r)
    assert not r._verify          # not for ever
    r._last_element = {"classe": xterm.CLASS}
    reader.Reader._still_arriving(r)
    assert not r._verify and not r._arriving


@pytest.fixture
def blind(typing, monkeypatch):
    """The terminal of a VS Code that does not know there is a screen reader."""
    def screen(rid):
        raise xterm.NoRows

    monkeypatch.setattr(typing.m, "_screen", screen)
    monkeypatch.setattr(module.programs, "name", lambda pid: "code")
    typing.now[0] += 10

    def turns(seconds):
        out = []
        for _i in range(round(seconds / 0.05)):
            typing.now[0] += 0.05
            typing.m.turn(typing.now[0])
            while not typing.m.l._q.empty():
                out.append(typing.m.l._q.get())
        return out

    typing.turns = turns
    typing.m.on_focus({**FIELD, "rid": 8, "pid": 5}, 1)
    return typing


def test_without_the_rows_it_says_once_why_it_is_silent(blind):
    said = blind.turns(10)
    assert len(said) == 1 and said[0][0] == "annuncio" and "F1" in said[0][1] and said[0][2] == 0
    assert blind.press("k") and blind.turns(3) == []
    blind.m.on_focus({**FIELD, "rid": 9, "pid": 5}, 1)
    assert blind.turns(10) == []              # not at every terminal


def test_a_terminal_that_is_opening_is_not_warned_about(blind, monkeypatch):
    assert blind.turns(1) == []
    monkeypatch.setattr(blind.m, "_screen", lambda rid: blind.t)
    assert blind.turns(10) == []


def test_the_echo_comes_back_when_the_rows_do(blind, monkeypatch):
    blind.turns(10)
    monkeypatch.setattr(blind.m, "_screen", lambda rid: blind.t)
    blind.turns(2.5)
    blind.press("a")
    blind.t.write("a")
    blind.t.refresh()
    assert blind.look() == ["a"]


def test_the_keys_are_told_only_in_vs_code():
    assert "F1" in module.not_said("code") and "F1" not in module.not_said("hyper")


# --- the arrows: the terminal moves its cursor later than the other programs -------------------

LEFT_ARROW, UP_ARROW = 0x25, 0x26


@pytest.fixture
def arrow(typing):
    """Presses an arrow; the jobs for the reader come from looks()."""
    def press(vk, unit):
        typing.now[0] += 0.001
        typing.m.key(vk, unit)
        typing.m.typed(vk, "", typing.now[0])

    def looks(seconds):
        jobs = []
        for _i in range(round(seconds / 0.03)):
            typing.now[0] += 0.03
            typing.m._look_for_letters(typing.now[0])
            while not typing.m.l._q.empty():
                jobs.append(typing.m.l._q.get())
        return jobs

    typing.t.write("abc")
    typing.t.refresh()
    typing.wait(0.3)
    typing.arrow, typing.looks = press, looks
    return typing


def test_after_an_arrow_the_character_is_read_once_the_cursor_has_moved(arrow):
    arrow.arrow(LEFT_ARROW, module.CHARACTER)
    assert arrow.m.reads_later() and arrow.looks(0.15) == []
    arrow.t.col -= 1
    (job,) = arrow.looks(0.5)
    assert job == ("cursore_fermo", arrow.m, module.CHARACTER, arrow.m.generation)
    assert not arrow.m.reads_later() and arrow.m.text_at_cursor({}, module.CHARACTER) == "c"


def test_with_arrows_in_a_hurry_only_the_last_place_is_read(arrow):
    for _i in range(3):
        arrow.arrow(LEFT_ARROW, module.CHARACTER)
        assert arrow.looks(0.03) == []
    for _i in range(3):
        arrow.t.col -= 1
        assert arrow.looks(0.03) == []
    (job,) = arrow.looks(0.5)
    assert job[3] == arrow.m.generation and arrow.m.text_at_cursor({}, module.CHARACTER) == "a"


def test_the_recalled_command_is_read_when_its_row_is_written_again(arrow):
    arrow.arrow(UP_ARROW, module.LINE)
    arrow.t.write("def")
    assert arrow.looks(0.9) == []       # the cursor has moved, the row is the one of before
    arrow.t.refresh()
    assert len(arrow.looks(0.3)) == 1
    assert arrow.m.text_at_cursor({}, module.LINE) == "prova$ abcdef"


def test_a_row_equal_to_the_one_before_is_another_row(arrow):
    arrow.t.write("\nx\nx")
    arrow.t.refresh()
    arrow.looks(0.3)
    arrow.arrow(UP_ARROW, module.LINE)
    arrow.t.row -= 1
    assert len(arrow.looks(0.3)) == 1


def test_an_arrow_that_moves_nothing_still_reads(arrow):
    arrow.arrow(LEFT_ARROW, module.CHARACTER)
    assert len(arrow.looks(1)) == 1
    arrow.arrow(UP_ARROW, module.LINE)
    assert arrow.looks(1.4) == [] and len(arrow.looks(0.5)) == 1


def test_another_key_or_terminal_takes_the_place_of_the_arrow(arrow):
    arrow.arrow(LEFT_ARROW, module.CHARACTER)
    arrow.press("x")
    assert not arrow.m.reads_later()
    arrow.arrow(LEFT_ARROW, module.CHARACTER)
    arrow.m._leave()
    arrow.now[0] += 1
    assert not arrow.m.reads_later() and not arrow.m._soon() and arrow.looks(1) == []


def test_the_reader_leaves_the_arrow_to_the_module():
    from grillo import reader

    said = []
    m = SimpleNamespace(reads_later=lambda: True, generation=4)
    l = SimpleNamespace(module=m, _read=(module.CHARACTER, 1.0), _vk=LEFT_ARROW, _last_element={}, _key_at=1.0)
    reader.Reader._cursor(l, 2.0)
    assert l._read is None
    l._cursor = lambda t: said.append((l._read, t))
    reader.Reader._cursor_still(l, m, module.CHARACTER, 3)      # a key came meanwhile
    assert said == []
    reader.Reader._cursor_still(l, m, module.CHARACTER, 4)
    assert said == [((module.CHARACTER, 1.0), 1.0)]


def test_a_row_written_again_while_it_is_read_loses_no_letter(typing):
    typing.press("p")
    typing.t.write("p")
    typing.t.refresh()
    typing.t.broken = True
    assert typing.look() == [] and typing.look() == []
    typing.t.broken = False
    assert typing.look() == ["p"]


def test_a_terminal_that_has_gone_is_not_asked_at_every_look(typing):
    typing.t.broken = True
    typing.t.looks = 0
    typing.press("p")
    typing.wait(1.5)
    assert typing.t.looks <= 4 and typing.m._before is None


def test_nothing_is_told_of_a_field_that_only_may_be_a_terminal(blind):
    blind.m.on_focus({**FIELD, "rid": 9, "pid": 5, "in_arrivo": True}, 1)
    assert blind.turns(10) == []


def test_reading_everything_reads_the_line(typing):
    read = []
    typing.m.l.read_line = lambda: read.append(typing.m.text_at_cursor(FIELD, module.LINE))
    assert typing.m.read_from_here() and read == ["prova$ "]
