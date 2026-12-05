# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del modulo console dentro il lettore: quando vale, la scrittura nel terminale, l'output di Windows
Terminal dalle notifiche, l'output della console classica. Servono Windows; altrove si saltano."""

import queue
import sys
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

TERMINALE = {"nome": "Prompt dei comandi", "tipo": 50020, "classe": "TermControl", "tipo_locale": "terminale",
             "hwnd": 40, "pid": 5, "rect": (0, 0, 800, 600), "abilitato": True}
CLASSICA = {"nome": "Text Area", "tipo": 50030, "classe": "", "tipo_locale": "documento", "hwnd": 41, "pid": 6,
            "rect": (0, 0, 800, 600), "abilitato": True}


@pytest.fixture
def lettore():
    from grillo import lettore

    return lettore


@pytest.fixture
def moduli():
    from grillo import moduli

    return moduli


@pytest.fixture
def console():
    from grillo.moduli import console

    return console


def _registro(moduli, classe=""):
    f = SimpleNamespace(java=None, web=None, _q=queue.Queue())
    return moduli.Registro.di_serie(f, nome_finestra=lambda h: "cmd", classe_finestra=lambda h: classe)


def test_il_terminale_e_la_console_classica_scelgono_la_console(moduli):
    assert _registro(moduli).per(dict(TERMINALE), 0).nome == "console"
    assert _registro(moduli, "ConsoleWindowClass").per(dict(CLASSICA), 0).nome == "console"
    assert _registro(moduli, "Notepad").per(dict(CLASSICA), 0).nome == "predefinito"


def test_nel_terminale_si_scrive_e_si_legge_al_cursore(moduli):
    m = _registro(moduli).per(dict(TERMINALE), 0)
    assert m.si_scrive(TERMINALE) and m.legge_al_cursore(TERMINALE) and m.segue_cursore_barra(TERMINALE)
    assert not m.segue_cursore_barra(dict(TERMINALE, password=True))
    assert m.legge_al_cursore(CLASSICA) and not m.legge_al_cursore({"tipo": 50000})


def _tastiera(l):
    l._parola, l._riga, l._leggi, l._formati, l._vk, l._tasto_a, l._verifica = "", None, None, None, 0, 0.0, 0.0
    return l


def test_nel_terminale_la_freccia_chiede_la_lettura(lettore_finto, console, lettore):
    l = _tastiera(lettore_finto)
    l.modulo = console.ModuloConsole(l)
    l._ultimo = dict(TERMINALE)
    l._tasto(0x27, "", 1.0)
    assert l._leggi == (lettore.eventi.CARATTERE, 1.0)


def test_un_tasto_svuota_l_output_in_attesa(lettore_finto, console):
    l = _tastiera(lettore_finto)
    l.modulo = console.ModuloConsole(l)
    l._ultimo = dict(TERMINALE)
    l.modulo.raccoglitore.aggiungi(["x"], 0.0)
    l._tasto(0x41, "a", 1.0)
    assert l.modulo.raccoglitore.tempo(9.0) is None


def test_al_focus_nel_terminale_si_copia_la_riga_del_cursore(lettore_finto, console, lettore, monkeypatch):
    l = _tastiera(lettore_finto)
    l._nav = l._scelta_detta = l._scheda = l._col_focus = l._rimandato = None
    l._finestra, l._intestazione = 0, ""
    l.modulo = console.ModuloConsole(l)
    monkeypatch.setattr(lettore.eventi, "riga_e_posizione", lambda: ("C:\\>dir", 7))
    l._modulo_del_focus = lambda d: None
    l._ultimo, l._ultimo_a = None, 0.0
    l._focus(dict(TERMINALE), 1.0)
    assert l._riga == ("C:\\>dir", 7)


# --- l'output di Windows Terminal dalle notifiche ----------------------------------------------------

@pytest.fixture
def con_notifiche(lettore_finto, lettore, console, monkeypatch):
    l = lettore_finto
    l._annunciati, l._detti_da_app, l._q = {}, {}, queue.Queue()
    l.modulo = console.ModuloConsole(l)
    monkeypatch.setattr(lettore, "processi_davanti", lambda: {5})
    return l


def test_l_output_del_terminale_va_al_modulo_e_non_si_dice_come_avviso(con_notifiche):
    l = con_notifiche
    l._notifica("ciao\nC:\\>\n", 5, "TerminalTextOutput", 1.0)
    assert l.voce.detto == [] and l.modulo.raccoglitore.tempo(9.0) == ["ciao", "C:\\>"]


def test_le_altre_notifiche_si_dicono_come_prima(con_notifiche, moduli):
    l = con_notifiche
    l._notifica("Copiato", 5, "Altro", 1.0)
    assert l.voce.detto == ["Copiato"]
    l.modulo = moduli.Modulo(l)
    l._notifica("ciao\nC:\\>\n", 5, "TerminalTextOutput", 1.0)
    assert l.voce.detto[-1] == "ciao C:\\>"           # fuori dalla console, come oggi: testo su una riga


def test_una_notifica_da_un_app_dietro_non_si_dice(con_notifiche):
    l = con_notifiche
    l._notifica("ciao\n", 9, "TerminalTextOutput", 1.0)
    assert l.voce.detto == [] and l.modulo.raccoglitore.tempo(9.0) is None


def test_l_output_si_dice_riga_per_riga(con_notifiche):
    l = con_notifiche
    l._output_console(["a", "b"], 1.0)
    assert l.voce.detto == ["a", "b"]


def test_quando_l_output_si_calma_va_in_coda_al_lettore(con_notifiche):
    l = con_notifiche
    l.modulo.raccoglitore.aggiungi(["ciao"], 1.0)
    l.modulo.giro(1.05)
    assert l._q.empty()
    l.modulo.giro(1.3)
    assert l._q.get_nowait()[:2] == ("output_console", ["ciao"])
