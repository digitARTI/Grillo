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


def sample_page(browser):
    """The page of the measures (header, navigation, headings, form, list, table, footer) as the browser shows it."""
    safari = browser == "safari"

    def link(name, *children):
        return Node("AXLink", *children, title=name, desc="" if safari else name)

    def item(words):
        return Node("AXGroup", Node("AXListMarker", value="•"), text(words), value=words if safari else "")

    def labelled(field, label):
        return [Node("AXGroup", field, text(" " + label))] if safari else [field]

    cells = [[Node("AXCell", text(words)) for words in row] for row in (("Nome", "Costo"), ("Pane", "2"))]
    table = Node("AXTable", Node("AXGroup", text("Prezzi")), *[Node("AXRow", *row) for row in cells],
                 *[Node("AXColumn", *column) for column in zip(*cells)], Node("AXGroup", *cells[0]), title="Prezzi")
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
    monkeypatch.setattr(ax, "attrs", attrs)
    monkeypatch.setattr(ax, "element", lambda w: state.window if w == WINDOW else None)
    monkeypatch.setattr(ax, "pid", lambda w: PID)
    monkeypatch.setattr(ax, "app", lambda pid: SimpleNamespace(get=lambda name: state.focus))
    monkeypatch.setattr(ax, "awaken", lambda pid: False)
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
        "Primo", "Secondo", "Prezzi", "Prezzi", "Nome", "Costo", "Pane", "2", "", "Fine"]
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
                                             "Accetto", "Sì", "Paese", "Note", "Segreto", "Cerca", "Premi"]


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


# --- what the reader asks ---------------------------------------------------------------

def test_focus_scroll_and_card(browser):
    engine = AxEngine()
    box = Node("AXCheckBox", title="Accetto", value=1)
    engine.focus(box)
    engine.scroll_to(box)
    assert browser.done == [(box, "AXFocused", True), (box, "AXScrollToVisible")]
    assert engine.table_size(box) is None and engine.table_cell(box, (0, 1)) == "outside"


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
    monkeypatch.setattr(ax, "answer", ax.attr)
    empty = web.Index(WINDOW, "Prova")

    def in_page(el):
        browser.focus = el
        return AxEngine().in_page(empty, {"rid": ax.identity(el)})

    assert in_page(note) and in_page(group) and in_page(browser.window)
    assert not in_page(browser.bar) and not in_page(item)
    browser.focus = group
    assert not AxEngine().in_page(empty, {"rid": ax.identity(note)})
    browser.focus = None
    monkeypatch.setattr(events, "_focused", lambda: browser.window)  # what it falls back to
    assert not AxEngine().in_page(empty, {"rid": ax.identity(browser.window)})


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
    monkeypatch.setattr(ax, "app", lambda pid: pid)
    monkeypatch.setattr(programs, "name", {1: "firefox", 2: "google chrome"}.get)
    monkeypatch.setattr(ax.AS, "AXUIElementSetAttributeValue",
                        lambda el, name, value: asked.append((el, name, value)) or -25208)
    assert ax.awaken(1) is True and ax.awaken(1) is False  # the error Firefox answers does not count
    assert asked == [(1, "AXEnhancedUserInterface", True)]
    assert ax.awaken(2) is False and asked[1:] == [(2, "AXManualAccessibility", True)]


def test_reading_a_page_awakens_its_browser(browser, monkeypatch):
    awakened = []
    monkeypatch.setattr(ax, "awaken", awakened.append)
    browser.show(sample_page("chrome"))
    AxEngine().build(WINDOW)
    assert awakened == [PID]
