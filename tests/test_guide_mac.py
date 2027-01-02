# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The first-start wizard on the Mac (Qt offscreen): the voice page with Piper and Apple voices, no Grillo key page
when only one key works, no "Start with Windows" page, and the assistant text without Windows. Skipped on Windows
(test_guide_windows.py covers it there)."""

import os
import sys
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the Mac wizard")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

APPLE = [{"id": "com.apple.voice.premium.it-IT.Alice", "nome": "Alice", "lingua": "it-IT"},
         {"id": "com.apple.voice.compact.it-IT.Luca", "nome": "Luca", "lingua": "it-IT"}]
PIPER = ["it_IT-paola-medium", "it_IT-riccardo-x_low"]


@pytest.fixture(scope="module")
def qapp():
    widgets = pytest.importorskip("PySide6.QtWidgets")
    return widgets.QApplication.instance() or widgets.QApplication([])


@pytest.fixture
def guide(qapp, settings_tmp, monkeypatch):
    """Opens the wizard in English, with two Apple voices, two Piper voices on the disk and no model."""
    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(query_devices=lambda: [], query_hostapis=lambda: []))
    from grillo import i18n, model_files, voices
    from grillo.mac import apple_voice

    monkeypatch.setattr(apple_voice, "listing", lambda code: list(APPLE))
    monkeypatch.setattr(voices, "piper_present", lambda folder: list(PIPER))
    monkeypatch.setattr(model_files, "find", lambda group: None)
    i18n.set_language("en")
    open_windows, changed = [], []

    def open_():
        from grillo.ui.guide import Guide

        ui = SimpleNamespace(pid={}, send=lambda a, m: None, say=lambda text, **k: None,
                             settings_changed=lambda keys: changed.extend(keys) or [], changed=changed)
        w = Guide(ui)
        open_windows.append(w)
        return w

    yield open_
    for w in open_windows:
        w.close()
        w.deleteLater()
    i18n.set_language("it")


def _titles(w):
    return [w.page(i).title() for i in w.pageIds()]


def _rows(w):
    return [w.voice.item(i).text() for i in range(w.voice.count())]


def test_mac_voice_page_lists_piper_and_apple(guide):
    from grillo.i18n import _

    w = guide()
    page = w.page(w.pageIds()[1])
    assert page.title() == _("Grillo's voice")
    assert page.text == _("Choose the voice Grillo speaks with: move with the arrows and Grillo reads their names. "
                          "Other voices are in the settings: Grillo menu, Settings, Reader voice.")
    names = _rows(w)
    assert any(n.endswith("(Piper)") for n in names) and "Alice (Apple)" in names and "Luca (Apple)" in names
    assert w.voice.currentItem().text().endswith("(Piper)")   # the engine of the Mac by default


def test_choosing_an_apple_voice_saves_engine_and_voice(guide, settings_tmp):
    w = guide()
    w.voice.setCurrentRow(_rows(w).index("Luca (Apple)"))
    w.accept()
    assert settings_tmp.value("reader.engine") == "apple"
    assert settings_tmp.value("reader.voice_apple") == "com.apple.voice.compact.it-IT.Luca"
    assert {"reader.engine", "reader.voice_apple"} <= set(w.ui.changed)


def test_choosing_a_piper_voice_saves_engine_and_voice(guide, settings_tmp):
    w = guide()
    row = next(i for i, n in enumerate(_rows(w)) if n.endswith("(Piper)") and i != w.voice.currentRow())
    w.voice.setCurrentRow(row)
    w.accept()
    assert settings_tmp.value("reader.engine") == "piper"
    assert settings_tmp.value("reader.voice_piper") in PIPER


def test_keeping_the_voice_shown_changes_nothing(guide, settings_tmp):
    w = guide()
    w.accept()
    assert settings_tmp.origin("reader.engine") == "predefinita"
    assert settings_tmp.value("reader.voice_apple") == ""


def test_no_voice_page_when_the_voice_was_chosen(guide, settings_tmp):
    from grillo.i18n import _

    settings_tmp.set("reader.engine", "apple")
    w = guide()
    assert w.voice is None
    assert _("Grillo's voice") not in _titles(w)


def test_no_grillo_key_page_with_one_choice(guide, settings_tmp):
    from grillo.i18n import _

    w = guide()
    assert _("The Grillo key") not in _titles(w)
    assert w.key is None
    w.accept()
    assert settings_tmp.value("keyboard.grillo_key") == "capslock"


def test_no_start_with_windows_page_on_mac(guide, settings_tmp):
    from grillo.i18n import _

    w = guide()
    assert _("Start with Windows") not in _titles(w)
    before = settings_tmp.value("updates.mode")
    w.accept()
    assert settings_tmp.value("updates.mode") == before


def test_assistant_text_does_not_name_windows_on_mac(guide):
    w = guide()
    page = next(w.page(i) for i in w.pageIds() if w.page(i).title() == "The assistant")
    assert "credentials of your user" in page.text
    assert "Windows" not in page.text


def test_apple_row_shown_without_piper_voices_is_saved_when_left_selected(guide, settings_tmp, monkeypatch):
    from grillo import voices

    monkeypatch.setattr(voices, "piper_present", lambda folder: [])
    w = guide()
    assert _rows(w) == ["Alice (Apple)", "Luca (Apple)"]
    w.accept()
    assert settings_tmp.value("reader.engine") == "apple"
    assert settings_tmp.value("reader.voice_apple") == APPLE[0]["id"]


def test_the_assistant_waits_to_be_asked(guide, settings_tmp):
    """As on Windows: the box is off, and finishing the guide as it is leaves Grillo a screen reader."""
    w = guide()
    assert not w.assistant.isChecked()
    w.accept()
    assert settings_tmp.value("general.start_assistant") is False and "general.start_assistant" not in w.ui.changed


def test_the_box_turns_the_assistant_on(guide, settings_tmp):
    w = guide()
    w.assistant.setChecked(True)
    w.accept()
    assert settings_tmp.value("general.start_assistant") is True and "general.start_assistant" in w.ui.changed


def test_going_back_to_the_defaults_does_not_turn_the_assistant_on(qapp, settings_tmp, monkeypatch, tmp_path):
    """«Restore the defaults», then the next start: who had used the assistant before does not find it on again."""
    from PySide6.QtWidgets import QMessageBox

    from grillo import first_run, install_mode, settings
    from grillo.ui.settings_window import SettingsWindow

    monkeypatch.setattr(install_mode, "data_dir", lambda root=None: tmp_path)
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "assistant.log").touch()
    first_run.prepare(settings_tmp)
    assert settings_tmp.value("general.start_assistant") is True
    settings_tmp.set("reader.rate", 3)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    SettingsWindow._restore_everything(SimpleNamespace(ui=SimpleNamespace(settings_changed=lambda keys: []),
                                                       close=lambda: None))
    assert settings_tmp.origin("reader.rate") == "predefinita"
    again = settings._open()
    first_run.prepare(again)
    assert again.value("general.start_assistant") is False
