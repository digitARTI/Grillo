# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Java programs on macOS (grillo/mac/java.py), on fake trees with the answers a real Swing window gave (Zulu 25, macOS
15). Only on macOS (PyObjC)."""

import sys
import threading
import time
import types

import pytest

if sys.platform != "darwin":
    pytest.skip("solo su macOS", allow_module_level=True)
pytest.importorskip("ApplicationServices")

from grillo.i18n import _, pgettext  # noqa: E402
from grillo.mac import ax, events, java  # noqa: E402
from grillo.reader_text import phrase, states  # noqa: E402
from test_mac_events import Node, fake_ax, observers, signals, soon, watching  # noqa: E402, F401


class Swing(Node):
    """An element that Java draws: it always gives its index and its least value."""

    def __init__(self, role, name=None, children=(), **values):
        super().__init__(role, children, **{"AXIndex": 0, "AXMinValue": 0, "AXDescription": name, "AXEnabled": True,
                                            "AXSelected": False, **values})


@pytest.fixture
def swing(fake_ax, monkeypatch):  # noqa: F811
    monkeypatch.setattr(java, "_java", {42: True})
    monkeypatch.setattr(java, "_count", None)
    monkeypatch.setattr(java, "_place", None)
    monkeypatch.setattr(ax, "count", lambda el, name: len(el.get(name) or []))
    monkeypatch.setattr(ax, "attr_actions", lambda el: el.get("actions") or [])


def said(el):
    d = java.focused(el, events.describe(el))
    return phrase(d) if d else None


# --- which elements -------------------------------------------------------------------

def test_java_is_known_by_the_file_of_its_classes(monkeypatch):
    opened = {1: ["/Applications/Idea.app/Contents/jbr/Contents/Home/lib/modules"], 2: ["/tmp/a.txt"],
              3: ["/Library/Java/8/jre/lib/rt.jar"]}
    asked = []

    class Process:
        def __init__(self, pid):
            asked.append(pid)
            if pid not in opened:
                raise java.psutil.AccessDenied(pid)
            self.pid = pid

        def open_files(self):
            return [types.SimpleNamespace(path=p) for p in opened[self.pid]]

    monkeypatch.setattr(java, "_java", {})
    monkeypatch.setattr(java.psutil, "Process", Process)
    assert [java.runs(p) for p in (1, 2, 3, 4, 0)] == [True, False, True, False, False]
    assert java.runs(1) and asked == [1, 2, 3, 4]  # once each


def test_a_locked_field_of_another_program_is_still_read_only(swing, monkeypatch):
    locked = Node("AXTextField", AXDescription="Fisso", AXValue="x", settable=False)
    assert events.describe(locked)["sola_lettura"] is True  # in a program that runs Java, but not drawn by it
    monkeypatch.setattr(java, "_java", {42: False})
    assert events.describe(Swing("AXTextField", "Fisso", AXValue="x", settable=False))["sola_lettura"] is True


def test_a_program_without_java_is_asked_nothing_more(swing, monkeypatch):
    monkeypatch.setattr(java, "_java", {42: False})
    d = {"pid": 42}
    monkeypatch.setattr(ax, "attrs", None)
    monkeypatch.setattr(ax, "attr", None)
    assert java.put_right(Node("AXRow"), "AXRow", d) is d and java.focused(Node("AXTable"), d) is d


# --- what was said wrong --------------------------------------------------------------

def test_a_java_field_is_not_read_only(swing):
    field = Swing("AXTextField", "Nome", AXValue="Anna", settable=False)
    assert said(field) == ", ".join(["Nome", _("edit"), "Anna"])


def test_the_chosen_radio_button_is_selected(swing):
    assert said(Swing("AXRadioButton", "Rosso", AXValue=1)).endswith(_("selected"))
    assert said(Swing("AXRadioButton", "Verde", AXValue=0)).endswith(_("not selected"))


def a_list(names, chosen):
    rows = [Swing("AXRow", n, AXIndex=i) for i, n in enumerate(names)]
    return Swing("AXList", "Frutta", rows, AXRows=rows, AXSelectedRows=[rows[chosen]]), rows


def test_the_chosen_row_of_a_list_is_selected_and_has_its_place(swing):
    _list, rows = a_list(["Mele", "Pere", "Uva"], 1)
    assert said(rows[1]) == "Pere, " + _("{position} of {total}").format(position=2, total=3)
    assert _("not selected") in phrase(events.describe(rows[0]))  # reached without the focus
    assert _("not selected") not in said(rows[0])  # the focus is on it: with a fast arrow the next is already chosen


def test_the_rows_of_a_list_are_known_by_their_place(swing):
    """Java makes a new element for a row of a list each time it is asked."""
    list_, rows = a_list(["Mele", "Pere"], 1)
    list_.values["AXSelectedRows"] = [Swing("AXRow", "Pere", AXIndex=1)]
    assert _("not selected") not in phrase(events.describe(rows[1]))
    assert _("not selected") in phrase(events.describe(rows[0]))
    list_.values["AXSelectedRows"] = [Swing("AXRow", "x", AXIndex=i) for i in range(2, 5000)]
    assert _("not selected") not in phrase(events.describe(rows[1]))  # too many to look at


def test_a_long_list_is_not_counted_at_every_arrow(swing, monkeypatch):
    list_, rows = a_list(["a", "b"], 0)
    asked, now = [], [100.0]

    def count(el, name):
        asked.append(name)
        now[0] += cost[0]
        return len(el.get(name))

    cost = [0.012]
    monkeypatch.setattr(ax, "count", count)
    monkeypatch.setattr(java.time, "monotonic", lambda: now[0])
    for _n in range(5):
        said(rows[0])
    assert len(asked) == 1
    list_.values["AXRows"] = [*rows, Swing("AXRow", "c", AXIndex=2)]
    rows[1].values["AXIndex"] = 2
    assert said(rows[1]).endswith(place(3, 3)) and len(asked) == 2  # past the end: counted again
    now[0] += 0.7
    list_.values["AXRows"] = rows[:1]  # fewer, while the focus is in the list
    assert said(rows[0]).endswith(place(1, 1)) and len(asked) == 3
    list_.values["AXRows"] = rows
    said(Swing("AXTextField", "Filtro"))
    assert said(rows[0]).endswith(place(1, 2)) and len(asked) == 4  # the focus has been elsewhere


def test_a_java_that_does_not_answer_holds_nobody(swing, monkeypatch):
    """The navigation among the objects asks from the reader's thread: a row could ask thirty questions."""
    t, asked, over = Table([[""] * 30]), [], threading.Event()

    def no_answer(el, name):
        asked.append(name)
        raise ax.Hung(name)

    def slow(el, name):
        if over.wait(0.1):
            raise ax.Hung(name)  # the thread left behind ends with the test

    monkeypatch.setattr(ax, "answer", no_answer)
    assert events.describe(t.rows[0])["posizione"] is None
    assert len(asked) == 1  # nor is it asked anything more
    monkeypatch.setattr(events, "FOCUS_WAIT", 0.2)
    monkeypatch.setattr(ax, "answer", slow)
    start = time.perf_counter()
    d = events.describe(t.rows[0])
    over.set()
    assert time.perf_counter() - start < 1 and d["posizione"] is None


