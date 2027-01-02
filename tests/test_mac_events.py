# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader's element cards and text on macOS (grillo/mac/events.py), on fake accessibility trees: no real app
is asked. Only on macOS (PyObjC)."""

import sys
import time

import pytest

if sys.platform != "darwin":
    pytest.skip("solo su macOS", allow_module_level=True)
pytest.importorskip("ApplicationServices")

import threading  # noqa: E402

from grillo import events as windows_events  # noqa: E402
from grillo.i18n import pgettext  # noqa: E402
from grillo.mac import ax, events  # noqa: E402


class Node:
    """A fake AX element: its attributes in a dictionary, its parameterized attributes worked out from AXValue."""

    def __init__(self, role, children=(), **values):
        self.values = {"AXRole": role, **values}
        self.children = list(children)
        self.parent = None
        for c in self.children:
            c.parent = self

    def get(self, name):
        if name == "AXChildren":
            return self.children or None
        if name == "AXParent":
            return self.parent
        return self.values.get(name)


def units(s):
    return len(s.encode("utf-16-le")) // 2


def text_param(el, name, arg):
    """AXLineForIndex, AXRangeForLine and AXStringForRange on the value of a fake text, as macOS gives them: the
    positions in UTF-16 units."""
    value = el.get("AXValue")
    if not isinstance(value, str):
        return None
    lines, start = [], 0
    for piece in value.splitlines(keepends=True) or [""]:
        lines.append((start, units(piece)))
        start += units(piece)
    if name == "AXLineForIndex":
        return next((i for i, (s, n) in enumerate(lines) if s <= arg < s + n), len(lines) - 1)
    if name == "AXRangeForLine":
        return lines[arg] if 0 <= arg < len(lines) else None
    if name == "AXStringForRange":
        return value.encode("utf-16-le")[arg[0] * 2:(arg[0] + arg[1]) * 2].decode("utf-16-le", "ignore")
    return None


@pytest.fixture
def fake_ax(monkeypatch):
    """ax answered by Node trees: elements of app 42, all in window number 7."""
    monkeypatch.setattr(ax, "attr", lambda el, name: el.get(name) if el is not None else None)
    monkeypatch.setattr(ax, "answer", lambda el, name: el.get(name) if el is not None else None)
    def attrs(el, names, strict=False):
        if strict and el.get("hangs"):
            raise ax.Hung
        return [None if el.get("hangs") else el.get(n) for n in names]
    monkeypatch.setattr(ax, "attrs", attrs)
    monkeypatch.setattr(ax, "attr_names", lambda el: [n for n in el.values if n not in el.values.get("unlisted", ())])
    monkeypatch.setattr(ax, "pid_of", lambda el: 42)
    monkeypatch.setattr(ax, "number", lambda pid, window: 7)
    monkeypatch.setattr(ax, "param", text_param)
    monkeypatch.setattr(ax, "text_range", lambda v: v)
    monkeypatch.setattr(ax, "settable", lambda el, name: el.get("settable") is not False)
    monkeypatch.setattr(ax, "point", lambda v: v)
    monkeypatch.setattr(ax, "size", lambda v: v)
    monkeypatch.setattr(ax, "awaken", lambda pid: False)
    monkeypatch.setattr(ax, "focused_pid", lambda: 42)


def card(role, **values):
    return events.describe(Node(role, **values))


# --- cards ----------------------------------------------------------------------------

def test_a_checkbox_card(fake_ax):
    d = card("AXCheckBox", AXTitle="Ricordami", AXValue=1, AXRoleDescription="casella di controllo",
             AXPosition=(10, 20), AXSize=(100, 18), AXEnabled=True, AXWindow=Node("AXWindow"))
    assert d["tipo"] == 50002 and d["nome"] == "Ricordami"
    assert d["ha_spunta"] is True and d["spunta"] == 1
    assert d["tipo_locale"] == "casella di controllo"
    assert d["rect"] == (10, 20, 100, 18)  # x, y, width, height, as on Windows
    assert d["abilitato"] is True and d["hwnd"] == 7 and d["pid"] == 42
    assert not d["ha_valore"]  # the tick is not a value to say
    assert set(d) == set(windows_events.PROPERTIES)  # the keys of the cards of Windows, no more
    assert card("AXCheckBox", AXTitle="Tutti", AXValue=2)["spunta"] == 2  # mixed


def test_a_ticked_menu_item_says_it_as_classic_menus(fake_ax):
    d = card("AXMenuItem", AXTitle="Mostra barra", AXMenuItemMarkChar="✓")
    assert set(d) == set(windows_events.PROPERTIES) | {"di_menu"}  # the one extra key, as menu.py and java.py give it
    assert d["di_menu"] == [pgettext("menu item", "checked")]
    assert "di_menu" not in card("AXMenuItem", AXTitle="Apri")


def test_a_document_value_is_not_read_for_its_card(fake_ax, monkeypatch):
    """Its value is all the text: the text functions read it, the card does not."""
    asked = []
    monkeypatch.setattr(ax, "attr", lambda el, name: asked.append(name) or el.get(name))
    monkeypatch.setattr(ax, "attrs", lambda el, names: asked.extend(names) or [el.get(n) for n in names])
    d = card("AXTextArea", AXValue="x" * 100000)
    assert "AXValue" not in asked and d["tipo"] == 50030 and not d["ha_valore"] and d["valore"] == ""
    assert card("AXTextField", AXValue="Anna")["valore"] == "Anna"


def test_roles_map_to_uia_types(fake_ax):
    assert card("AXButton", AXTitle="OK")["tipo"] == 50000
    field = card("AXTextField", AXValue="Anna")
    assert field["tipo"] == 50004 and field["ha_valore"] and field["valore"] == "Anna"
    secret = card("AXTextField", AXSubrole="AXSecureTextField", AXValue="••••")
    assert secret["tipo"] == 50004 and secret["password"] is True and secret["valore"] == ""
    assert card("AXMenuItem", AXTitle="Apri")["tipo"] == 50011
    assert card("AXRow", AXSubrole="AXOutlineRow")["tipo"] == 50007
    assert card("AXRow", AXSubrole="AXTableRow")["tipo"] == 50007
    assert card("AXRadioButton", AXSubrole="AXTabButton", AXTitle="Generale")["tipo"] == 50019
    assert card("AXLink", AXTitle="Home")["tipo"] == 50005
    assert card("AXWindow", AXSubrole="AXDialog", AXTitle="Salva")["tipo"] == 50032
    assert card("AXSheet")["tipo"] == 50032
    assert card("AXTextArea", AXValue="Caro Mario")["tipo"] == 50030  # a document
    assert card("AXStaticText", AXValue="Nuovo messaggio")["nome"] == "Nuovo messaggio"  # its text is its name
    assert card("AXSomethingNew")["tipo"] == 50025  # unknown: "custom", as UI Automation says
    assert card("AXTextField", AXValue="x", settable=False)["sola_lettura"] is True


def test_disclosure_and_selection_states(fake_ax):
    opened, closed = card("AXPopUpButton", AXExpanded=True), card("AXPopUpButton", AXExpanded=False)
    assert opened["ha_espansione"] and opened["espansione"] == 1
    assert closed["ha_espansione"] and closed["espansione"] == 0
    assert not card("AXButton", AXTitle="OK")["ha_espansione"]
    triangle = card("AXDisclosureTriangle", AXValue=1)
    assert triangle["ha_espansione"] and triangle["espansione"] == 1
    row = card("AXRow", AXSelected=True)
    assert row["ha_selezione"] and row["selezionato"] is True
    assert card("AXRow", AXSelected=False)["selezionato"] is False
    tab = card("AXRadioButton", AXSubrole="AXTabButton", AXValue=1)
    assert tab["ha_selezione"] and tab["selezionato"] is True and not tab["ha_spunta"]
    pressed = card("AXButton", AXSubrole="AXToggle", AXTitle="Grassetto", AXValue=1)
    assert pressed["tipo"] == 50000 and pressed["ha_spunta"] and pressed["spunta"] == 1
    assert card("AXButton", AXSubrole="AXToggle", AXValue=0)["spunta"] == 0
    slider = card("AXSlider", AXValue=40)
    assert slider["ha_intervallo"] and slider["intervallo"] == 40


def test_only_what_expands_is_collapsed(fake_ax, monkeypatch):
    """Safari and Chrome answer AXExpanded False for any element of a page: it counts if the element lists it."""
    unlisted = {"AXExpanded": False, "unlisted": ("AXExpanded",)}
    for role in ("AXTextField", "AXCheckBox", "AXWebArea", "AXPopUpButton"):
        assert not card(role, **unlisted)["ha_espansione"]
    assert card("AXPopUpButton", AXExpanded=False)["espansione"] == 0
    asked = []
    monkeypatch.setattr(ax, "attr_names", lambda el: asked.append(el) or [])
    assert card("AXButton", AXExpanded=True)["espansione"] == 1
    card("AXButton", AXTitle="OK")
    assert not asked  # only a False is in doubt


def test_a_row_is_named_by_its_cells(fake_ax):
    row = Node("AXRow", AXSubrole="AXOutlineRow", children=[
        Node("AXCell", children=[Node("AXTextField", AXValue="Documenti")]),
        Node("AXCell", children=[Node("AXStaticText", AXValue="Oggi, 10:12")]),
    ])
    assert events.describe(row)["nome"] == "Documenti"


# --- the focus ------------------------------------------------------------------------

def test_the_focus_is_asked_to_the_app_in_front(fake_ax, monkeypatch):
    button = Node("AXButton", AXTitle="Invia")
    monkeypatch.setattr(ax, "app", lambda pid: Node("AXApplication", AXFocusedUIElement=button) if pid == 42 else None)
    d = events.focus_now()
    assert d["nome"] == "Invia" and d["tipo"] == 50000
    assert events.focus_element() is button


def test_a_selected_row_counts_as_the_focus_of_its_list(fake_ax, monkeypatch):
    """Finder: the arrows move the selection of the list, the focus stays on the list."""
    row = Node("AXRow", AXSubrole="AXOutlineRow", AXSelected=True,
               children=[Node("AXCell", children=[Node("AXTextField", AXValue="Foto")])])
    outline = Node("AXOutline", AXSelectedRows=[row], children=[row])
    monkeypatch.setattr(ax, "app", lambda pid: Node("AXApplication", AXFocusedUIElement=outline))
    d = events.focus_now()
    assert d["nome"] == "Foto" and d["tipo"] == 50007


def test_focus_lost_on_desktop_asks_the_main_window(fake_ax, monkeypatch):
    field = Node("AXTextField", AXDescription="Cerca", AXValue="")
    window = Node("AXWindow", AXTitle="Scrivania", AXFocusedUIElement=field, children=[field])
    finder = Node("AXApplication", AXTitle="Finder", AXMainWindow=window)
    monkeypatch.setattr(ax, "app", lambda pid: finder)
    d = events.focus_now()
    assert d["nome"] == "Cerca" and d["tipo"] == 50004


def test_a_hung_app_does_not_hold_the_reader(fake_ax, monkeypatch):
    def stuck(pid):
        time.sleep(10)
        return None

    monkeypatch.setattr(ax, "app", stuck)
    started = time.perf_counter()
    assert events.focus_now() is None
    assert time.perf_counter() - started < events.FOCUS_WAIT + 0.5


def test_a_hung_app_is_asked_nothing_more(fake_ax, monkeypatch):
    """The first question that runs out of time stops the others: each would wait as long."""
    asked = []

    def hung(el, name):
        asked.append(name)
        raise ax.Hung(name)

    monkeypatch.setattr(ax, "answer", hung)
    monkeypatch.setattr(ax, "app", lambda pid: Node("AXApplication"))
    monkeypatch.setattr(ax, "foreground", lambda: asked.append("foreground") or 7)
    assert events.focus_now() is None and events.text_at_cursor(events.LINE) is None
    assert asked == ["AXFocusedUIElement", "AXFocusedUIElement"]


@pytest.mark.parametrize("ask, nothing", [
    (events.selection, None), (lambda: events.text_at_cursor(events.LINE), None), (events.line_and_position, None),
    (events.line_with_selection, None), (events.text_from_here, None), (events.document_text, None),
    (events.more_lines, False)])
def test_text_questions_to_a_hung_app_do_not_hold_the_reader(fake_ax, monkeypatch, ask, nothing):
    released = threading.Event()

    def stuck(pid):
        released.wait(10)
        return None

    monkeypatch.setattr(ax, "app", stuck)
    monkeypatch.setattr(events, "FOCUS_WAIT", 1.0)
    try:
        started = time.perf_counter()
        assert ask() == nothing
        assert time.perf_counter() - started < events.FOCUS_WAIT + 0.5
    finally:
        released.set()  # the abandoned question ends, its thread too


def test_menu_open_to_a_hung_app_does_not_hold_the_reader(fake_ax, monkeypatch):
    released = threading.Event()

    def stuck(pid):
        released.wait(10)
        return None

    monkeypatch.setattr(ax, "app", stuck)
    monkeypatch.setattr(events, "FOCUS_WAIT", 1.0)
    try:
        started = time.perf_counter()
        assert events.menu_open() is False
        assert time.perf_counter() - started < events.FOCUS_WAIT + 0.5
    finally:
        released.set()


# --- text -----------------------------------------------------------------------------

@pytest.fixture
def text_field(fake_ax, monkeypatch):
    """A text area with the focus; the test sets its value and its selection."""
    area = Node("AXTextArea", AXValue="uno\ndue\ntre", AXSelectedTextRange=(5, 0))
    monkeypatch.setattr(ax, "app", lambda pid: Node("AXApplication", AXFocusedUIElement=area))
    return area


def test_line_and_position_from_ax_text(text_field):
    assert events.line_and_position() == ("due", 1)
    assert events.text_at_cursor(events.LINE) == "due"


def test_word_and_character_at_cursor(text_field):
    text_field.values.update(AXValue="Caro Mario,\nti scrivo", AXSelectedTextRange=(7, 0))
    assert events.text_at_cursor(events.CHARACTER) == "r"
    assert events.text_at_cursor(events.WORD) == "Mario"
    text_field.values["AXSelectedTextRange"] = (0, 0)
    assert events.text_at_cursor(events.WORD) == "Caro "
    assert events.text_at_cursor(events.CHARACTER) == "C"


def test_right_after_a_word_the_word_is_read(text_field):
    """Option+Right stops at the end of the word, on what follows it: the word is said, not the space or the mark."""
    text_field.values.update(AXValue="Ora: 12 e 30, fine\nx")
    for at, word in ((3, "Ora"), (7, "12 "), (12, "30"), (18, "fine"), (0, "Ora"), (5, "12 "), (13, ", ")):
        text_field.values["AXSelectedTextRange"] = (at, 0)
        assert events.text_at_cursor(events.WORD) == word, at
    text_field.values.update(AXValue="Caro Mario", AXSelectedTextRange=(10, 0))  # the end of the text
    assert events.text_at_cursor(events.WORD) == "Mario"
    text_field.values.update(AXValue="", AXSelectedTextRange=(0, 0))
    assert events.text_at_cursor(events.WORD) == ""


def test_without_the_text_attributes_the_value_is_used(text_field, monkeypatch):
    """Some apps give only AXValue and AXSelectedTextRange: the lines are those between two line breaks."""
    monkeypatch.setattr(ax, "param", lambda el, name, arg: None)
    assert events.line_and_position() == ("due", 1)
    assert events.text_at_cursor(events.CHARACTER) == "u"
    assert events.document_text() == "uno\ndue\ntre"


def test_positions_are_in_python_characters(text_field):
    """macOS counts an emoji as two units, Python as one character."""
    text_field.values.update(AXValue="ok 😀 ciao", AXSelectedTextRange=(6, 0))  # before the "c"
    assert events.line_and_position() == ("ok 😀 ciao", 5)
    assert events.text_at_cursor(events.WORD) == "ciao"
    text_field.values["AXSelectedTextRange"] = (3, 0)
    assert events.text_at_cursor(events.CHARACTER) == "😀"


def test_selection_and_the_line_with_it(text_field):
    text_field.values.update(AXSelectedTextRange=(4, 2), AXSelectedText="du")
    assert events.selection() == "du"
    assert events.line_with_selection() == ("due", 0, (0, 2))
    text_field.values["AXSelectedTextRange"] = (5, 0)
    assert events.line_with_selection() == ("due", 1, None)


def test_document_text_and_from_here(text_field):
    assert events.document_text() == "uno\ndue\ntre"
    assert events.document_text(5) == "uno\nd"
    assert events.text_from_here() == "ue\ntre"
    assert events.more_lines() is True


def _styled(*pieces):
    """The pieces (text, attributes) as an app gives them to AXAttributedStringForRange."""
    from Foundation import NSAttributedString, NSMutableAttributedString

    out = NSMutableAttributedString.alloc().init()
    for text, attributes in pieces:
        out.appendAttributedString_(NSAttributedString.alloc().initWithString_attributes_(text, attributes))
    return out


def _font(name, **more):
    return {"AXFont": {"AXFontName": name, "AXFontSize": 12.0, **more}}


@pytest.fixture
def styled_line(fake_ax, monkeypatch):
    """The focus in a text whose second line has these pieces, with the cursor on it."""
    def put(*pieces):
        before, line = "\U0001F600 prima\n", "".join(t for t, _ in pieces)
        whole = _styled((before, _font("Helvetica-Bold")), *pieces, ("\ndopo", _font("Helvetica-Bold")))
        area = Node("AXTextArea", AXValue=before + line + "\ndopo", AXSelectedTextRange=(units(before) + 1, 0))

        def param(el, name, arg):
            if name == "AXAttributedStringForRange":
                return whole.attributedSubstringFromRange_(arg)
            return text_param(el, name, arg)

        monkeypatch.setattr(ax, "param", param)
        monkeypatch.setattr(ax, "app", lambda pid: Node("AXApplication", AXFocusedUIElement=area))
    return put


def test_bold_italic_and_underlined_as_textedit_gives_them(styled_line):
    plain = _font("Helvetica")
    styled_line(("uno ", plain), ("due", _font("Helvetica-Bold")), (" tre ", plain),
                ("quattro", _font("Helvetica-Oblique")), (" ", plain), ("cinque", {**plain, "AXUnderline": 1}),
                (" fine", plain))
    assert events.line_formatting() == [(4, 7), (12, 19), (20, 26)]


def test_bold_and_italic_as_safari_gives_them(styled_line):
    styled_line(("a", _font("X", AXFontBold=True)), ("b", _font("X", AXFontItalic=True)), ("c", _font("X")),
                ("d", {**_font("X"), "AXUnderline": True}), ("e", {**_font("X"), "AXUnderline": 0}))
    assert events.line_formatting() == [(0, 1), (1, 2), (3, 4)]


def test_the_formatting_counts_characters_and_not_utf16_units(styled_line):
    styled_line(("\U0001F600\U0001F600 ", _font("Helvetica")), ("si", _font("Helvetica-Bold")))
    assert events.line_formatting() == [(3, 5)]


@pytest.mark.parametrize("name, yes", [("TimesNewRomanPS-BoldItalicMT", True), ("Arial-Black", True),
                                       ("NonInstallato-Semibold", True), ("NonInstallato-Italic", True),
                                       ("HelveticaNeue-Medium", False), ("NonInstallato", False), ("Menlo-Regular", False)])
def test_bold_and_italic_from_the_name_of_the_font(styled_line, name, yes):
    styled_line(("x", _font(name)),)
    assert events.line_formatting() == ([(0, 1)] if yes else [])


def test_an_app_that_does_not_say_the_formatting(text_field):
    assert events.line_formatting() == []


def test_without_text_there_is_nothing_to_read(fake_ax, monkeypatch):
    button = Node("AXButton", AXTitle="Invia")
    monkeypatch.setattr(ax, "app", lambda pid: Node("AXApplication", AXFocusedUIElement=button))
    assert events.text_at_cursor(events.LINE) is None
    assert events.line_and_position() is None
    assert events.document_text() is None
    assert events.selection() is None
    assert events.line_formatting() == [] and events.column_header() == "" and events.suggestion() is None


# --- the column header of a cell ---------------------------------------------------------

def table_of(monkeypatch, heads, cell, role="AXTable", **values):
    """A table of a program with the focus on that cell (or inside it)."""
    inside = cell
    while inside.children:
        inside = inside.children[0]
    table = Node(role, [Node("AXRow", [cell])], AXColumnHeaderUIElements=heads, **values)
    Node("AXWindow", [table])
    monkeypatch.setattr(ax, "app", lambda pid: Node("AXApplication", AXFocusedUIElement=inside))
    monkeypatch.setattr(ax, "same", lambda a, b: a is b)
    return table


def heads_at(*places, **values):
    return [Node("AXButton", AXTitle=name, AXPosition=(x, 0), AXSize=(100, 20), **values) for name, x in places]


@pytest.mark.parametrize("role", ["AXTable", "AXOutline", "AXGrid"])
def test_the_header_is_the_one_above_the_cell(fake_ax, monkeypatch, role):
    """The headers of an AppKit table do not say their column: only where they are."""
    cell = Node("AXCell", [Node("AXStaticText", AXValue="12 KB")], AXPosition=(110, 60), AXSize=(80, 20))
    table_of(monkeypatch, heads_at(("Name", 0), ("  Size\n(KB)", 100), ("Kind", 200)), cell, role)
    assert events.column_header() == "Size (KB)"


def test_the_header_that_says_its_column_counts_wherever_it_is(fake_ax, monkeypatch):
    heads = heads_at(("Name", 0), ("Size", 100))
    for i, h in enumerate(heads):
        h.values["AXColumnIndexRange"] = (i, 1)
    cell = Node("AXCell", AXPosition=(0, 60), AXSize=(80, 20), AXColumnIndexRange=(1, 1))
    table_of(monkeypatch, heads, cell)
    assert events.column_header() == "Size"


def test_the_headers_can_be_in_the_group_of_the_table(fake_ax, monkeypatch):
    cell = Node("AXCell", AXPosition=(0, 60), AXSize=(80, 20))
    table_of(monkeypatch, None, cell, AXHeader=Node("AXGroup", heads_at(("Name", 0), ("Size", 100))))
    assert events.column_header() == "Name"


def test_a_header_without_a_title_says_the_text_inside(fake_ax, monkeypatch):
    head = Node("AXCell", [Node("AXStaticText", AXValue="Town")], AXPosition=(0, 0), AXSize=(100, 20))
    table_of(monkeypatch, [head], Node("AXCell", AXPosition=(0, 60), AXSize=(80, 20)))
    assert events.column_header() == "Town"


def test_no_header_for_a_header_or_outside_a_table(fake_ax, monkeypatch):
    head = Node("AXCell", AXTitle="Town", AXPosition=(0, 0), AXSize=(100, 20))
    table_of(monkeypatch, [head], head)
    assert events.column_header() == ""
    cell = Node("AXCell", AXPosition=(0, 60), AXSize=(80, 20))
    Node("AXWindow", [Node("AXList", [cell])])
    monkeypatch.setattr(ax, "app", lambda pid: Node("AXApplication", AXFocusedUIElement=cell))
    assert events.column_header() == ""


def test_no_header_if_the_program_hangs(fake_ax, monkeypatch):
    def hung(el, name):
        raise ax.Hung

    table_of(monkeypatch, heads_at(("Name", 0)), Node("AXCell", AXPosition=(0, 60), AXSize=(80, 20)))
    monkeypatch.setattr(ax, "answer", hung)
    assert events.column_header() == ""


# --- the suggestion chosen with the arrows while the focus stays in the field (as seen on macOS 15) ---

def field_with(monkeypatch, windows=(), role="AXTextField", **values):
    field = Node(role, AXValue="wiki", **values)
    window = Node("AXWindow", [field])
    monkeypatch.setattr(ax, "app", lambda pid: Node("AXApplication", AXFocusedUIElement=field,
                                                    AXWindows=[*windows, window]))
    return field


def option(name):
    return Node("AXStaticText", AXTitle=name)


def test_the_active_option_of_a_page_is_the_suggestion(fake_ax, monkeypatch):
    field_with(monkeypatch, role="AXComboBox", AXActiveElement=option("Aosta"))
    assert events.suggestion()["nome"] == "Aosta"


@pytest.mark.parametrize("link", ["AXSharedFocusElements", "AXLinkedUIElements"])
def test_the_selected_item_of_the_list_of_the_field_is_the_suggestion(fake_ax, monkeypatch, link):
    chosen = option("Aosta")
    field_with(monkeypatch, **{link: [Node("AXList", [option("Ancona"), chosen], AXSelectedChildren=[chosen])]})
    assert events.suggestion()["nome"] == "Aosta"


def test_the_selected_row_of_the_popup_under_the_field_is_the_suggestion(fake_ax, monkeypatch):
    row = Node("AXRow", [Node("AXCell", [Node("AXStaticText", AXValue="wikipedia")])])
    popup = Node("AXScrollArea", [Node("AXScrollBar"), Node("AXTable", [row], AXSelectedRows=[row])])
    field_with(monkeypatch, [popup])
    assert "wikipedia" in events.suggestion()["nome"]


@pytest.mark.parametrize("role", ["AXTable", "AXOutline"])
def test_the_table_that_a_search_field_filters_is_not_its_suggestions(fake_ax, monkeypatch, role):
    """Its selected row stays the one of before while one writes: the field is what has to be read."""
    row = Node("AXRow", [Node("AXCell", [Node("AXStaticText", AXValue="Fattura")])])
    field_with(monkeypatch, AXLinkedUIElements=[Node(role, [row], AXSelectedRows=[row])])
    assert events.suggestion() is None


def test_no_suggestion_without_a_selected_item(fake_ax, monkeypatch):
    other = Node("AXWindow", [Node("AXTable", AXSelectedRows=[option("of another window")])])
    field_with(monkeypatch, [other, Node("AXScrollArea", [Node("AXTable", AXSelectedRows=[])])],
               AXLinkedUIElements=[Node("AXList", AXSelectedChildren=[]), option("a label")])
    assert events.suggestion() is None


def test_no_suggestion_outside_a_field_or_if_the_program_hangs(fake_ax, monkeypatch):
    chosen = option("x")
    field_with(monkeypatch, role="AXButton", AXLinkedUIElements=[Node("AXList", AXSelectedChildren=[chosen])])
    assert events.suggestion() is None
    field_with(monkeypatch, AXActiveElement=chosen)

    def hung(el, name):
        raise ax.Hung

    monkeypatch.setattr(ax, "answer", hung)
    assert events.suggestion() is None


# --- the progress bars ------------------------------------------------------------------

def bar(value=30.0, low=0.0, high=100.0, **values):
    return Node("AXProgressIndicator", AXValue=value, AXMinValue=low, AXMaxValue=high,
                **{"AXPosition": (10, 40), "AXSize": (300, 20), **values})


@pytest.fixture
def bar_window(fake_ax, monkeypatch):
    """bar_window(children...): window 7, with them inside."""
    monkeypatch.setattr(events, "_bars_known", {})
    monkeypatch.setattr(events, "_bars_cut", {}, raising=False)
    monkeypatch.setattr(ax, "identity", id)
    here = Node("AXWindow", AXPosition=(0, 0), AXSize=(400, 300))
    monkeypatch.setattr(ax, "element", lambda w: here if w == 7 else None)

    def fill(*children):
        here.children = list(children)
        for c in children:
            c.parent = here
        return here
    return fill


def test_the_bars_of_a_window(bar_window):
    first = bar(0.3, 0.0, 1.0, AXDescription="Copying")
    bar_window(Node("AXGroup", [first]), bar(None, None, None, AXPosition=(10, 80)))
    found = events.progress_bars(7)
    assert [(b.name, b.percent, b.area) for b in found] == [("Copying", 30.0, 6000), ("", None, 6000)]
    assert found[0].key == (id(first),)


def test_the_bars_of_a_page_or_out_of_the_window_are_not_followed(bar_window):
    bar_window(Node("AXWebArea", [bar()], AXPosition=(0, 0), AXSize=(400, 300)), bar(AXPosition=(10, 900)),
           bar(AXSize=(0, 0)), Node("AXBusyIndicator", AXPosition=(10, 10), AXSize=(16, 16)))
    assert events.progress_bars(7) == []


def test_a_bar_without_a_percentage_has_the_role_of_the_wheel_but_is_long(bar_window):
    bar_window(Node("AXBusyIndicator", AXPosition=(10, 10), AXSize=(300, 20)),
               Node("AXBusyIndicator", AXPosition=(10, 80), AXSize=(32, 32)))
    assert [(b.percent, b.area) for b in events.progress_bars(7)] == [(None, 6000)]


@pytest.mark.parametrize("there", [True, False])
def test_the_window_of_a_program_that_has_ended_is_gone(monkeypatch, there):
    # An ended program answers like one that hangs (Archive Utility at the end of its work).
    from grillo.mac import progress

    def hung(el, name):
        raise ax.Hung

    def kill(pid, signal):
        assert (pid, signal) == (4321, 0)
        if not there:
            raise ProcessLookupError
    monkeypatch.setattr(ax, "answer", hung)
    monkeypatch.setattr(ax, "_windows", {7: (4321, object())})
    monkeypatch.setattr(progress.os, "kill", kill)
    assert progress._alive(7) is there


def test_a_bar_found_is_only_read_again(bar_window, monkeypatch):
    one, here = bar(40.0), None
    here = bar_window(Node("AXGroup", [one]))
    events.progress_bars(7)
    here.children = []   # not searched
    one.values["AXValue"] = 50.0
    assert [b.percent for b in events.progress_bars(7)] == [50.0]
    assert [b.percent for b in events.progress_bars(7, hidden=True)] == [50.0]
    one.values.clear()   # gone: searched again
    assert events.progress_bars(7) == []


def test_of_a_minimised_window_nothing_is_concluded(bar_window):
    bar_window(bar())
    assert events.progress_bars(7, hidden=True) is None


def test_a_program_that_hangs_gives_no_answer(bar_window, monkeypatch):
    bar_window(bar())

    def hung(el, name):
        raise ax.Hung
    monkeypatch.setattr(ax, "answer", hung)
    assert events.progress_bars(7) is None


def test_a_search_cut_short_does_not_say_that_the_bar_has_gone(bar_window, monkeypatch):
    """The bar is at the end of a big window: «gone at 41 percent» was said with the copy still going on."""
    bar_window(*[Node("AXGroup") for _n in range(20)], bar())
    monkeypatch.setattr(events, "_BAR_ELEMENTS", 10)
    assert events.progress_bars(7) is None
    monkeypatch.setattr(events, "_BAR_ELEMENTS", 3000)
    monkeypatch.setattr(events, "_BAR_TIME", 0.0)
    assert events.progress_bars(7) is None


def test_a_group_that_does_not_answer_does_not_say_that_the_bar_has_gone(bar_window):
    bar_window(Node("AXGroup", [bar()], hangs=True))
    assert events.progress_bars(7) is None
    bar_window(bar(hangs=True))
    assert events.progress_bars(7) is None


@pytest.fixture
def big_window(bar_window, monkeypatch):
    """big_window(near, far): the bars near are in the part of a big window that a search reaches, those far were found
    when it was small. big_window.clock: the time; big_window.asked: the elements asked."""
    attrs = ax.attrs

    def counted(el, names, strict=False):
        fill.asked.append(el)
        return attrs(el, names, strict)

    def fill(near, far):
        here = bar_window(*near, *far)
        found = events.progress_bars(7)
        here.children = [*near, *[Node("AXGroup") for _n in range(20)], *far]
        monkeypatch.setattr(events, "_BAR_ELEMENTS", 10)
        fill.clock += 1000   # the bars found are searched again
        fill.asked.clear()
        return here, found
    fill.asked, fill.clock = [], 1000.0
    monkeypatch.setattr(ax, "attrs", counted)
    monkeypatch.setattr(events.time, "perf_counter", lambda: fill.clock)
    return fill


def test_a_known_bar_out_of_a_search_cut_short_is_still_there(big_window):
    """The bar of the file at 100 was given alone, without that of all the files at 44: «Completed»."""
    one, whole = bar(10.0), bar(40.0, AXPosition=(10, 80))
    _window, found = big_window([one], [whole])
    assert len(found) == 2
    one.values["AXValue"], whole.values["AXValue"] = 100.0, 44.0
    for _n in range(60):
        assert sorted(b.percent for b in events.progress_bars(7)) == [44.0, 100.0]
        big_window.clock += 1


def test_a_bar_that_goes_from_a_window_too_big_has_gone(big_window):
    far = bar(40.0)
    window, _found = big_window([], [far])
    assert [b.percent for b in events.progress_bars(7)] == [40.0]
    window.children.remove(far)
    far.values.clear()
    big_window.clock += 1
    assert events.progress_bars(7) == []
    assert events.progress_bars(7) is None   # said once: after it, as if there had never been one


def test_a_known_bar_that_has_gone_is_not_the_end_while_a_part_does_not_answer(big_window):
    """The window may be making its bars again."""
    near = bar(40.0)
    window, _found = big_window([near], [])
    near.values.clear()
    window.children = [Node("AXGroup", hangs=True)]
    for _n in range(5):
        assert events.progress_bars(7) is None
        big_window.clock += 1
    window.children = []
    big_window.clock += 60
    assert events.progress_bars(7) == []


def test_a_window_that_has_just_closed_is_not_a_bar_gone(big_window):
    near = bar(40.0)
    window, _found = big_window([near], [])
    near.values.clear()
    window.values.clear()
    assert events.progress_bars(7) is None


def test_a_window_too_big_is_searched_less_and_less(big_window):
    window, _found = big_window([], [])
    searches = 0
    for _n in range(120):
        big_window.asked.clear()
        assert events.progress_bars(7) is None
        searches += window in big_window.asked
        big_window.clock += 1
    assert 3 <= searches <= 8
    window.children = [bar(20.0)]
    big_window.clock += events._CUT_LONGEST
    assert [b.percent for b in events.progress_bars(7)] == [20.0]


def test_the_bars_found_before_the_search_is_cut_short_count(bar_window, monkeypatch):
    bar_window(bar(), *[Node("AXGroup") for _n in range(20)])
    monkeypatch.setattr(events, "_BAR_ELEMENTS", 10)
    assert [b.percent for b in events.progress_bars(7)] == [30.0]


def test_the_texts_read_before_the_search_is_cut_short_count(bar_window, monkeypatch):
    bar_window(Node("AXStaticText", AXValue="Copying", AXPosition=(10, 10), AXSize=(300, 20)),
               *[Node("AXGroup") for _n in range(20)])
    monkeypatch.setattr(events, "_BAR_ELEMENTS", 10)
    assert events.window_texts(7) == ("Copying",)


def test_the_texts_of_a_window(bar_window):
    bar_window(Node("AXStaticText", AXValue="Copying 3 files", AXPosition=(10, 10), AXSize=(300, 20)),
           Node("AXGroup", [Node("AXStaticText", AXTitle="2 minutes", AXPosition=(10, 60), AXSize=(300, 20))]),
           Node("AXStaticText", AXValue="far", AXPosition=(10, 900), AXSize=(300, 20)),
           Node("AXWebArea", [Node("AXStaticText", AXValue="page", AXPosition=(10, 60), AXSize=(300, 20))]))
    assert events.window_texts(7) == ("Copying 3 files", "2 minutes")


def test_the_focus_for_the_bars_does_not_hold_the_reader_s_questions(fake_ax, monkeypatch):
    button = Node("AXButton", AXTitle="Done")
    monkeypatch.setattr(ax, "app", lambda pid: Node("AXApplication", AXFocusedUIElement=button))
    monkeypatch.setattr(events._asker, "ask", lambda *a: pytest.fail("the reader's own"))
    assert events.focus_probed()["nome"] == "Done"


@pytest.fixture
def moved(fake_ax, monkeypatch):
    """moved(element): its value has changed. moved.told: the bars told; moved.asked: the elements asked."""
    s = events.Signals.__new__(events.Signals)
    s.on_signal, s.on_menu, s._open_menus = lambda kind, t: None, None, {}
    s._bar_windows, s._slow_apps = {}, {}

    def asked(el, name):
        run.asked.append(el)
        if el.get("hangs"):
            raise ax.Hung
        return el.get(name)

    def run(el):
        s._one("AXValueChanged", el, None, 1.0)
    run.told, run.asked, run.clock = [], [], 100.0
    s.on_change = lambda kind, window: run.told.append((kind, window))
    def without_raising(el, name):
        try:
            return asked(el, name)
        except ax.Hung:
            return None
    monkeypatch.setattr(ax, "answer", asked)
    monkeypatch.setattr(ax, "attr", without_raising)
    monkeypatch.setattr(ax, "identity", id)
    monkeypatch.setattr(ax, "hurry", lambda el, seconds: None, raising=False)
    monkeypatch.setattr(ax, "pid_of", lambda el: el.get("pid") or 42)
    monkeypatch.setattr(events.time, "monotonic", lambda: run.clock)
    return run


def test_a_bar_that_moves_is_told_with_its_window(moved):
    moved(bar(AXWindow=Node("AXWindow")))
    moved(Node("AXTextField", AXWindow=Node("AXWindow")))
    assert moved.told == [(0x800E, 7)]


def test_what_has_changed_is_asked_only_once(moved):
    """The signals of the focus wait behind these questions."""
    one, field = bar(AXWindow=Node("AXWindow")), Node("AXTextField")
    for _n in range(50):
        moved(one)
        moved(field)
    assert len(moved.told) == 50 and len(moved.asked) <= 3


def test_an_app_that_hangs_is_left_alone_for_a_while(moved):
    for _n in range(20):   # each another element
        moved(bar(hangs=True, AXWindow=Node("AXWindow")))
    assert len(moved.asked) == 1
    moved(bar(pid=43, AXWindow=Node("AXWindow")))   # another app
    assert moved.told == [(0x800E, 7)]
    moved.clock += events._SLOW_FOR
    moved(bar(AXWindow=Node("AXWindow")))
    assert len(moved.told) == 2



# --- object navigation and windows ----------------------------------------------------

def test_only_the_last_windows_met_are_remembered(monkeypatch):
    import ApplicationServices as AS

    monkeypatch.setattr(ax, "WINDOWS_MAX", 3)
    monkeypatch.setattr(ax, "_windows", {})
    monkeypatch.setattr(ax, "_numbers", {})
    windows = [AS.AXUIElementCreateApplication(p) for p in (101, 102, 103, 104)]
    numbers = [ax.number(1, w) for w in windows[:3]]
    assert ax.number(1, windows[0]) == numbers[0]  # met again: now the most recent
    fourth = ax.number(1, windows[3])
    assert ax.element(numbers[1]) is None and len(ax._windows) == 3 and len(ax._numbers) == 3  # the oldest forgotten
    assert ax.element(numbers[0]) is windows[0] and ax.element(fourth) is windows[3]


def test_walk_moves_in_the_tree(fake_ax):
    a, b = Node("AXButton", AXTitle="A"), Node("AXButton", AXTitle="B")
    group = Node("AXGroup", children=[a, b])
    window = Node("AXWindow", AXTitle="Posta", children=[group])
    Node("AXApplication", children=[window])
    assert events.walk(a, "dx") is b and events.walk(b, "sx") is a
    assert events.walk(b, "dx") is None and events.walk(a, "sx") is None
    assert events.walk(a, "su") is group and events.walk(group, "giu") is a
    assert events.walk(window, "su") is None  # not up to the application
    assert events.aggiorna(a) is a


def test_activate_presses_or_selects(fake_ax, monkeypatch):
    done = []
    monkeypatch.setattr(ax, "attr_actions", lambda el: el.get("actions") or [])
    monkeypatch.setattr(ax, "perform", lambda el, action, late: done.append((el.get("AXTitle"), action)) or True)
    monkeypatch.setattr(ax, "set_value", lambda el, name, value: done.append((el.get("AXTitle"), name, value)) or True)
    assert events.activate(Node("AXButton", AXTitle="Invia", actions=["AXPress"]))
    assert events.activate(Node("AXRow", AXTitle="Riga"))
    assert events.activate(Node("AXStaticText", AXTitle="Testo"))
    assert done == [("Invia", "AXPress"), ("Riga", "AXSelected", True), ("Testo", "AXFocused", True)]


def test_a_press_still_waiting_for_its_answer_is_sent(fake_ax, monkeypatch):
    """The press opened a menu or an alert, and the app answers only when it closes: no other action, no failure."""
    stuck, done = threading.Event(), []
    monkeypatch.setattr(events, "FOCUS_WAIT", 0.1)
    monkeypatch.setattr(events, "_asker", events._Asker("prova"))
    monkeypatch.setattr(ax, "attr_actions", lambda el: ["AXPress", "AXOpen"])
    monkeypatch.setattr(ax, "perform", lambda el, action, late: done.append(action) or stuck.wait(5))
    try:
        assert events.activate(Node("AXPopUpButton")) and done == ["AXPress"]
    finally:
        stuck.set()


@pytest.fixture
def window(fake_ax, monkeypatch):
    w = Node("AXWindow", AXTitle="Posta", AXPosition=(0, 0), AXSize=(400, 300), children=[
        Node("AXButton", AXTitle="Invia", AXPosition=(10, 10), AXSize=(50, 20)),
        Node("AXGroup", AXPosition=(0, 100), AXSize=(400, 200), children=[
            Node("AXCheckBox", AXTitle="Ricevuta di lettura", AXValue=0, AXPosition=(10, 110), AXSize=(20, 20)),
        ]),
        Node("AXButton", AXTitle="Invia dopo", AXPosition=(10, 900), AXSize=(50, 20)),  # scrolled away
    ])
    monkeypatch.setattr(ax, "element", lambda n: w if n == 7 else None)
    return w


def test_descendants_are_the_visible_elements_in_order(window):
    assert [(d["tipo"], d["nome"]) for d in events.descendants(7)] == [
        (50000, "Invia"), (50026, ""), (50002, "Ricevuta di lettura")]
    assert events.descendants(8) == []


def test_find_looks_for_the_name_in_the_window(window):
    found = events.find(7, "INVIA")
    assert [ax.attr(el, "AXTitle") for el in found] == ["Invia"]


# --- the status bar: the texts in the strip at the bottom of the window ---------------------

def _finder(monkeypatch, *children):
    w = Node("AXWindow", AXPosition=(0, 0), AXSize=(800, 600), children=list(children))
    monkeypatch.setattr(ax, "element", lambda n: w if n == 7 else None)
    return w


def _strip_text(value, x, y, w, h, key="AXValue"):
    return Node("AXStaticText", AXPosition=(x, y), AXSize=(w, h), **{key: value})


def test_status_bar_bottom_texts(fake_ax, monkeypatch):
    _finder(monkeypatch, _strip_text("100 GB disponibili", 300, 570, 120, 16), _strip_text("12 elementi", 10, 570, 80, 16),
            _strip_text("12 elementi", 500, 570, 80, 16), _strip_text("Titolo", 10, 5, 80, 16),
            _strip_text("Ultimo", 600, 570, 50, 16, key="AXTitle"))
    assert events.status_bar(7) == "12 elementi, 100 GB disponibili, Ultimo"


@pytest.mark.parametrize("container", ["AXList", "AXTable", "AXOutline", "AXScrollArea", "AXToolbar", "AXBrowser"])
def test_status_bar_skips_lists(fake_ax, monkeypatch, container):
    _finder(monkeypatch, Node(container, [_strip_text("Una riga", 10, 570, 80, 16)], AXPosition=(0, 0), AXSize=(800, 600)))
    assert events.status_bar(7) == ""


def test_status_bar_reads_a_list_that_is_all_in_the_strip(fake_ax, monkeypatch):
    """System Information's path bar at the bottom is an AXList of static texts: seen live on macOS 15. A list that
    reaches up into the window is content and stays out (test above)."""
    path = Node("AXList", [_strip_text("Mac", 10, 575, 40, 16), _strip_text("Hardware", 60, 575, 80, 16)],
                AXPosition=(0, 574), AXSize=(800, 22))
    _finder(monkeypatch, path)
    assert events.status_bar(7) == "Mac, Hardware"


def test_status_bar_strip_edges(fake_ax, monkeypatch):
    _finder(monkeypatch, _strip_text("sopra", 10, 550, 80, 16), _strip_text("fuori", 10, 590, 80, 16),
            _strip_text("dentro", 10, 560, 80, 40))
    assert events.status_bar(7) == "dentro"


def test_status_bar_none(fake_ax, monkeypatch):
    _finder(monkeypatch, _strip_text("In alto", 10, 5, 80, 16), Node("AXButton", AXPosition=(10, 570), AXSize=(20, 16)))
    assert events.status_bar(7) == ""
    assert events.status_bar(9) == ""


def test_status_bar_hung_app(fake_ax, monkeypatch):
    _finder(monkeypatch)

    def hung(el, names):
        raise ax.Hung()

    monkeypatch.setattr(ax, "attrs", hung)
    assert events.status_bar(7) == ""


def test_status_bar_visits_few(fake_ax, monkeypatch):
    seen = []
    _finder(monkeypatch, *[Node("AXGroup", AXPosition=(0, 0), AXSize=(1, 1)) for _ in range(1000)])
    real = ax.attrs
    monkeypatch.setattr(ax, "attrs", lambda el, names: seen.append(1) or real(el, names))
    assert events.status_bar(7) == ""
    assert len(seen) <= 400


# --- the memory of the threads that never end ---------------------------------------------

@pytest.fixture
def pools(monkeypatch):
    """How many autorelease pools are open on each thread, by name."""
    open_ones = {}

    class Pool:
        def __enter__(self):
            name = threading.current_thread().name
            open_ones[name] = open_ones.get(name, 0) + 1

        def __exit__(self, *error):
            open_ones[threading.current_thread().name] -= 1

    monkeypatch.setattr(events.objc, "autorelease_pool", Pool)
    return open_ones


def test_every_question_to_an_app_has_its_pool(pools, fake_ax, monkeypatch):
    seen = []

    def look():
        seen.append(pools.get(threading.current_thread().name, 0))

    monkeypatch.setattr(events, "_focus_now_here", look)
    monkeypatch.setattr(events, "_focused", look)
    events.focus_now()
    events.focus_element()
    events._ask(look, None)
    assert seen == [1, 1, 1]


def test_every_notification_and_look_has_its_pool(observers, watching, pools, monkeypatch):
    seen = {}

    def note(*a):
        seen[threading.current_thread().name] = pools.get(threading.current_thread().name, 0)

    monkeypatch.setattr(events, "POLL", 0.02)
    monkeypatch.setattr(events.Signals, "_front", lambda self: note() or 42)
    s = watching(events.Signals, lambda kind, t: note())
    seen.clear()  # the first look, before the loop
    s.notification(Node("AXButton"), "AXFocusedUIElementChanged", None)
    assert soon(lambda: len(seen) == 2)
    assert set(seen.values()) == {1}


# --- signals and announcements ----------------------------------------------------------

class Activation:
    """A fake NSWorkspace notification of an app activated."""

    def __init__(self, pid):
        self.pid = pid

    def userInfo(self):
        app = type("App", (), {"processIdentifier": lambda _self: self.pid})()
        return {"NSWorkspaceApplicationKey": app}


@pytest.fixture
def observers(fake_ax, monkeypatch):
    """No real AXObserver: what is observed is written down; the app in front is front[0]."""
    front, done = [42], []
    monkeypatch.setattr(ax, "focused_pid", lambda: front[0])
    monkeypatch.setattr(ax, "foreground", lambda: 7)
    monkeypatch.setattr(events, "_observe", lambda pid, callback, names: done.append(("on", pid)) or f"obs{pid}")
    monkeypatch.setattr(events, "_unobserve", lambda observer: done.append(("off", observer)))
    return front, done


def test_an_element_that_is_gone_is_not_the_focus(fake_ax, monkeypatch):
    """A window just closed: its last focused element answers nothing any more, not even its role."""
    gone = Node(None)
    monkeypatch.setattr(ax, "app", lambda pid: Node("AXApplication"))
    monkeypatch.setattr(ax, "foreground", lambda: 0)
    monkeypatch.setattr(events, "_last_focus", (gone, 0))
    assert events._focused() is None
    monkeypatch.setattr(ax, "app", lambda pid: Node("AXApplication", AXFocusedUIElement=gone))
    assert events._focused() is None


# --- the web pages of the apps --------------------------------------------------------

def test_web_place_page(fake_ax):
    link = Node("AXLink", AXTitle="Leggi")
    page = Node("AXWebArea", [Node("AXGroup", [link])])
    Node("AXWindow", [Node("AXGroup", [page])])
    assert events.web_place(link) == "pagina"
    assert events.web_place(page) == "pagina"  # the element itself counts


@pytest.mark.parametrize("role, subrole", sorted(events._FOCUS_MODE_ROLES, key=str))
def test_web_place_application(fake_ax, role, subrole):
    """A list box, a tree, tabs, menus, a toolbar, role=application: their keys are theirs, as with NVDA. A button or
    a link inside one counts as the container."""
    item = Node("AXLink", AXTitle="Uno")
    container = Node(role, [Node("AXGroup", [item])], **({"AXSubrole": subrole} if subrole else {}))
    Node("AXWindow", [Node("AXWebArea", [container])])
    assert events.web_place(item) == "applicazione"
    assert events.web_place(container) == "applicazione"


def test_web_place_content_list_is_page(fake_ax):
    """A list of contents (<ul>) and a data table are read in browse mode."""
    link = Node("AXLink", AXTitle="Leggi")
    cell = Node("AXCell", [Node("AXStaticText", AXValue="1")])
    Node("AXWindow", [Node("AXWebArea", [Node("AXList", [Node("AXGroup", [link])], AXSubrole="AXContentList"),
                                         Node("AXTable", [Node("AXRow", [cell])])])])
    assert events.web_place(link) == "pagina"
    assert events.web_place(cell) == "pagina"


def test_web_place_native(fake_ax):
    """Mail's sidebar: an outline of the app, no page above it."""
    row = Node("AXRow", AXSubrole="AXOutlineRow")
    Node("AXWindow", [Node("AXOutline", [row])])
    assert events.web_place(row) == ""
    assert events.web_place(None) == ""


