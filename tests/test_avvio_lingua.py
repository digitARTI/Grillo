# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The language chosen by avvio.py (standard library only, before the grillo package is in place)."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import avvio  # noqa: E402


@pytest.fixture
def ambiente(tmp_path, monkeypatch):
    monkeypatch.delenv("GRILLO_LANGUAGE", raising=False)
    monkeypatch.setenv("GRILLO_IMPOSTAZIONI", str(tmp_path / "impostazioni.json"))
    monkeypatch.setenv("GRILLO_CRITERI", str(tmp_path / "criteri.json"))
    monkeypatch.setattr(avvio, "RADICE", tmp_path)
    monkeypatch.setattr(avvio, "_windows_it", lambda: False)
    return tmp_path


def _utente(ambiente, valore):
    (ambiente / "impostazioni.json").write_text(json.dumps({"valori": {"general.language": valore}}))


def test_l_ambiente_vince(ambiente, monkeypatch):
    _utente(ambiente, "it")
    monkeypatch.setenv("GRILLO_LANGUAGE", "en")
    assert avvio.lingua() == "en"


@pytest.mark.parametrize("valore", ["it", "en"])
def test_vale_l_impostazione(ambiente, valore):
    _utente(ambiente, valore)
    assert avvio.lingua() == valore


def test_auto_segue_windows(ambiente, monkeypatch):
    _utente(ambiente, "auto")
    assert avvio.lingua() == "en"
    monkeypatch.setattr(avvio, "_windows_it", lambda: True)
    assert avvio.lingua() == "it"


def test_senza_file_segue_windows(ambiente, monkeypatch):
    assert avvio.lingua() == "en"
    monkeypatch.setattr(avvio, "_windows_it", lambda: True)
    assert avvio.lingua() == "it"


def test_file_illeggibile(ambiente, monkeypatch):
    (ambiente / "impostazioni.json").write_text("{non json")
    assert avvio.lingua() == "en"
    (ambiente / "impostazioni.json").write_text("[1, 2]")
    assert avvio.lingua() == "en"
    (ambiente / "impostazioni.json").write_text(json.dumps({"valori": 5}))
    assert avvio.lingua() == "en"


def test_i_criteri_bloccati_vincono(ambiente):
    _utente(ambiente, "en")
    (ambiente / "criteri.json").write_text(json.dumps({"bloccate": {"general.language": "it"}}))
    assert avvio.lingua() == "it"


def test_i_criteri_predefiniti_solo_se_l_utente_non_sceglie(ambiente):
    (ambiente / "criteri.json").write_text(json.dumps({"predefinite": {"general.language": "it"}}))
    assert avvio.lingua() == "it"
    _utente(ambiente, "en")
    assert avvio.lingua() == "en"


@pytest.mark.parametrize("lingua, atteso", [
    ("it", "Grillo è aggiornato alla versione 1.2."),
    ("en", "Grillo is updated to version 1.2."),
])
def test_testi_di_avvio(ambiente, monkeypatch, lingua, atteso):
    monkeypatch.setenv("GRILLO_LANGUAGE", lingua)
    assert avvio.messaggio("aggiornato", version="1.2") == atteso


def test_avvio_segna_la_lingua_che_mette_lui(ambiente, monkeypatch):
    monkeypatch.setattr(avvio, "_gia_aperto", lambda: True)
    monkeypatch.setattr(avvio.runpy, "run_module", lambda *a, **k: None)
    monkeypatch.setattr(sys, "argv", ["avvio"])
    monkeypatch.delenv("GRILLO_LANGUAGE_FROM_LAUNCHER", raising=False)
    monkeypatch.delenv("GRILLO_LANGUAGE", raising=False)
    avvio.main()
    import os
    assert os.environ["GRILLO_LANGUAGE"] == "en" and os.environ["GRILLO_LANGUAGE_FROM_LAUNCHER"] == "1"
    monkeypatch.delenv("GRILLO_LANGUAGE_FROM_LAUNCHER")
    monkeypatch.setenv("GRILLO_LANGUAGE", "it")
    avvio.main()
    assert "GRILLO_LANGUAGE_FROM_LAUNCHER" not in os.environ


def test_il_rilancio_di_avvio_come_quello_del_supervisore():
    assert avvio.ambiente_rilancio({"GRILLO_LANGUAGE": "en", "GRILLO_LANGUAGE_FROM_LAUNCHER": "1", "A": "x"}) == {"A": "x"}
    assert avvio.ambiente_rilancio({"GRILLO_LANGUAGE": "it", "A": "x"}) == {"GRILLO_LANGUAGE": "it", "A": "x"}
