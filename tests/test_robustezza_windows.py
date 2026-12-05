# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove delle reti di sicurezza del lettore: avvisi delle app ospitate, tempi massimi di UI Automation,
voce che non parte al primo colpo. Servono Windows; altrove si saltano."""

import sys
import time
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


class VoceFinta:
    def __init__(self):
        self.detti = []

    def di(self, testo, **_):
        self.detti.append(testo)


@pytest.fixture
def lettore():
    modulo = pytest.importorskip("grillo.lettore")
    finto = SimpleNamespace(voce=VoceFinta(), _annunciati={}, _detti_da_app={},
                            braille=pytest.importorskip("grillo.braille").Braille(None))
    return modulo, finto


def test_vale_l_avviso_del_processo_ospitato_nella_finestra(lettore, monkeypatch):
    # Nuovo Teams o WhatsApp: la finestra è dell'app, la pagina (che manda l'avviso) di msedgewebview2.
    modulo, finto = lettore
    monkeypatch.setattr(modulo, "processi_davanti", lambda: {100, 200})
    modulo.Lettore._annuncio(finto, "Nuovo messaggio da Anna", 200, time.perf_counter())
    assert finto.voce.detti == ["Nuovo messaggio da Anna"]


def test_l_avviso_di_un_app_dietro_non_vale(lettore, monkeypatch):
    modulo, finto = lettore
    monkeypatch.setattr(modulo, "processi_davanti", lambda: {100, 200})
    modulo.Lettore._annuncio(finto, "Download completato", 300, time.perf_counter())
    assert finto.voce.detti == []


def test_i_processi_davanti_comprendono_quello_della_finestra():
    modulo = pytest.importorskip("grillo.lettore")
    import ctypes
    from ctypes import wintypes

    hwnd = modulo.user32.GetForegroundWindow()
    pids = modulo.processi_davanti()
    assert isinstance(pids, set)
    if hwnd:  # via SSH, senza nessuno collegato, può non esserci una finestra in primo piano
        pid = wintypes.DWORD()
        modulo.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        assert pid.value in pids


def test_ui_automation_non_aspetta_20_secondi_un_app_bloccata():
    eventi = pytest.importorskip("grillo.eventi")
    uia = eventi.uia()
    assert uia.TransactionTimeout == eventi.ATTESA_DOMANDA
    assert uia.ConnectionTimeout == eventi.ATTESA_CONNESSIONE


def test_la_voce_che_non_parte_riprova_e_poi_parla(monkeypatch):
    parlato = pytest.importorskip("grillo.parlato")
    monkeypatch.setattr(parlato, "ATTESE_VOCE", (0.05,))
    monkeypatch.setattr(parlato, "segnale_errore", lambda: None)
    vero = parlato.Voce._apri
    tentativi = []

    def apri(self):
        tentativi.append(1)
        if len(tentativi) < 3:
            raise OSError("servizio audio non ancora pronto")
        return vero(self)

    monkeypatch.setattr(parlato.Voce, "_apri", apri)
    monkeypatch.setattr(parlato.Voce, "_carica_piper", lambda self: None)
    v = parlato.Voce(muta=True)
    assert v._pronta.wait(5)  # chi aspetta la voce non resta fermo anche se non è partita
    fine = time.monotonic() + 10
    while not v.motore and time.monotonic() < fine:
        time.sleep(0.02)
    assert len(tentativi) == 3 and v.motore
    v.di("prova")
    v.aspetta(5)
    assert "prova" in [d[0] if isinstance(d, tuple) else d for d in v.detto]
