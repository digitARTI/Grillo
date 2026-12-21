# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Which UI Automation action the assistant's click uses (screen._click): an item is selected, like a mouse
click, not opened like a double click. They need Windows (comtypes); elsewhere they are skipped."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


class Element:
    """A fake UI Automation element with the given patterns; it records the action done."""

    def __init__(self, *patterns):
        self.patterns, self.done = set(patterns), []

    def GetCurrentPattern(self, pid):
        if pid not in self.patterns:
            return None
        element = self

        class Pattern:
            def QueryInterface(self, iface):
                return self

            def __getattr__(self, action):
                return lambda: element.done.append(action)

        return Pattern()


@pytest.fixture
def screen():
    import comtypes.client

    from grillo import screen

    # In Grillo, finding the control has already generated the UI Automation interfaces: here nobody has, in a new .venv.
    comtypes.client.GetModule("UIAutomationCore.dll")
    return screen


def control(screen, kind, element):
    return screen.Control(id=1, kind=kind, name="Accesso dati utente", rect=(0, 0, 10, 10), element=element)


@pytest.mark.parametrize("kind", ["voce", "riga", "scheda"])
def test_an_item_is_selected_not_opened(screen, kind):
    el = Element(screen._INVOKE, screen._SELECT)
    assert screen._click(control(screen, kind, el)) == "uia"
    assert el.done == ["Select"]


def test_an_item_that_can_only_be_invoked_is_invoked(screen):
    el = Element(screen._INVOKE)
    screen._click(control(screen, "voce", el))
    assert el.done == ["Invoke"]


def test_a_button_is_still_invoked(screen):
    el = Element(screen._INVOKE, screen._SELECT)
    screen._click(control(screen, "pulsante", el))
    assert el.done == ["Invoke"]


def snapshot(screen, controls=(), texts=()):
    out = [screen.Control(id=i, kind=k, name=n, rect=(0, 0, 10, 10), element=None) for i, (k, n) in enumerate(controls)]
    return screen.Snapshot(1, "Strumento di diagnostica DirectX", (0, 0, 400, 200), out, "", list(texts))


TITLE_BAR = [("pulsante", "Riduci a icona Cattura e annota"), ("pulsante", "Ingrandisci Cattura e annota"),
             ("pulsante", "Chiudi Cattura e annota")]


def test_a_small_dialog_with_its_message_is_read_by_ui_automation(screen):
    snap = snapshot(screen, [("pulsante", "Sì"), ("pulsante", "No")],
                    ["Strumento di diagnostica DirectX", "Verificare che i driver siano dotati di firma digitale?"])
    assert screen._has_a_sentence(snap)


def test_a_button_that_says_what_it_does_counts(screen):
    snap = snapshot(screen, [*TITLE_BAR, ("pulsante", "Fai clic per riprovare a caricare i suggerimenti")])
    assert screen._has_a_sentence(snap)


def test_the_title_bar_and_the_title_alone_do_not_count(screen):
    snap = snapshot(screen, [*TITLE_BAR, ("pulsante", "OK")], ["Strumento di diagnostica DirectX"])
    assert not screen._has_a_sentence(snap)


def failing(screen, code):
    """A button whose Invoke acts and then answers with an error; it could also be toggled."""
    import _ctypes

    class Acts(Element):
        def GetCurrentPattern(self, pid):
            pattern = super().GetCurrentPattern(pid)
            if pattern is None or pid != screen._INVOKE:
                return pattern
            element = self

            class Invoke:
                def QueryInterface(self, iface):
                    return self

                def Invoke(self):
                    element.done.append("Invoke")
                    raise _ctypes.COMError(code, "", (None,) * 5)

            return Invoke()

    return Acts(screen._INVOKE, screen._TOGGLE)


def test_a_press_that_ran_out_of_time_is_not_repeated_another_way(screen):
    el = failing(screen, -2146233083)  # UIA_E_TIMEOUT: a button that opens a dialog answers when that closes
    assert screen._click(control(screen, "pulsante", el)) == "uia"
    assert el.done == ["Invoke"]


def test_a_press_that_was_refused_tries_the_next_way(screen):
    el = failing(screen, -2147467259)  # E_FAIL
    assert screen._click(control(screen, "pulsante", el)) == "uia"
    assert el.done == ["Invoke", "Toggle"]


def test_the_questions_of_the_assistant_have_a_time_limit(screen):
    import comtypes.gen.UIAutomationClient as U

    uia = screen._uia().QueryInterface(U.IUIAutomation2)
    assert uia.ConnectionTimeout == screen.CONNECTION_WAIT and uia.TransactionTimeout == screen.QUESTION_WAIT


def test_the_state_of_a_check_box_is_read(screen):
    """A real window with a check box: its state is in the reading, and changes with it."""
    import ctypes

    import win32con
    import win32gui

    top = win32gui.CreateWindow("STATIC", "Grillo states", win32con.WS_OVERLAPPEDWINDOW | win32con.WS_VISIBLE,
                                50, 50, 300, 200, 0, 0, 0, None)
    try:
        box = win32gui.CreateWindow("BUTTON", "Ricordami", win32con.WS_CHILD | win32con.WS_VISIBLE
                                    | win32con.BS_AUTOCHECKBOX, 10, 10, 150, 30, top, 0, 0, None)
        ctypes.windll.user32.SendMessageW(box, 0x00F1, 1, 0)  # BM_SETCHECK
        assert [c.state for c in screen.capture(top).controls if c.name == "Ricordami"] == ["checked"]
        ctypes.windll.user32.SendMessageW(box, 0x00F1, 0, 0)
        assert [c.state for c in screen.capture(top).controls if c.name == "Ricordami"] == ["not checked"]
    finally:
        win32gui.DestroyWindow(top)