def test_web_place_stops(fake_ax):
    """A chain of parents that goes back on itself, or one too long: it ends, and says no page."""
    a, b = Node("AXGroup"), Node("AXGroup")
    a.parent, b.parent = b, a
    assert events.web_place(a) == ""
    deep = Node("AXLink")
    top = deep
    for _ in range(100):
        top = Node("AXGroup", [top])
    Node("AXWindow", [Node("AXWebArea", [top])])
    assert events.web_place(deep) == ""


def test_focus_card_has_place_only_for_apps(fake_ax, monkeypatch):
    from grillo.app_modules import programs

    link = Node("AXLink", AXTitle="Leggi")
    row = Node("AXRow", AXSubrole="AXOutlineRow")
    Node("AXWindow", [Node("AXWebArea", [link]), Node("AXOutline", [row])])
    focus = [link]
    monkeypatch.setattr(ax, "app", lambda pid: Node("AXApplication", AXFocusedUIElement=focus[0]))
    program = ["slack"]
    monkeypatch.setattr(programs, "name", lambda pid: program[0] if pid == 42 else "")
    assert events.focus_now()["pagina_app"] == "pagina"
    focus[0] = row
    assert events.focus_now()["pagina_app"] == ""  # the app's own sidebar
    program[0], focus[0] = "safari", link
    assert "pagina_app" not in events.focus_now()  # a browser: the web module is its own already
    program[0] = "slack"
    assert "pagina_app" not in events.describe(link)  # only the card of the focus


