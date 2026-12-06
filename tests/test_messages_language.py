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
def _language(monkeypatch):
    monkeypatch.setattr(i18n, "_lock", threading.Lock())
    i18n._reset()
    yield
    monkeypatch.setattr(i18n, "_lock", threading.Lock())
    i18n._reset()


def _updater(spoken, busy=False):
    from grillo.updater import Updater

    return Updater(spoken.append, lambda: busy, lambda: None, threading.Event(), lambda: True, ROOT,
                        mode=lambda: "chiedi")


@pytest.mark.parametrize("language, wait", [
    ("it", "L'assistente sta lavorando: riprova tra poco."),
    ("en", "The assistant is working: try again in a moment."),
])
def test_updater_speaks_in_the_language(language, wait):
    i18n.set_language(language)
    spoken = []
    _updater(spoken, busy=True).back()
    assert spoken == [wait]


@pytest.mark.parametrize("language, child_callback, due", [
    ("it", "È disponibile la voce Serena. Tasto Grillo più U per scaricarla.",
     "Sono disponibili le voci Serena e Ugo. Tasto Grillo più U per scaricarle."),
    ("en", "The voice Serena is available. Press Grillo plus U to download it.",
     "The voices Serena and Ugo are available. Press Grillo plus U to download them."),
])
def test_voices_announcement(monkeypatch, language, child_callback, due):
    from grillo import download_voices

    i18n.set_language(language)
    voices = [{"nome": "s", "etichetta": "Serena"}, {"nome": "u", "etichetta": "Ugo"}]
    monkeypatch.setattr(download_voices, "missing_ones", lambda folder=None: voices[:1])
    spoken = []
    ag = _updater(spoken)
    monkeypatch.setattr(ag, "_check", lambda: None)
    ag.check_and_announce()
    monkeypatch.setattr(download_voices, "missing_ones", lambda folder=None: voices)
    ag.check_and_announce()
    assert spoken == [child_callback, due]


@pytest.mark.parametrize("language, expected", [("it", "Paola, Serena e Ugo"), ("en", "Paola, Serena and Ugo")])
def test_list_of_names(language, expected):
    from grillo import download_voices

    i18n.set_language(language)
    assert download_voices.names([{"etichetta": "Paola"}, {"etichetta": "Serena"}, {"etichetta": "Ugo"}]) == expected


