# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the focus inside hosted pages (WhatsApp): they need Windows and the events module.

Run them on Windows (python -m pytest tests/test_focus_windows.py); elsewhere they are skipped.
"""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


_PROPERTY_KEYS = {
    "amount": "quanti",
    "check": "spunta",
    "class_name": "classe",
    "help": "aiuto",
    "kind": "tipo",
    "name": "nome",
    "position": "posizione",
    "value": "valore",
}


class Element:
    """A fake UI Automation element: it answers only the properties given."""

    def __init__(self, **values):
        # keywords with the English names; events.PROPERTIES and the readers keep the Italian keys
        self.values = {_PROPERTY_KEYS.get(k, k): v for k, v in values.items()}

    def GetCachedPropertyValue(self, pid):
        from grillo import events

        name = next(n for n, p in events.PROPERTIES.items() if p == pid)
        return self.values.get(name)


@pytest.fixture
def events(monkeypatch):
    module = pytest.importorskip("grillo.events")
    # comtypes generates the UI Automation interfaces the first time they are needed: in the Reader
    # events.uia() does it, which is fake here. On a freshly prepared PC (the CI) they would be missing without this.
    import comtypes.client

    comtypes.client.GetModule("UIAutomationCore.dll")
    panel = Element(kind=50033, name="", class_name="Microsoft.UI.Content.DesktopChildSiteBridge")
    fake = type("Uia", (), {"GetFocusedElementBuildCache": lambda self, c: panel})()
    monkeypatch.setattr(module, "uia", lambda: fake)
    monkeypatch.setattr(module, "cache", lambda: None)
    monkeypatch.setattr(module, "_in_front", lambda: 100)
    monkeypatch.setattr(module, "_last_focus", None)
    return module


def test_without_events_what_windows_says_stays(events):
    assert events.focus_now()["tipo"] == 50033


def test_inside_a_hosted_page_the_event_element_counts(events):
    events.mark_focus(Element(kind=50000, name="Nuova chat"), 100)
    d = events.focus_now()
    assert (d["tipo"], d["nome"]) == (50000, "Nuova chat")
    assert events.focus_element().values["nome"] == "Nuova chat"


def test_the_event_of_another_window_does_not_count(events):
    events.mark_focus(Element(kind=50000, name="Nuova chat"), 200)
    assert events.focus_now()["tipo"] == 50033


def test_if_windows_answers_well_the_event_is_not_needed(events, monkeypatch):
    field = Element(kind=50004, name="Cerca")
    fake = type("Uia", (), {"GetFocusedElementBuildCache": lambda self, c: field})()
    monkeypatch.setattr(events, "uia", lambda: fake)
    events.mark_focus(Element(kind=50000, name="Nuova chat"), 100)
    assert events.focus_now()["nome"] == "Cerca"


# --- modern combo boxes: they have no "value", the chosen item is asked of the selection ---

class Selection:
    """The fake selection pattern of a combo box: the chosen items."""

    def __init__(self, *names):
        self.names = names
        self.Length = len(names)

    def QueryInterface(self, ui):
        return self

    def GetCurrentSelection(self):
        return self

    def GetElement(self, i):
        return type("Voce", (), {"CurrentName": self.names[i]})()


class Combo(Element):
    def __init__(self, selection=None, **values):
        super().__init__(kind=50003, name="Mostra schede", **values)
        self.selection = selection

    def GetCurrentPattern(self, pid):
        return self.selection if pid == 10001 else None


def _with_focus_on(events, monkeypatch, element):
    fake = type("Uia", (), {"GetFocusedElementBuildCache": lambda self, c: element})()
    monkeypatch.setattr(events, "uia", lambda: fake)


def test_a_combo_without_a_value_takes_the_chosen_voice(events, monkeypatch):
    _with_focus_on(events, monkeypatch, Combo(Selection("3 schede più recenti")))
    d = events.focus_now()
    assert (d["ha_valore"], d["valore"]) == (True, "3 schede più recenti")


def test_a_combo_with_its_value_stays_as_it_is(events, monkeypatch):
    _with_focus_on(events, monkeypatch, Combo(Selection("altro"), ha_valore=True, value="Home"))
    assert events.focus_now()["valore"] == "Home"


def test_a_combo_with_nothing_chosen_does_not_invent_a_value(events, monkeypatch):
    _with_focus_on(events, monkeypatch, Combo(Selection()))
    assert not events.focus_now()["ha_valore"]
    _with_focus_on(events, monkeypatch, Combo(None))
    assert not events.focus_now()["ha_valore"]


# --- open lists (Qt 5 dropdowns): the item is only in the focus event ---

class Speaker(Element):
    """A fake list item that arrived with an event: it also says whether it still has the focus."""

    def __init__(self, in_focus=True, **values):
        super().__init__(kind=50007, **values)
        self.CurrentHasKeyboardFocus = in_focus


def test_with_the_dropdown_open_the_event_voice_counts(events, monkeypatch):
    _with_focus_on(events, monkeypatch, Combo(None, ha_valore=True, value="Se minimizzato"))
    events.mark_focus(Speaker(name="Sempre"), 100)
    d = events.focus_now()
    assert (d["tipo"], d["nome"]) == (50007, "Sempre")


def test_dropdown_closed_the_old_voice_no_longer_counts(events, monkeypatch):
    _with_focus_on(events, monkeypatch, Combo(None, ha_valore=True, value="Se minimizzato"))
    events.mark_focus(Speaker(in_focus=False, name="Sempre"), 100)
    assert events.focus_now()["tipo"] == 50003


def test_the_voice_of_another_window_does_not_count(events, monkeypatch):
    _with_focus_on(events, monkeypatch, Combo(None, ha_valore=True, value="Se minimizzato"))
    events.mark_focus(Speaker(name="Sempre"), 200)
    assert events.focus_now()["tipo"] == 50003


# --- LibreOffice Writer: Windows answers with the window, the paragraph is in the event and in the classic text ---

class Paragraph(Element):
    def __init__(self, text, in_focus=True):
        super().__init__(kind=50025, name="", rid=(42, 1, 7))
        self.CurrentHasKeyboardFocus = in_focus
        self.text = text

    def GetCurrentPropertyValue(self, pid):
        return self.text if pid == 30093 else None


def test_the_writer_paragraph_is_read_from_the_classic_text(events, monkeypatch):
    _with_focus_on(events, monkeypatch, Element(kind=50032, name="Senza nome 1 — LibreOffice Writer"))
    events.mark_focus(Paragraph("seconda  riga"), 100)
    d = events.focus_now()
    assert (d["tipo"], d["nome"], d.get("paragrafo")) == (50025, "seconda riga", True)


def test_a_paragraph_that_no_longer_has_the_focus_does_not_count(events, monkeypatch):
    _with_focus_on(events, monkeypatch, Element(kind=50032, name="Senza nome 1 — LibreOffice Writer"))
    events.mark_focus(Paragraph("seconda riga", in_focus=False), 100)
    assert events.focus_now()["tipo"] == 50032


# --- activating an element that opens and closes (a "Details" button in a web page) ---

class OpensAndCloses:
    """A fake element that exposes only "expand and collapse"."""

    def __init__(self, opened):
        self.CurrentExpandCollapseState = int(opened)
        self.done = []

    def GetCurrentPattern(self, pid):
        return self if pid == 10005 else None

    def QueryInterface(self, ui):
        return self

    def Expand(self):
        self.done.append("espandi")

    def Collapse(self):
        self.done.append("comprimi")


def test_activating_a_closed_element_opens_it(events):
    el = OpensAndCloses(opened=False)
    assert events.activate(el) and el.done == ["espandi"]


def test_activating_an_open_element_closes_it(events):
    el = OpensAndCloses(opened=True)
    assert events.activate(el) and el.done == ["comprimi"]


class Listing(Element):
    """A list holding the given items (only FindFirst on the descendants is asked)."""

    def __init__(self, items, **values):
        super().__init__(kind=50008, **values)
        self.items = items

    def FindFirst(self, scope, condition):
        assert scope == 4  # the descendants: items may be inside groups
        return self.items[0] if self.items else None


class _Conditions:
    """Just enough of UI Automation to build the conditions (they are not looked at by the fake list)."""

    def CreatePropertyCondition(self, pid, value):
        return (pid, value)

    def CreateOrCondition(self, a, b):
        return ("or", a, b)


def test_a_list_without_items_is_empty(events, monkeypatch):
    monkeypatch.setattr(events, "uia", lambda: _Conditions())
    assert events._without_items(Listing([]), (50007,))
    assert not events._without_items(Listing([Element(kind=50007, name="(Predefinito)")]), (50007,))


def test_when_the_list_cannot_be_asked_it_is_not_said_empty(events):
    class Broken(Element):
        def FindFirst(self, scope, condition):
            raise OSError("app gone")

    assert not events._without_items(Broken(kind=50008), (50007,))


class Toolbar(Element):
    """A classic toolbar with the given children (Volume Mixer: one button per bar)."""

    def __init__(self, children, **values):
        super().__init__(kind=50021, class_name="ToolbarWindow32", **values)
        self.children = children

    def FindAllBuildCache(self, scope, condition, cache):
        assert scope == 2
        children = self.children
        return type("Found", (), {"Length": len(children), "GetElement": lambda self, i: children[i]})()


def _focus_on(events, monkeypatch, element):
    fake = type("Uia", (), {"GetFocusedElementBuildCache": lambda self, c: element,
                            "CreateTrueCondition": lambda self: True})()
    monkeypatch.setattr(events, "uia", lambda: fake)


def test_a_toolbar_with_one_button_says_the_button(events, monkeypatch):
    button = Element(kind=50000, name="Riattiva audio Altoparlante")
    _focus_on(events, monkeypatch, Toolbar([button], name="Disattiva audio Altoparlante"))
    d = events.focus_now()
    assert (d["tipo"], d["nome"]) == (50000, "Riattiva audio Altoparlante")


def test_a_toolbar_with_several_buttons_stays_the_toolbar(events, monkeypatch):
    buttons = [Element(kind=50000, name="Grassetto"), Element(kind=50000, name="Corsivo")]
    _focus_on(events, monkeypatch, Toolbar(buttons, name="Formattazione"))
    assert events.focus_now()["tipo"] == 50021
