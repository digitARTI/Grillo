# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of settings changed by the Reader (rotor, keys) with the interface open (Qt offscreen):
Windows is required, because overlay.py loads user32.

Run them on Windows (python -m pytest tests/test_settings_changed_windows.py); elsewhere they are skipped.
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
    Interface._message(fake, {"t": "impostazioni_cambiate", "chiavi": ["reader.rate"]}, b"")
    assert calls == [["reader.rate"]]


def test_the_open_window_shows_the_reader_value_and_does_not_rewrite_it(window, settings_tmp):
    from grillo import settings
    from grillo.ui import Interface

    core = settings._open()                  # the other process, on the same file
    core.set("reader.rate", 5)          # from the rotor
    core.set("keyboard.echo_characters", False)
    Interface.settings_from_outside(SimpleNamespace(_windows={"impostazioni": window}),
                                      ["reader.rate", "keyboard.echo_characters"])
    assert settings_tmp.value("reader.rate") == 5
    assert window.controls["reader.rate"].value() == 5
    assert window.controls["keyboard.echo_characters"].isChecked() is False
    window.applica()
    assert settings._open().value("reader.rate") == 5


def test_without_an_open_window_it_just_rereads(qapp, settings_tmp):
    from grillo import settings
    from grillo.ui import Interface

    settings._open().set("reader.volume", 60)
    Interface.settings_from_outside(SimpleNamespace(_windows={}), ["reader.volume"])
    assert settings_tmp.value("reader.volume") == 60
