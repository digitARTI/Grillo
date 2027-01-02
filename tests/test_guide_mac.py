# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The first-start wizard on the Mac (Qt offscreen): the voice page with Piper and Apple voices, no Grillo key page
when only one key works, no "Start with Windows" page but that of the app, and the assistant text without Windows. Skipped on Windows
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


@pytest.mark.parametrize("start", [True, False])
def test_the_app_has_the_page_of_the_start_and_applies_it(guide, settings_tmp, monkeypatch, start):
    """The same page as on Windows. Applied even where nothing was changed: no installer has done it before."""
    from grillo.mac import app_install

    monkeypatch.setattr(app_install, "is_app", lambda root=None: True)
    w = guide()
    assert "Start with the Mac" in _titles(w) and "Start with Windows" not in _titles(w)
    assert w.avvio.isChecked() and w.aggiorna.isChecked()
    w.avvio.setChecked(start)
    w.aggiorna.setChecked(False)
    told = []
    monkeypatch.setattr(w.ui, "settings_changed", lambda keys: told.extend(keys) or [])
    w.accept()
    assert "general.start_with_windows" in told
    assert settings_tmp.value("general.start_with_windows") is start and settings_tmp.value("updates.mode") == "off"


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


@pytest.fixture
def downloads(monkeypatch):
    """The models that are missing, and what the guide sends to the supervisor when it ends."""
    from grillo import model_fetch

    lacking = {"whisper", "kokoro"}
    monkeypatch.setattr(model_fetch, "missing", lambda items: [i for i in items if i in lacking])
    return lacking


def _finish(w, monkeypatch):
    sent = []
    monkeypatch.setattr(w.ui, "send", lambda to, message: sent.append((to, message["t"])))
    w.accept()
    return sent


@pytest.fixture
def on_from_the_start(monkeypatch):
    """The assistant on by default, whatever the default of this version is."""
    import dataclasses

    from grillo import settings

    key = "general.start_assistant"
    monkeypatch.setitem(settings.SCHEMA, key, dataclasses.replace(settings.SCHEMA[key], default=True))


def test_the_first_guide_asks_for_the_models_of_the_assistant(guide, settings_tmp, monkeypatch, downloads, on_from_the_start):
    """With the assistant on from the start, leaving the box ticked is the request, and it says how much."""
    from grillo import model_fetch
    from grillo.i18n import _

    w = guide()
    mb = model_fetch.megabytes(["whisper", "kokoro"])
    assert w.assistant.isChecked()
    assert w.assistant.text() == _("Use the &assistant too (it downloads about {mb} megabytes)").format(mb=mb)
    assert _finish(w, monkeypatch) == [("supervisore", "scarica_modelli")]


def test_no_models_asked_with_the_box_cleared(guide, settings_tmp, monkeypatch, downloads):
    w = guide()
    w.assistant.setChecked(False)
    assert _finish(w, monkeypatch) == []


def test_the_guide_opened_again_asks_for_nothing(guide, settings_tmp, monkeypatch, downloads, on_from_the_start):
    from grillo.i18n import _

    settings_tmp.set("general.first_start_done", True)
    w = guide()
    assert w.assistant.text() == _("Use the &assistant too")
    assert _finish(w, monkeypatch) == []


def test_with_the_models_there_the_guide_says_no_megabytes(guide, settings_tmp, monkeypatch, downloads):
    from grillo.i18n import _

    downloads.clear()
    w = guide()
    assert w.assistant.text() == _("Use the &assistant too") and _finish(w, monkeypatch) == []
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
                                                       close=lambda: None, _can_save=lambda: True))
    assert settings_tmp.origin("reader.rate") == "predefinita"
    again = settings._open()
    first_run.prepare(again)
    assert again.value("general.start_assistant") is False


@pytest.fixture
def not_read(qapp, settings_tmp, busy, monkeypatch):
    """The settings file does not open; the warnings shown to the person."""
    from PySide6.QtWidgets import QMessageBox

    from grillo import settings

    settings_tmp.user_file.write_text('{"version": 2, "values": {"reader.volume": 50}}', encoding="utf-8")
    busy(settings_tmp.user_file)
    monkeypatch.setattr(settings, "SETTINGS", settings._open())
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text, *a: warnings.append(text))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    return SimpleNamespace(warnings=warnings, file=settings_tmp.user_file, text=lambda: str(settings.Unreadable()))


def test_the_guide_says_that_it_did_not_save_and_stays_open(guide, not_read, busy):
    w = guide()
    w.show()
    w.accept()
    assert not_read.warnings == [not_read.text()] and w.isVisible()
    busy(None)
    assert "first_start_done" not in not_read.file.read_text(encoding="utf-8")
    w.accept()
    saved = not_read.file.read_text(encoding="utf-8")
    assert not w.isVisible() and "first_start_done" in saved and '"reader.volume": 50' in saved


@pytest.mark.parametrize("what", ["impostazioni", "guida"])
def test_no_window_with_the_defaults_in_place_of_the_choices(not_read, busy, monkeypatch, what):
    """Opened then, its Apply would save the defaults it shows once the file can be read again."""
    import grillo.ui as ui
    from grillo.ui import guide as guide_module, settings_window

    said, opened = [], []
    monkeypatch.setattr(ui, "ask", lambda title, text, question=True: said.append(text))
    monkeypatch.setattr(ui, "bring_to_front", lambda w: None)
    monkeypatch.setattr(settings_window, "SettingsWindow", lambda u: opened.append(u))
    monkeypatch.setattr(guide_module, "Guide", lambda u: opened.append(u))
    self = SimpleNamespace(_windows={})
    ui.Interface.open_(self, what)
    assert said == [not_read.text()] and not opened
    busy(None)
    ui.Interface.open_(self, what)
    assert opened == [self]


def test_the_settings_window_says_once_that_it_did_not_save(not_read, busy, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    from grillo.ui.settings_window import SettingsWindow

    closed = []
    ui = SimpleNamespace(settings_changed=lambda keys: [], say=lambda *a, **k: None)
    window = SimpleNamespace(ui=ui, close=lambda: closed.append(1), delete=set(), _models_to_download=set, restarted=[],
                             _can_save=lambda: SettingsWindow._can_save(window),
                             controls={k: SimpleNamespace(property=lambda name: False) for k in ("reader.rate", "reader.volume")},
                             _value=lambda key: 7 if key == "reader.rate" else 70)
    assert SettingsWindow.applica(window) is False
    assert not_read.warnings == [not_read.text()]
    other = tmp_path / "other.json"
    other.write_text('{"version": 2, "values": {"reader.rate": 4, "reader.volume": 60}}', encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(other), ""))
    SettingsWindow._import(window)
    SettingsWindow._restore_everything(window)
    assert not_read.warnings == [not_read.text()] * 3 and not closed
    busy(None)
    assert '"reader.volume": 50' in not_read.file.read_text(encoding="utf-8")