class Table:
    """Java's table, as it answered: the rows are never enabled, the cells without a text are written 0 or 1."""

    def __init__(self, rows, titles=(), enabled=True):
        self.cells = [[Swing("AXCell", v if isinstance(v, str) and v else None, [self.inside(v)], AXIndex=r * len(row) + c,
                             AXPosition=(100 * c, 20 * r), AXSize=(100, 20),
                             AXRowIndexRange=(r, 1), AXColumnIndexRange=(c, 1)) for c, v in enumerate(row)]
                      for r, row in enumerate(rows)]
        names = [", ".join(str(int(v)) if isinstance(v, bool) else v or "0" for v in row) for row in rows]
        self.rows = [Swing("AXRow", n, cells, AXSubrole="AXTableRow", AXEnabled=False, AXIndex=i)
                     for i, (n, cells) in enumerate(zip(names, self.cells))]
        self.table = Swing("AXTable", "Listino", self.rows, AXRows=self.rows, AXRowCount=len(rows), AXEnabled=enabled,
                           AXColumnCount=len(rows[0]))
        Swing("AXScrollArea", None, [self.table, Swing("AXScrollBar"), *[Swing("AXStaticText", t) for t in titles]])

    @staticmethod
    def inside(v):
        return Swing("AXCheckBox", None, AXValue=int(v)) if isinstance(v, bool) else Swing("AXStaticText", v or None,
                                                                                            AXValue=0)

    def go(self, row, column):
        self.table.values.update(AXSelectedRows=[self.rows[row]], AXSelectedCells=[self.cells[row][column]])
        return said(self.rows[row])


def place(n, total):
    return _("{position} of {total}").format(position=n, total=total)


def test_a_row_of_a_table_is_available_if_the_table_is(swing):
    assert Table([["Mele", "2 euro"], ["Pere", "3 euro"]]).go(1, 0) == "Pere, 3 euro, " + place(2, 2)
    assert _("unavailable") in Table([["Mele", "2 euro"]], enabled=False).go(0, 0)


def test_the_cells_without_a_text_are_not_read_as_numbers(swing):
    t = Table([["Mele", "0", True, "si"], ["Pere", "3", False, ""]])
    checked, not_checked = (pgettext("item with a check box", s) for s in ("checked", "not checked"))
    assert t.go(0, 0) == f"Mele, 0, {checked}, si, " + place(1, 2)
    assert t.go(1, 0) == f"Pere, 3, {not_checked}, " + place(2, 2)