@pytest.mark.parametrize("language, expected", [
    ("it", "La firma dell'aggiornamento non è valida"),
    ("en", "The update signature is not valid"),
])
def test_update_loaded_alone_as_avvio_does(language, expected):
    """avvio.py carica aggiorna.py dal suo percorso, prima di avere il pacchetto grillo a posto: i testi
    arrivano lo stesso nella lingua giusta, e il pacchetto non viene importato."""
    code = (
        "import importlib.util, sys\n"
        "spec = importlib.util.spec_from_file_location('grillo_aggiorna', 'grillo/aggiorna.py')\n"
        "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
        "print(m._('The update signature is not valid'))\n"
        "print('grillo' in sys.modules)\n")
    env = {**os.environ, "GRILLO_LANGUAGE": language, "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == [expected, "False"]


@pytest.mark.parametrize("language, expected", [
    ("it", "L'aggiornamento non è partito: ho rimesso la versione precedente."),
    ("en", "The update did not start: I put the previous version back."),
])
def test_the_way_back_speaks_in_the_language_even_without_locale_after_the_swap(tmp_path, language, expected):
    """avvio.py carica aggiorna.py dal suo percorso e chiama fallita(): lo scambio rimette in grillo\\ la versione
    vecchia, che può non avere locale\\ (0.1.19 e prima). La frase detta dopo lo scambio resta nella lingua giusta."""
    import shutil

    root = tmp_path / "Grillo"
    (root / "grillo").mkdir(parents=True)
    shutil.copy2(ROOT / "grillo" / "aggiorna.py", root / "grillo" / "aggiorna.py")
    shutil.copytree(ROOT / "grillo" / "locale", root / "grillo" / "locale")
    (root / "grillo.vecchia").mkdir()
    (root / "grillo.vecchia" / "aggiorna.py").write_text("# la versione vecchia, senza locale\n", encoding="utf-8")
    (root / "aggiornamenti").mkdir()
    (root / "aggiornamenti" / "in_prova.json").write_text('{"versione": "9.9.9", "avvii": 0}', encoding="utf-8")
    code = (
        "import importlib.util, pathlib, sys\n"
        "radice = pathlib.Path(sys.argv[1])\n"
        "spec = importlib.util.spec_from_file_location('grillo_aggiorna', radice / 'grillo' / 'aggiorna.py')\n"
        "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
        "print(m.fallita(radice))\n"
        "print((radice / 'grillo' / 'locale').exists())\n")
    env = {**os.environ, "GRILLO_LANGUAGE": language, "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, "-c", code, str(root)], cwd=tmp_path, env=env, capture_output=True,
                       text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == [expected, "False"]  # la vecchia è al suo posto, senza locale


def test_aggiorna_loads_even_with_a_damaged_catalog(tmp_path):
    """Un grillo.mo tagliato a metà non deve impedire ad avvio.py di caricare aggiorna.py: i testi restano
    in inglese e la causa va nel diario."""
    import shutil

    folder = tmp_path / "grillo"
    shutil.copytree(ROOT / "grillo" / "locale", folder / "locale")
    shutil.copy2(ROOT / "grillo" / "aggiorna.py", folder / "aggiorna.py")
    mo = folder / "locale" / "it" / "LC_MESSAGES" / "grillo.mo"
    mo.write_bytes(mo.read_bytes()[:30])
    code = (
        "import importlib.util, logging, sys\n"
        "logging.basicConfig(level=logging.WARNING, stream=sys.stdout, format='%(message)s')\n"
        "spec = importlib.util.spec_from_file_location('grillo_aggiorna', sys.argv[1])\n"
        "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
        "print(m._('The update signature is not valid'))\n")
    env = {**os.environ, "GRILLO_LANGUAGE": "it", "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, "-c", code, str(folder / "aggiorna.py")], cwd=tmp_path, env=env,
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    assert lines[-1] == "The update signature is not valid"
    assert any(x.startswith("Update texts not translated:") for x in lines[:-1])


@pytest.mark.parametrize("language, answers", [
    ("it", {"s": True, "sì": True, "si": True, " SI ": True, "n": False, "no": False, "boh": None, "": None}),
    ("en", {"y": True, "yes": True, "Yes": True, "n": False, "no": False, "o": None, "si": None}),
])
def test_answer_to_the_confirmation_in_the_console(language, answers):
    pytest.importorskip("psutil")
    from grillo.__main__ import confirm_answer

    i18n.set_language(language)
    assert {k: confirm_answer(k) for k in answers} == answers


def test_day_and_month_names_follow_the_language():
    from grillo.languages import profile

    assert profile("it").time_locales[0].startswith("it_")
    assert profile("en").time_locales[0].startswith("en_")
    for code in ("it", "en"):
        assert len(profile(code).time_locales) == 3  # C library, Windows and BCP-47 names


@pytest.mark.parametrize("language, expected", [
    ("it", "L'assistente di Grillo continua a chiudersi: non lo riavvio più. Guarda la diagnostica nel menu di Grillo."),
    ("en", "The assistant keeps closing: I am not restarting it any more. "
           "Look at the diagnostics in the Grillo menu."),
])
def test_the_supervisor_says_who_closed(language, expected):
    from grillo.supervisor import Supervisor
    from grillo.i18n import _

    i18n.set_language(language)
    who = Supervisor._who_says("assistente")
    assert _("{who} keeps closing: I am not restarting it any more. "
             "Look at the diagnostics in the Grillo menu.").format(who=who) == expected


def test_the_relaunch_does_not_carry_the_language_set_by_the_launcher():
    from grillo.supervisor import Supervisor

    set_by_launcher = {"GRILLO_LANGUAGE": "en", "GRILLO_LANGUAGE_FROM_LAUNCHER": "1", "ALTRO": "x"}
    assert Supervisor.restart_environment(set_by_launcher) == {"ALTRO": "x"}


def test_the_relaunch_keeps_the_language_chosen_by_the_user():
    from grillo.supervisor import Supervisor

    choice = {"GRILLO_LANGUAGE": "it", "ALTRO": "x"}
    assert Supervisor.restart_environment(choice) == choice
