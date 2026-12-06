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
    assert l.modulo.raccoglitore.ready_lines(9.0) is None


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
    l._annunciati, l._detti_da_app, l._q, l._console_a = {}, {}, queue.Queue(), -100.0
    l.voce.parla = lambda: False
    l.modulo = console.ModuloConsole(l)
    monkeypatch.setattr(lettore, "processi_davanti", lambda: {5})
    return l


def test_l_output_del_terminale_va_al_modulo_e_non_si_dice_come_avviso(con_notifiche):
    l = con_notifiche
    l._notifica("ciao\nC:\\>\n", 5, "TerminalTextOutput", 1.0)
    assert l.voce.detto == [] and l.modulo.raccoglitore.ready_lines(9.0) == ["ciao", "C:\\>"]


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
    assert l.voce.detto == [] and l.modulo.raccoglitore.ready_lines(9.0) is None


def test_l_output_si_dice_riga_per_riga(con_notifiche):
    l = con_notifiche
    l._console_a = -100.0
    l._output_console(l.modulo, ["a", "b"], l.modulo.generazione, 1.0)
    assert l.voce.detto == ["a", "b"]


def test_quando_l_output_si_calma_va_in_coda_al_lettore(con_notifiche):
    l = con_notifiche
    l.modulo.raccoglitore.aggiungi(["ciao"], 1.0)
    l.modulo.giro(1.05)
    assert l._q.empty()
    l.modulo.giro(1.3)
    evento = l._q.get_nowait()
    assert evento[0] == "output_console" and evento[2] == ["ciao"]


# --- l'output della console classica --------------------------------------------------------------------

P = "C:\\Windows\\System32>"


@pytest.fixture
def classica(lettore_finto, console):
    """Il modulo con lo schermo e l'iscrizione finti: le prove cambiano `schermo` e chiamano giro()."""
    l = lettore_finto
    l._q = queue.Queue()
    m = console.ModuloConsole(l)
    m._avvia = lambda: None                       # niente thread: il giro lo fanno le prove
    m.schermo = ([P], 0)
    m.iscritte, m.tolte = [], []
    m._iscrivi = lambda hwnd: m.iscritte.append(hwnd) or f"elemento {hwnd}"
    m._togli = lambda: m.tolte.append(1)
    m._leggi_schermo = lambda elemento: m.schermo
    return l, m


def test_la_prima_lettura_fa_solo_la_copia(classica):
    l, m = classica
    m.su_focus(dict(CLASSICA), 41)
    m.giro(1.0)
    m.schermo = ([P + "echo ciao", "ciao", P], 2)
    m.cambiato(1.1)
    m.giro(1.3)                                   # calma passata: le righe nuove vanno al raccoglitore
    m.giro(1.6)
    evento = l._q.get_nowait()
    assert evento[0] == "output_console" and evento[2] == ["ciao", P] and l._q.empty()


def test_scrivere_sul_prompt_non_manda_niente(classica):
    l, m = classica
    m.su_focus(dict(CLASSICA), 41)
    m.giro(1.0)
    m.schermo = ([P + "e"], 0)
    m.cambiato(1.1)
    m.giro(1.3)
    m.giro(1.6)
    assert l._q.empty()


def test_la_stessa_finestra_non_si_iscrive_due_volte(classica):
    l, m = classica
    m.su_focus(dict(CLASSICA), 41)
    m.su_focus(dict(CLASSICA), 41)
    m.giro(1.0)
    m.giro(1.1)
    assert m.iscritte == [41]


def test_un_altra_finestra_toglie_la_vecchia_iscrizione(classica):
    l, m = classica
    m.su_focus(dict(CLASSICA), 41)
    m.giro(1.0)
    m.su_focus(dict(CLASSICA, hwnd=42), 42)
    m.giro(1.1)
    assert m.iscritte == [41, 42] and m.tolte == [1]
    m.lasciato()
    m.giro(1.2)
    assert m.tolte == [1, 1]


