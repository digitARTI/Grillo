# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del focus dentro le pagine ospitate (WhatsApp): servono Windows e il modulo degli eventi.

Si lanciano su Windows (python -m pytest tests/test_fuoco_windows.py); altrove si saltano.
"""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


class Elemento:
    """Un elemento finto di UI Automation: risponde solo alle proprietà date."""

    def __init__(self, **valori):
        self.valori = valori

    def GetCachedPropertyValue(self, pid):
        from grillo import eventi

        nome = next(n for n, p in eventi.PROPRIETA.items() if p == pid)
        return self.valori.get(nome)


@pytest.fixture
def eventi(monkeypatch):
    modulo = pytest.importorskip("grillo.eventi")
    pannello = Elemento(tipo=50033, nome="", classe="Microsoft.UI.Content.DesktopChildSiteBridge")
    finta = type("Uia", (), {"GetFocusedElementBuildCache": lambda self, c: pannello})()
    monkeypatch.setattr(modulo, "uia", lambda: finta)
    monkeypatch.setattr(modulo, "cache", lambda: None)
    monkeypatch.setattr(modulo, "_davanti", lambda: 100)
    monkeypatch.setattr(modulo, "_ultimo_focus", None)
    return modulo


def test_senza_eventi_resta_quello_che_dice_windows(eventi):
    assert eventi.focus_ora()["tipo"] == 50033


def test_dentro_una_pagina_ospitata_vale_l_elemento_dell_evento(eventi):
    eventi.segna_focus(Elemento(tipo=50000, nome="Nuova chat"), 100)
    d = eventi.focus_ora()
    assert (d["tipo"], d["nome"]) == (50000, "Nuova chat")
    assert eventi.elemento_focus().valori["nome"] == "Nuova chat"


def test_l_evento_di_un_altra_finestra_non_vale(eventi):
    eventi.segna_focus(Elemento(tipo=50000, nome="Nuova chat"), 200)
    assert eventi.focus_ora()["tipo"] == 50033


def test_se_windows_risponde_bene_l_evento_non_serve(eventi, monkeypatch):
    campo = Elemento(tipo=50004, nome="Cerca")
    finta = type("Uia", (), {"GetFocusedElementBuildCache": lambda self, c: campo})()
    monkeypatch.setattr(eventi, "uia", lambda: finta)
    eventi.segna_focus(Elemento(tipo=50000, nome="Nuova chat"), 100)
    assert eventi.focus_ora()["nome"] == "Cerca"
