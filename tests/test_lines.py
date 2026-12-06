# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove di lines.py: la riga del cursore dentro un testo di più righe (girano ovunque)."""

from grillo import lines


def test_a_single_line_stays_as_it_is():
    assert lines.line_at("Seconda riga qui\r", 3) == "Seconda riga qui\r"
    assert lines.line_at("", 0) == ""


def test_in_a_multi_line_text_the_cursor_line_counts():
    # l'area di testo di una pagina in Chrome: come «riga» arriva tutto il campo
    text = "riga uno\nriga due\nriga tre"
    assert lines.line_at(text, 0) == "riga uno"
    assert lines.line_at(text, 8) == "riga uno"      # in fondo alla prima riga, prima dell'a capo
    assert lines.line_at(text, 9) == "riga due"      # all'inizio della seconda
    assert lines.line_at(text, 12) == "riga due"
    assert lines.line_at(text, len(text)) == "riga tre"


def test_windows_newlines_and_empty_lines():
    assert lines.line_at("uno\r\n\r\ntre", 5) == ""
    assert lines.line_at("uno\r\ndue", 6) == "due"


def test_position_outside_the_text_does_not_break():
    assert lines.line_at("uno\ndue", 99) == "due" and lines.line_at("uno\ndue", -3) == "uno"
