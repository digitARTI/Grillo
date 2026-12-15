# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The settings window in Italian and in English (Qt offscreen): labels, buttons, choices and the
Piper voice rows. Needs Windows (overlay.py loads user32) and PySide6; skipped elsewhere."""

import os
import sys
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp():
    pytest.importorskip("PySide6")
    overlay = pytest.importorskip("grillo.overlay")
    return overlay.app()


@pytest.fixture
def open_(qapp, settings_tmp):
    from grillo import i18n
    from grillo.ui.settings_window import SettingsWindow

    open_apps = []

    def open_(language: str):
        i18n.set_language(language)
        ui = SimpleNamespace(pid={}, send=lambda a, m: None, say=lambda text, raw=False: None,
                             settings_changed=lambda keys: [])
        w = SettingsWindow(ui)
        open_apps.append(w)
        return w

    yield open_
    i18n.set_language("it")
    for w in open_apps:
        w.close()
        w.deleteLater()


def _choices(combo):
    return [(combo.itemText(i), combo.itemData(i)) for i in range(combo.count())]


@pytest.mark.parametrize("language, expected", [
    ("it", {"titolo": "Impostazioni di Grillo", "categoria": "Generale", "lettore": "Avvia il lettore di schermo",
            "annulla": "Annulla", "automatica": "Automatica (lingua di Windows)"}),
    ("en", {"titolo": "Grillo settings", "categoria": "General", "lettore": "Start the screen reader",
            "annulla": "Cancel", "automatica": "Automatic (Windows language)"}),
])
def test_texts_in_the_grillo_language(open_, language, expected):
    from PySide6.QtWidgets import QDialogButtonBox

    w = open_(language)
    assert w.windowTitle() == expected["titolo"]
    assert w.categories.item(0).text() == expected["categoria"]
    assert w.controls["general.start_reader"].text() == expected["lettore"]
    assert w.controls["general.start_reader"].accessibleName() == expected["lettore"]
    buttons = w.findChild(QDialogButtonBox)
    assert buttons.button(QDialogButtonBox.Cancel).text() == expected["annulla"]
    assert buttons.button(QDialogButtonBox.Ok).text() == "OK"
    # "English" and "Italiano" stay in their own language; the saved values do not change.
    assert _choices(w.controls["general.language"]) == [(expected["automatica"], "auto"), ("English", "en"),
                                                         ("Italiano", "it")]


@pytest.mark.parametrize("registered", [True, False])
def test_the_secure_desktop_switch_only_where_windows_knows_grillo(open_, monkeypatch, registered):
    """The all-users install with its key in the registry: one updated with the code only has no key."""
    from grillo import ease_of_access

    monkeypatch.setattr(ease_of_access, "registered_here", lambda root: registered)
    w = open_("en")
    assert ("reader.secure_desktop" in w.controls) is registered
    assert "general.start_reader" in w.controls


@pytest.mark.parametrize("language, before", [
    ("it", "Come la voce Piper dell'assistente (xx_XX-nessuna-low)"),
    ("en", "Same voice as the assistant (xx_XX-nessuna-low)"),
])
def test_piper_assistant_voice_without_it_not_installed(open_, settings_tmp, language, before):
    """The assistant voice that is not on the PC is said by its name, without "(non installata)", in both
    languages: the name comes from the voice, not from stripping the text off the list row."""
    settings_tmp.set("assistant.voice_piper", "xx_XX-nessuna-low")
    w = open_(language)
    lines = _choices(w.controls["reader.voice_piper"])
    assert lines[0] == (before, "")
    # In the assistant's list the same voice does have the mark, for whoever chooses it.
    assistant = dict((d, t) for t, d in _choices(w.controls["assistant.voice_piper"]))
    assert assistant["xx_XX-nessuna-low"] != "xx_XX-nessuna-low"
