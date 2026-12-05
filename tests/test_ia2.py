# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della base IAccessible2 che non dipendono da Windows (grillo/ia2.py)."""

from grillo import ia2


def test_gli_attributi_ia2_si_dividono():
    assert ia2.attributi("Formula:A1*2;Note:;rowindextext:2;") == {"Formula": "A1*2", "Note": "", "rowindextext": "2"}
    assert ia2.attributi("") == {}


def test_negli_attributi_due_punti_e_punto_e_virgola_si_scrivono_con_la_barra():
    assert ia2.attributi(r"a\:b:c\;d;e:f\\;") == {"a:b": "c;d", "e": "f\\"}
    assert ia2.attributi("senza;") == {}                 # un pezzo senza «:» non è un attributo


def test_le_unita_del_lettore_diventano_confini_ia2():
    # Le unità di testo di UI Automation (eventi: carattere 0, parola 2, riga 3) e i confini IA2.
    assert ia2.CONFINI == {0: 0, 2: 1, 3: 4}
