# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The first-start wizard of the light installer (Qt offscreen): the voice page, for whoever did not choose a voice in
the installer, and the assistant's box with its megabytes. Needs Windows (overlay.py loads user32) and PySide6; skipped
elsewhere."""

import os
import sys
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# What voices.listing() finds, in no order: an English OneCore voice, two Italian ones, a SAPI5 of another program.
FOUND = [{"nome": "Microsoft Zira", "lingua": "409", "famiglia": "onecore"},
         {"nome": "Microsoft Elsa", "lingua": "410", "famiglia": "onecore"},
         {"nome": "Microsoft Elsa Desktop", "lingua": "410", "famiglia": "sapi5"},
         {"nome": "Loquendo Paola", "lingua": "410", "famiglia": "sapi5_other"}]


@pytest.fixture(scope="module")
def qapp():
    pytest.importorskip("PySide6")
    overlay = pytest.importorskip("grillo.overlay")
    return overlay.app()


@pytest.fixture
def guide(qapp, settings_tmp, monkeypatch, tmp_path):
    """Opens the wizard in Italian, with the voices of FOUND and no model on the disk."""
    # The real sounddevice starts PortAudio, which sets the COM mode of the thread for the tests after this one.
    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(query_devices=lambda: []))
    from grillo import download_voices, i18n, install_mode, model_files, voices

    monkeypatch.setattr(voices, "listing", lambda: list(FOUND))
    monkeypatch.setattr(model_files, "find", lambda group: None)
    monkeypatch.setattr(download_voices, "present", lambda voice, where: False)
    monkeypatch.setattr(install_mode, "data_dir", lambda root=None: tmp_path)
    i18n.set_language("it")
    open_windows = []
    changed = []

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


def _rows(w):
    return [w.voice.item(i).text() for i in range(w.voice.count())]


def test_the_guide_asks_the_voice_first_only_if_nobody_chose_it(guide, settings_tmp):
    from grillo.i18n import _

    w = guide()
    second = w.page(w.pageIds()[1])
    assert second.title() == _("Grillo's voice")
    assert "Piper" in second.text   # the other voices are in the settings
    # The voices of Grillo's language first; the current one (the default: the first OneCore voice in Italian) chosen.
    assert _rows(w) == ["Loquendo Paola", "Microsoft Elsa", "Microsoft Elsa Desktop", "Microsoft Zira"]
    assert w.voice.currentItem().text() == "Microsoft Elsa"
    assert w.voice.accessibleName() == _("Voice")
    w.close()

    settings_tmp.set("reader.engine", "sapi5")   # chosen in the installer, or in the settings
    w = guide()
    assert w.voice is None
    assert w.page(w.pageIds()[1]).title() == _("The Grillo key")


def test_choosing_a_voice_in_the_guide_saves_its_engine_and_name(guide, settings_tmp):
    w = guide()
    w.voice.setCurrentRow(_rows(w).index("Microsoft Elsa Desktop"))
    w.accept()
    assert settings_tmp.value("reader.engine") == "sapi5"
    assert settings_tmp.value("reader.voice_sapi5") == "Microsoft Elsa Desktop"
    assert settings_tmp.origin("reader.engine") == "utente"
    assert {"reader.engine", "reader.voice_sapi5"} <= set(w.ui.changed)


def test_keeping_the_voice_shown_changes_nothing(guide, settings_tmp):
    w = guide()
    w.accept()
    assert settings_tmp.origin("reader.engine") == "predefinita"
    assert settings_tmp.value("reader.voice_onecore") == ""


def test_the_assistant_box_says_the_megabytes(guide, settings_tmp, monkeypatch):
    from grillo import model_fetch, model_files
    from grillo.i18n import _

    w = guide()
    assert not w.assistant.isChecked()   # off by default on Windows
    mb = model_fetch.megabytes(["whisper", "decisore", "classificatore"])
    assert w.assistant.text() == _("Use the &assistant too (it downloads about {mb} megabytes)").format(mb=mb)
    w.close()

    monkeypatch.setattr(model_files, "find", lambda group: settings_tmp)   # everything is there
    w = guide()
    assert w.assistant.text() == _("Use the &assistant too")


def test_ticking_the_assistant_and_finishing_is_the_request(guide, settings_tmp):
    w = guide()
    w.assistant.setChecked(True)
    w.accept()
    assert settings_tmp.value("general.start_assistant") is True
    assert settings_tmp.origin("general.start_assistant") == "utente"
    assert "general.start_assistant" in w.ui.changed