# --- the texts of a dialog ------------------------------------------------------------

def _text(value, y, x=0):
    return Node("AXStaticText", AXValue=value, AXPosition=(x, y), AXSize=(100, 16))


def _save_sheet(role="AXSheet", **values):
    """TextEdit's sheet for a new document, in the order macOS gives its elements."""
    return Node(role, children=[Node("AXSplitGroup", children=[
        _text("Situato in:", 370), _text("Desideri conservare questo documento?", 144),
        _text("Questa operazione è irreversibile.", 182), _text("Salva col nome:", 262),
        _text("Nota in fondo", 400)])], **values)


def test_a_sheet_says_the_texts_above_the_focus(fake_ax, monkeypatch):
    monkeypatch.setattr(ax, "element", lambda w: _save_sheet())
    texts = events.dialog_texts(7, 258)
    assert texts == ["Desideri conservare questo documento?", "Questa operazione è irreversibile."]
    assert events.dialog_texts(7, None)[-1] == "Nota in fondo"  # place unknown: all but the labels of the fields


def test_only_dialogs_say_their_texts(fake_ax, monkeypatch):
    monkeypatch.setattr(ax, "element", lambda w: _save_sheet("AXWindow", AXSubrole="AXStandardWindow"))
    assert events.dialog_texts(7, 258) == []
    monkeypatch.setattr(ax, "element", lambda w: _save_sheet("AXWindow", AXSubrole="AXDialog"))
    assert len(events.dialog_texts(7, 258)) == 2
    monkeypatch.setattr(ax, "element", lambda w: None)
    assert events.dialog_texts(7, 258) == []


