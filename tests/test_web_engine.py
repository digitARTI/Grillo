# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the page (web.Page) and of the engine it asks: with a fake engine nothing of the system is touched, so
they run on both systems. The questions UiaEngine makes to the browser for a table are tested on fake elements."""

import sys
import threading
from types import SimpleNamespace

import pytest

from grillo import web
from grillo.i18n import _
from grillo.keys import VK

WINDOW, TITLE = 7, "Pagina"


class FakeEngine:
    """A page read beforehand; what Page asks it to do ends up in `done`."""

    browsers = frozenset({"finto"})

    def __init__(self, entries):
        self.index = web.Index(WINDOW, TITLE)
        for entry in entries:
            self.index.by_rid[entry.rid] = len(self.index.voices)
            self.index.voices.append(entry)
        self.done, self.opening, self.cell, self.motions = [], set(), "outside", []
        self.holding = None  # the element the focus is inside of

    def foreground(self):
        return WINDOW

    def window_title(self, hwnd):
        return TITLE

    def build(self, hwnd):
        return self.index

    def build_start(self, hwnd, amount, seconds):
        return self.index

    def card(self, el):
        return {"nome": f"scheda di {el}"}

    def focus(self, el):
        self.done.append(("focus", el))

    def scroll_to(self, el):
        self.done.append(("scroll", el))

    def focused_element(self):
        return "fuoco"

    def holds(self, el):
        return el == self.holding

    def in_page(self, index, d):
        return False

    def focus_kind(self, d):
        return d["tipo"]

    def opens(self, entry):
        return entry.name in self.opening

    def table_size(self, el):
        return 3, 2

    def table_cell(self, el, motion):
        self.motions.append((el, motion))
        if isinstance(self.cell, Exception):
            raise self.cell
        return self.cell


def _entry(name, kind, level=0, tab=False):
    v = web.Entry()
    v.el, v.rid, v.name, v.kind, v.level, v.ref, v.aria, v.tab = name, (name,), name, kind, level, 0, "", tab
    return v


@pytest.fixture
def page(monkeypatch):
    """The page as the reader gets it: the focus enters it, the thread reads it, the keys are on. Every other road to
    the system is closed."""
    def forbidden(*a, **k):
        pytest.fail("the page went past its engine")

    for name in ("window_title", "build", "build_start"):
        monkeypatch.setattr(web, name, forbidden)
    monkeypatch.setattr(web, "user32", None)
    monkeypatch.setattr(web, "events", None)
    engine = FakeEngine([_entry("Benvenuti", web._TEXT), _entry("Notizie", web._TEXT, level=2),
                         _entry("Leggi", web._LINK, tab=True), _entry("Cerca", web._FIELD, tab=True),
                         _entry("Paese", web._COMBO_BOX, tab=True), _entry("Prezzi", web._TABLE)])
    voice = SimpleNamespace(spoken=[], speak=lambda: False)
    voice.say = lambda text, interrupt=True, since=None: voice.spoken.append(text)
    read_one, arrived = [], threading.Event()
    p = web.Page(voice, SimpleNamespace(quick_ones=None), lambda d: d["nome"], {web._LINK: "link"},
                 lambda event: (read_one.append(event), arrived.set()), engine=engine)
    focus = {"rid": ("Benvenuti",), "tipo": web._TEXT}
    monkeypatch.setattr(web, "_rid", lambda value: value or ())  # the fake identifiers are names, not numbers
    p.on_focus(focus, WINDOW)
    assert arrived.wait(5)
    p.ready_flag(*read_one[0][1:], focus)
    assert p.inside and p.keys.quick_ones == web._NAVIGATION_KEYS
    return p


def _press(page, vk, ctrl_alt=False):
    """The key: what is said, what the engine is asked to do, the element to activate."""
    page.voice.spoken.clear()
    page.engine.done.clear()
    to_activate = page.quick(ctrl_alt, False, VK[vk], 0.0)
    return list(page.voice.spoken), list(page.engine.done), to_activate


def test_the_page_asks_only_its_engine(language, page):
    assert _press(page, "h") == ([_("{name}, heading level {level}").format(name="Notizie", level=2)],
                                 [("scroll", "Notizie")], None)
    assert _press(page, "giu") == (["Leggi, link"], [("focus", "Leggi")], None)
    assert _press(page, "invio") == ([], [], "Leggi")
    assert _press(page, "giu") == (["scheda di Cerca"], [("focus", "Cerca")], None)
    assert _press(page, "invio") == ([_("focus mode")], [("focus", "Cerca")], None)
    assert page.typing


def test_enter_with_no_item_activates_the_focus(page):
    page.cursor = -1
    assert _press(page, "invio") == ([], [], "fuoco")


def test_the_voice_comes_before_the_focus(page):
    order = []
    page.voice.say = lambda text, **k: order.append(text)
    page.engine.focus = lambda el: order.append("focus")
    page.quick(False, False, VK["k"], 0.0)
    assert order == ["Leggi, link", "focus"]


def test_a_refused_command_does_not_act_in_the_browser(page, monkeypatch):
    monkeypatch.setattr(web.command_gate, "input_allowed", lambda: False)
    assert _press(page, "h")[1] == _press(page, "k")[1] == _press(page, "f")[1] == []
    assert _press(page, "invio") == ([_("focus mode")], [], None)


def test_an_entry_that_opens_is_activated(page):
    page.cursor = 4
    page.engine.opening = {"Paese"}
    assert _press(page, "invio") == ([], [], "Paese") and not page.typing
    page.engine.opening = set()
    assert _press(page, "invio") == ([_("focus mode")], [("focus", "Paese")], None) and page.typing


def test_the_size_of_a_table_is_said(language, page):
    assert _press(page, "t")[0] == [{"it": "Prezzi, tabella, 3 righe, 2 colonne",
                                     "en": "Prezzi, table, 3 rows, 2 columns"}[language]]
    page.cursor, page.engine.table_size = 0, lambda el: None
    assert _press(page, "t")[0] == ["Prezzi"]


def test_table_moves_are_said(language, page):
    page.engine.cell = web.Cell(("Leggi",), "2", "Costo", 1, 1)
    page.cursor = 0
    assert _press(page, "destra", True)[0] == ["Costo, 2, " + _("column {number}").format(number=2)]
    assert page.cursor == 2 and page.engine.motions == [("Benvenuti", (0, 1))]  # the cursor goes to the new cell
    page.engine.cell = web.Cell(("altrove",), "", "", 2, 1)
    assert _press(page, "giu", True)[0] == [_("empty cell") + ", " + _("row {number}").format(number=3)]
    assert page.cursor == 2 and page.engine.motions[-1] == ("Leggi", (1, 0))  # not in the index: it stays
    page.engine.cell = "edge"
    assert _press(page, "su", True)[0] == [_("Table edge")] and page.engine.motions[-1][1] == (-1, 0)
    page.engine.cell = "outside"
    assert _press(page, "sinistra", True)[0] == [_("You are not in a table")]
    assert page.engine.motions[-1][1] == (0, -1)
    page.engine.cell = OSError("gone")
    assert _press(page, "giu", True)[0] == [_("I can't read the table")]
    page.cursor = -1
    assert _press(page, "giu", True)[0] == [_("You are not in a table")]


def _a_table(page, *cells):
    """The page with a table as macOS gives it: cells without a name, and the pieces of each one after it."""
    page.index.voices[:] = [_entry("Prezzi", web._TABLE)]
    for n, pieces in enumerate(cells):
        v = _entry("", 50029)  # DataItem
        v.rid = (n,)
        page.index.voices += [v, *pieces]
    page.index.by_rid = {v.rid: i for i, v in enumerate(page.index.voices)}
    page.cursor = 0


def test_after_a_table_move_down_does_not_repeat_the_cell(page):
    _a_table(page, [_entry("Pane", web._TEXT)],
             [_entry("", 50026), _entry("Due", web._TEXT), _entry("euro", web._TEXT)],
             [_entry("Due", web._TEXT)], [_entry("Vino", web._TEXT)])
    page.engine.cell = web.Cell((1,), "Due euro", "", 1, 1)
    _press(page, "destra", True)
    assert _press(page, "giu")[0] == ["Due"]  # of the next cell: the same word is another thing
    assert _press(page, "su")[0] == ["euro"]  # going back, everything is read
    _press(page, "destra", True)
    assert _press(page, "su")[0] == ["Pane"]
    assert _press(page, "giu")[0] == ["Due"]  # the arrows have moved: this one was not said by them


def test_after_a_table_move_down_stops_on_what_was_not_said(page):
    """A link says it is one; a text beyond the pieces that a move says has not been heard."""
    _a_table(page, [_entry("Vedi", web._TEXT), _entry("Leggi", web._LINK)], [_entry("Uno", web._TEXT),
                                                                          _entry("Unodue", web._TEXT)])
    page.engine.cell = web.Cell((0,), "Vedi Leggi", "", 0, 0)
    _press(page, "destra", True)
    assert _press(page, "giu")[0] == ["Leggi, link"]
    page.engine.cell = web.Cell((1,), "Uno", "", 0, 1)
    _press(page, "destra", True)
    assert _press(page, "giu")[0] == ["Unodue"]


@pytest.mark.parametrize("key", ["su", "giu", "sinistra", "destra"])
def test_from_the_table_itself_row_and_column_are_said(language, page, key):
    page.cursor = 5
    page.engine.cell = web.Cell(("altrove",), "Voce", "", 0, 0)
    assert _press(page, key, True)[0] == ["Voce, " + _("row {row}, column {column}").format(row=1, column=1)]


# --- UiaEngine: the questions about a table --------------------------------------------------------

class FakeElement:
    """A UI Automation element that writes down the questions that reach the browser."""

    def __init__(self, asked, name, kind=web._TEXT, patterns=None, aria=""):
        self.asked, self.name, self.kind, self.patterns, self.aria = asked, name, kind, patterns or {}, aria

    def GetCachedPropertyValue(self, pid):  # in memory: not a question
        return {30003: self.kind}[pid]

    def GetCurrentPattern(self, pid):
        self.asked.append(f"{self.name}.pattern")
        return self.patterns.get(pid)

    def GetRuntimeId(self):
        self.asked.append(f"{self.name}.rid")
        return (4, 2)

    @property
    def CurrentName(self):
        self.asked.append(f"{self.name}.name")
        return self.name

    @property
    def CurrentAriaRole(self):
        self.asked.append(f"{self.name}.aria")
        return self.aria


@pytest.fixture
def grid(monkeypatch):
    """A 2 by 2 table: the columns Voce and Costo, and the row Pane, 2."""
    U = SimpleNamespace(IUIAutomationGridPattern="griglia", IUIAutomationGridItemPattern="cella")
    generated = SimpleNamespace(UIAutomationClient=U)
    monkeypatch.setitem(sys.modules, "comtypes", SimpleNamespace(gen=generated))
    monkeypatch.setitem(sys.modules, "comtypes.gen", generated)
    asked = []
    parent = SimpleNamespace(GetParentElement=lambda el: None)
    monkeypatch.setattr(web.events, "uia", lambda: SimpleNamespace(ControlViewWalker=parent))
    cells = {}
    pattern = SimpleNamespace(CurrentRowCount=2, CurrentColumnCount=2, GetItem=lambda r, c: cells[r, c])
    pattern.QueryInterface = lambda which: pattern
    table = FakeElement(asked, "Prezzi", web._TABLE, {10006: pattern})
    for (row, column), name in {(0, 0): "Voce", (0, 1): "Costo", (1, 0): "Pane", (1, 1): "2"}.items():
        item = SimpleNamespace(CurrentRow=row, CurrentColumn=column, CurrentContainingGrid=table)
        item.QueryInterface = lambda which, item=item: item
        cells[row, column] = FakeElement(asked, name, patterns={10007: item}, aria="" if row else "columnheader")
    return SimpleNamespace(asked=asked, table=table, cells=cells)


def test_uia_cells_and_their_header(grid):
    engine = web.UiaEngine()
    assert engine.table_cell(grid.cells[1, 0], (0, 1)) == web.Cell((4, 2), "2", "Costo", 1, 1)
    assert grid.asked == ["Pane.pattern", "Prezzi.pattern", "Costo.aria", "Costo.name", "2.name", "2.rid"]
    assert engine.table_cell(grid.cells[0, 1], (1, 0)) == web.Cell((4, 2), "2", "", 1, 1)    # same column
    assert engine.table_cell(grid.cells[0, 0], (0, 1)) == web.Cell((4, 2), "Costo", "", 0, 1)  # on the headers
    assert engine.table_cell(grid.cells[1, 1], (0, 1)) == engine.table_cell(grid.cells[0, 0], (-1, 0)) == "edge"
    assert engine.table_cell(FakeElement([], "fuori"), (0, 1)) == "outside"


@pytest.mark.parametrize("motion", [(-1, 0), (1, 0), (0, -1), (0, 1)])
def test_uia_from_the_table_itself_the_first_cell(grid, motion):
    assert web.UiaEngine().table_cell(grid.table, motion) == web.Cell((4, 2), "Voce", "", 0, 0)
    assert grid.asked == ["Prezzi.pattern", "Voce.name", "Voce.rid"]


@pytest.mark.parametrize("answer, read_again", [(False, False), (None, True), (True, True)])
def test_a_focus_known_to_be_outside_does_not_read_the_page_again(page, answer, read_again):
    """Typing in the address bar. Not known (always, with UI Automation) or in the page but not in the index: the page
    may have changed."""
    asked = []
    page._request, page.engine.in_page = asked.append, lambda index, d: answer
    page.index.when -= 2
    for _letter in range(3):
        page.on_focus({"rid": ("Indirizzo",), "tipo": web._FIELD}, WINDOW)
    assert page.inside == bool(answer) and asked == ([WINDOW] * 3 if read_again else [])


def test_ui_automation_never_says_that_the_focus_is_outside():
    assert web.UiaEngine().in_page(None, {"rid": (1,)}) is None  # so on Windows the page is read again, as ever


def test_without_an_engine_the_page_asks_ui_automation():
    page = web.Page(None, None, None, {}, None)
    assert isinstance(page.engine, web.UiaEngine) and page.engine.browsers == {"msedge", "chrome"}
    assert not page.engine.opens(_entry("Paese", web._COMBO_BOX))
    assert not page.engine.in_page(None, {"rid": (1,), "tipo": web._FIELD})  # the index alone decides


def _date_page(monkeypatch):
    engine = FakeEngine([_entry("Scadenza", web._TEXT), _entry("Data", web._FIELD, tab=True),
                         _entry("Giorno", 50016, tab=True), _entry("Mese", 50016, tab=True), _entry("Dopo", web._TEXT),
                         _entry("Altro", web._FIELD, tab=True)])
    voice = SimpleNamespace(spoken=[], speak=lambda: False)
    voice.say = lambda text, interrupt=True, since=None: voice.spoken.append(text)
    read_one, arrived = [], threading.Event()
    p = web.Page(voice, SimpleNamespace(quick_ones=None), lambda d: d["nome"], {web._LINK: "link"},
                 lambda event: (read_one.append(event), arrived.set()), engine=engine)
    monkeypatch.setattr(web, "_rid", lambda value: value or ())
    focus = {"rid": ("Scadenza",), "tipo": web._TEXT}
    p.on_focus(focus, WINDOW)
    assert arrived.wait(5)
    p.ready_flag(*read_one[0][1:], focus)
    return p


def test_a_date_field_that_hands_the_focus_to_its_day_stays_in_browse_mode(monkeypatch):
    """Edge: the arrows reach the date field, the reader focuses it, Edge moves the focus to its "day" part. That is
    still the reader's doing: no focus mode, or the next arrow would change the day instead of reading on."""
    page = _date_page(monkeypatch)
    assert _press(page, "giu")[1] == [("focus", "Data")]
    page.on_focus({"rid": ("Giorno",), "tipo": 50016}, WINDOW)
    assert not page.typing and page.keys.quick_ones == web._NAVIGATION_KEYS
    assert _press(page, "giu")[0] and page.index.voices[page.cursor].name == "Giorno"


