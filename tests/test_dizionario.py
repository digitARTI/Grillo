# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del dizionario di pronuncia: l'elenco integrato di parole inglesi e quello dell'utente, che vince."""

from grillo import dizionario as d
from grillo import impostazioni

INT = [{"scritto": "download", "detto": "daunlod", "maiuscole": False},
       {"scritto": "update", "detto": "apdeit", "maiuscole": False},
       {"scritto": "browser", "detto": "brauser", "maiuscole": False}]


def test_integrate_riscrivono():
    assert d.Pronuncia([], INT)("Il download è finito") == "Il daunlod è finito"


def test_utente_vince():
    utente = [{"scritto": "Download", "detto": "scarico", "maiuscole": False}]
    assert d.Pronuncia(utente, INT)("download e update") == "scarico e apdeit"


def test_utente_annulla_con_detto_uguale():
    utente = [{"scritto": "update", "detto": "update", "maiuscole": False}]
    assert d.Pronuncia(utente, INT)("un update") == "un update"


def test_non_guarda_le_maiuscole():
    assert d.Pronuncia([], INT)("DOWNLOAD Download") == "daunlod daunlod"


def test_solo_parole_intere():
    assert d.Pronuncia([], INT)("downloads updated") == "downloads updated"


def test_apostrofo_e_punteggiatura():
    assert d.Pronuncia([], INT)("l'update. (browser)") == "l'apdeit. (brauser)"


def test_voci_date_senza_integrate_non_leggono_il_file():
    # chi passa solo le voci (come tools/prova_unica.py) non riceve l'elenco integrato
    assert d.Pronuncia([])("download") == "download"


def test_file_integrato_rotto(tmp_path):
    f = tmp_path / "rotto.json"
    f.write_text("{non json", encoding="utf-8")
    assert d.leggi_integrate(f) == []
    assert d.leggi_integrate(tmp_path / "manca.json") == []


def test_interruttore_spegne(tmp_path, monkeypatch):
    f = tmp_path / "integrato.json"
    f.write_text('[{"scritto": "download", "detto": "daunlod"}]', encoding="utf-8")
    monkeypatch.setattr(d, "INTEGRATO", f)
    monkeypatch.setattr(d, "file", lambda: tmp_path / "dizionario.json")
    monkeypatch.setattr(impostazioni, "leggi", lambda chiave: True)
    assert d.Pronuncia()("download") == "daunlod"
    monkeypatch.setattr(impostazioni, "leggi", lambda chiave: False)
    assert d.Pronuncia()("download") == "download"


def test_impostazione_dichiarata():
    # dallo schema, non dal file dell'utente: la prova non dipende dal PC su cui gira
    assert impostazioni._schema()["lettore.parole_inglesi"].predefinito is True