def test_a_dialog_says_each_text_once(fake_ax, monkeypatch):
    """Live test 18/12, Grillo's first-start guide (Qt): the page title is both a label's value and the title label,
    and the window's title is a text of its own; each was said twice."""
    window = Node("AXWindow", AXSubrole="AXDialog", children=[
        _text("Benvenuto in Grillo", 60), _text("Benvenuto in Grillo", 40), _text("Grillo: primo avvio", 0)])
    monkeypatch.setattr(ax, "element", lambda w: window)
    assert events.dialog_texts(7, 258) == ["Grillo: primo avvio", "Benvenuto in Grillo"]


def test_a_qt_combo_says_its_label_and_its_value(fake_ax):
    """Live test 18/12: a QComboBox is an AXMenuButton titled with the chosen item; its label is AXTitleUIElement.
    Only "OpenAI, menu button" was said, without which field it is."""
    label = Node("AXStaticText", AXValue="Servizio:")
    d = card("AXMenuButton", AXTitle="OpenAI", AXTitleUIElement=label)
    assert d["nome"] == "Servizio" and d["ha_valore"] and d["valore"] == "OpenAI"
    assert d["tipo"] == 50003  # a combo box, which says its value (reader_text.states)
    plain = card("AXMenuButton", AXTitle="Azione")  # a menu button with no label stays as it was
    assert plain["nome"] == "Azione" and not plain["ha_valore"]