@pytest.mark.parametrize("inside", [True, False])
def test_a_part_that_is_not_in_the_index_counts_if_the_browser_says_it_is_inside(monkeypatch, inside):
    """Safari: the day of the date field is not in the index; the browser says whether the focus is inside the field."""
    page = _date_page(monkeypatch)
    _press(page, "giu")
    page.engine.holding = "Data" if inside else None
    page.engine.in_page = lambda index, d: True
    page.on_focus({"rid": ("giorno di Safari",), "tipo": 50016}, WINDOW)
    assert page.typing is not inside


def test_the_parts_of_a_date_field_say_their_value(monkeypatch):
    """Read with the arrows, the day of a date field is asked to the browser as it is now: its value is said."""
    page = _date_page(monkeypatch)
    _press(page, "giu")
    assert _press(page, "giu")[0] == ["scheda di Giorno"]


@pytest.mark.parametrize("inside", [True, False])
def test_a_focus_far_from_the_element_reached_is_the_users_unless_inside_it(monkeypatch, inside):
    """Safari puts groups between the date field and its day: the day is further than two elements, but inside it."""
    page = _date_page(monkeypatch)
    _press(page, "giu")
    page.engine.holding = "Data" if inside else None
    page.on_focus({"rid": ("Altro",), "tipo": web._FIELD}, WINDOW)  # four elements further
    assert page.typing is not inside


@pytest.mark.parametrize("read, now", [(web._TEXT, web._FIELD), (web._FIELD, web._TEXT)])
def test_the_mode_comes_from_the_focus_as_it_is_now(page, read, now):
    """An element that has become a field since the page was read is typed in, and the other way round."""
    page.engine.focus_kind = web.UiaEngine().focus_kind
    page.index.voices[0].kind, page._focus_rid = read, ()
    page.on_focus({"rid": ("Benvenuti",), "tipo": now}, WINDOW)
    assert page.inside and page.typing == (now == web._FIELD)
