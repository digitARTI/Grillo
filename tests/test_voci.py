# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove dell'elenco delle voci di Windows: la logica pura gira ovunque, l'elenco vero solo su Windows."""

import sys

import pytest

from grillo import voci as v

ELSA = {"nome": "Microsoft Elsa - Italian (Italy)", "lingua": "410"}
ELSA_DESKTOP = {"nome": "Microsoft Elsa Desktop - Italian (Italy)", "lingua": "410"}
ZIRA = {"nome": "Microsoft Zira Desktop - English (United States)", "lingua": "409"}
ANNA = {"nome": "Anna - tedesco", "lingua": "407"}


def test_la_prima_scelta_e_la_predefinita():
    assert v.scelte([ZIRA, ELSA])[0] == ("", "Predefinita: la prima voce italiana")


def test_prima_le_italiane_poi_le_altre_in_ordine_alfabetico():
    nomi = [valore for valore, _ in v.scelte([ZIRA, ANNA, ELSA_DESKTOP, ELSA])[1:]]
    assert nomi == [ELSA["nome"], ELSA_DESKTOP["nome"], ANNA["nome"], ZIRA["nome"]]


def test_la_stessa_voce_in_due_posti_compare_una_volta():
    assert len(v.scelte([ZIRA, dict(ZIRA), ELSA])) == 3


def test_una_voce_scelta_che_non_c_e_piu_resta_in_elenco():
    s = v.scelte([ELSA], "Loquendo Paola")
    assert s[-1] == ("Loquendo Paola", "Loquendo Paola (non trovata)") and v.indice(s, "Loquendo Paola") == len(s) - 1


def test_l_indice_segue_il_valore_salvato_anche_se_e_un_pezzo_del_nome():
    s = v.scelte([ZIRA, ELSA_DESKTOP, ELSA], "zira")
    assert s[v.indice(s, "zira")][0] == ZIRA["nome"] and len(s) == 4
    assert v.indice(s, "") == 0


def test_trova_preferisce_il_nome_esatto_al_pezzo():
    nomi = [ELSA_DESKTOP["nome"], ELSA["nome"]]
    assert v.trova(nomi, "Microsoft Elsa - Italian (Italy)") == 1
    assert v.trova(nomi, "elsa") == 0 and v.trova(nomi, "") is None and v.trova(nomi, "paola") is None


@pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")
def test_su_windows_c_e_almeno_una_voce_con_nome_e_lingua():
    elenco = v.elenco()
    assert elenco and all(e["nome"] and isinstance(e["lingua"], str) for e in elenco)
    assert len({e["nome"] for e in elenco}) == len(elenco)
