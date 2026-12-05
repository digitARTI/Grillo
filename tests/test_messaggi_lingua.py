# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Messages of the update, the supervisor and the developer console in Italian and in English."""

import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from grillo import i18n

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _lingua(monkeypatch):
    monkeypatch.setattr(i18n, "_lock", threading.Lock())
    i18n._reset()
    yield
    monkeypatch.setattr(i18n, "_lock", threading.Lock())
    i18n._reset()


def _aggiornatore(dette, occupato=False):
    from grillo.aggiornatore import Aggiornatore

    return Aggiornatore(dette.append, lambda: occupato, lambda: None, threading.Event(), lambda: True, ROOT,
                        modo=lambda: "chiedi")


@pytest.mark.parametrize("lingua, attesa", [
    ("it", "L'assistente sta lavorando: riprova tra poco."),
    ("en", "The assistant is working: try again in a moment."),
])
def test_aggiornatore_parla_nella_lingua(lingua, attesa):
    i18n.set_language(lingua)
    dette = []
    _aggiornatore(dette, occupato=True).indietro()
    assert dette == [attesa]


@pytest.mark.parametrize("lingua, una, due", [
    ("it", "È disponibile la voce Serena. Tasto Grillo più U per scaricarla.",
     "Sono disponibili le voci Serena e Ugo. Tasto Grillo più U per scaricarle."),
    ("en", "The voice Serena is available. Press Grillo plus U to download it.",
     "The voices Serena and Ugo are available. Press Grillo plus U to download them."),
])
def test_annuncio_delle_voci(monkeypatch, lingua, una, due):
    from grillo import scarica_voci

    i18n.set_language(lingua)
    voci = [{"nome": "s", "etichetta": "Serena"}, {"nome": "u", "etichetta": "Ugo"}]
    monkeypatch.setattr(scarica_voci, "mancanti", lambda cartella=None: voci[:1])
    dette = []
    ag = _aggiornatore(dette)
    monkeypatch.setattr(ag, "_controlla", lambda: None)
    ag.controlla_e_annuncia()
    monkeypatch.setattr(scarica_voci, "mancanti", lambda cartella=None: voci)
    ag.controlla_e_annuncia()
    assert dette == [una, due]


@pytest.mark.parametrize("lingua, atteso", [("it", "Paola, Serena e Ugo"), ("en", "Paola, Serena and Ugo")])
def test_elenco_di_nomi(lingua, atteso):
    from grillo import scarica_voci

    i18n.set_language(lingua)
    assert scarica_voci.nomi([{"etichetta": "Paola"}, {"etichetta": "Serena"}, {"etichetta": "Ugo"}]) == atteso


