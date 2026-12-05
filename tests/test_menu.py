# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della logica pura dei menu classici (girano anche sul Mac: niente Windows)."""

from grillo import menu as m
from grillo.i18n import _, pgettext


def test_voce_con_scorciatoia():
    d = m.voce("Nuovo\tCtrl+N", 0, 1, 12)
    assert d["nome"] == "Nuovo" and d["di_menu"] == ["Ctrl+N"]
    assert (d["posizione"], d["quanti"]) == (1, 12)
    assert d["menu"] is True and d["abilitato"] is True and d["tipo"] == m.VOCE_DI_MENU


def test_voce_senza_scorciatoia_e_senza_posizione():
    d = m.voce("Esci", 0)
    assert d["nome"] == "Esci" and d["di_menu"] == [] and not d["posizione"] and not d["quanti"]


def test_voce_non_disponibile():
    assert m.voce("Dividi documento", m.NON_DISPONIBILE, 5, 12)["abilitato"] is False


def test_voce_spuntata_e_con_sottomenu(language):
    spuntata, sottomenu = pgettext("menu item", "checked"), _("submenu")
    assert m.voce("A capo automatico", m.SPUNTATA)["di_menu"] == [spuntata]
    assert m.voce("File recenti", m.HA_SOTTOMENU)["di_menu"] == [sottomenu]
    assert m.voce("Zoom\tCtrl+0", m.SPUNTATA | m.HA_SOTTOMENU)["di_menu"] == [spuntata, sottomenu, "Ctrl+0"]
    if language == "it":  # ancora: il catalogo italiano dice ancora «spuntata» e «sottomenu»
        assert (spuntata, sottomenu) == ("spuntata", "sottomenu")
    else:
        assert (spuntata, sottomenu) == ("checked", "submenu")


def test_voce_toglie_la_e_commerciale_della_scorciatoia():
    assert m.voce("&File", 0)["nome"] == "File"
    assert m.voce("Taglia && incolla", 0)["nome"] == "Taglia & incolla"


def test_voce_senza_nome_non_c_e():
    assert m.voce(None, 0) is None and m.voce("", 0) is None and m.voce("  \t ", 0) is None


def test_voce_stato_non_numerico():
    assert m.voce("Apri", None)["abilitato"] is True


def test_voce_di_una_tendina():
    d = m.voce("Arial Black", 0, 2, 250, tipo=m.VOCE_DI_ELENCO, classe=m.TENDINA)
    assert d["nome"] == "Arial Black" and d["tipo"] == m.VOCE_DI_ELENCO and d["di_menu"] == []
    assert (d["posizione"], d["quanti"], d["classe_menu"]) == (2, 250, m.TENDINA)


def test_in_una_tendina_il_nome_resta_com_e():
    # In un elenco «&» e il tabulatore non sono scorciatoie: fanno parte del nome.
    assert m.voce("Franklin & Gothic", 0, tipo=m.VOCE_DI_ELENCO, classe=m.TENDINA)["nome"] == "Franklin & Gothic"


def test_la_voce_di_menu_ricorda_la_sua_finestra():
    assert m.voce("Nuovo", 0)["classe_menu"] == m.CLASSE


def test_scelta_valida_ha_un_nome_e_un_ruolo_che_interessa():
    assert m.scelta_valida("Dimensione puntatore  mouse", 34) == ("Dimensione puntatore mouse", 34)
    assert m.scelta_valida("Cartelle", 37) == ("Cartelle", 37)
    assert m.scelta_valida("", 34) is None and m.scelta_valida(None, 37) is None
    assert m.scelta_valida("File", 12) is None
