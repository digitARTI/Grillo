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
            "annulla": "Annulla", "automatica": "Automatica (lingua del sistema)"}),
    ("en", {"titolo": "Grillo settings", "categoria": "General", "lettore": "Start the screen reader",
            "annulla": "Cancel", "automatica": "Automatic (system language)"}),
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


@pytest.fixture
def nothing_on_the_disk(monkeypatch, tmp_path):
    from grillo import download_voices, install_mode, model_files

    monkeypatch.setattr(model_files, "find", lambda group: None)
    monkeypatch.setattr(download_voices, "present", lambda voice, where: False)
    monkeypatch.setattr(install_mode, "data_dir", lambda root=None: tmp_path)


@pytest.fixture
def answer(monkeypatch):
    """QMessageBox.question answered by the test: the questions asked, with their default button."""
    from PySide6.QtWidgets import QMessageBox

    state = SimpleNamespace(asked=[], reply=QMessageBox.No)

    def question(parent, title, text, buttons=None, default=None):
        state.asked.append((title, text, default))
        return state.reply

    monkeypatch.setattr(QMessageBox, "question", staticmethod(question))
    return state


def _window(open_, changed):
    w = open_("en")
    w.ui.settings_changed = lambda keys: changed.extend(keys) or []
    return w


def test_turning_the_assistant_on_in_the_settings_asks_first(open_, settings_tmp, nothing_on_the_disk, answer):
    from PySide6.QtWidgets import QMessageBox

    from grillo import model_fetch
    from grillo.i18n import _

    changed = []
    w = _window(open_, changed)
    box = w.controls["general.start_assistant"]
    assert not box.isChecked()
    box.setChecked(True)
    w.applica()
    mb = model_fetch.megabytes(["whisper", "decisore", "classificatore"])
    assert [(t, d) for t, __, d in answer.asked] == [(_("Models to download"), QMessageBox.No)]
    assert f" {mb} " in answer.asked[0][1]
    # No: off on the screen too, not saved, nothing said to the others (the supervisor would download).
    assert not box.isChecked()
    assert settings_tmp.value("general.start_assistant") is False and changed == []

    answer.reply = QMessageBox.Yes
    box.setChecked(True)
    w.applica()
    assert settings_tmp.value("general.start_assistant") is True and changed == ["general.start_assistant"]


def test_without_grillo_running_yes_asks_for_the_next_start(open_, settings_tmp, nothing_on_the_disk, answer,
                                                           tmp_path):
    """--settings with Grillo closed: nobody would download now. The question says the download starts with Grillo,
    and Yes leaves the request where Grillo reads it at its start."""
    from PySide6.QtWidgets import QMessageBox

    from grillo import model_fetch
    from grillo.ui import _SettingsOnly

    w = open_("en")
    w.ui = _SettingsOnly()
    answer.reply = QMessageBox.Yes
    w.controls["general.start_assistant"].setChecked(True)
    w.applica()
    assert len(answer.asked) == 1 and "when Grillo starts" in answer.asked[0][1]
    assert settings_tmp.value("general.start_assistant") is True
    assert model_fetch.requested() == ["whisper", "decisore", "classificatore"]
    assert (tmp_path / "modelli" / model_fetch.REQUEST).is_file()


def test_with_grillo_running_no_request_is_written(open_, settings_tmp, nothing_on_the_disk, answer, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    w = _window(open_, [])
    answer.reply = QMessageBox.Yes
    w.controls["general.start_assistant"].setChecked(True)
    w.applica()
    assert "when Grillo starts" not in answer.asked[0][1]
    assert not (tmp_path / "modelli").exists()   # the supervisor asks for it, as it hears the change


def test_a_piper_voice_is_one_question_with_its_megabytes(open_, settings_tmp, nothing_on_the_disk, answer):
    from grillo import download_voices, model_fetch

    changed = []
    w = _window(open_, changed)
    w.controls["reader.engine"].setCurrentIndex(w.controls["reader.engine"].findData("piper"))
    voice = w.controls["reader.voice_piper"]
    name = next(voice.itemData(i) for i in range(voice.count()) if voice.itemData(i))
    voice.setCurrentIndex(voice.findData(name))
    w.applica()
    assert len(answer.asked) == 1
    assert f" {model_fetch.megabytes(['piper:' + name])} " in answer.asked[0][1]
    assert download_voices.from_catalog(name) is not None
    assert w.controls["reader.engine"].currentData() == "onecore" and voice.currentData() == ""
    assert changed == []


def test_a_change_that_downloads_nothing_asks_nothing(open_, settings_tmp, nothing_on_the_disk, answer):
    changed = []
    w = _window(open_, changed)
    w.controls["reader.engine"].setCurrentIndex(w.controls["reader.engine"].findData("sapi5"))
    w.applica()
    assert answer.asked == [] and changed == ["reader.engine"]


@pytest.mark.parametrize("language, row", [("it", "Scarica i modelli mancanti"), ("en", "Download the missing models")])
def test_the_menu_says_what_is_missing_and_asks(qapp, settings_tmp, nothing_on_the_disk, monkeypatch, language, row):
    from grillo import i18n, model_fetch
    from grillo import ui as module
    from grillo.i18n import _
    from grillo.ui.windows import MenuGrillo

    i18n.set_language(language)
    keys = [k for k, __ in module.MENU_ITEMS]
    assert keys.index("modelli") == keys.index("aggiorna") - 1
    assert dict(module.MENU_ITEMS)["modelli"] == "Download the &missing models…"
    sent, asked = [], []
    fake = SimpleNamespace(send=lambda a, m: sent.append((a, m)), say=lambda text, **k: None)
    fake._missing_models = lambda: module.Interface._missing_models(fake)
    menu = MenuGrillo(fake)
    assert row in [menu.listing.item(i).text() for i in range(menu.listing.count())]
    menu.close()

    def ask(title, text, question=True):
        asked.append((title, text, question))
        return True

    monkeypatch.setattr(module, "ask", ask)
    module.Interface.open_(fake, "modelli")   # nothing is missing: it says so and sends nothing
    assert asked == [(_("Download the missing models"), _("Nothing is missing: your settings have what they need."),
                      False)] and sent == []

    asked.clear()
    settings_tmp.set("general.start_assistant", True)
    module.Interface.open_(fake, "modelli")
    mb = model_fetch.megabytes(["whisper", "decisore", "classificatore"])
    assert len(asked) == 1 and asked[0][2] is True and f" {mb} " in asked[0][1]
    assert sent == [("supervisore", {"t": "scarica_modelli"})]
    i18n.set_language("it")


@pytest.mark.parametrize("own", ("", "en_US-mine-medium"))  # the default voice; one the catalog does not have
def test_a_refused_voice_of_the_other_language_keeps_the_setting(open_, settings_tmp, nothing_on_the_disk, answer,
                                                                 monkeypatch, own):
    from grillo import download_voices

    # The window is in English: the reader's own voice is there, only the Italian one is missing.
    monkeypatch.setattr(download_voices, "present", lambda voice, where: voice["nome"].startswith("en_"))
    settings_tmp.set("reader.engine", "piper")
    settings_tmp.set("reader.voice_piper", own)
    w = _window(open_, [])
    w.controls["reader.voice_by_language"].setChecked(True)
    w.applica()
    assert len(answer.asked) == 1
    assert settings_tmp.value("reader.voice_by_language") is True
    assert settings_tmp.value("reader.voice_by_language_download") is False
