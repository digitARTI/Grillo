# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of settings saved by two processes (the Reader and the interface) on the same file."""

from grillo import settings


def _due(tmp_path, monkeypatch):
    """Two Settings on the same file, like the core and the interface: both opened before the changes."""
    monkeypatch.setenv("GRILLO_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("GRILLO_POLICIES", str(tmp_path / "policies.json"))
    for spec in settings.SCHEMA.values():
        for name in spec.env:
            monkeypatch.delenv(name, raising=False)
    return settings._open(), settings._open()


def test_set_does_not_rewrite_what_another_saved(tmp_path, monkeypatch):
    core, ui = _due(tmp_path, monkeypatch)
    core.set("reader.rate", 5)              # from the rotor
    ui.set("reader.volume", 50)          # from the window, which did not reread the file
    third = settings._open()
    assert third.value("reader.rate") == 5 and third.value("reader.volume") == 50
    assert ui.value("reader.rate") == 5


def test_restore_does_not_rewrite_what_another_saved(tmp_path, monkeypatch):
    core, ui = _due(tmp_path, monkeypatch)
    ui.set("reader.volume", 50)
    core.set("reader.rate", 5)
    ui.reset("reader.volume")
    third = settings._open()
    assert third.value("reader.rate") == 5 and third.origin("reader.volume") != "utente"


def test_if_the_file_does_not_open_what_is_known_is_saved(tmp_path, monkeypatch):
    core, _ = _due(tmp_path, monkeypatch)
    core.set("reader.volume", 50)
    real_open = open

    def busy(f, *a, **k):  # the other process is replacing it
        if str(f) == str(core.user_file) and a == ("rb",):
            raise PermissionError("occupato")
        return real_open(f, *a, **k)

    monkeypatch.setattr("builtins.open", busy)
    core.set("reader.rate", 5)
    monkeypatch.setattr("builtins.open", real_open)
    third = settings._open()
    assert third.value("reader.volume") == 50 and third.value("reader.rate") == 5


def test_the_reader_volume_does_not_reach_silence():
    # With the volume at zero the Reader is mute and there is no going back by voice: same limit as the keys.
    from grillo.settings import SCHEMA

    v, notice = SCHEMA["reader.volume"].convert(0)
    assert v == 10 and notice
    assert SCHEMA["reader.volume"].convert(10) == (10, "")


def test_model_names_that_are_paths_are_ignored_with_ui_access(tmp_path, monkeypatch):
    # With uiAccess a setting must not make the core load a model from a folder of the user.
    from grillo import elevation

    monkeypatch.setenv("GRILLO_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("GRILLO_POLICIES", str(tmp_path / "policies.json"))
    for spec in settings.SCHEMA.values():
        for name in spec.env:
            monkeypatch.delenv(name, raising=False)
    s = settings._open()
    s.set("listening.whisper", "C:\\Users\\x\\mio-modello")
    s.set("assistant.voice_piper", "..\\..\\x\\voce")
    s.set("reader.voice_piper", "it_IT-paola-medium")
    monkeypatch.setattr(elevation, "has_ui_access", lambda: False)
    assert s.value("listening.whisper") == "C:\\Users\\x\\mio-modello"
    monkeypatch.setattr(elevation, "has_ui_access", lambda: True)
    assert s.value("listening.whisper") == "small"
    assert s.value("assistant.voice_piper") == ""
    assert s.value("reader.voice_piper") == "it_IT-paola-medium"  # a plain name stays
    s.set("listening.whisper", "medium")
    assert s.value("listening.whisper") == "medium"
