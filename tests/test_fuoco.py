# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della scelta tra il focus chiesto a Windows e quello dell'ultimo evento (girano ovunque)."""

from grillo import fuoco as f

PANNELLO = {"tipo": 50033, "nome": "", "classe": "Microsoft.UI.Content.DesktopChildSiteBridge"}
PULSANTE = {"tipo": 50000, "nome": "Nuova chat"}


def test_un_pannello_senza_nome_e_vuoto():
    assert f.vuoto(PANNELLO) and f.vuoto(None) and f.vuoto({})
    assert not f.vuoto(PULSANTE) and not f.vuoto({"tipo": 50033, "nome": "Barra laterale"})


def test_pannello_vuoto_e_evento_buono_nella_stessa_finestra_vale_l_evento():
    assert f.meglio_l_evento(PANNELLO, PULSANTE, 100, 100)


def test_se_windows_risponde_bene_vale_la_risposta():
    assert not f.meglio_l_evento(PULSANTE, {"tipo": 50004, "nome": "Scrivi"}, 100, 100)


def test_evento_di_un_altra_finestra_non_vale():
    assert not f.meglio_l_evento(PANNELLO, PULSANTE, 100, 200)
    assert not f.meglio_l_evento(PANNELLO, PULSANTE, 0, 0)


def test_senza_evento_o_con_evento_vuoto_resta_la_risposta():
    assert not f.meglio_l_evento(PANNELLO, None, 100, 100)
    assert not f.meglio_l_evento(PANNELLO, dict(PANNELLO), 100, 100)
