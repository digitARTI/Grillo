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
    # Le interfacce di UI Automation comtypes le genera la prima volta che servono: nel lettore lo fa
    # eventi.uia(), che qui è finto. Su un PC appena preparato (la CI) senza questo mancherebbero.
    import comtypes.client

    comtypes.client.GetModule("UIAutomationCore.dll")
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


# --- caselle combinate moderne: non hanno un «valore», la voce scelta si chiede alla selezione ---

class Selezione:
    """Il pattern di selezione finto di una casella combinata: le voci scelte."""

    def __init__(self, *nomi):
        self.nomi = nomi
        self.Length = len(nomi)

    def QueryInterface(self, interfaccia):
        return self

    def GetCurrentSelection(self):
        return self

    def GetElement(self, i):
        return type("Voce", (), {"CurrentName": self.nomi[i]})()


class Combinata(Elemento):
    def __init__(self, selezione=None, **valori):
        super().__init__(tipo=50003, nome="Mostra schede", **valori)
        self.selezione = selezione

    def GetCurrentPattern(self, pid):
        return self.selezione if pid == 10001 else None


def _col_focus_su(eventi, monkeypatch, elemento):
    finta = type("Uia", (), {"GetFocusedElementBuildCache": lambda self, c: elemento})()
    monkeypatch.setattr(eventi, "uia", lambda: finta)


def test_una_combinata_senza_valore_prende_la_voce_scelta(eventi, monkeypatch):
    _col_focus_su(eventi, monkeypatch, Combinata(Selezione("3 schede più recenti")))
    d = eventi.focus_ora()
    assert (d["ha_valore"], d["valore"]) == (True, "3 schede più recenti")


def test_una_combinata_con_il_suo_valore_resta_com_e(eventi, monkeypatch):
    _col_focus_su(eventi, monkeypatch, Combinata(Selezione("altro"), ha_valore=True, valore="Home"))
    assert eventi.focus_ora()["valore"] == "Home"


def test_una_combinata_senza_niente_di_scelto_non_inventa_un_valore(eventi, monkeypatch):
    _col_focus_su(eventi, monkeypatch, Combinata(Selezione()))
    assert not eventi.focus_ora()["ha_valore"]
    _col_focus_su(eventi, monkeypatch, Combinata(None))
    assert not eventi.focus_ora()["ha_valore"]


# --- elenchi aperti (le tendine di Qt 5): la voce sta solo nell'evento di focus ---

class Voce(Elemento):
    """Una voce d'elenco finta arrivata con un evento: dice anche se ha ancora il focus."""

    def __init__(self, a_fuoco=True, **valori):
        super().__init__(tipo=50007, **valori)
        self.CurrentHasKeyboardFocus = a_fuoco


def test_con_la_tendina_aperta_vale_la_voce_dell_evento(eventi, monkeypatch):
    _col_focus_su(eventi, monkeypatch, Combinata(None, ha_valore=True, valore="Se minimizzato"))
    eventi.segna_focus(Voce(nome="Sempre"), 100)
    d = eventi.focus_ora()
    assert (d["tipo"], d["nome"]) == (50007, "Sempre")


def test_chiusa_la_tendina_la_voce_vecchia_non_vale_piu(eventi, monkeypatch):
    _col_focus_su(eventi, monkeypatch, Combinata(None, ha_valore=True, valore="Se minimizzato"))
    eventi.segna_focus(Voce(a_fuoco=False, nome="Sempre"), 100)
    assert eventi.focus_ora()["tipo"] == 50003


def test_la_voce_di_un_altra_finestra_non_vale(eventi, monkeypatch):
    _col_focus_su(eventi, monkeypatch, Combinata(None, ha_valore=True, valore="Se minimizzato"))
    eventi.segna_focus(Voce(nome="Sempre"), 200)
    assert eventi.focus_ora()["tipo"] == 50003


# --- LibreOffice Writer: Windows risponde con la finestra, il paragrafo sta nell'evento e nel testo classico ---

class Paragrafo(Elemento):
    def __init__(self, testo, a_fuoco=True):
        super().__init__(tipo=50025, nome="", rid=(42, 1, 7))
        self.CurrentHasKeyboardFocus = a_fuoco
        self.testo = testo

    def GetCurrentPropertyValue(self, pid):
        return self.testo if pid == 30093 else None


def test_il_paragrafo_di_writer_si_legge_dal_testo_classico(eventi, monkeypatch):
    _col_focus_su(eventi, monkeypatch, Elemento(tipo=50032, nome="Senza nome 1 — LibreOffice Writer"))
    eventi.segna_focus(Paragrafo("seconda  riga"), 100)
    d = eventi.focus_ora()
    assert (d["tipo"], d["nome"], d.get("paragrafo")) == (50025, "seconda riga", True)


def test_un_paragrafo_che_non_ha_piu_il_focus_non_vale(eventi, monkeypatch):
    _col_focus_su(eventi, monkeypatch, Elemento(tipo=50032, nome="Senza nome 1 — LibreOffice Writer"))
    eventi.segna_focus(Paragrafo("seconda riga", a_fuoco=False), 100)
    assert eventi.focus_ora()["tipo"] == 50032


# --- attivare un elemento che si apre e si chiude (un pulsante «Dettagli» in una pagina web) ---

class ApreEChiude:
    """Un elemento finto che espone solo «espandi e comprimi»."""

    def __init__(self, aperto):
        self.CurrentExpandCollapseState = int(aperto)
        self.fatto = []

    def GetCurrentPattern(self, pid):
        return self if pid == 10005 else None

    def QueryInterface(self, interfaccia):
        return self

    def Expand(self):
        self.fatto.append("espandi")

    def Collapse(self):
        self.fatto.append("comprimi")


def test_attivare_un_elemento_chiuso_lo_apre(eventi):
    el = ApreEChiude(aperto=False)
    assert eventi.attiva(el) and el.fatto == ["espandi"]


def test_attivare_un_elemento_aperto_lo_chiude(eventi):
    el = ApreEChiude(aperto=True)
    assert eventi.attiva(el) and el.fatto == ["comprimi"]
