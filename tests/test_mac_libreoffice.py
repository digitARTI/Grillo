# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""LibreOffice on macOS (grillo/mac/libreoffice.py and app_modules/libreoffice_mac.py), on fake trees like the ones
LibreOffice 26.8.4 gave live: the focused element stays the paragraph where the focus came in, with a cursor at
kCFNotFound, and the right one is another paragraph with AXFocused true. Only on macOS."""

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "darwin":
    pytest.skip("solo su macOS", allow_module_level=True)
pytest.importorskip("ApplicationServices")

from conftest import _FakeVoice  # noqa: E402
from test_mac_events import Node, fake_ax  # noqa: E402, F401  (a fixture)

from grillo import reader  # noqa: E402
from grillo.app_modules import Registry, libreoffice_mac, programs  # noqa: E402
from grillo.i18n import pgettext  # noqa: E402
from grillo.mac import ax, events, libreoffice  # noqa: E402

NOWHERE = (2 ** 63 - 1, 0)


def par(text):
    return Node("AXTextArea", AXValue=text, AXFocused=False, AXSelectedTextRange=NOWHERE)


@pytest.fixture
def writer(fake_ax, monkeypatch):  # noqa: F811
    """A document: given(paragraph) is what the app says has the focus, cursor(paragraph, start, length) where the
    cursor really is; asked counts the questions to the app."""
    app, asked, clock = Node("AXApplication"), [], [0.0]
    libreoffice.forget()
    monkeypatch.setattr(libreoffice, "_now", lambda: clock[0])
    monkeypatch.setattr(events, "_last_focus", None)
    monkeypatch.setattr(ax, "app", lambda pid: app)
    monkeypatch.setattr(programs, "name", lambda pid: "soffice")
    plain, several = ax.answer, ax.attrs

    def answer(el, name):
        asked.append(name)
        clock[0] += cost[0]
        return plain(el, name)

    def attrs(el, names, strict=False):
        asked.append(names)
        clock[0] += cost[0]
        return several(el, names)

    cost = [0.0]
    monkeypatch.setattr(ax, "answer", answer)
    monkeypatch.setattr(ax, "holds_keys", lambda el, role=None: False)
    monkeypatch.setattr(ax, "attrs", attrs)
    here = [None]

    def given(el):
        app.values["AXFocusedUIElement"] = el

    def cursor(el, start=0, length=0):
        if here[0] is not None:
            here[0].values.update(AXFocused=False, AXSelectedTextRange=NOWHERE)
        here[0] = el
        if el is not None:
            el.values.update(AXFocused=True, AXSelectedTextRange=(start, length))

    return SimpleNamespace(given=given, cursor=cursor, asked=asked, cost=cost, clock=clock)


def test_the_text_is_of_the_paragraph_with_the_cursor(writer):
    title, body, last = par("Titolo di prova"), par("Seconda riga qui"), par("")
    Node("AXGroup", [title, body, last])
    writer.given(title)
    writer.cursor(title)
    assert events._text_at_cursor_here(events.LINE) == "Titolo di prova"
    writer.cursor(body, 8, 4)
    assert events._text_at_cursor_here(events.LINE) == "Seconda riga qui"
    assert events._text_at_cursor_here(events.CHARACTER) == "r"
    assert events._selection_here() == "riga"
    assert events._line_with_selection_here() == ("Seconda riga qui", 8, (8, 12))
    writer.cursor(last)
    assert events._text_at_cursor_here(events.LINE) == ""  # an empty paragraph, not the title


def test_without_the_paragraph_nothing_is_read(writer):
    """Silence, not the text of a paragraph where the cursor is not."""
    title = par("Titolo di prova")
    Node("AXGroup", [title, par("Altro")])
    writer.given(title)
    assert events._focused() is None
    assert events._text_at_cursor_here(events.LINE) is None


def test_a_table_a_header_and_a_note_are_reached_and_left(writer):
    cells = [par("A1"), par("B1")]
    table = Node("AXTable", [Node("AXRow", [Node("AXCell", [c]) for c in cells])])
    header, note = par("Intestazione"), par("Nota")
    first, after = par("Prima"), par("Dopo")
    Node("AXWindow", [Node("AXScrollArea", [Node("AXGroup", [header]), first, table, after, Node("AXGroup", [note])])])
    writer.given(first)
    for p in (*cells, after, header, note, first):
        writer.cursor(p)
        assert events._focused() is p


def cells_of_writer(rows, columns, cell="AXTextField"):
    """A table of Writer as 26.8.4 gives it: a cell is a text field, with its paragraphs inside."""
    cells = [par(f"cella {r} {c}") for r in range(rows) for c in range(columns)]
    return cells, Node("AXTable", [Node(cell, [c], AXDescription=f"A{i}") for i, c in enumerate(cells)])


@pytest.mark.parametrize("cell", ["AXTextField", "AXCell"])
def test_the_arrows_go_into_a_table_through_it_and_out(writer, cell):
    first, last = par("Prima"), par("Dopo")
    cells, table = cells_of_writer(2, 2, cell)
    Node("AXWindow", [Node("AXGroup", [first, table, last])])
    for given in (first, cells[0]):      # the app goes on giving where the focus came in
        libreoffice.forget()
        writer.given(given)
        for p in (first, *cells, last, cells[3], first):
            writer.clock[0] += 5
            writer.cursor(p)
            assert events._focused() is p
            assert events._text_at_cursor_here(events.LINE) == p.values["AXValue"]
    assert libreoffice.after(first, 999) == "cella 0 0\ncella 0 1\ncella 1 0\ncella 1 1\nDopo"


def test_a_field_that_is_not_a_cell_of_a_table_is_not_looked_into(writer):
    first, inside = par("Prima"), par("Dentro un campo")
    Node("AXWindow", [Node("AXGroup", [first, Node("AXTextField", [inside]), Node("AXTable", [Node("AXTextField")])])])
    writer.given(first)
    writer.cursor(inside)
    assert events._focused() is None and libreoffice.after(first, 999) == ""
    assert libreoffice.in_window(Node("AXWindow", [Node("AXGroup", [Node("AXTextField", [inside])])])) is None
    other = par("Accanto")               # and the search does not come out of one
    Node("AXGroup", [Node("AXTextField", [first]), other])
    libreoffice.forget()
    writer.cursor(other)
    assert events._focused() is None


def test_the_search_does_not_leave_the_document(writer):
    first, elsewhere = par("Prima"), par("Un altro campo")
    Node("AXWindow", [Node("AXGroup", [first]), Node("AXToolbar", [elsewhere])])
    writer.given(first)
    writer.cursor(elsewhere)
    assert events._focused() is None


def test_the_next_paragraph_of_a_long_document_costs_a_few_questions(writer):
    long = [par(f"Paragrafo {i}") for i in range(3000)]
    Node("AXGroup", long)
    writer.given(long[0])
    writer.cursor(long[0])
    events._focused()
    for i in range(1, 50):
        writer.cursor(long[i])
        writer.asked.clear()
        assert events._focused() is long[i]
        assert len(writer.asked) < 10
    writer.asked.clear()
    assert events._focused() is long[49]
    assert len(writer.asked) < 5  # the same paragraph: no search


def test_the_search_stops_in_time(writer):
    long = [par(f"Paragrafo {i}") for i in range(3000)]
    Node("AXGroup", long)
    writer.given(long[0])
    writer.cursor(long[1500])
    writer.cost[0] = 0.001
    assert events._focused() is None
    assert len(writer.asked) < 1000 * libreoffice.SEARCH + 10


def test_command_end_and_the_arrows_in_a_long_document(writer):
    long = [par(f"Paragrafo {i}") for i in range(3000)]
    Node("AXGroup", long)
    writer.given(long[0])
    writer.cursor(long[0])
    assert events._focused() is long[0]
    writer.cost[0] = 0.001
    for i in range(1, 8):   # Command+Down, then the arrow up
        writer.cursor(long[-i])
        assert events._focused() is long[-i]
    writer.cursor(long[0])   # Command+Up
    assert events._focused() is long[0]


def test_a_search_that_runs_out_of_time_goes_on_where_it_was(writer):
    """In the middle of a long document, after a click: the next looks find it, each in its time."""
    long = [par(f"Paragrafo {i}") for i in range(3000)]
    Node("AXGroup", long)
    writer.given(long[0])
    writer.cursor(long[1500])
    writer.cost[0] = 0.0004
    looks = 0
    while events._focused() is None:
        looks += 1
        writer.clock[0] += 0.1   # the reader looks again after 0.1 seconds
        assert looks < 30
    assert events._focused() is long[1500]
    writer.cursor(long[1501])
    assert events._focused() is long[1501]


def test_looking_again_does_not_hold_the_reader(writer):
    """Not found: the reader looks every 0.1 seconds for 3 seconds, and the keys wait for it."""
    long = [par(f"Paragrafo {i}") for i in range(3000)]
    Node("AXGroup", long)
    writer.given(long[0])
    writer.cost[0] = 0.001
    held = 0.0
    for _look in range(25):
        before = writer.clock[0]
        assert events._focused() is None
        held += writer.clock[0] - before
        writer.clock[0] += 0.1
    assert held < 0.4 * writer.clock[0]


def test_the_time_of_a_search_counts_every_question(writer):
    """An app that answers, but after a second."""
    first, second, third = par("Prima"), par("Seconda"), par("Terza")
    Node("AXGroup", [first, second, third])
    writer.given(first)
    writer.cursor(second)
    assert events._focused() is second
    writer.cursor(third)
    writer.cost[0] = 1.0
    before = writer.clock[0]
    libreoffice.paragraph(first)
    assert writer.clock[0] - before <= 1.0


def test_an_impossible_cursor_is_not_the_right_paragraph(writer):
    """It says it has the focus, but not where the cursor is."""
    first, second = par("Prima"), par("Seconda")
    Node("AXGroup", [first, second])
    writer.given(first)
    writer.cursor(second)
    first.values["AXFocused"] = True
    assert events._focused() is second
    second.values.update(AXFocused=True, AXSelectedTextRange=NOWHERE)   # nobody has a cursor: what the app says
    assert events._focused() is first
    assert events._text_at_cursor_here(events.LINE) is None


def test_another_document_has_its_own_last_paragraph(writer):
    """The other window goes on saying that its paragraph has the focus."""
    a, b = [par("A uno"), par("A due")], [par("B uno"), par("B due")]
    Node("AXGroup", a), Node("AXGroup", b)
    writer.given(a[0])
    writer.cursor(a[1])
    assert events._focused() is a[1]
    writer.given(b[0])
    b[1].values.update(AXFocused=True, AXSelectedTextRange=(0, 0))
    assert events._focused() is b[1]
    writer.given(a[0])
    assert events._focused() is a[1]


def test_continuous_reading_has_a_limit_inside_a_table_too(writer):
    first = par("Prima")
    table = Node("AXTable", [Node("AXRow", [Node("AXCell", [par(f"cella {r} {c}")]) for c in range(4)]) for r in range(90)])
    Node("AXGroup", [first, table, par("Dopo")])
    writer.cost[0] = 0.01
    text = libreoffice.after(first, 30000)
    assert text.startswith("cella 0 0") and "Dopo" not in text
    assert len(writer.asked) < 100 * libreoffice.SEARCH + 5


def test_an_app_that_hangs_during_a_search_is_asked_once(writer, monkeypatch):
    """Each question without an answer takes 1.5 seconds: the first one ends the search, and the reading."""
    first, other = par("Prima"), par("Altra")
    Node("AXGroup", [first, Node("AXGroup", [other]), Node("AXGroup", [par("Altra ancora")])])
    writer.given(first)
    asked = []

    def hung(el, names, strict=False):
        asked.append(names)
        if strict:
            raise ax.Hung
        return [None] * len(names)

    monkeypatch.setattr(ax, "attrs", hung)
    for search in (lambda: libreoffice.paragraph(first), lambda: libreoffice.after(first, 100)):
        asked.clear()
        with pytest.raises(ax.Hung):
            search()
        assert len(asked) == 1


def test_an_app_that_hangs_is_not_asked_again(writer, monkeypatch):
    first = par("Prima")
    Node("AXGroup", [first, par("Seconda")])
    writer.given(first)
    monkeypatch.setattr(ax, "answer", lambda el, name: (_ for _ in ()).throw(ax.Hung(name)))
    with pytest.raises(ax.Hung):
        libreoffice.paragraph(first)


def test_continuous_reading_goes_on_with_the_next_paragraphs(writer):
    first, last = par("Uno due"), par("Fine")
    table = Node("AXTable", [Node("AXRow", [Node("AXCell", [par("A1")]), Node("AXCell", [par("B1")])])])
    Node("AXGroup", [par("Prima"), first, table, last])
    writer.given(first)
    writer.cursor(first, 4)
    assert events._from_cursor_here() == "due\nA1\nB1\nFine"
    assert events._from_cursor_here(6) == "due\nA1"


def test_other_apps_keep_their_element(writer, monkeypatch):
    monkeypatch.setattr(programs, "name", lambda pid: "textedit")
    area = par("Testo")
    Node("AXGroup", [area, par("Altro")])
    writer.given(area)
    assert events._focused() is area


# --- the module ------------------------------------------------------------------------

def paragraph(rid, **more):
    return {"classe": "AXTextArea", "tipo": 50030, "nome": "", "hwnd": 7, "rid": rid, "rect": (), **more}


@pytest.fixture
def module(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(libreoffice_mac.time, "perf_counter", lambda: now[0])
    reads = []
    l = SimpleNamespace(_last_element=paragraph(1), _word="", read_again=lambda unit, t: reads.append(unit))
    m = libreoffice_mac.MacLibreOfficeModule(l)
    m.reads, m.now = reads, now
    return m


def test_the_registry_gives_it_to_libreoffice(monkeypatch):
    r = Registry.stock(None, window_name=lambda h: "soffice")
    assert r.for_device(paragraph(1), 7).name == "libreoffice"


def test_a_cell_is_said_as_a_cell(module):
    d = {"classe": "AXTextField", "nome": "B1", "tipo": 50004, "ha_valore": True, "valore": "Prezzo"}
    d = module.focus_now(d, 7)
    assert reader.phrase(d) == "B1, Prezzo"
    empty = module.focus_now({"classe": "AXTextField", "nome": "C12", "tipo": 50004, "ha_valore": True,
                              "valore": ""}, 7)
    assert reader.phrase(empty) == "C12, " + pgettext("spreadsheet cell", "empty")
    field = module.focus_now({"classe": "AXTextField", "nome": "Cerca", "tipo": 50004}, 7)
    assert field["tipo"] == 50004 and not field.get("cella")


def test_grillo_l_on_a_cell_says_its_content(module, monkeypatch):
    cell = {"nome": "B1", "cella": True}
    monkeypatch.setattr(events, "focus_now", lambda: {"nome": "B1", "valore": "Prezzo"})
    assert module.text_at_cursor(cell, events.LINE) == "Prezzo"
    assert module.text_at_cursor(cell, events.CHARACTER) is None  # no cursor: an arrow does not add "end"


def test_an_arrow_into_another_paragraph_reads_only_what_it_reads(module):
    module.key(0x28, events.LINE)
    assert module.on_focus(paragraph(2), 7)
    assert module.reads == [events.LINE]


def test_what_was_already_read_there_is_not_read_twice(module, monkeypatch):
    module.key(0x28, events.LINE)
    monkeypatch.setattr(events, "text_at_cursor", lambda unit: "Seconda")
    monkeypatch.setattr(libreoffice, "current", lambda: 2)
    assert module.text_at_cursor(paragraph(1), events.LINE) == "Seconda"
    assert module.on_focus(paragraph(2), 7) and module.reads == []


def test_return_says_the_line_where_it_takes(module):
    module.key(0x0D)
    assert module.on_focus(paragraph(2), 7) and module.reads == [events.LINE]


def test_return_and_a_letter_right_after_read_nothing_over_the_writing(module):
    module.key(0x0D)
    module.key(0x41)
    module.l._word = "a"
    assert module.on_focus(paragraph(2), 7) and module.reads == []


@pytest.mark.parametrize("sign", [0x20, 0x31, 0x6D, 0xBD, 0xBE, 0xE2])   # space, 1 or !, minus, hyphen, full stop, <
def test_return_and_a_sign_right_after_read_nothing_over_the_writing(module, sign):
    """A list written by hand: Return, a hyphen. A sign makes no word, as a letter does."""
    module.key(0x0D)
    module.key(sign)
    assert module.on_focus(paragraph(2), 7) and module.reads == []


def test_a_paragraph_not_reached_with_a_key_is_said_as_an_element(module):
    module.key(0x28, events.LINE)
    module.now[0] += 5
    assert not module.on_focus(paragraph(2), 7)  # a click
    module.key(0x28, events.LINE)
    assert not module.on_focus(paragraph(2, hwnd=8), 8)  # another document
    module.l._last_element = {"classe": "AXButton", "hwnd": 7}
    assert not module.on_focus(paragraph(2), 7)  # back from a toolbar


def test_typing_in_a_cell_does_not_announce_its_text(module):
    module.l._last_element = {"classe": "AXTextField", "nome": "B1", "cella": True, "hwnd": 7}
    module.key(0x41)
    assert module.on_focus(paragraph(2), 7) and module.reads == []
    module.key(0x71)  # F2: one wants to know that the cell is being edited
    assert not module.on_focus(paragraph(2), 7)


def test_the_arrows_read_writer_in_the_whole_reader(writer, settings_tmp, monkeypatch):
    title, body = par("Titolo"), par("Corpo del testo")
    Node("AXGroup", [title, body])
    writer.given(title)
    writer.cursor(title)
    l = reader.Reader.for_tests(_FakeVoice(), window_name=lambda w: "soffice")
    monkeypatch.setattr(reader, "_foreground", lambda: 7)
    l._last_element = events.describe(title)
    l._focus_module(l._last_element)
    assert l.module.name == "libreoffice"
    l._key(0x28, "", 1.0)
    writer.cursor(body)
    l._cursor(1.1)
    assert l.voice.spoken[-1] == "Corpo del testo"


def test_when_libreoffice_gives_no_focus_the_cursor_is_found_in_the_window(writer):
    """Seen live with 26.8.4, often when a document is opened: no focused element, for as long as one does not move
    far, and the cursor moves. Grillo was silent at every arrow."""
    first, cell, last = par("Prima"), par("Cella"), par("Ultima")
    document = Node("AXGroup", [first, Node("AXTable", [Node("AXTextField", [cell])]), last])
    bar = Node("AXToolbar", [Node("AXComboBox", [Node("AXTextArea", AXValue="Stile", AXFocused=False)])])
    window = Node("AXWindow", [Node("AXGroup"), Node("AXGroup", [Node("AXGroup", [document])]), Node("AXGroup", [bar])])
    writer.given(None)
    ax.app(1).values["AXFocusedWindow"] = window
    assert events._focused() is window   # before the first key no paragraph has it
    for at in (first, cell, last):
        writer.clock[0] += 5
        writer.cursor(at)
        assert events._focused() is at
        assert events._text_at_cursor_here(events.LINE) == at.values["AXValue"]
    writer.cursor(None)
    last.values.update(AXFocused=False, AXSelectedTextRange=NOWHERE)
    writer.cost[0] = 0.01
    start = writer.clock[0]
    assert events._focused() is window and writer.clock[0] - start < libreoffice.SEARCH + 0.1


def test_the_search_in_the_window_goes_on_where_it_was(writer):
    """A big table, an arrow every 0.4 seconds, one look for each: it started again each time, and stayed silent."""
    cells, table = cells_of_writer(60, 6)
    window = Node("AXWindow", [Node("AXGroup", [par("Prima"), table])])
    writer.cost[0] = 0.0002
    assert libreoffice.in_window(window) is None
    found = []
    for i in range(200, 212):
        writer.clock[0] += 0.4
        writer.cursor(cells[i])
        before = writer.clock[0]
        found.append(libreoffice.in_window(window))
        assert writer.clock[0] - before < libreoffice.SEARCH + 0.01
    assert found[4:] == cells[204:212]   # and then from the cell next to it, at once


def test_a_text_that_says_where_the_cursor_is_is_read_if_no_other_has_it(writer):
    """A text area that says it has not the focus, with a cursor at a possible place."""
    area, other = par("testo"), par("Altro")
    Node("AXGroup", [area, other])
    area.values["AXSelectedTextRange"] = (3, 0)
    writer.given(area)
    assert events._focused() is area
    writer.cursor(other)
    assert events._focused() is other    # the one that says it has the focus comes first
    nothing = Node("AXTextArea", AXValue="x", AXFocused=False)
    Node("AXGroup", [nothing])
    writer.given(nothing)
    assert events._focused() is None


def test_the_first_arrow_in_a_document_just_opened_reads_the_line(module):
    module.l._last_element = {"classe": "AXWindow:AXStandardWindow", "hwnd": 7}
    module.key(0x28)
    assert module.on_focus(paragraph(2), 7) and module.reads == [events.LINE]
    module.key(0x09)
    assert not module.on_focus(paragraph(2), 7)   # not an arrow: the document is announced


def test_a_cell_does_not_say_that_it_is_not_selected(module):
    """Seen live: «B1, not selected, 42» at each cell."""
    d = {"classe": "AXTextField", "nome": "B1", "tipo": 50004, "ha_selezione": True, "selezionato": False}
    module.focus_now(d, 7)
    from grillo.reader_text import states

    assert states(d) == []