def test_along_a_row_the_cells_are_said_with_their_column(swing):
    t = Table([["Mele", "2 euro", ""], ["Pere", "3 euro", "x"]], ["Nome", "Prezzo", "Scorta"])
    assert t.go(0, 0).startswith("Mele, 2 euro")
    assert t.go(0, 1) == t.go(0, 1) == "Prezzo, 2 euro"  # asked again: the same
    assert t.go(0, 2) == "Scorta, " + pgettext("spreadsheet cell", "empty")
    assert t.go(1, 2).startswith("Pere, 3 euro, x")  # another row: all of it
    assert t.go(1, 1) == "Prezzo, 3 euro"
    said(Swing("AXButton", "OK"))
    assert t.go(1, 1).startswith("Pere, 3 euro")  # back in the table


def test_a_table_without_titles_says_the_number_of_the_column(swing):
    t = Table([["a", "b"]])
    t.go(0, 0)
    assert t.go(0, 1) == _("column {number}").format(number=2) + ", b"


def test_more_cells_chosen_are_their_row(swing):
    t = Table([["a", "b"]])
    t.go(0, 0)
    t.table.values["AXSelectedCells"] = t.cells[0]
    assert said(t.rows[0]).startswith("a, b")


def test_a_node_of_a_tree_says_if_it_is_open(swing):
    def node(name, **values):
        row = Swing("AXRow", name, AXSubrole="AXOutlineRow", **values)
        Swing("AXOutline", "Stanze", [row], AXSelectedRows=[row])
        return row

    salotto = node("Salotto", AXDisclosing=False, actions=["AXPress"])
    assert said(salotto) == "Salotto, " + _("collapsed")
    salotto.values["AXDisclosing"] = True
    assert said(salotto) == "Salotto, " + _("expanded")
    assert said(node("Lampada", AXDisclosing=False)) == "Lampada"  # nothing inside


def test_a_combo_box_says_if_it_is_open(swing):
    popup, button = Swing("AXPopUpButton"), Swing("AXButton", "Giallo")
    combo = Swing("AXComboBox", "Colore", [popup, button], AXValue="Giallo", AXVisibleChildren=[button])
    assert states(events.describe(combo))[0] == _("collapsed")
    combo.values["AXVisibleChildren"] = [popup, button]
    assert states(events.describe(combo))[0] == _("expanded")


def test_a_group_of_tabs_says_the_chosen_one(swing):
    chosen = Swing("AXRadioButton", "Elenchi", AXIndex=1, AXValue=1)
    group = Swing("AXTabGroup", "Elenchi", AXSelectedChildren=[chosen], AXTabs=[Node(None)] * 3)
    assert said(group) == ", ".join(["Elenchi", _("tab"), _("selected"), place(2, 3)])
    assert said(Swing("AXTabGroup", "Vuote")).startswith("Vuote")


# --- dialogs --------------------------------------------------------------------------

def a_window(*children, minimize=False, title="Avviso", **values):
    return Node("AXWindow", [*children, Node("AXStaticText", AXValue=title, AXPosition=(0, 0))], **values, AXTitle=title,
                AXSubrole="AXStandardWindow", AXMinimizeButton=Node("AXButton", AXEnabled=minimize))


def text(name, y):
    return Swing("AXStaticText", name, AXValue=name, AXPosition=(10, y))


@pytest.mark.parametrize("children, minimize, expected", [
    ([text("Salvato.", 50), text("Due righe.", 70), Swing("AXButton", "OK")], False, ["Salvato.", "Due righe."]),
    ([text("Nome del gruppo:", 50), Swing("AXTextField", None, AXValue="")], False, ["Nome del gruppo"]),
    ([text("Scegli.", 50), text("Cartella:", 60), Swing("AXTextField", "Cartella:")], False, ["Scegli."]),
    ([text("Scegli.", 50), text("Cartella:", 60), Swing("AXTextField", "Cartella")], False, ["Scegli."]),
    ([text("Ora", 40), text(":", 50), text(" : ", 60)], False, ["Ora"]),
    ([text(f"Riga {n}.", 50 + n) for n in range(5)] + [text("Continuare?", 90)], False,
     ["Riga 0.", "Riga 1.", "Riga 2.", "Riga 3.", "Riga 4.", "Continuare?"]),
    ([text("In fondo", 300), Swing("AXButton", "OK")], False, []),
    ([text("Testo", 50)], True, []),                  # a window, not a dialog
    ([Node("AXStaticText", AXValue="Testo")], False, []),  # not drawn by Java
])
def test_a_java_dialog_says_its_message(swing, monkeypatch, children, minimize, expected):
    monkeypatch.setattr(ax, "element", lambda w: a_window(*children, minimize=minimize))
    assert events.dialog_texts(7, 200) == expected