@pytest.mark.parametrize("lingua, atteso", [
    ("it", "La firma dell'aggiornamento non è valida"),
    ("en", "The update signature is not valid"),
])
def test_aggiorna_caricato_da_solo_come_fa_avvio(lingua, atteso):
    """avvio.py carica aggiorna.py dal suo percorso, prima di avere il pacchetto grillo a posto: i testi
    arrivano lo stesso nella lingua giusta, e il pacchetto non viene importato."""
    codice = (
        "import importlib.util, sys\n"
        "spec = importlib.util.spec_from_file_location('grillo_aggiorna', 'grillo/aggiorna.py')\n"
        "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
        "print(m._('The update signature is not valid'))\n"
        "print('grillo' in sys.modules)\n")
    env = {**os.environ, "GRILLO_LANGUAGE": lingua, "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, "-c", codice], cwd=ROOT, env=env, capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == [atteso, "False"]


@pytest.mark.parametrize("lingua, atteso", [
    ("it", "L'aggiornamento non è partito: ho rimesso la versione precedente."),
    ("en", "The update did not start: I put the previous version back."),
])
def test_il_ritorno_indietro_parla_nella_lingua_anche_senza_locale_dopo_lo_scambio(tmp_path, lingua, atteso):
    """avvio.py carica aggiorna.py dal suo percorso e chiama fallita(): lo scambio rimette in grillo\\ la versione
    vecchia, che può non avere locale\\ (0.1.19 e prima). La frase detta dopo lo scambio resta nella lingua giusta."""
    import shutil

    radice = tmp_path / "Grillo"
    (radice / "grillo").mkdir(parents=True)
    shutil.copy2(ROOT / "grillo" / "aggiorna.py", radice / "grillo" / "aggiorna.py")
    shutil.copytree(ROOT / "grillo" / "locale", radice / "grillo" / "locale")
    (radice / "grillo.vecchia").mkdir()
    (radice / "grillo.vecchia" / "aggiorna.py").write_text("# la versione vecchia, senza locale\n", encoding="utf-8")
    (radice / "aggiornamenti").mkdir()
    (radice / "aggiornamenti" / "in_prova.json").write_text('{"versione": "9.9.9", "avvii": 0}', encoding="utf-8")
    codice = (
        "import importlib.util, pathlib, sys\n"
        "radice = pathlib.Path(sys.argv[1])\n"
        "spec = importlib.util.spec_from_file_location('grillo_aggiorna', radice / 'grillo' / 'aggiorna.py')\n"
        "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
        "print(m.fallita(radice))\n"
        "print((radice / 'grillo' / 'locale').exists())\n")
    env = {**os.environ, "GRILLO_LANGUAGE": lingua, "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, "-c", codice, str(radice)], cwd=tmp_path, env=env, capture_output=True,
                       text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == [atteso, "False"]  # la vecchia è al suo posto, senza locale


def test_aggiorna_si_carica_anche_con_un_catalogo_rovinato(tmp_path):
    """Un grillo.mo tagliato a metà non deve impedire ad avvio.py di caricare aggiorna.py: i testi restano
    in inglese e la causa va nel diario."""
    import shutil

    cartella = tmp_path / "grillo"
    shutil.copytree(ROOT / "grillo" / "locale", cartella / "locale")
    shutil.copy2(ROOT / "grillo" / "aggiorna.py", cartella / "aggiorna.py")
    mo = cartella / "locale" / "it" / "LC_MESSAGES" / "grillo.mo"
    mo.write_bytes(mo.read_bytes()[:30])
    codice = (
        "import importlib.util, logging, sys\n"
        "logging.basicConfig(level=logging.WARNING, stream=sys.stdout, format='%(message)s')\n"
        "spec = importlib.util.spec_from_file_location('grillo_aggiorna', sys.argv[1])\n"
        "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
        "print(m._('The update signature is not valid'))\n")
    env = {**os.environ, "GRILLO_LANGUAGE": "it", "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, "-c", codice, str(cartella / "aggiorna.py")], cwd=tmp_path, env=env,
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    righe = r.stdout.splitlines()
    assert righe[-1] == "The update signature is not valid"
    assert any(x.startswith("Update texts not translated:") for x in righe[:-1])


@pytest.mark.parametrize("lingua, risposte", [
    ("it", {"s": True, "sì": True, "si": True, " SI ": True, "n": False, "no": False, "boh": None, "": None}),
    ("en", {"y": True, "yes": True, "Yes": True, "n": False, "no": False, "o": None, "si": None}),
])
def test_risposta_alla_conferma_nella_console(lingua, risposte):
    pytest.importorskip("psutil")
    from grillo.__main__ import risposta_conferma

    i18n.set_language(lingua)
    assert {k: risposta_conferma(k) for k in risposte} == risposte


def test_nomi_di_giorni_e_mesi_seguono_la_lingua():
    from grillo.languages import profile

    assert profile("it").time_locales[0].startswith("it_")
    assert profile("en").time_locales[0].startswith("en_")
    for codice in ("it", "en"):
        assert len(profile(codice).time_locales) == 3  # C library, Windows and BCP-47 names


@pytest.mark.parametrize("lingua, atteso", [
    ("it", "L'assistente di Grillo continua a chiudersi: non lo riavvio più. Guarda la diagnostica nel menu di Grillo."),
    ("en", "The assistant keeps closing: I am not restarting it any more. "
           "Look at the diagnostics in the Grillo menu."),
])
def test_il_supervisore_dice_chi_si_e_chiuso(lingua, atteso):
    from grillo.supervisore import Supervisore
    from grillo.i18n import _

    i18n.set_language(lingua)
    chi = Supervisore._chi_dice("assistente")
    assert _("{who} keeps closing: I am not restarting it any more. "
             "Look at the diagnostics in the Grillo menu.").format(who=chi) == atteso


def test_il_rilancio_non_porta_la_lingua_messa_da_avvio():
    from grillo.supervisore import Supervisore

    messa_da_avvio = {"GRILLO_LANGUAGE": "en", "GRILLO_LANGUAGE_FROM_LAUNCHER": "1", "ALTRO": "x"}
    assert Supervisore.ambiente_rilancio(messa_da_avvio) == {"ALTRO": "x"}


def test_il_rilancio_tiene_la_lingua_scelta_dall_utente():
    from grillo.supervisore import Supervisore

    scelta = {"GRILLO_LANGUAGE": "it", "ALTRO": "x"}
    assert Supervisore.ambiente_rilancio(scelta) == scelta
