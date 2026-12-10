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


def test_the_spelling_settings():
    from grillo.settings import SCHEMA

    expected = {
        "keyboard.repeat_time": ("intero", 500, "tastiera", 200, 5000, ()),
        "keyboard.spell_first_press": ("si_no", False, "tastiera", None, None, ()),
        "keyboard.phonetic_second_press": ("si_no", False, "tastiera", None, None, ()),
        "reader.spelling_alphabet": ("testo", "traditional", "voce_lettore", None, None,
                                     ("traditional", "singers", "footballers", "politicians")),
        "reader.spelling_rate": ("intero", -2, "voce_lettore", -5, 0, ()),
        "reader.spelling_pause": ("intero", 250, "voce_lettore", 0, 1000, ()),
        "reader.capital_beep": ("si_no", False, "voce_lettore", None, None, ()),
    }
    for key, (kind, default, category, minimum, maximum, choices) in expected.items():
        s = SCHEMA[key]
        assert (s.kind, s.default, s.category, s.minimum, s.maximum, s.choices) == (
            kind, default, category, minimum, maximum, choices), key
        assert s.process == "lettore" and s.immediately, key
        assert len(s.choice_names) == len(s.choices), key
    assert SCHEMA["keyboard.repeat_time"].convert(100)[0] == 200
    assert SCHEMA["reader.spelling_rate"].convert(3)[0] == 0
