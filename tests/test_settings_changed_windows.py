# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove delle impostazioni cambiate dal lettore (rotore, tasti) con l'interfaccia aperta (Qt offscreen):
serve Windows, perché overlay.py carica user32.

Si lanciano su Windows (python -m pytest tests/test_settings_changed_windows.py); altrove si saltano.
"""

import os
import sys
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp():
    overlay = pytest.importorskip("grillo.overlay")
    return overlay.app()


@pytest.fixture
def window(qapp, settings_tmp):
    from grillo.ui.settings_window import SettingsWindow

    ui = SimpleNamespace(pid={}, send=lambda a, m: None, say=lambda text, raw=False: None,
                         settings_changed=lambda keys: [])
    w = SettingsWindow(ui)
    w.show()
    yield w
    w.close()
    w.deleteLater()


def test_the_reader_message_reaches_the_ui(qapp):
    from grillo.ui import Interface

    calls = []
    fake = SimpleNamespace(overlay=None, settings_from_outside=calls.append)
    Interface._message(fake, {"t": "impostazioni_cambiate", "chiavi": ["lettore.velocita"]}, b"")
    assert calls == [["lettore.velocita"]]


def test_the_open_window_shows_the_reader_value_and_does_not_rewrite_it(window, settings_tmp):
    from grillo import settings
    from grillo.ui import Interface

    core = settings._open()                  # l'altro processo, sullo stesso file
    core.set("lettore.velocita", 5)          # dal rotore
    core.set("tastiera.eco_caratteri", False)
    Interface.settings_from_outside(SimpleNamespace(_windows={"impostazioni": window}),
                                      ["lettore.velocita", "tastiera.eco_caratteri"])
    assert settings_tmp.value("lettore.velocita") == 5
    assert window.controls["lettore.velocita"].value() == 5
    assert window.controls["tastiera.eco_caratteri"].isChecked() is False
    window.applica()
    assert settings._open().value("lettore.velocita") == 5


def test_without_an_open_window_it_just_rereads(qapp, settings_tmp):
    from grillo import settings
    from grillo.ui import Interface

    settings._open().set("lettore.volume", 60)
    Interface.settings_from_outside(SimpleNamespace(_windows={}), ["lettore.volume"])
    assert settings_tmp.value("lettore.volume") == 60
