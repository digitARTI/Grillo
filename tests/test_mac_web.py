# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Web pages read into the index on macOS (grillo/mac/web.py), on fake accessibility trees copied from the ones Safari
and Chrome give for the same page: no real browser is asked. Only on macOS (PyObjC)."""

import sys
import threading
from types import SimpleNamespace

import pytest

if sys.platform != "darwin":
    pytest.skip("solo su macOS", allow_module_level=True)
pytest.importorskip("ApplicationServices")

from grillo import web  # noqa: E402
from grillo.app_modules import programs  # noqa: E402
from grillo.keys import VK  # noqa: E402
from grillo.mac import ax, events  # noqa: E402
from grillo.mac import web as mac_web  # noqa: E402
from grillo.mac.web import AxEngine  # noqa: E402

WINDOW, PID = 7, 42


class Node:
    """A fake AX element. Its parent is the first element that lists it: a cell is of its row, not of its column."""

    def __init__(self, role, *children, sub=None, title="", desc="", value="", **more):
        self.values = {"AXRole": role, "AXSubrole": sub, "AXTitle": title, "AXDescription": desc, "AXValue": value,
                       **more}
        self.children, self.parent = list(children), None
        for child in self.children:
            child.parent = child.parent or self

    def get(self, name):
        if name == "AXChildren":
            return self.children
        return self.parent if name == "AXParent" else self.values.get(name)


def text(value, *children):
    return Node("AXStaticText", *children, value=value)


def landmark(which, *children, name=""):
    return Node("AXGroup", *children, sub="AXLandmark" + which, title=name, desc=name)


def web_table(browser, *rows, caption="Prezzi"):
    """A table as the browser shows it, the first row of headers: a cell is its text, an element, or (one of these,
    the rows and the columns it covers), and None where no cell starts."""
    def ax_range(start, length):
        return ax.AS.AXValueCreate(ax.AS.kAXValueCFRangeType, (start, length))

    at, lines = {}, []
    for r, row in enumerate(rows):
        lines.append(Node("AXRow"))
        for c, content in enumerate(row):
            if content is None:
                continue
            content, height, width = content if isinstance(content, tuple) else (content, 1, 1)
            cell = Node("AXCell", text(content) if isinstance(content, str) else content,
                        AXRowIndexRange=ax_range(r, height), AXColumnIndexRange=ax_range(c, width))
            cell.parent = lines[-1]
            lines[-1].children.append(cell)
            at.update({(c + i, r + j): cell for i in range(width) for j in range(height)})
    columns = [Node("AXColumn", *[cell for (c, _r), cell in at.items() if c == n]) for n in range(len(rows[0]))]
    heads = lines[0].children
    table = Node("AXTable", *([Node("AXGroup", text(caption))] if caption else []), *lines, *columns,
                 Node("AXGroup", *heads), title="" if browser == "firefox" else caption, AXRows=lines,
                 AXColumns=columns, AXColumnHeaderUIElements=heads)
    if browser != "chrome":  # Chrome does not give the counts
        table.values.update(AXRowCount=len(lines), AXColumnCount=len(columns))
    table.at = at
    return table


def sample_page(browser):
    """The page of the measures (header, navigation, headings, form, list, table, footer) as the browser shows it."""
    safari = browser == "safari"

    def link(name, *children):
        return Node("AXLink", *children, title=name, desc="" if safari else name)

    def item(words):
        return Node("AXGroup", Node("AXListMarker", value="•"), text(words), value=words if safari else "")

    def labelled(field, label):
        return [Node("AXGroup", field, text(" " + label))] if safari else [field]

    table = web_table(browser, ("Nome", "Costo"), ("Pane", "2"))
    country = Node("AXPopUpButton", *([] if safari else [Node("AXMenuItem", value="Italia")]), title="Paese",
                   desc="Paese", value="Italia")
    form = landmark(
        "Form", text("Nome", text("Nome")) if safari else Node("AXGroup", text("Nome")),
        Node("AXTextField", title="Nome", value="Ada"),
        *labelled(Node("AXCheckBox", title="Accetto", value=1), "Accetto"),
        *labelled(Node("AXRadioButton", title="Sì", value=0), "Sì"), country,
        Node("AXTextArea", title="Note", desc="Note", value="Una nota"),
        Node("AXTextField", text("••••"), sub="AXSecureTextField", title="Segreto", desc="Segreto", value="••••"),
        Node("AXTextField", sub="AXSearchField", title="Cerca", desc="Cerca"), Node("AXButton", title="Premi"),
        name="Dati")
    main = landmark(
        "Main", Node("AXHeading", text("Titolo primo"), title="Titolo primo", value=1),
        Node("AXGroup", text("Testo semplice con "),
             link("un link in grassetto", text("un link "), text("in grassetto")), text(" dentro la riga.")),
        Node("AXHeading", link("Titolo link", text("Titolo link")), title="Titolo link", value=2), link(""), form,
        Node("AXList", item("Primo"), item("Secondo"), sub="AXContentList"), table)
    logo = Node("AXImage", title="" if safari else "Logo", desc="Logo")
    navigation = landmark("Navigation", link("Uno", text("Uno")), text(" "), link("Logo", logo), name="Principale")
    title = {"desc" if safari else "title": "GrilloProvaWeb"}
    return Node("AXWebArea", landmark("Banner", navigation), main, landmark("ContentInfo", text("Fine")), **title)


@pytest.fixture
def browser(monkeypatch):
    """show(page): a window with an address bar and that page, in front. `asked` counts the questions about elements,
    `focus` is the element with the focus, `done` what the browser was asked to do, `late` the elements that do not
    answer in time, with how many times."""
    state = SimpleNamespace(window=None, focus=None, asked=0, closed_after=None, done=[], title="Prova", late={})

    def get(el, name):
        closed = state.closed_after is not None and state.asked > state.closed_after
        return None if el is None or closed else el.get(name)

    def attrs(el, names):
        state.asked += 1
        if state.late.get(el):
            state.late[el] -= 1
            return [None] * len(names)
        return [get(el, name) for name in names]

    def show(*pages):
        state.bar = Node("AXTextField", title="Indirizzo")
        state.window = Node("AXWindow", Node("AXToolbar", state.bar),
                            Node("AXGroup", *[Node("AXScrollArea", page) for page in pages]), title=state.title)

    state.show = show
    monkeypatch.setattr(ax, "attr", get)
    monkeypatch.setattr(ax, "holds_keys", lambda el, role=None: False)
    monkeypatch.setattr(ax, "attrs", attrs)
    monkeypatch.setattr(ax, "answer", get)
    monkeypatch.setattr(ax, "param", lambda el, name, arg: (
        el.at.get(tuple(arg)) if name == "AXCellForColumnAndRow" and isinstance(arg, list) else None))
    monkeypatch.setattr(ax, "element", lambda w: state.window if w == WINDOW else None)
    monkeypatch.setattr(ax, "pid", lambda w: PID)
    monkeypatch.setattr(ax, "app", lambda pid: SimpleNamespace(get=lambda name: state.focus))
    monkeypatch.setattr(ax, "awaken", lambda pid, again=False: False)
    monkeypatch.setattr(ax, "foreground", lambda: WINDOW)
    monkeypatch.setattr(ax, "set_value", lambda el, name, value: state.done.append((el, name, value)) or True)
    monkeypatch.setattr(ax, "perform", lambda el, action: state.done.append((el, action)) or True)
    return state


@pytest.fixture(params=["safari", "chrome"])
def index(request, browser):
    browser.show(sample_page(request.param))
    return AxEngine().build(WINDOW)


def names(index, applies=lambda v: True):
    return [v.name for v in index.voices if applies(v)]


def key(index, letter):
    """The names of the entries a quick key stops on."""
    return names(index, web.WHICH[VK[letter]][1])


def read(index):
    return [v.name for i, v in enumerate(index.voices) if web._readable(index.voices, i)]


# --- what is in the index ---------------------------------------------------------------

def test_the_page_is_read_in_its_order(index):
    assert read(index) == [
        "", "Principale", "Uno", "Logo", "Logo", "", "Titolo primo", "Testo semplice con", "un link in grassetto",
        "dentro la riga.", "Titolo link", "Dati", "Nome", "Accetto", "Sì", "Paese", "Note", "Segreto", "Cerca", "Premi",
        "Primo", "Secondo", "Prezzi", "Nome", "Costo", "Pane", "2", "", "Fine"]
    assert index.complete and index.title == "Prova" and index.hwnd == WINDOW


def test_cells_under_the_columns_are_not_repeated(index):
    assert names(index).count("Pane") == names(index).count("Costo") == 1
    assert len(key(index, "t")) == 1


def test_headings_landmarks_and_fields(index):
    assert [(v.name, v.level) for v in index.voices if v.level] == [("Titolo primo", 1), ("Titolo link", 2)]
    assert [(v.ref, v.aria) for v in index.voices if v.ref] == [
        (80000, "banner"), (80003, ""), (80002, ""), (80001, ""), (80000, "contentinfo")]
    assert key(index, "f") == ["Nome", "Accetto", "Sì", "Paese", "Note", "Segreto", "Cerca"]
    assert key(index, "e") == ["Nome", "Note", "Segreto", "Cerca"]
    assert names(index, lambda v: v.tab) == ["Uno", "Logo", "un link in grassetto", "Titolo link", "", "Nome",
                                             "Accetto", "Sì", "Paese", "Note", "Cerca", "Premi"]  # not the password


def test_every_landmark_has_its_name(browser):
    which = ["Form", "Main", "Navigation", "Search", "Banner", "ContentInfo", "Complementary", "Region"]
    browser.show(Node("AXWebArea", *[landmark(w) for w in which]))
    said = [web._reference(v.ref, v.aria) for v in AxEngine().build(WINDOW).voices]
    assert all(said) and len(set(said)) == len(which)


def test_the_text_inside_a_link_is_not_read_twice(index):
    assert [n for n in names(index) if "grassetto" in n or "un link" in n] == ["un link in grassetto"]
    assert key(index, "k") == ["Uno", "Logo", "un link in grassetto", "Titolo link", ""]  # the one in the heading too
    assert key(index, "g") == ["Logo"]


def test_the_text_inside_a_nameless_link_is_not_lost(browser):
    browser.show(Node("AXWebArea", Node("AXLink", text("Leggi"))))
    assert names(AxEngine().build(WINDOW)) == ["", "Leggi"]


def test_the_value_of_a_field_is_not_in_the_index(index):
    assert not {"Ada", "Una nota", "••••", "Italia"} & set(names(index))


def test_a_field_takes_the_name_of_its_label(browser):
    """As its focus card (events.describe)."""
    field = Node("AXTextField", value="Ada", AXTitleUIElement=text("Nome"))
    browser.show(Node("AXWebArea", field, Node("AXTextField", AXPlaceholderValue="Cerca qui")))
    assert names(AxEngine().build(WINDOW)) == ["Nome", "Cerca qui"]


def test_the_entry_is_known_by_the_focus_card(index):
    """The "rid" of a card on macOS is a plain number."""
    for pos, v in enumerate(index.voices):
        assert index.by_rid[web._rid(ax.identity(v.el))] == pos
    assert web._rid((42, 7)) == (42, 7) and web._rid(None) == ()


def test_a_very_deep_page_is_read_whole(browser):
    inner = text("In fondo")
    for _level in range(3000):
        inner = Node("AXGroup", inner)
    browser.show(Node("AXWebArea", inner))
    assert names(AxEngine().build(WINDOW))[-1] == "In fondo"


# --- which page -------------------------------------------------------------------------

def test_a_frame_is_part_of_the_page(browser):
    inside = text("Nel riquadro")
    page = Node("AXWebArea", text("Prima"), Node("AXGroup", Node("AXWebArea", inside, title="Riquadro")), text("Dopo"))
    browser.show(page)
    for focus in (None, inside, browser.bar):  # also with the focus in the frame, the page is the outermost
        browser.focus = focus
        index = AxEngine().build(WINDOW)
        assert names(index) == ["Prima", "", "Riquadro", "Nel riquadro", "Dopo"]
        assert index.doc_rid == web._rid(ax.identity(page))


def test_the_page_is_the_one_with_the_focus(browser):
    here = text("Pagina")
    browser.show(Node("AXWebArea", text("Pannello")), Node("AXWebArea", here))
    assert names(AxEngine().build(WINDOW)) == ["Pannello"]
    browser.focus = here
    assert names(AxEngine().build(WINDOW)) == ["Pagina"]
    browser.focus = Node("AXWebArea", text("Altra finestra")).children[0]
    assert names(AxEngine().build(WINDOW)) == ["Pannello"]


def test_without_a_page_there_is_no_index(browser):
    browser.show()
    assert AxEngine().build(WINDOW) is None and AxEngine().build_start(WINDOW, 5, 1.0) is None
    assert AxEngine().build(99) is None  # a window that is not known


# --- the two steps ----------------------------------------------------------------------

def test_the_first_step_stops_and_keeps_the_order(browser):
    browser.show(sample_page("safari"))
    engine = AxEngine()
    whole, start = engine.build(WINDOW), engine.build_start(WINDOW, 5, 60.0)
    assert len(start.voices) == 5 and not start.complete
    assert [v.rid for v in start.voices] == [v.rid for v in whole.voices[:5]]
    late = engine.build_start(WINDOW, 200, -1.0)  # out of time: at least one, an empty index means "not there yet"
    assert len(late.voices) == 1 and not late.complete
    short = engine.build_start(WINDOW, 200, 60.0)
    assert short.complete and len(short.voices) == len(whole.voices) and short.ms_total == short.ms


def test_a_window_closed_while_reading_gives_none(browser):
    browser.show(sample_page("safari"))
    browser.closed_after = 30
    assert AxEngine().build(WINDOW) is None
    browser.asked = 0
    assert AxEngine().build_start(WINDOW, 200, 60.0) is None


def test_an_element_gone_while_reading_is_skipped(browser):
    gone = text("Sparito")
    gone.values.clear()
    browser.show(Node("AXWebArea", text("Prima"), gone, text("Dopo")))
    assert names(AxEngine().build(WINDOW)) == ["Prima", "Dopo"]


def test_an_element_that_answers_late_is_asked_again(browser):
    late = Node("AXGroup", text("Dentro"), title="Lento")
    browser.show(Node("AXWebArea", text("Prima"), late, text("Dopo")))
    browser.late = {late: 1}
    index = AxEngine().build_start(WINDOW, 200, 60.0)
    assert names(index) == ["Prima", "Lento", "Dentro", "Dopo"] and index.complete


def test_an_element_left_out_is_read_by_the_second_step(browser, caplog):
    """The first step says it is not whole, so Page reads again. The second is the last one: if it said so, Page would
    wait for ever for the rest."""
    late = Node("AXGroup", text("Dentro"), title="Lento")
    browser.show(Node("AXWebArea", text("Prima"), late, text("Dopo")))
    browser.late = {late: 2}
    start = AxEngine().build_start(WINDOW, 200, 60.0)
    assert names(start) == ["Prima", "Dopo"] and not start.complete
    browser.late = {late: 2}
    with caplog.at_level("INFO", "grillo.web"):
        whole = AxEngine().build(WINDOW)
    assert names(whole) == ["Prima", "Dopo"] and whole.complete
    assert "1 elements did not answer" in caplog.text


def test_a_hung_window_is_not_asked_piece_by_piece(browser):
    browser.show()
    browser.window.children = [Node("AXGroup") for _piece in range(50)]
    browser.closed_after = 3
    assert AxEngine().build(WINDOW) is None
    assert browser.asked == 4  # each question to an app that hangs costs its whole time limit


@pytest.mark.parametrize("step", ["build", "build_start"])
def test_a_browser_that_hangs_is_not_asked_again(browser, monkeypatch, step):
    """Each attempt would cost several time limits, and web._with_patience makes 25 of them."""
    attempts, engine = [], AxEngine()
    read = {"build": lambda: engine.build(WINDOW), "build_start": lambda: engine.build_start(WINDOW, 200, 0.2)}[step]

    def hung(el, name):
        raise ax.Hung(name)

    browser.show()
    monkeypatch.setattr(web.time, "sleep", lambda seconds: None)
    assert web._with_patience(lambda: attempts.append(1) or read()) is None and len(attempts) == 25  # no page yet
    attempts.clear()
    monkeypatch.setattr(ax, "answer", hung)
    with pytest.raises(web.Unanswered):
        web._with_patience(lambda: attempts.append(1) or read())
    assert len(attempts) == 1


def test_a_page_gone_before_its_children_are_read_gives_none(browser, monkeypatch):
    find = mac_web._first_page

    def found_and_gone(window):
        page = find(window)
        browser.closed_after = -1
        return page

    monkeypatch.setattr(mac_web, "_first_page", found_and_gone)
    browser.show(sample_page("safari"))
    assert AxEngine().build(WINDOW) is None
    assert browser.closed_after == -1


def test_a_page_still_empty_gives_an_empty_index(browser):
    browser.show(Node("AXWebArea"))
    assert AxEngine().build(WINDOW).voices == []


def test_a_page_read_again_keeps_the_cursor(browser):
    page = sample_page("safari")
    browser.show(page)
    engine = AxEngine()
    p = web.Page(None, SimpleNamespace(quick_ones=None), None, {}, None, engine=engine)
    p.ready_flag(WINDOW, engine.build(WINDOW), None)
    p.cursor = names(p.index).index("Premi")
    before = p.cursor
    page.children.insert(0, text("Novità"))
    p.ready_flag(WINDOW, engine.build(WINDOW), None)
    assert p.cursor == before + 1 and p.index.voices[p.cursor].name == "Premi"


# --- tables -----------------------------------------------------------------------------

BROWSERS = ["safari", "chrome", "firefox"]


@pytest.fixture
def page(browser):
    """page(table, start): a page with that table between two texts, the cursor on the entry with that name (the last
    one), and the phrases said in `said`."""
    def make(table, start):
        browser.show(Node("AXWebArea", text("Prima"), table, text("Dopo")))
        engine, said = AxEngine(), []
        voice = SimpleNamespace(say=lambda words, **_more: said.append(words))
        p = web.Page(voice, SimpleNamespace(quick_ones=None), None, {}, None, engine=engine)
        p.ready_flag(WINDOW, engine.build(WINDOW), None)
        p.cursor = max(i for i, v in enumerate(p.index.voices) if v.name == start)
        p.said = said
        return p

    return make


def press(page, *keys, ctrl_alt=True):
    """What is said for each key."""
    page.said.clear()
    for vk in keys:
        page.quick(ctrl_alt, False, vk, 0.0)
    return list(page.said)


@pytest.mark.parametrize("name", BROWSERS)
def test_table_size(browser, name):
    table = web_table(name, ("Nome", "Costo", "Peso"), ("Pane", "2", "1"))
    assert AxEngine().table_size(table) == (2, 3)
    assert AxEngine().table_size(Node("AXTable")) is None


@pytest.mark.parametrize("name", BROWSERS)
def test_the_caption_is_read_once_and_names_the_table(page, name):
    p = page(web_table(name, ("Nome", "Costo"), ("Pane", "2")), "Prima")
    assert read(p.index) == ["Prima", "Prezzi", "Nome", "Costo", "Pane", "2", "Dopo"]
    assert press(p, VK["t"], ctrl_alt=False) == ["Prezzi, tabella, 2 righe, 2 colonne"]


@pytest.mark.parametrize("name", BROWSERS)
def test_a_caption_in_pieces(page, name):
    table = web_table(name, ("Nome", "Costo"), caption="Prezzi (EUR)")
    link = Node("AXLink", text("EUR"), title="EUR")
    table.children[0].children = [text("Prezzi ("), link, text(")")]
    assert read(page(table, "Prima").index)[2:] == ["EUR", "Nome", "Costo", "Dopo"]  # the link can still be reached


def test_a_caption_that_is_not_the_name_is_read(page):
    table = web_table("safari", ("Nome", "Costo"))
    table.values["AXTitle"] = "Listino"
    assert read(page(table, "Prima").index) == ["Prima", "Listino", "Prezzi", "Nome", "Costo", "Dopo"]


def test_without_a_caption_the_rows_do_not_name_the_table(page):
    table = web_table("firefox", ("Nome", "Costo"), caption="")
    table.children[0] = Node("AXGroup", table.children[0])  # the rows in a group: a thead
    p = page(table, "Prima")
    assert read(p.index) == ["Prima", "Nome", "Costo", "Dopo"]
    assert key(p.index, "t") == [""]


@pytest.mark.parametrize("name", BROWSERS)
def test_ctrl_option_arrows_move_between_cells(page, name):
    p = page(web_table(name, ("Nome", "Costo"), ("Pane", "2")), "Pane")
    assert press(p, web._RIGHT) == ["Costo, 2, colonna 2"]
    assert press(p, web._UP) == ["Costo, riga 1"]
    assert press(p, web._LEFT) == ["Nome, colonna 1"]  # among the headers there is no header to say
    assert press(p, web._DOWN) == ["Pane, riga 2"]


def test_the_arrows_of_the_page_go_on_from_the_cell(page):
    p = page(web_table("safari", ("Nome", "Costo"), ("Pane", "2"), ("Latte", "3")), "Costo")
    press(p, web._DOWN)
    cell = p.cursor
    assert p.index.voices[cell + 1].name == "2"
    press(p, web._UP, ctrl_alt=False)
    assert p.index.voices[p.cursor].name == "Pane"
    p.cursor = cell
    press(p, web._DOWN, ctrl_alt=False)  # the next cell: the text of this one has just been said
    assert p.index.voices[p.cursor].name == "Latte"


def test_from_the_table_to_its_first_cell(page):
    p = page(web_table("safari", ("Nome", "Costo"), ("Pane", "2")), "Prezzi")
    assert press(p, web._DOWN) == ["Nome, riga 1, colonna 1"]


def test_the_edge_of_a_table(page):
    p = page(web_table("chrome", ("Nome", "Costo"), ("Pane", "2")), "2")
    cursor = p.cursor
    assert press(p, web._RIGHT, web._DOWN) == ["Bordo della tabella"] * 2 and p.cursor == cursor
    p = page(web_table("chrome", ("Nome", "Costo"), ("Pane", "2")), "Nome")
    assert press(p, web._LEFT, web._UP) == ["Bordo della tabella"] * 2
    p = page(web_table("safari", ("Nome", "Costo"), ("Pane", None)), "Pane")  # a row with a cell less
    assert press(p, web._RIGHT) == ["Bordo della tabella"]


def test_outside_a_table(page):
    p = page(web_table("safari", ("Nome", "Costo"), ("Pane", "2")), "Dopo")
    assert press(p, web._RIGHT) == ["Non sei in una tabella"]


def test_a_cell_across_two_columns(page):
    p = page(web_table("safari", ("Nome", "Costo", "Peso"), (("Pane", 1, 2), None, "1")), "Pane")
    assert press(p, web._RIGHT) == ["Peso, 1, colonna 3"]
    assert press(p, web._LEFT) == ["Nome, Pane, colonna 1"]


def test_a_cell_across_two_rows(page):
    p = page(web_table("safari", ("Nome", "Costo"), (("Pane", 2, 1), "2"), (None, "3"), ("Latte", "4")), "Pane")
    assert press(p, web._DOWN) == ["Latte, riga 4"]
    assert press(p, web._UP) == ["Pane, riga 2"]


def test_the_header_is_the_one_of_the_column(page):
    """Not the one in the same place of the list: a header can cover two columns."""
    p = page(web_table("safari", (("Prezzo", 1, 2), None, "Peso"), ("2", "3", "1")), "2")
    assert press(p, web._RIGHT, web._RIGHT) == ["Prezzo, 3, colonna 2", "Peso, 1, colonna 3"]


def test_from_a_link_deep_in_a_nested_table(page):
    link = Node("AXLink", text("Qui"), title="Qui")
    inner = web_table("safari", (Node("AXGroup", Node("AXGroup", link)), "Accanto"), caption="")
    p = page(web_table("safari", (inner, "Fuori")), "Qui")
    assert press(p, web._RIGHT) == ["Accanto, colonna 2"]
    assert press(p, web._RIGHT) == ["Bordo della tabella"]


def test_the_text_of_a_cell(page):
    item = Node("AXGroup", Node("AXListMarker", value="•"), text("Uno"), text("Uno"))
    link = Node("AXLink", text("due "), text("tre"), title="due tre")
    content = Node("AXGroup", item, link, Node("AXImage", desc="Logo"))
    many = Node("AXGroup", *[text(str(n)) for n in range(30)])
    p = page(web_table("safari", ("A", "B", "C", "D"), ("x", content, Node("AXGroup"), many)), "x")
    assert press(p, *[web._RIGHT] * 3) == [
        "B, Uno due tre Logo, colonna 2", "C, vuota, colonna 3",
        f"D, {' '.join(str(n) for n in range(20))}, colonna 4"]


def sortable(*rows):
    """A table whose headers have a tooltip, as in Wikipedia: Safari gives it as their description."""
    table = web_table("safari", *rows)
    for head in table.values["AXColumnHeaderUIElements"]:
        head.values["AXDescription"] = "Ordina"
    return table


def test_the_text_inside_a_cell_comes_before_its_description(page):
    p = page(sortable(("Nome", "Costo"), ("Pane", "2")), "Pane")
    assert read(p.index) == ["Prima", "Prezzi", "Nome", "Costo", "Pane", "2", "Dopo"]
    assert press(p, web._RIGHT, web._UP) == ["Costo, 2, colonna 2", "Costo, riga 1"]


def test_a_cell_without_text_keeps_its_description(page):
    p = page(sortable(("Nome", Node("AXGroup")), ("Pane", "2")), "Pane")
    assert read(p.index) == ["Prima", "Prezzi", "Nome", "Ordina", "Pane", "2", "Dopo"]
    assert press(p, web._RIGHT, web._UP) == ["Ordina, 2, colonna 2", "Ordina, riga 1"]


def test_a_row_is_not_named_if_something_inside_is(page):
    table = web_table("safari", ("Nome", "Costo"), (Node("AXGroup"), Node("AXGroup")))
    for row in table.values["AXRows"]:
        row.values["AXDescription"] = "Riga"
    assert read(page(table, "Prima").index) == ["Prima", "Prezzi", "Nome", "Costo", "Riga", "Dopo"]


def test_the_first_step_does_not_stop_on_the_description_of_a_cell(browser):
    """Its text is not read yet: with the description the arrows would say that."""
    browser.show(Node("AXWebArea", sortable(("Nome", "Costo"), ("Pane", "2"))))
    engine = AxEngine()
    whole = engine.build(WINDOW)
    for amount in range(1, len(whole.voices)):
        start = engine.build_start(WINDOW, amount, 60.0)
        assert names(start) == names(whole)[:amount] and not start.complete


def test_the_cells_of_a_nested_table_say_their_text(page):
    p = page(web_table("safari", ("A", "B"), ("x", sortable(("Nome", "Costo")))), "x")
    assert press(p, web._RIGHT) == ["B, Prezzi Nome Costo, colonna 2"]


@pytest.mark.parametrize("missing", ["AXColumnIndexRange", "AXRole"])
def test_a_header_that_is_gone_is_not_said(page, missing):
    table = web_table("safari", ("Nome", "Costo"), ("Pane", "2"))
    p = page(table, "Pane")
    table.at[1, 0].values[missing] = None
    assert press(p, web._RIGHT) == ["2, colonna 2"]


def test_a_header_that_hangs_stops_the_move(page, monkeypatch):
    table = web_table("safari", ("Nome", "Costo"), ("Pane", "2"))
    p, head, get = page(table, "Pane"), table.at[0, 0], ax.answer
    head.values["AXColumnIndexRange"] = None

    def answer(el, name):
        if el is head:
            raise ax.Hung(name)
        return get(el, name)

    monkeypatch.setattr(ax, "answer", answer)
    assert press(p, web._RIGHT) == ["Non riesco a leggere la tabella"]


def test_a_table_that_does_not_say_its_size(page):
    table = web_table("safari", ("Nome", "Costo"), ("Pane", "2"))
    table.values.update(AXRowCount=None, AXColumnCount=None, AXRows=None, AXColumns=None)
    p = page(table, "Pane")
    assert press(p, web._RIGHT, web._RIGHT) == ["Costo, 2, colonna 2", "Bordo della tabella"]
    assert press(p, web._UP, web._UP) == ["Costo, riga 1", "Bordo della tabella"]


def test_from_a_link_under_many_levels(page):
    content = Node("AXLink", text("Qui"), title="Qui")
    for _level in range(20):
        content = Node("AXGroup", content)
    p = page(web_table("safari", ("Nome", "Costo"), (content, "2")), "Qui")
    assert press(p, web._RIGHT) == ["Costo, 2, colonna 2"]


@pytest.mark.parametrize("silent", ["AXRole", "AXRowIndexRange", "AXCellForColumnAndRow"])
def test_a_table_that_does_not_answer_is_not_read(page, monkeypatch, silent):
    p = page(web_table("safari", ("Nome", "Costo"), ("Pane", "2")), "Pane")
    attrs, cursor = ax.attrs, p.cursor

    def hung(*_question):
        raise ax.Hung("AXRole")

    if silent == "AXCellForColumnAndRow":
        monkeypatch.setattr(ax, "param", lambda el, name, arg: None)
        monkeypatch.setattr(ax, "answer", hung)
    else:
        monkeypatch.setattr(ax, "attrs", lambda el, wanted: [None] * len(wanted) if silent in wanted
                            else attrs(el, wanted))
    assert press(p, web._RIGHT) == ["Non riesco a leggere la tabella"] and p.cursor == cursor


def test_a_table_that_hangs_does_not_hold_the_reader(page, monkeypatch):
    p = page(web_table("safari", ("Nome", "Costo"), ("Pane", "2")), "Pane")
    free = threading.Event()
    monkeypatch.setattr(events, "FOCUS_WAIT", 0.5)
    monkeypatch.setattr(events, "_asker", events._Asker("prova"))
    monkeypatch.setattr(ax, "attrs", lambda el, wanted: free.wait(10) and [None] * len(wanted))
    try:
        assert press(p, web._RIGHT) == ["Non riesco a leggere la tabella"]
    finally:
        free.set()


# --- what the reader asks ---------------------------------------------------------------

def test_focus_scroll_and_card(browser):
    engine = AxEngine()
    box = Node("AXCheckBox", title="Accetto", value=1)
    engine.focus(box)
    engine.scroll_to(box)
    assert browser.done == [(box, "AXFocused", True), (box, "AXScrollToVisible")]
    assert engine.table_size(box) is None and engine.table_cell(box, (0, 1)) == "outside"


def test_a_password_field_is_reached_without_the_focus(browser):
    """With the focus there macOS turns on secure input, and Grillo hears no more keys: only Enter moves it."""
    browser.show(sample_page("chrome"))
    fields = {v.name: v.tab for v in AxEngine().build(WINDOW).voices if v.kind == web._FIELD}
    assert fields == {"Nome": True, "Note": True, "Segreto": False, "Cerca": True}


def test_only_a_drop_down_menu_opens(browser):
    """An editable combo box has the same type, but it is typed in."""
    menu, editable = Node("AXPopUpButton", title="Paese"), Node("AXComboBox", title="Città")
    browser.show(Node("AXWebArea", menu, editable, Node("AXLink", title="Uno")))
    engine = AxEngine()
    voices = engine.build(WINDOW).voices
    assert [v.kind for v in voices] == [web._COMBO_BOX, web._COMBO_BOX, web._LINK]
    assert [engine.opens(v) for v in voices] == [True, False, False]


def test_the_card_of_a_text_area_is_a_field_with_its_value(browser, monkeypatch):
    monkeypatch.setattr(ax, "settable", lambda el, name: True)
    area = Node("AXTextArea", title="Note", value="Una nota")
    card = AxEngine().card(area)
    assert (card["nome"], card["tipo"], card["ha_valore"], card["valore"]) == ("Note", web._FIELD, True, "Una nota")
    area.values["AXValue"] = None
    assert AxEngine().card(area)["valore"] == ""
    assert events.describe(area)["tipo"] == 50030  # in a native app it stays a document
    secret = AxEngine().card(Node("AXTextArea", sub="AXSecureTextField", title="Segreto", value="abc"))
    assert secret["tipo"] == web._FIELD and secret["password"] and secret["valore"] == ""


def test_the_card_is_that_of_the_focus(monkeypatch):
    monkeypatch.setattr(events, "describe", lambda el: {"nome": el, "classe": "AXCheckBox"})
    assert AxEngine().card("Accetto") == {"nome": "Accetto", "classe": "AXCheckBox"}
    monkeypatch.setattr(events, "describe", lambda el: {"nome": "", "classe": ""})  # an element that is gone
    assert AxEngine().card("Accetto") is None


def test_the_focus_the_index_does_not_have(browser, monkeypatch):
    """In the page, or the window itself if the browser says that it has the focus (a page just opened). Not the address
    bar, a menu, a focus that has moved meanwhile, nor the window that stands for a focus nobody says."""
    note, group, item = Node("AXTextArea"), Node("AXGroup"), Node("AXMenuItem")
    browser.show(Node("AXWebArea", Node("AXGroup", note, group, Node("AXPopUpButton", Node("AXMenu", item)))))
    monkeypatch.setattr(ax, "focused_pid", lambda: PID)
    empty = web.Index(WINDOW, "Prova")

    def in_page(el):
        browser.focus = el
        return AxEngine().in_page(empty, {"rid": ax.identity(el)})

    assert in_page(note) and in_page(group) and in_page(browser.window)
    drawn = Node("AXMenuItem")
    browser.show(Node("AXWebArea", Node("AXMenu", drawn), Node("AXGroup", note, group, Node("AXPopUpButton", Node(
        "AXMenu", item)))))
    assert in_page(drawn)  # role=menuitem: no menu is open
    assert in_page(browser.bar) is False and in_page(item) is False
    browser.focus = group
    assert AxEngine().in_page(empty, {"rid": ax.identity(note)}) is None  # not known
    browser.focus = None
    monkeypatch.setattr(events, "_focused", lambda: browser.window)  # what it falls back to
    assert AxEngine().in_page(empty, {"rid": ax.identity(browser.window)}) is None


def test_only_a_text_area_of_a_page_is_a_field_for_the_focus():
    kind = AxEngine().focus_kind
    assert kind({"tipo": 50030, "classe": "AXTextArea", "password": False}) == web._FIELD
    assert kind({"tipo": 50030, "classe": "AXWebArea", "password": False}) == 50030
    assert kind({"tipo": web._LINK, "classe": "AXLink"}) == web._LINK


@pytest.mark.parametrize("error, sent", [(0, True), (ax.CANNOT_COMPLETE, True), (-25206, False)])
def test_a_press_that_times_out_is_sent(monkeypatch, error, sent):
    monkeypatch.setattr(ax.AS, "AXUIElementPerformAction", lambda el, action: error)
    assert ax.perform("x", "AXPress", late=True) is sent
    assert ax.perform("x", "AXPress") is (error == 0)


def test_an_app_that_hangs_does_not_hold_the_reader(monkeypatch):
    free = threading.Event()
    for name in ("foreground", "title", "set_value", "perform", "attr"):
        monkeypatch.setattr(ax, name, lambda *a: free.wait(10))
    for name in ("describe", "_focused"):
        monkeypatch.setattr(events, name, lambda *a: free.wait(10))
    engine, menu = AxEngine(), web.Entry()
    menu.el, menu.kind = "x", web._COMBO_BOX
    try:
        for ask, harmless in ((engine.foreground, 0), (lambda: engine.window_title(WINDOW), ""),
                              (lambda: engine.card("x"), None), (lambda: engine.focus("x"), None),
                              (lambda: engine.scroll_to("x"), None), (engine.focused_element, None),
                              (lambda: engine.opens(menu), False)):
            monkeypatch.setattr(events, "FOCUS_WAIT", 0.02)
            monkeypatch.setattr(events, "_asker", events._Asker("prova"))
            assert ask() == harmless
    finally:
        free.set()


# --- the browsers -----------------------------------------------------------------------

def test_the_browsers_are_named_as_programs_does(monkeypatch):
    paths = ["Safari.app/Contents/MacOS/Safari", "Google Chrome.app/Contents/MacOS/Google Chrome",
             "Microsoft Edge.app/Contents/MacOS/Microsoft Edge", "Firefox.app/Contents/MacOS/firefox"]
    monkeypatch.setattr("psutil.Process", lambda pid: SimpleNamespace(exe=lambda: "/Applications/" + paths[pid]))
    assert {programs._read(pid) for pid in range(4)} == AxEngine.browsers


def test_firefox_is_awakened(monkeypatch):
    asked = []
    monkeypatch.setattr(ax, "_awakened", set())
    monkeypatch.setattr(ax, "_awaken_at", {})
    monkeypatch.setattr(ax, "app", lambda pid: pid)
    monkeypatch.setattr(programs, "name", {1: "firefox", 2: "google chrome"}.get)
    monkeypatch.setattr(ax.AS, "AXUIElementSetAttributeValue",
                        lambda el, name, value: asked.append((el, name, value)) or -25208)
    assert ax.awaken(1) is True and ax.awaken(1) is False  # the error Firefox answers does not count
    assert asked == [(1, "AXEnhancedUserInterface", True)]
    assert ax.awaken(2) is False and asked[1:] == [(2, "AXManualAccessibility", True)]


@pytest.fixture
def apps(monkeypatch):
    """Apps 1 (Firefox) and 2 (Chrome): `asked` has the requests they got, `answers` the error each gives, `now` the
    time."""
    state = SimpleNamespace(asked=[], answers={1: -25208, 2: 0}, now=100.0)
    monkeypatch.setattr(ax, "_awakened", set())
    monkeypatch.setattr(ax, "_awaken_at", {})
    monkeypatch.setattr(ax.time, "monotonic", lambda: state.now)
    monkeypatch.setattr(ax, "app", lambda pid: pid)
    monkeypatch.setattr(programs, "name", {1: "firefox", 2: "google chrome"}.get)
    monkeypatch.setattr(ax.AS, "AXUIElementSetAttributeValue",
                        lambda pid, name, value: state.asked.append(pid) or state.answers[pid])
    return state


@pytest.mark.parametrize("pid", [1, 2])
def test_an_app_that_could_not_take_the_request_is_asked_again(apps, pid):
    taken, apps.answers[pid] = apps.answers[pid], ax.CANNOT_COMPLETE  # still starting
    assert ax.awaken(pid) is False and ax.awaken(pid) is False
    assert apps.asked == [pid]  # each request to an app that hangs is a wait: not at every look
    apps.now += ax.AWAKEN_EVERY
    apps.answers[pid] = taken
    assert ax.awaken(pid) is True
    apps.now += ax.AWAKEN_EVERY
    assert ax.awaken(pid) is False and apps.asked == [pid, pid]


def test_only_firefox_is_asked_again_after_it_has_answered(apps):
    """Its answer is the same whether it has taken the request or not."""
    for pid in (1, 2):
        assert ax.awaken(pid) is True and ax.awaken(pid, again=True) is False
    apps.now += ax.AWAKEN_EVERY
    assert ax.awaken(1, again=True) is True and ax.awaken(2, again=True) is False
    assert apps.asked == [1, 2, 1]


def test_a_window_without_a_page_asks_its_browser_again(browser, monkeypatch):
    awakened = []
    monkeypatch.setattr(ax, "awaken", lambda pid, again=False: awakened.append((pid, again)))
    browser.show()
    assert AxEngine().build(WINDOW) is None and awakened == [(PID, False), (PID, True)]
    browser.show(sample_page("chrome"))
    assert AxEngine().build(WINDOW) and awakened[2:] == [(PID, False)]


def test_reading_a_page_awakens_its_browser(browser, monkeypatch):
    awakened = []
    monkeypatch.setattr(ax, "awaken", awakened.append)
    browser.show(sample_page("chrome"))
    AxEngine().build(WINDOW)
    assert awakened == [PID]