def test_il_terminale_non_si_iscrive(classica):
    l, m = classica
    m.su_focus(dict(TERMINALE), 40)
    m.giro(1.0)
    assert m.iscritte == []


def test_togliere_l_iscrizione_su_una_console_chiusa_non_ferma_il_giro(classica):
    l, m = classica

    def rotto():
        raise OSError("elemento non più disponibile")

    m.su_focus(dict(CLASSICA), 41)
    m.giro(1.0)
    m._togli = rotto
    m.lasciato()
    m.giro(1.1)                                   # non solleva
    m.su_focus(dict(CLASSICA, hwnd=43), 43)
    m.giro(1.2)
    assert m.iscritte == [41, 43]


def test_su_focus_non_salta_mai_l_annuncio(classica):
    l, m = classica
    assert m.su_focus(dict(CLASSICA), 41) is False and m.su_focus(dict(TERMINALE), 40) is False


# --- Windows Terminal: il comando richiamato con le frecce non si ripete ----------------------------------

def test_il_comando_richiamato_con_la_freccia_non_si_ripete(con_notifiche, console):
    import time

    l = con_notifiche
    l.modulo.tasto(0x26)                                   # freccia su: la riga la legge il cursore
    assert l.modulo.avviso("dir C:\\Windows\\Fonts /b", console.OUTPUT_ACTIVITY, time.perf_counter())
    assert l.modulo.raccoglitore.ready_lines(time.perf_counter() + 9) is None


def test_il_completamento_con_tab_si_dice(con_notifiche, console):
    import time

    l = con_notifiche
    l.modulo.tasto(0x09)
    l.modulo.avviso("cd C:\\Windows", console.OUTPUT_ACTIVITY, time.perf_counter())
    assert l.modulo.raccoglitore.ready_lines(time.perf_counter() + 9) == ["cd C:\\Windows"]


def test_dopo_la_freccia_l_output_di_piu_righe_si_dice(con_notifiche, console):
    import time

    l = con_notifiche
    l.modulo.tasto(0x26)
    l.modulo.avviso("uno\ndue\n", console.OUTPUT_ACTIVITY, time.perf_counter())
    assert l.modulo.raccoglitore.ready_lines(time.perf_counter() + 9) == ["uno", "due"]



# --- dalla revisione finale: un tasto ferma anche l'output già in coda, e non si accumula ---------------------

class VoceCheParla:
    def __init__(self):
        self.detto, self.zittita, self.parla_ancora = [], 0, False

    def di(self, testo, **k):
        self.detto.append(testo)

    def parla(self):
        return self.parla_ancora

    def taci_lettura(self):
        self.zittita += 1


def test_un_tasto_ferma_anche_l_output_gia_in_coda(con_notifiche):
    l = con_notifiche
    l.modulo.raccoglitore.aggiungi(["ciao"], 1.0)
    l.modulo.giro(1.3)
    evento = l._q.get_nowait()
    l.modulo.tasto(0x11)                       # Control, dopo che le righe erano già in coda al lettore
    getattr(l, "_" + evento[0])(*evento[1:])
    assert l.voce.detto == []


def test_l_output_che_non_si_ferma_non_si_accumula_nella_voce(con_notifiche):
    l = con_notifiche
    l.voce = VoceCheParla()
    l.modulo.raccoglitore.aggiungi(["a"], 1.0)
    l.modulo.giro(1.3)
    evento = l._q.get_nowait()
    getattr(l, "_" + evento[0])(*evento[1:])
    assert l.voce.zittita == 0 and l.voce.detto == ["a"]
    l.voce.parla_ancora = True                 # sta ancora dicendo le righe di prima
    l.modulo.raccoglitore.aggiungi(["b"], 2.0)
    l.modulo.giro(2.3)
    evento = l._q.get_nowait()
    getattr(l, "_" + evento[0])(*evento[1:])
    assert l.voce.zittita == 1 and l.voce.detto[-1] == "b"
