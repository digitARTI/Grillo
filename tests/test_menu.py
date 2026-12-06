# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della logica pura dei menu classici (girano anche sul Mac: niente Windows)."""

from grillo import menu as m
from grillo.i18n import _, pgettext


def test_voice_with_shortcut():
    d = m.voice("Nuovo\tCtrl+N", 0, 1, 12)
    assert d["nome"] == "Nuovo" and d["di_menu"] == ["Ctrl+N"]
    assert (d["posizione"], d["quanti"]) == (1, 12)
    assert d["menu"] is True and d["abilitato"] is True and d["tipo"] == m.MENU_ITEM


def test_voice_without_shortcut_and_without_position():
    d = m.voice("Esci", 0)
    assert d["nome"] == "Esci" and d["di_menu"] == [] and not d["posizione"] and not d["quanti"]


def test_unavailable_voice():
    assert m.voice("Dividi documento", m.UNAVAILABLE, 5, 12)["abilitato"] is False


def test_checked_voice_with_a_submenu(language):
    checked, submenu = pgettext("menu item", "checked"), _("submenu")
    assert m.voice("A capo automatico", m.CHECKED)["di_menu"] == [checked]
    assert m.voice("File recenti", m.HAS_SUBMENU)["di_menu"] == [submenu]
    assert m.voice("Zoom\tCtrl+0", m.CHECKED | m.HAS_SUBMENU)["di_menu"] == [checked, submenu, "Ctrl+0"]
    if language == "it":  # ancora: il catalogo italiano dice ancora «spuntata» e «sottomenu»
        assert (checked, submenu) == ("spuntata", "sottomenu")
    else:
        assert (checked, submenu) == ("checked", "submenu")


def test_voice_removes_the_ampersand_of_the_shortcut():
    assert m.voice("&File", 0)["nome"] == "File"
    assert m.voice("Taglia && incolla", 0)["nome"] == "Taglia & incolla"


def test_voice_without_a_name_is_not_there():
    assert m.voice(None, 0) is None and m.voice("", 0) is None and m.voice("  \t ", 0) is None


def test_non_numeric_state_voice():
    assert m.voice("Apri", None)["abilitato"] is True


def test_dropdown_voice():
    d = m.voice("Arial Black", 0, 2, 250, kind=m.LIST_ITEM, class_name=m.DROPDOWN)
    assert d["nome"] == "Arial Black" and d["tipo"] == m.LIST_ITEM and d["di_menu"] == []
    assert (d["posizione"], d["quanti"], d["classe_menu"]) == (2, 250, m.DROPDOWN)


def test_in_a_dropdown_the_name_stays_as_it_is():
    # In un elenco «&» e il tabulatore non sono scorciatoie: fanno parte del nome.
    assert m.voice("Franklin & Gothic", 0, kind=m.LIST_ITEM, class_name=m.DROPDOWN)["nome"] == "Franklin & Gothic"


def test_the_menu_item_voice_remembers_its_window():
    assert m.voice("Nuovo", 0)["classe_menu"] == m.CLASS


def test_valid_choice_has_a_name_and_a_role_that_matters():
    assert m.valid_choice("Dimensione puntatore  mouse", 34) == ("Dimensione puntatore mouse", 34)
    assert m.valid_choice("Cartelle", 37) == ("Cartelle", 37)
    assert m.valid_choice("", 34) is None and m.valid_choice(None, 37) is None
    assert m.valid_choice("File", 12) is None
