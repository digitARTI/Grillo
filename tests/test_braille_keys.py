# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della mappa dei tasti della barra e della scrittura dalla tastiera braille (braille_keys.py)."""

import json

from grillo import braille_keys as bt
from grillo.braille_translate import back_8_dots, table_8_dots

COMMANDS = {"leggi_da_qui", "menu", "leggi_focus"}


def test_the_base_map_is_like_the_nvda_one():
    m = bt.key_map(None, COMMANDS)
    assert m["punto1+spazio"] == "tasti:su" and m["punto1+punto5+spazio"] == "tasti:esc"
    assert m[bt.key(["spazio", "punto3", "punto4"])] == "tasti:win"
    assert m["punto7"] == "tasti:backspace" and m["avanti"] == "barra:avanti"
    assert m["punto1+punto2+punto3+punto4+punto5+punto6+spazio"] == "comando:leggi_da_qui"


def test_a_command_that_does_not_exist_does_not_enter_the_map():
    assert "punto1+punto3+punto4+punto5+spazio" not in bt.key_map(None, {"leggi_da_qui"})


def test_the_user_choices_add_replace_and_remove(tmp_path):
    f = tmp_path / "braille_tasti.json"
    f.write_text(json.dumps({"spazio+punto1+punto4": "comando:leggi_focus", "punto8": None,
                             "avanti": "tasti:paggiu", "punto2+spazio": "tasti:boh", "punto5+spazio": "comando:x",
                             "punto6+spazio": "volare"}), encoding="utf-8")
    m = bt.key_map(f, COMMANDS)
    assert m["punto1+punto4+spazio"] == "comando:leggi_focus"
    assert "punto8" not in m and m["avanti"] == "tasti:paggiu"
    assert "punto2+spazio" not in m and "punto5+spazio" not in m and m["punto6+spazio"] == "tasti:destra"


def test_a_broken_file_leaves_the_base_map(tmp_path):
    f = tmp_path / "braille_tasti.json"
    f.write_text("[1, 2", encoding="utf-8")
    assert bt.key_map(f, COMMANDS) == bt.key_map(None, COMMANDS)


def test_combinations_and_dots():
    assert bt.combination("maiusc+tab") == [(0x10, False), (0x09, False)]
    assert bt.combination("win+d") == [(0x5B, True), (ord("D"), False)]
    assert bt.combination("ctrl+boh") is None
    assert bt.only_dots({"punto1", "punto2"}) and not bt.only_dots({"punto1", "spazio"}) and not bt.only_dots(set())
    assert bt.dots({"punto1", "punto7"}) == 0x41


def _cells(text):
    return table_8_dots(text)[0]


def test_writing_letter_by_letter_with_the_8_dot_table():
    s = bt.Writing(back_8_dots)
    assert [s.cell(c) for c in _cells("Ciao")] == [(0, "C"), (0, "i"), (0, "a"), (0, "o")]
    assert s.delete() == (1, "")    # punto 7: via l'ultima lettera
    s.end()
    assert s.delete() == (1, "")    # fuori da una parola: un Backspace


def test_a_sign_that_changes_the_next_cell_is_corrected():
    # Come il segno di maiuscola a 6 punti: da solo non scrive niente, con la lettera dopo diventa «C».
    def back(cells):
        out, capital = "", False
        for c in cells:
            if c == 0x28:
                capital = True
                continue
            ch = {0x09: "c", 0x01: "a"}.get(c, "?")
            out += ch.upper() if capital else ch
            capital = False
        return out

    s = bt.Writing(back)
    assert s.cell(0x28) == (0, "")
    assert s.cell(0x09) == (0, "C")
    assert s.cell(0x01) == (0, "a")
    assert s.delete() == (1, "")
    assert s.delete() == (1, "")    # via la C: resta il segno, che da solo non scrive
    assert s.delete() == (0, "")
