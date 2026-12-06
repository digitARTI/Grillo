# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the IAccessible2 base that do not depend on Windows (grillo/ia2.py)."""

from grillo import ia2


def test_ia2_attributes_are_split():
    assert ia2.attributes("Formula:A1*2;Note:;rowindextext:2;") == {"Formula": "A1*2", "Note": "", "rowindextext": "2"}
    assert ia2.attributes("") == {}


def test_in_attributes_colon_and_semicolon_are_escaped_with_a_backslash():
    assert ia2.attributes(r"a\:b:c\;d;e:f\\;") == {"a:b": "c;d", "e": "f\\"}
    assert ia2.attributes("senza;") == {}                 # a piece without ":" is not an attribute


def test_reader_units_become_ia2_boundaries():
    # The UI Automation text units (events: character 0, word 2, line 3) and the IA2 boundaries.
    assert ia2.BOUNDARIES == {0: 0, 2: 1, 3: 4}
