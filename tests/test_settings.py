# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove delle impostazioni salvate da due processi (il lettore e l'interfaccia) sullo stesso file."""

from grillo import settings


def _due(tmp_path, monkeypatch):
    """Due Impostazioni sullo stesso file, come il nucleo e l'interfaccia: aperte tutte e due prima dei cambi."""
    monkeypatch.setenv("GRILLO_IMPOSTAZIONI", str(tmp_path / "impostazioni.json"))
    monkeypatch.setenv("GRILLO_CRITERI", str(tmp_path / "criteri.json"))
    for spec in settings.SCHEMA.values():
        for name in spec.env:
            monkeypatch.delenv(name, raising=False)
    return settings._open(), settings._open()


def test_set_does_not_rewrite_what_another_saved(tmp_path, monkeypatch):
    core, ui = _due(tmp_path, monkeypatch)
    core.set("lettore.velocita", 5)              # dal rotore
    ui.set("lettore.volume", 50)          # dalla finestra, che non ha riletto il file
    third = settings._open()
    assert third.value("lettore.velocita") == 5 and third.value("lettore.volume") == 50
    assert ui.value("lettore.velocita") == 5


def test_restore_does_not_rewrite_what_another_saved(tmp_path, monkeypatch):
    core, ui = _due(tmp_path, monkeypatch)
    ui.set("lettore.volume", 50)
    core.set("lettore.velocita", 5)
    ui.reset("lettore.volume")
    third = settings._open()
    assert third.value("lettore.velocita") == 5 and third.origin("lettore.volume") != "utente"


def test_if_the_file_does_not_open_what_is_known_is_saved(tmp_path, monkeypatch):
    core, _ = _due(tmp_path, monkeypatch)
    core.set("lettore.volume", 50)
    real_open = open

    def busy(f, *a, **k):  # l'altro processo lo sta sostituendo
        if str(f) == str(core.user_file) and a == ("rb",):
            raise PermissionError("occupato")
        return real_open(f, *a, **k)

    monkeypatch.setattr("builtins.open", busy)
    core.set("lettore.velocita", 5)
    monkeypatch.setattr("builtins.open", real_open)
    third = settings._open()
    assert third.value("lettore.volume") == 50 and third.value("lettore.velocita") == 5


def test_the_reader_volume_does_not_reach_silence():
    # Col volume a zero il lettore è muto e a voce non si torna indietro: lo stesso limite dei tasti.
    from grillo.settings import SCHEMA

    v, notice = SCHEMA["lettore.volume"].convert(0)
    assert v == 10 and notice
    assert SCHEMA["lettore.volume"].convert(10) == (10, "")
