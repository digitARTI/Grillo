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


def _machine(tmp_path, monkeypatch):
    """The real %PROGRAMDATA%\\Grillo layout in tmp_path, with a policies file that locks reader.rate."""
    monkeypatch.setenv("GRILLO_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "ProgramData"))
    for name in ("GRILLO_POLICIES", "GRILLO_CRITERI"):
        monkeypatch.delenv(name, raising=False)
    for spec in settings.SCHEMA.values():
        for name in spec.env:
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(settings, "_untrusted_logged", set())
    policies = tmp_path / "ProgramData" / "Grillo" / "policies.json"
    policies.parent.mkdir(parents=True)
    policies.write_text('{"locked": {"reader.rate": 7}}', encoding="utf-8")
    return policies


def test_machine_policies_only_if_an_administrator_owns_them(tmp_path, monkeypatch, caplog):
    import logging
    import sys

    if sys.platform == "win32":
        import pytest

        pytest.skip("the owners are simulated here; the real check is the Windows test below")
    policies = _machine(tmp_path, monkeypatch)
    owners = {}
    monkeypatch.setattr(settings, "_WINDOWS", True)
    monkeypatch.setattr(settings, "_owner_sid", lambda path: owners.get(path.name, "S-1-5-32-544"))
    assert settings._open().origin("reader.rate") == "bloccata"
    # Made by a standard user (ProgramData lets him make Grillo when it is not there): ignored, logged once.
    owners["policies.json"] = "S-1-5-21-1-2-3-1001"
    with caplog.at_level(logging.WARNING, logger="grillo.settings"):
        assert settings._open().origin("reader.rate") != "bloccata"
        assert settings._open().origin("reader.rate") != "bloccata"
    assert len([r for r in caplog.records if "ignored" in r.getMessage()]) == 1
    owners["policies.json"] = "S-1-5-18"
    owners["Grillo"] = "S-1-5-21-1-2-3-1001"  # an admin's file in a user's folder: the user can replace it
    assert settings._open().origin("reader.rate") != "bloccata"
    owners["Grillo"] = "S-1-5-32-544"
    assert settings._open().origin("reader.rate") == "bloccata"
    assert policies.exists()


def test_machine_policies_of_a_user_are_ignored_on_windows(tmp_path, monkeypatch):
    import subprocess
    import sys

    import pytest

    if sys.platform != "win32":
        pytest.skip("serve Windows")
    policies = _machine(tmp_path, monkeypatch)
    # claude is an administrator: what it makes elevated belongs to the Administrators group. The owner of the file
    # is set to the user himself, as a standard user's file would be.
    user = subprocess.run(["whoami"], capture_output=True, text=True, check=True).stdout.strip()
    for path in (policies.parent, policies):
        subprocess.run(["icacls", str(path), "/setowner", "*S-1-5-32-544"], check=True, capture_output=True)
    if settings._owner_sid(policies) != "S-1-5-32-544":
        pytest.skip("this account cannot give its files to the Administrators")
    assert settings._open().origin("reader.rate") == "bloccata"
    subprocess.run(["icacls", str(policies), "/setowner", user], check=True, capture_output=True)
    assert settings._owner_sid(policies) not in ("S-1-5-18", "S-1-5-32-544")
    assert settings._open().origin("reader.rate") != "bloccata"
