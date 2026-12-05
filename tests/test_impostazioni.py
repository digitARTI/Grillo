# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove delle impostazioni salvate da due processi (il lettore e l'interfaccia) sullo stesso file."""

from grillo import impostazioni


def _due(tmp_path, monkeypatch):
    """Due Impostazioni sullo stesso file, come il nucleo e l'interfaccia: aperte tutte e due prima dei cambi."""
    monkeypatch.setenv("GRILLO_IMPOSTAZIONI", str(tmp_path / "impostazioni.json"))
    monkeypatch.setenv("GRILLO_CRITERI", str(tmp_path / "criteri.json"))
    for imp in impostazioni.SCHEMA.values():
        for nome in imp.env:
            monkeypatch.delenv(nome, raising=False)
    return impostazioni._apri(), impostazioni._apri()


def test_imposta_non_riscrive_quello_salvato_da_un_altro(tmp_path, monkeypatch):
    nucleo, interfaccia = _due(tmp_path, monkeypatch)
    nucleo.imposta("lettore.velocita", 5)              # dal rotore
    interfaccia.imposta("lettore.volume", 50)          # dalla finestra, che non ha riletto il file
    terzo = impostazioni._apri()
    assert terzo.valore("lettore.velocita") == 5 and terzo.valore("lettore.volume") == 50
    assert interfaccia.valore("lettore.velocita") == 5


def test_ripristina_non_riscrive_quello_salvato_da_un_altro(tmp_path, monkeypatch):
    nucleo, interfaccia = _due(tmp_path, monkeypatch)
    interfaccia.imposta("lettore.volume", 50)
    nucleo.imposta("lettore.velocita", 5)
    interfaccia.ripristina("lettore.volume")
    terzo = impostazioni._apri()
    assert terzo.valore("lettore.velocita") == 5 and terzo.origine("lettore.volume") != "utente"


def test_se_il_file_non_si_apre_si_salva_quello_che_si_sa(tmp_path, monkeypatch):
    nucleo, _ = _due(tmp_path, monkeypatch)
    nucleo.imposta("lettore.volume", 50)
    vero_open = open

    def occupato(f, *a, **k):  # l'altro processo lo sta sostituendo
        if str(f) == str(nucleo.file_utente) and a == ("rb",):
            raise PermissionError("occupato")
        return vero_open(f, *a, **k)

    monkeypatch.setattr("builtins.open", occupato)
    nucleo.imposta("lettore.velocita", 5)
    monkeypatch.setattr("builtins.open", vero_open)
    terzo = impostazioni._apri()
    assert terzo.valore("lettore.volume") == 50 and terzo.valore("lettore.velocita") == 5


def test_il_volume_del_lettore_non_arriva_al_silenzio():
    # Col volume a zero il lettore è muto e a voce non si torna indietro: lo stesso limite dei tasti.
    from grillo.impostazioni import SCHEMA

    v, avviso = SCHEMA["lettore.volume"].converti(0)
    assert v == 10 and avviso
    assert SCHEMA["lettore.volume"].converti(10) == (10, "")
