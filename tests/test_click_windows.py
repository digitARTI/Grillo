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
