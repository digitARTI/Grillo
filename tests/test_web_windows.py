# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della navigazione nelle pagine web per tipo (H, K, ... e il rotore): web.py carica user32, quindi serve Windows.

Si lanciano su Windows (python -m pytest tests/test_web_windows.py); altrove si saltano.
"""

import sys
from types import SimpleNamespace

import pytest

from grillo.i18n import _

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


@pytest.fixture(scope="module")
def web():
    return pytest.importorskip("grillo.web")


def _titolo(nome, livello):
    return _("{name}, heading level {level}").format(name=nome, level=livello)


def _non_ce_ne(dove):
    return _("There are no {things} {where}").format(things=_("more headings"), where=_(dove))


def _voce(web, nome, tipo=50020, livello=0):
    v = web.Voce_()
    v.el, v.rid, v.nome, v.tipo, v.livello, v.rif, v.aria, v.tab = (
        SimpleNamespace(GetCurrentPattern=lambda n: None), (nome,), nome, tipo, livello, 0, "", False)
    return v


@pytest.fixture
def pagina_finta(web):
    """Una pagina senza thread di lettura: un paragrafo e un titolo, il cursore sul paragrafo."""
    p = web.Pagina.__new__(web.Pagina)
    detto = []
    p.voce = SimpleNamespace(detto=detto, di=lambda testo, *a, **k: detto.append(testo))
    p.ruoli = {}
    p.indice = web.Indice(7, "Pagina")
    p.indice.voci = [_voce(web, "Benvenuti"), _voce(web, "Notizie", livello=2)]
    p.cursore = 0
    p._sospeso = p._continua = None
    p._in_corso = True  # la lettura del resto è già in corso: _richiedi non fa niente
    return p


def test_titoli_oltre_la_parte_letta_aspetta(language, pagina_finta, web):
    from grillo.tasti import VK

    pagina_finta.cursore = 1               # sull'ultimo titolo letto
    pagina_finta.indice.completo = False   # nessun titolo nella parte letta
    pagina_finta.vai_tipo(VK["h"], False, 0.0)
    assert pagina_finta._sospeso is not None and not any(d.startswith(_("There are no {things} {where}").split("{")[0]) for d in pagina_finta.voce.detto)
    assert pagina_finta.voce.detto == [_("Reading the rest of the page")]


def test_titolo_trovato(language, pagina_finta):
    from grillo.tasti import VK

    pagina_finta.vai_tipo(VK["h"], False, 0.0)
    assert pagina_finta.cursore == 1 and pagina_finta.voce.detto == [_titolo("Notizie", 2)]
    if language == "it":  # ancora
        assert pagina_finta.voce.detto == ["Notizie, titolo di livello 2"]


def test_all_indietro_non_si_aspetta(language, pagina_finta):
    from grillo.tasti import VK

    pagina_finta.indice.completo = False   # all'indietro c'è già tutto
    pagina_finta.vai_tipo(VK["h"], True, 0.0)
    assert pagina_finta._sospeso is None and pagina_finta.voce.detto == [_non_ce_ne("above")]
    if language == "it":  # ancora
        assert pagina_finta.voce.detto == ["Non ci sono altri titoli prima"]


def test_il_tasto_h_passa_dalla_stessa_strada(language, pagina_finta, web, monkeypatch):
    from grillo.tasti import VK

    monkeypatch.setattr(web.user32, "GetForegroundWindow", lambda: 7)
    monkeypatch.setattr(web, "titolo_finestra", lambda hwnd: "Pagina")
    pagina_finta.cursore = 1
    pagina_finta.indice.completo = False
    pagina_finta.rapido(False, False, VK["h"], 0.0)
    assert pagina_finta._sospeso is not None
    pagina_finta.indice.voci.append(_voce(web, "Contatti", livello=2))
    pagina_finta._sospeso[2]()             # arriva il resto della pagina: il tasto si rifà
    assert pagina_finta.voce.detto[-1] == _titolo("Contatti", 2)


def test_il_rotore_su_una_pagina_cambiata_non_usa_l_indice_vecchio(language, pagina_finta, web, monkeypatch):
    from grillo.tasti import VK

    monkeypatch.setattr(web.user32, "GetForegroundWindow", lambda: 7)
    monkeypatch.setattr(web, "titolo_finestra", lambda hwnd: "Un'altra pagina")
    arrivati, richiesti = [], []
    pagina_finta._arriva = lambda pos, t, testo=None: arrivati.append(pos)
    pagina_finta._richiedi = richiesti.append
    pagina_finta.tasti = SimpleNamespace(rapidi=None)
    pagina_finta.dal_rotore(VK["h"], False, 0.0)
    assert pagina_finta.voce.detto == [_("Page loading")] and arrivati == []
    if language == "it":  # ancora
        assert pagina_finta.voce.detto == ["Pagina in caricamento"]
    assert pagina_finta.indice is None and richiesti == [7]


def test_il_rotore_va_al_titolo_e_rilegge_l_indice_vecchio(language, pagina_finta, web, monkeypatch):
    from grillo.tasti import VK

    monkeypatch.setattr(web.user32, "GetForegroundWindow", lambda: 7)
    monkeypatch.setattr(web, "titolo_finestra", lambda hwnd: "Pagina")
    richiesti = []
    pagina_finta._richiedi = richiesti.append
    pagina_finta.indice.quando -= web.VECCHIO + 1
    pagina_finta.dal_rotore(VK["h"], False, 0.0)
    assert pagina_finta.voce.detto == [_titolo("Notizie", 2)] and richiesti == [7]


def test_il_rotore_con_un_altra_finestra_davanti_esce_dalla_pagina(pagina_finta, web, monkeypatch):
    from grillo.tasti import VK

    monkeypatch.setattr(web.user32, "GetForegroundWindow", lambda: 8)
    pagina_finta.tasti = SimpleNamespace(rapidi=None)
    pagina_finta.dal_rotore(VK["h"], False, 0.0)
    assert pagina_finta.voce.detto == [] and pagina_finta.cursore == 0