def test_of_a_very_long_dialog_the_question_is_said(swing, monkeypatch):
    lines = [f"{n} " + "a" * 198 for n in range(8)]

    def texts(*names):
        monkeypatch.setattr(ax, "element", lambda w: a_window(*[text(t, 50 + n) for n, t in enumerate(names)]))
        return events.dialog_texts(7, 200)

    assert texts(*lines, "Continuare?") == [*lines[:3], "…", "Continuare?"]
    assert texts("a" * 2000, "Continuare?") == ["a" * 2000, "Continuare?"]
    assert texts("a" * 2000) == ["a" * 2000]
    assert texts("a" * 2000, lines[0], "Continuare?") == ["a" * 2000, "…", "Continuare?"]


def test_the_title_of_a_java_dialog_is_left_to_the_reader(swing, monkeypatch):
    for window in (a_window(text("Attenzione", 50), text("Salvato.", 60), title="Attenzione:"),
                   a_window(text("Attenzione:", 50), text("Salvato.", 60), title="Attenzione")):
        monkeypatch.setattr(ax, "element", lambda w, window=window: window)
        assert events.dialog_texts(7, 200) == ["Salvato."]


def test_a_java_window_in_full_screen_is_not_a_dialog(swing, monkeypatch):
    monkeypatch.setattr(ax, "element", lambda w: a_window(text("Testo", 50), AXFullScreen=True))
    assert events.dialog_texts(7, 200) == []


# --- menus ----------------------------------------------------------------------------

def a_menu():
    recent = [Swing("AXMenuItem", "Lettera"), Swing("AXMenuItem", "Conto")]
    items = [Swing("AXMenuItem", "Apri ⌘O"), Swing("AXMenuItem", "Salva con nome ⇧⌘S", AXEnabled=False),
             Swing("AXMenuItem", "Recenti", recent)]
    title = Swing("AXMenuBarItem", "File", items)
    Swing("AXMenuBar", None, [title, Swing("AXMenuBarItem", "Aiuto")])
    return title, items, recent


def test_the_items_of_a_java_menu_are_said_as_the_arrows_reach_them(swing, signals):  # noqa: F811
    title, items, recent = a_menu()
    menu, submenu = Swing("AXMenu"), Swing("AXMenu")
    for element, name in ((title, "AXMenuItemSelected"), (menu, "AXMenuOpened"), (items[0], "AXMenuItemSelected"),
                          (items[1], "AXMenuItemSelected"), (items[2], "AXMenuItemSelected"),
                          (submenu, "AXMenuOpened"), (recent[0], "AXMenuItemSelected"), (submenu, "AXMenuClosed"),
                          (items[2], "AXMenuItemSelected"),  # carried out: already said
                          (menu, "AXMenuClosed"), (items[0], "AXMenuItemSelected")):  # a shortcut, with no menu
        signals.notification(element, name, None)
    signals.notification(Swing("AXSlider"), "AXValueChanged", None)
    assert soon(lambda: signals.said)
    assert [d["nome"] for d in signals.menus] == ["File", "Apri", "Salva con nome", "Recenti", "Lettera", "Recenti"]
    file_menu, first, second, third = signals.menus[:4]
    assert file_menu["di_menu"] == [] and (file_menu["posizione"], file_menu["quanti"]) == (1, 2)
    assert first["di_menu"] == [f"{_('Command')} O"] and (first["posizione"], first["quanti"]) == (1, 3)
    assert second["di_menu"] == [f"{_('Shift')} {_('Command')} S"] and second["abilitato"] is False
    assert third["di_menu"] == [_("submenu")]


def test_a_java_item_with_a_tick_is_said_when_it_says_only_its_value(swing, signals):  # noqa: F811
    title, items, _recent = a_menu()
    signals.notification(Swing("AXMenu"), "AXMenuOpened", None)
    for left, reached in ((items[0], items[1]), (items[1], items[2])):
        title.values["AXSelectedChildren"] = [reached]
        for item in (left, reached, reached):
            signals.notification(item, "AXValueChanged", None)
        assert soon(lambda: signals.menus and signals.menus[-1]["nome"] == reached.get("AXDescription").split(" ⇧")[0])
    assert len(signals.menus) == 2


def test_an_open_java_menu_has_the_focus(swing, monkeypatch):
    hidden = Swing("JavaAxIgnore")
    app = Node("AXApplication", AXFocusedUIElement=hidden)
    monkeypatch.setattr(ax, "app", lambda pid: app)
    assert events.menu_open() is True and said(hidden) is None  # "JavaAxIgnore" was read
    app.values["AXFocusedUIElement"] = Swing("AXButton", "OK")
    assert events.menu_open() is False
