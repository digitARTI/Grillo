# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della base IAccessible2 che non dipendono da Windows (grillo/ia2.py)."""

from grillo import ia2


def test_ia2_attributes_are_split():
    assert ia2.attributes("Formula:A1*2;Note:;rowindextext:2;") == {"Formula": "A1*2", "Note": "", "rowindextext": "2"}
    assert ia2.attributes("") == {}


def test_in_attributes_colon_and_semicolon_are_escaped_with_a_backslash():
    assert ia2.attributes(r"a\:b:c\;d;e:f\\;") == {"a:b": "c;d", "e": "f\\"}
    assert ia2.attributes("senza;") == {}                 # un pezzo senza «:» non è un attributo


def test_reader_units_become_ia2_boundaries():
    # Le unità di testo di UI Automation (eventi: carattere 0, parola 2, riga 3) e i confini IA2.
    assert ia2.BOUNDARIES == {0: 0, 2: 1, 3: 4}