@pytest.fixture
def watching(observers):
    """Signals and Announcements with what they say in lists; stopped at the end of the test."""
    started = []

    def make(kind, *args, **kwargs):
        w = kind(*args, **kwargs)
        started.append(w)
        assert w.ready_flag.wait(2)
        return w

    yield make
    for w in started:
        w.stop()


def soon(check, seconds=2.0):
    """Waits for check() to be true: the notifications are read on another thread."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return check()


@pytest.fixture
def signals(watching):
    said, menus = [], []
    s = watching(events.Signals, lambda kind, t: said.append(kind), lambda d, t: menus.append(d))
    s.said, s.menus = said, menus
    return s


def test_focus_notifications_become_focus_signals(signals):
    button = Node("AXButton", AXTitle="Invia")
    for name in ("AXFocusedUIElementChanged", "AXFocusedWindowChanged", "AXMainWindowChanged"):
        signals.notification(button, name, None)
    assert soon(lambda: len(signals.said) == 3)
    assert signals.said == ["focus"] * 3
    assert events._last_focus == (button, 7)  # remembered, for an app that does not say its focus


def test_selection_rows_and_text_become_signals(signals):
    outline = Node("AXOutline")
    signals.notification(outline, "AXSelectedRowsChanged", None)
    signals.notification(Node("AXList"), "AXSelectedChildrenChanged", None)
    signals.notification(Node("AXTextField", AXFocused=True), "AXSelectedTextChanged", None)
    signals.notification(Node("AXSlider", AXFocused=True), "AXValueChanged", None)
    assert soon(lambda: len(signals.said) == 4)
    assert signals.said == ["focus", "focus", "cursore", "cambio"]


def test_spurious_notifications_are_dropped(signals):
    """Finder: a hidden text area without a name; Safari: bursts on the web area."""
    signals.notification(Node("AXTextArea", AXFocused=False), "AXSelectedTextChanged", None)
    signals.notification(Node("AXWebArea", AXFocused=True), "AXSelectedTextChanged", None)
    signals.notification(Node("AXSlider", AXFocused=True), "AXValueChanged", None)  # comes after them: they were read
    assert soon(lambda: signals.said)
    time.sleep(0.05)
    assert signals.said == ["cambio"]


def test_menu_items_go_to_on_menu(signals):
    items = [Node("AXMenuItem", AXTitle="Taglia"), Node("AXMenuItem"),  # a separator
             Node("AXMenuItem", AXTitle="Copia"), Node("AXMenuItem", AXTitle="Incolla")]
    Node("AXMenu", children=items)
    signals.notification(items[2], "AXFocusedUIElementChanged", None)
    signals.notification(items[3], "AXFocusedUIElementChanged", None)
    assert soon(lambda: len(signals.menus) == 2)
    copy, paste = signals.menus
    assert copy["nome"] == "Copia" and copy["menu"] is True and copy["tipo"] == 50011
    assert (copy["posizione"], copy["quanti"]) == (2, 3)  # the separator does not count
    assert paste["nome"] == "Incolla" and paste["posizione"] == 3 and paste["di_menu"] == []
    assert signals.said == []  # not a focus to ask again: the item is already said
    assert events._last_focus == (items[3], 7)  # the focused item is remembered, as the other focus notifications


def test_the_items_of_chrome_s_drop_down_have_their_text_in_the_value(signals):
    items = [Node("AXMenuItem", AXTitle="", AXDescription="", AXValue=v) for v in ("Italia", "", "Francia")]
    Node("AXMenu", children=items)
    signals.notification(items[2], "AXFocusedUIElementChanged", None)
    assert soon(lambda: signals.menus)
    d = signals.menus[0]
    assert (d["nome"], d["posizione"], d["quanti"]) == ("Francia", 2, 2)
    assert events.menu_card(items[1]) is None  # a separator
    assert card("AXMenuItem", AXTitle="Apri", AXValue="altro")["nome"] == "Apri"


def test_the_menu_chrome_keeps_in_the_page_does_not_repeat_its_item(signals):
    """Chrome gives a drop-down two menus: the one that opens, and the one of the page under the button, that sends the
    focus of its old item again on every key."""
    def menu():
        items = [Node("AXMenuItem", AXValue=v) for v in ("Italia", "Francia")]
        return Node("AXMenu", items), items

    (native, (italia, francia)), (in_page, (stale, _other)) = menu(), menu()
    button, focus = Node("AXPopUpButton", [in_page], AXTitle="Paese"), "AXFocusedUIElementChanged"

    def said(*notifications):
        signals.menus.clear()
        signals.said.clear()
        for element, name in (*notifications, (Node("AXSlider"), "AXValueChanged")):
            signals.notification(element, name, None)
        assert soon(lambda: "cambio" in signals.said)  # all of them read
        return [d["nome"] for d in signals.menus]

    assert said((native, "AXMenuOpened"), (button, focus), (stale, focus)) == ["Italia"]  # it may be the only one
    assert said((francia, focus), (stale, focus)) == ["Francia"]
    assert events._last_focus[0] is francia
    assert said((italia, focus), (stale, focus), (francia, focus)) == ["Italia", "Francia"]  # back up, and down
    assert said((stale, focus), (stale, focus), (native, "AXMenuClosed"), (button, focus)) == []
    assert said((native, "AXMenuOpened"), (stale, focus)) == ["Italia"]  # opened again: from the start
    assert said((native, "AXMenuClosed"), (stale, focus), (stale, focus)) == ["Italia"] * 2  # no menu is open


def test_a_chosen_menu_item_is_not_read(signals):
    """macOS says AXMenuItemSelected when an item is carried out, also by its shortcut (Cmd+W): the user is not in
    the menu. Only the focus is asked again."""
    item = Node("AXMenuItem", AXTitle="Chiudi")
    Node("AXMenu", children=[item])
    signals.notification(item, "AXMenuItemSelected", None)
    assert soon(lambda: signals.said == ["focus"])
    assert signals.menus == []


def test_switching_app_observes_the_new_one(signals, observers):
    front, done = observers
    assert soon(lambda: done == [("on", 42)])
    assert signals.said == []  # the first app: no signal
    signals.activated(Activation(43))  # the app looked at is still 42: only NSWorkspace says 43
    assert soon(lambda: "focus" in signals.said, events._TRUST_WORKSPACE - 0.1)
    assert done == [("on", 42), ("off", "obs42"), ("on", 43)]
    front[0] = 43
    signals.activated(Activation(43))  # the same app again: nothing to do
    time.sleep(0.1)
    assert done == [("on", 42), ("off", "obs42"), ("on", 43)] and signals.said == ["focus"]


def test_the_window_that_comes_in_front_is_said_at_once(signals, observers, monkeypatch):
    """Another app: said before its observer is made (an app that hangs holds it); another window of the same app."""
    came, observe = [], events._observe
    signals.on_window = came.append
    monkeypatch.setattr(events, "_observe", lambda *a: came.append("observed") or observe(*a))
    monkeypatch.setattr(ax, "number", lambda pid, window: 9)
    signals.notification(Node("AXWindow"), "AXFocusedWindowChanged", None)
    signals.notification(Node("AXButton"), "AXFocusedUIElementChanged", None)
    assert soon(lambda: len(signals.said) == 2) and came == [9]
    signals.activated(Activation(43))
    assert soon(lambda: len(came) == 3) and came == [9, 0, "observed"]


@pytest.fixture
def menus(signals):
    """What on_menu_open is told."""
    told = []
    signals.on_menu_open = told.append

    def send(*notifications):
        told.clear()
        signals.said.clear()
        for element, name in (*notifications, (Node("AXSlider"), "AXValueChanged")):
            signals.notification(element, name, None)
        assert soon(lambda: "cambio" in signals.said)  # all of them read
        return list(told)

    return send


def test_a_menu_is_open_until_the_last_one_closes(menus):
    menu, submenu = Node("AXMenu"), Node("AXMenu")
    assert menus((menu, "AXMenuOpened"), (submenu, "AXMenuOpened")) == [True, True]
    assert menus((submenu, "AXMenuClosed")) == []
    assert menus((menu, "AXMenuClosed")) == [False]
    assert menus((menu, "AXMenuOpened"), (Node("AXMenu"), "AXMenuClosed")) == [True, False]  # gone: not recognized


def test_a_menu_that_does_not_say_it_closed_is_forgotten(menus):
    menu = Node("AXMenu")
    items = (menu, "AXFocusedUIElementChanged"), (Node("AXMenuItem", AXTitle="Uno"), "AXFocusedUIElementChanged")
    assert menus((menu, "AXMenuOpened"), *items) == [True]  # the focus in the menu: still open
    link = Node("AXLink")
    assert menus((link, "AXFocusedUIElementChanged")) == []  # browsers say the button again, with its menu open
    menu.values["AXRole"] = None  # destroyed
    assert menus((Node(None), "AXFocusedUIElementChanged")) == []  # nothing is known of this focus: the app may hang
    assert menus((link, "AXFocusedUIElementChanged")) == [False]
    assert menus((link, "AXFocusedUIElementChanged"), (menu, "AXMenuClosed")) == []  # said once
    menu.values["AXRole"] = "AXMenu"
    for name in ("AXFocusedWindowChanged", "AXMainWindowChanged", events._SWITCHED):
        assert menus((menu, "AXMenuOpened"), (Node("AXWindow"), name)) == [True, False]


def test_a_focus_on_a_text_field_is_said_at_once(signals):
    fields, came = [Node(role) for role in ("AXTextField", "AXTextArea", "AXComboBox")], []
    signals.on_field = came.append
    for el in (Node("AXLink"), *fields, Node("AXPopUpButton")):
        signals.notification(el, "AXFocusedUIElementChanged", None)
    assert soon(lambda: len(signals.said) == 5) and came == [ax.identity(el) for el in fields]


def test_an_app_switch_is_seen_without_the_main_run_loop(signals, observers):
    """No NSWorkspace notification (the main run loop does not run): the app in front is looked at often."""
    front, done = observers
    assert soon(lambda: done == [("on", 42)])
    front[0] = 44
    assert soon(lambda: "focus" in signals.said, events.POLL + 1)
    assert done == [("on", 42), ("off", "obs42"), ("on", 44)]


def test_an_app_that_could_not_be_observed_is_tried_again(observers, watching, monkeypatch):
    """Hung or still starting: observed as soon as it can be, and its focus asked again."""
    front, done = observers
    failures = [1]

    def observe(pid, callback, names):
        if failures[0]:
            failures[0] -= 1
            done.append(("fail", pid))
            return None
        done.append(("on", pid))
        return f"obs{pid}"

    monkeypatch.setattr(events, "_observe", observe)
    said = []
    watching(events.Signals, lambda kind, t: said.append(kind))
    assert soon(lambda: done == [("fail", 42), ("on", 42)] and said == ["focus"])


def test_a_hung_app_is_not_asked_at_every_look(observers, watching, monkeypatch):
    front, done = observers
    monkeypatch.setattr(events, "_observe", lambda pid, callback, names: done.append(("fail", pid)))
    watching(events.Signals, lambda kind, t: None)
    time.sleep(1.2)  # tries at 0, 0.25, 0.75 (then 1.75): not every POLL
    assert 2 <= len(done) <= 4 and set(done) == {("fail", 42)}


def test_an_app_that_does_not_answer_is_not_observed(fake_ax, monkeypatch):
    import ApplicationServices as AS

    added = []
    monkeypatch.setattr(AS, "AXObserverCreateWithInfoCallback", lambda pid, callback, refcon: (0, "observer"))
    monkeypatch.setattr(AS, "AXObserverAddNotification", lambda *a: ax.CANNOT_COMPLETE)
    monkeypatch.setattr(ax, "app", lambda pid: Node("AXApplication"))
    monkeypatch.setattr(events, "CFRunLoopAddSource", lambda *a: added.append(a))
    assert events._observe(42, None, ["AXFocusedUIElementChanged", "AXValueChanged"]) is None and added == []


def test_announcements_are_said(watching):
    said = []
    a = watching(events.Announcements, lambda text, pid, t: said.append((text, pid)))
    a.notification(Node("AXApplication"), "AXAnnouncementRequested", {"AXAnnouncementKey": "Copiato"})
    a.notification(Node("AXApplication"), "AXAnnouncementRequested", {"AXAnnouncementKey": ""})  # nothing to say
    a.notification(Node("AXApplication"), "AXAnnouncementRequested",
                   {"AXAnnouncementKey": "  Download\n completato "})
    assert soon(lambda: len(said) == 2)
    assert said == [("Copiato", 42), ("Download completato", 42)]


def test_announcements_with_on_notification_keep_the_text_and_the_priority(watching):
    said = []
    a = watching(events.Announcements, lambda text, pid, t: said.append(("annuncio", text)),
                 on_notification=lambda text, pid, activity, t, interrupt: said.append((text, pid, interrupt)))
    a.notification(Node("AXApplication"), "AXAnnouncementRequested",
                   {"AXAnnouncementKey": "Riga 1\nRiga 2", "AXPriorityKey": 90})
    a.notification(Node("AXApplication"), "AXAnnouncementRequested",
                   {"AXAnnouncementKey": "Fatto", "AXPriorityKey": 50})
    assert soon(lambda: len(said) == 2)
    assert said == [("Riga 1\nRiga 2", 42, True), ("Fatto", 42, False)]


def test_the_menu_bar_walked_with_the_keys_goes_to_on_menu(signals):
    """Seen live in TextEdit (Ctrl+F2, arrows): the focus stays on the document and only the bar, then the open menu,
    says that its selected child changed."""
    titles = [Node("AXMenuBarItem", AXTitle=t) for t in ("Apple", "TextEdit", "File")]
    bar = Node("AXMenuBar", children=titles, AXSelectedChildren=[titles[2]])
    items = [Node("AXMenuItem", AXTitle="Nuovo"), Node("AXMenuItem", AXTitle="Apri…")]
    menu = Node("AXMenu", children=items, AXSelectedChildren=[items[1]])
    signals.notification(bar, "AXSelectedChildrenChanged", None)
    signals.notification(menu, "AXSelectedChildrenChanged", None)
    assert soon(lambda: len(signals.menus) == 2)
    file_menu, open_item = signals.menus
    assert file_menu["nome"] == "File" and (file_menu["posizione"], file_menu["quanti"]) == (3, 3)
    assert open_item["nome"] == "Apri…" and open_item["posizione"] == 2
    assert signals.said == []


def test_a_menu_without_a_selected_child_says_nothing(signals):
    signals.notification(Node("AXMenuBar", children=[Node("AXMenuBarItem", AXTitle="File")]),
                         "AXSelectedChildrenChanged", None)  # the bar left with Esc
    signals.notification(Node("AXList"), "AXSelectedChildrenChanged", None)  # not a menu: the focus is asked
    assert soon(lambda: signals.said == ["focus"])
    assert signals.menus == []


def test_a_menu_is_open_while_the_bar_has_a_title_selected(fake_ax, monkeypatch):
    titles = [Node("AXMenuBarItem", AXTitle="Apple"), Node("AXMenuBarItem", AXTitle="File")]
    app = Node("AXApplication", children=[Node("AXMenuBar", children=titles)],
               AXFocusedUIElement=Node("AXTextArea"))
    app.values["AXMenuBar"] = app.children[0]
    monkeypatch.setattr(ax, "app", lambda pid: app)
    assert events.menu_open() is False
    titles[1].values["AXSelected"] = True  # Ctrl+F2 and the arrows: the focus stays on the document
    assert events.menu_open() is True
    titles[1].values["AXSelected"] = False
    app.values["AXFocusedUIElement"] = Node("AXMenu")  # a context menu
    assert events.menu_open() is True


def test_a_menu_is_on_screen_while_its_window_is(monkeypatch):
    def window(pid, level):
        return {"kCGWindowOwnerPID": pid, "kCGWindowLayer": level}

    monkeypatch.setattr(ax, "focused_pid", lambda: 7)
    for windows, answer in (([window(7, 0), window(7, 101)], True), ([window(7, 0), window(8, 101)], False),
                            ([window(7, 3)], False), (None, False)):
        monkeypatch.setattr(events.Quartz, "CGWindowListCopyWindowInfo", lambda *_a, w=windows: w)
        assert events.menu_on_screen() is answer


@pytest.mark.parametrize("around, page", [("AXGroup", True), ("AXMenu", True), ("AXPopUpButton", False), (None, False)])
def test_a_menu_item_of_a_page_is_not_an_open_menu(fake_ax, monkeypatch, around, page):
    """A link with role=menuitem, or a menu that the page draws; not the items of its drop-downs, nor a native menu."""
    item = Node("AXMenuItem", AXTitle="Prodotti")
    menu = Node("AXMenu", [item])
    Node("AXWebArea", [Node(around, [menu])]) if around else Node("AXWindow", [menu])
    monkeypatch.setattr(ax, "app", lambda pid: Node("AXApplication", AXFocusedUIElement=item))
    assert events.menu_open() is not page
    assert bool(events.menu_card(item).get("di_pagina")) is page


def test_menus_can_be_forgotten(menus, signals):
    menu = Node("AXMenu")
    signals.forget_menus()
    assert menus() == []
    assert menus((menu, "AXMenuOpened")) == [True]
    signals.forget_menus()
    assert menus((menu, "AXMenuClosed")) == [False]  # once
    assert menus((menu, "AXMenuOpened")) == [True]


def test_menu_items_are_not_expandable(fake_ax):
    """Seen live: macOS answers AXExpanded False for every menu item, and the reader said "submenu" for each one
    (twice for the titles of the bar, which have their menu)."""
    new = Node("AXMenuItem", AXTitle="Nuovo", AXExpanded=False)
    recent = Node("AXMenuItem", AXTitle="Apri recenti", AXExpanded=False, children=[Node("AXMenu")])
    Node("AXMenu", children=[new, recent])
    title = Node("AXMenuBarItem", AXTitle="File", AXExpanded=False, children=[Node("AXMenu")])
    Node("AXMenuBar", children=[title])
    assert not events.menu_card(new)["ha_espansione"] and events.menu_card(new)["di_menu"] == []
    for d in (events.menu_card(recent), events.menu_card(title)):
        assert not d["ha_espansione"] and d["di_menu"] == [events._("submenu")]
    assert card("AXDisclosureTriangle", AXTitle="Dettagli", AXExpanded=True)["espansione"] == 1  # the others keep it


# --- live regions of web pages ---------------------------------------------------------

def region(*children, live="polite", **values):
    """A live region as Safari and Chrome show it: a group; a text alone is an AXStaticText in it."""
    inside = [Node("AXStaticText", AXValue=c) if isinstance(c, str) else c for c in children]
    return Node("AXGroup", children=inside, AXARIALive=live, **values)


@pytest.fixture
def regions(watching):
    """Announcements, with what is said as (text, pid, interrupt) in said; changed(el) and created(el) notify."""
    said = []
    a = watching(events.Announcements, lambda *_args: None,
                 on_notification=lambda text, pid, activity, t, interrupt: said.append((text, pid, interrupt)))
    a.said = said
    a.changed = lambda el: a.notification(el, "AXLiveRegionChanged", None)
    a.created = lambda el: a.notification(el, "AXLiveRegionCreated", None)
    return a


def test_live_regions_are_observed():
    assert {"AXLiveRegionChanged", "AXLiveRegionCreated"} <= set(events.Announcements.NAMES)


def test_a_polite_region_is_said_without_interrupting(regions, monkeypatch):
    monkeypatch.setattr(ax, "pid_of", lambda el: 99)  # the process of the page: the app in front is another
    regions.changed(region("Messaggio", "  inviato\n"))
    assert soon(lambda: regions.said)
    assert regions.said == [("Messaggio inviato", 42, False)]


def test_an_assertive_region_interrupts(regions):
    regions.changed(region("Connessione persa", live="assertive"))
    assert soon(lambda: regions.said)
    chrome = region("Posta non inviata", live=None, AXSubrole="AXApplicationAlert")  # a role=alert
    regions.changed(chrome)
    assert soon(lambda: len(regions.said) == 2)
    assert regions.said == [("Connessione persa", 42, True), ("Posta non inviata", 42, True)]


def test_a_region_that_keeps_changing_is_said_once_it_settles(regions):
    el = region("0")
    for i in range(1, 11):  # 10 changes in half a second
        el.children[0].values["AXValue"] = str(i)
        regions.changed(el)
        time.sleep(0.05)
    assert soon(lambda: regions.said)
    first = time.monotonic()
    assert regions.said == [("10", 42, False)]
    for value in ("11", "12"):  # each one settles, but the region has just spoken
        el.children[0].values["AXValue"] = value
        regions.changed(el)
        time.sleep(0.25)
    assert len(regions.said) == 1
    assert soon(lambda: len(regions.said) == 2)
    assert time.monotonic() - first > events.REGION_EVERY - 0.1
    assert regions.said[1:] == [("12", 42, False)]  # the last text is not lost


def test_a_region_that_never_settles_is_said_all_the_same(regions):
    el, end = region("0"), time.monotonic() + 2.5
    while time.monotonic() < end and not regions.said:
        el.children[0].values["AXValue"] = str(int(el.children[0].values["AXValue"]) + 1)
        regions.changed(el)
        time.sleep(0.05)
    assert time.monotonic() < end and len(regions.said) == 1


def test_an_empty_or_busy_region_is_silent(regions):
    regions.changed(region())
    regions.changed(region("  "))
    regions.changed(region("Carico", AXElementBusy=True))
    regions.changed(region("Pubblicità", live="off"))
    regions.changed(Node(None))  # gone meanwhile
    regions.changed(region("Fine"))
    assert soon(lambda: regions.said)
    assert regions.said == [("Fine", 42, False)]


def test_a_new_region_speaks_only_if_assertive(regions):
    """The browsers say every region as created when the page loads, and Chrome as changed too."""
    polite = region("Nessun messaggio")
    regions.created(polite)
    regions.changed(polite)
    regions.created(region(live="assertive"))
    regions.created(region("Sessione scaduta", live="assertive"))
    assert soon(lambda: regions.said)
    time.sleep(0.2)
    assert regions.said == [("Sessione scaduta", 42, True)]
    polite.children[0].values["AXValue"] = "Un messaggio"
    regions.changed(polite)
    assert soon(lambda: len(regions.said) == 2)
    assert regions.said[1] == ("Un messaggio", 42, False)


def test_the_text_of_a_region(regions):
    """The names of what is in it, without the text that a link, a button or a heading already says."""
    logo = Node("AXImage", AXDescription="Logo")
    regions.changed(region(
        Node("AXHeading", AXTitle="Novità", children=[
            Node("AXLink", AXTitle="Novità", children=[Node("AXStaticText", AXValue="Novità")])]),
        Node("AXGroup", AXTitle="Punteggio", children=[Node("AXStaticText", AXValue=v) for v in ("2", "a", "2")]),
        Node("AXLink", AXTitle="Logo Casa", children=[logo, Node("AXStaticText", AXValue="Casa")]),
        Node("AXLink", children=[Node("AXStaticText", AXValue="Altro")]),
        Node("AXImage", AXDescription="Busta"), Node("AXButton", AXTitle="Chiudi")))
    assert soon(lambda: regions.said)
    assert regions.said[0][0] == "Novità 2 a 2 Logo Casa Altro Busta Chiudi"


def test_a_big_region_is_read_only_in_part(regions, fake_ax, monkeypatch):
    regions.changed(region(*["parola"] * 5000))
    assert soon(lambda: regions.said)
    assert len(regions.said[0][0]) == 600
    asked = []
    monkeypatch.setattr(ax, "attrs", lambda el, names: asked.append(el) or [el.get(n) for n in names])
    regions.changed(region(*[""] * 5000))
    assert soon(lambda: asked)
    time.sleep(0.2)
    assert len(asked) < 500 and len(regions.said) == 1  # its end and its opening


def test_a_region_does_not_delay_the_other_announcements(regions):
    regions.changed(region("Salvato"))
    regions.notification(Node("AXApplication"), "AXAnnouncementRequested", {"AXAnnouncementKey": "Copiato"})
    assert soon(lambda: len(regions.said) == 2)
    assert [text for text, _pid, _interrupt in regions.said] == ["Copiato", "Salvato"]


def test_the_regions_of_an_app_that_hangs_are_silent(regions, monkeypatch, caplog):
    asked, answer = [], ax.answer

    def hung(el, name):
        asked.append(el)
        raise ax.Hung(name)

    monkeypatch.setattr(ax, "answer", hung)
    for text in ("Uno", "Due", "Tre"):
        regions.changed(region(text))
    assert soon(lambda: asked)
    time.sleep(0.2)
    assert len(asked) == 1  # each other question would wait as long
    monkeypatch.setattr(ax, "answer", answer)
    regions.changed(region("Di nuovo qui"))
    assert soon(lambda: regions.said)
    assert regions.said == [("Di nuovo qui", 42, False)]
    assert not [r for r in caplog.records if r.levelname == "ERROR"]


def test_the_regions_of_an_app_no_longer_in_front_are_silent(observers, regions):
    front, done = observers
    regions.changed(region("Vecchio"))
    front[0] = 43
    regions.activated(Activation(43))
    assert soon(lambda: ("on", 43) in done)
    regions.changed(region("Nuovo"))
    assert soon(lambda: regions.said)
    assert regions.said == [("Nuovo", 43, False)]


@pytest.fixture
def quick(monkeypatch):
    """Shorter waits, for the tests with several changes of a region."""
    monkeypatch.setattr(events, "REGION_SETTLE", 0.05)
    monkeypatch.setattr(events, "REGION_EVERY", 0.1)


def says(regions, el, *texts):
    """What is said when the region changes: its children become these texts (none given: as they are)."""
    if texts:
        el.children = [Node("AXGroup", children=[Node("AXStaticText", AXValue=t)]) for t in texts]
    count = len(regions.said)
    regions.changed(el)
    time.sleep(0.35)
    return [text for text, _pid, _interrupt in regions.said[count:]]


def test_the_window_of_the_doubles_is_the_one_of_the_reader():
    from grillo import reader

    assert events.REGION_REPEATED == reader.REPEATED


def test_an_unchanged_region_is_not_said_again_at_once(quick, regions, monkeypatch):
    monkeypatch.setattr(events, "REGION_REPEATED", 1.5)
    el = region("Salvato")
    assert says(regions, el) == ["Salvato"]
    assert says(regions, el) == says(regions, el) == []
    time.sleep(1.2)
    assert len(regions.said) == 1  # the time alone does not say it
    assert says(regions, el) == ["Salvato"]
    el.children = []
    assert says(regions, el) == says(regions, el) == []  # emptied: not what it said before


def test_a_log_says_only_what_is_added(quick, regions):
    messages = [f"Messaggio numero {i}" for i in range(300)]
    el = region()
    regions.created(el)
    el.children = [Node("AXGroup", children=[Node("AXStaticText", AXValue=m)]) for m in messages]
    time.sleep(0.2)
    assert regions.said == []  # silent, but it is what the next reading is compared with
    assert says(regions, el, *messages, "Ciao") == ["Ciao"]
    assert says(regions, el, *messages, "Ciao", "Come va?", "Bene") == ["Come va? Bene"]
    assert says(regions, el, *messages, "Ciao", "Come va?") == []  # one taken away: nothing new, not the opening
    edited = [*messages[:-1], "Corretto", "Ciao", "Come va?"]
    assert says(regions, el, *edited) == ["Corretto"]
    assert says(regions, el, *edited, "x" * 700) == ["x" * 600]


def group(*texts):
    return Node("AXGroup", children=[Node("AXStaticText", AXValue=t) for t in texts])


def says_nodes(regions, el, *children):
    el.children = list(children)
    return says(regions, el)


@pytest.mark.parametrize("relevant", (None, "additions text", "additions"))
@pytest.mark.parametrize("length", (4, 300))
def test_only_what_is_added_to_a_chat_is_said_wherever_it_is(quick, regions, length, relevant):
    el = region(AXARIARelevant=relevant)
    chat = [group(f"Messaggio numero {i}") for i in range(length)]
    assert says_nodes(regions, el, *chat, group("sta scrivendo"))
    assert says_nodes(regions, el, *chat, group("Ciao")) == ["Ciao"]
    assert says_nodes(regions, el, *chat) == []  # deleted
    assert says_nodes(regions, el, group("In cima"), *chat) == ["In cima"]
    assert says_nodes(regions, el, *chat[:1], *chat[2:], group("ok")) == ["ok"]
    chat = [*chat[:1], *chat[2:], el.children[-1]]
    assert says_nodes(regions, el, *chat, group("ok")) == ["ok"]


def test_a_long_chat_emptied_by_half_does_not_say_its_middle(quick, regions):
    """Of a long region only the two ends are read: what was between them is not new when it comes into sight."""
    el, chat = region(), [group(f"Messaggio numero {i}") for i in range(500)]
    says_nodes(regions, el, *chat)
    assert says_nodes(regions, el, *chat[:400]) == []
    assert says_nodes(regions, el, *chat[100:400]) == []
    assert says_nodes(regions, el, *chat[100:200], *chat[350:400], group("Ciao")) == ["Ciao"]


def test_more_messages_than_are_read_at_the_end_are_not_lost(quick, regions):
    el, chat = region(), [group(f"Messaggio numero {i}") for i in range(300)]
    says_nodes(regions, el, *chat)
    said = says_nodes(regions, el, *chat, *[group(f"Nuovo {i}") for i in range(300)])
    assert len(said) == 1 and said[0].endswith("Nuovo 299")


def test_a_text_that_changes_is_silent_if_only_the_additions_are_relevant(quick, regions):
    chat = [group(f"Messaggio numero {i}") for i in range(6)]
    for relevant, said in (("additions", []), ("additions text", ["2 minuti fa"])):
        el, time_ = region(AXARIARelevant=relevant), group("1 minuto fa")
        says_nodes(regions, el, *chat, time_)
        time_.children = [Node("AXStaticText", AXValue="2 minuti fa")]
        assert says(regions, el) == said


@pytest.mark.parametrize("relevant", (None, "additions"))
def test_a_message_right_in_a_box_that_loses_another_one_is_said(quick, regions, relevant):
    el, box = region(AXARIARelevant=relevant), group("Ciao a tutti", "sta scrivendo")
    says_nodes(regions, el, box)
    box.children = [box.children[0], Node("AXStaticText", AXValue="Eccomi")]
    assert says(regions, el) == ["Eccomi"]
    box.children = [box.children[1], Node("AXLink", AXTitle="Una foto")]
    assert says(regions, el) == ["Una foto"]


def test_a_link_alone_in_a_box_put_in_place_of_another_is_said(quick, regions):
    el, box = region(AXARIARelevant="additions"), Node("AXGroup", children=[Node("AXLink", AXTitle="Uno")])
    says_nodes(regions, el, group("Le ultime notizie"), box)
    box.children = [Node("AXLink", AXTitle="Due")]
    assert says(regions, el) == ["Due"]


def test_a_form_that_finds_the_same_error_is_heard(quick, regions, monkeypatch):
    monkeypatch.setattr(events, "REGION_REPEATED", 0.2)
    el, title = region(), group("Controlla il modulo")
    says_nodes(regions, el, title, group("Il nome manca"))
    assert says_nodes(regions, el, title, group("Il nome manca")) == ["Il nome manca"]


@pytest.mark.parametrize("relevant", (None, "additions"))
@pytest.mark.parametrize("length", (2, 300))
@pytest.mark.parametrize("same_text_element", (False, True))
def test_texts_that_roll_through_the_same_rows_say_the_new_one(quick, regions, relevant, length, same_text_element):
    el, lines = region(AXARIARelevant=relevant), [group(f"Riga {i}") for i in range(length)]
    says_nodes(regions, el, *lines)
    for turn in (1, 2):
        for i, line in enumerate(lines, turn):
            if same_text_element:
                line.children[0].values["AXValue"] = f"Riga {i}"
            else:
                line.children = [Node("AXStaticText", AXValue=f"Riga {i}")]
        assert says(regions, el) == [f"Riga {length + turn - 1}"]


def test_the_opening_of_a_long_region_is_said_when_it_is_replaced(quick, regions):
    el = region()
    assert says(regions, el, *[f"Uno {i}" for i in range(300)])[0].startswith("Uno 0 Uno 1 ")
    assert says(regions, el, *[f"Due {i}" for i in range(300)])[0].startswith("Due 0 Due 1 ")


def test_a_region_replaced_is_said_whole(quick, regions):
    el = region()
    assert [says(regions, el, str(i)) for i in range(1, 4)] == [["1"], ["2"], ["3"]]
    assert says(regions, el, "2", "a", "2") == ["2 a 2"]
    assert says(regions, el, "2", "a", "3") == ["2 a 3"]  # not a list that has lost "2 a"


def test_a_list_that_drops_the_first_says_the_one_added(quick, regions):
    el = region()
    assert says(regions, el, "Uno", "Due", "Tre") == ["Uno Due Tre"]
    assert says(regions, el, "Due", "Tre", "Quattro") == ["Quattro"]
    assert says(regions, el, "Quattro", "Cinque") == ["Cinque"]


def test_an_atomic_region_is_always_said_whole(quick, regions):
    el = region(AXARIAAtomic=True)
    assert says(regions, el, "Ore", "10") == ["Ore 10"]
    assert says(regions, el, "Ore", "10", "e 5") == ["Ore 10 e 5"]


def test_a_region_is_remembered_after_the_window_of_the_doubles(quick, regions, monkeypatch):
    monkeypatch.setattr(events, "REGION_REPEATED", 0.2)
    el = region()
    assert says(regions, el, "Uno") == ["Uno"]
    time.sleep(0.5)
    regions.changed(region("Altro"))
    time.sleep(0.2)
    assert says(regions, el, "Uno", "Due") == ["Due"]


def test_a_region_that_does_not_say_how_it_is_live_is_asked_once_more(quick, regions, monkeypatch):
    attrs, failures, asked = ax.attrs, [1], []

    def failing(el, names):
        if "AXARIALive" in names:
            asked.append(el)
            if failures[0]:
                failures[0] -= 1
                return [None] * len(names)
        return attrs(el, names)

    monkeypatch.setattr(ax, "attrs", failing)
    regions.changed(region("Errore", live="assertive"))
    assert soon(lambda: regions.said)
    assert regions.said == [("Errore", 42, True)] and len(asked) == 2
    failures[0] = 10
    regions.changed(region("Pubblicità", live="off"))
    assert soon(lambda: len(asked) == 4)
    time.sleep(0.2)
    assert len(asked) == 4 and len(regions.said) == 1


class FakeDate:
    """An NSDate as PyObjC gives it: seconds since 1970."""

    def __init__(self, when):
        self.when = when

    def timeIntervalSince1970(self):
        return self.when.timestamp()


@pytest.mark.parametrize("components, written", [
    (0xE0, "2026-03-05"), (0xEE, "2026-03-05 09:05:07"), (0xEC, "2026-03-05 09:05"), (0x0C, "09:05"),
    (0xC0, "03/2026"), (None, "2026-03-05")])
def test_an_appkit_date_picker_says_its_date(fake_ax, components, written):
    """NSDatePicker is an AXDateTimeArea whose value is a date, not a text: it was said with nothing at all."""
    import datetime
    picker = Node("AXDateTimeArea", AXDescription="Data", AXRoleDescription="date time area",
                  AXValue=FakeDate(datetime.datetime(2026, 3, 5, 9, 5, 7)), AXDateTimeComponents=components)
    d = events.describe(picker)
    assert (d["nome"], d["tipo"], d["ha_valore"], d["valore"]) == ("Data", 50004, True, written)


def test_zero_seconds_are_not_said(fake_ax):
    """Safari's <input type=time> declares the seconds: "9 e 5 e 0 secondi" was said for 09:05."""
    import datetime
    picker = Node("AXDateTimeArea", AXDescription="Ora", AXValue=FakeDate(datetime.datetime(2026, 3, 5, 9, 5, 0)),
                  AXDateTimeComponents=0x0E)
    assert events.describe(picker)["valore"] == "09:05"


def test_a_date_picker_without_a_date_has_no_value(fake_ax):
    d = events.describe(Node("AXDateTimeArea", AXDescription="Data", AXValue=None))
    assert d["valore"] == ""
