# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della mappa dei tasti della barra e della scrittura dalla tastiera braille (braille_keys.py)."""

import json

from grillo import braille_keys as bt
from grillo.braille_translate import back_8_dots, table_8_dots

COMMANDS = {"read_from_here", "menu", "read_focus"}


def test_the_base_map_is_like_the_nvda_one():
    m = bt.key_map(None, COMMANDS)
    assert m["dot1+space"] == "keys:up" and m["dot1+dot5+space"] == "keys:esc"
    assert m[bt.key(["space", "dot3", "dot4"])] == "keys:win"
    assert m["dot7"] == "keys:backspace" and m["forward"] == "display:forward"
    assert m["dot1+dot2+dot3+dot4+dot5+dot6+space"] == "command:read_from_here"


def test_a_command_that_does_not_exist_does_not_enter_the_map():
    assert "dot1+dot3+dot4+dot5+space" not in bt.key_map(None, {"read_from_here"})


def test_the_user_choices_add_replace_and_remove(tmp_path):
    f = tmp_path / "braille_keys.json"
    f.write_text(json.dumps({"space+dot1+dot4": "command:read_focus", "dot8": None,
                             "forward": "keys:pagedown", "dot2+space": "keys:boh", "dot5+space": "command:x",
                             "dot6+space": "volare"}), encoding="utf-8")
    m = bt.key_map(f, COMMANDS)
    assert m["dot1+dot4+space"] == "command:read_focus"
    assert "dot8" not in m and m["forward"] == "keys:pagedown"
    assert "dot2+space" not in m and "dot5+space" not in m and m["dot6+space"] == "keys:right"


def test_the_italian_vocabulary_of_015_is_accepted(tmp_path):
    """braille_tasti.json of 0.1.x, written by hand: Italian gestures, kinds, keys, display actions and
    command ids keep working (decision 4), and mean what the English names mean."""
    f = tmp_path / "braille_tasti.json"
    f.write_text(json.dumps({"spazio+punto1+punto4": "comando:leggi_focus", "punto8": None,
                             "avanti": "tasti:paggiu", "indietro": "barra:studio",
                             "joystick_centro": "tasti:maiusc+invio", "tasto_inizio": "tasti:ctrl+inizio",
                             "bilanciere_premuto": "barra:indietro", "spazio_sinistro+punto2": "comando:dove_sono",
                             "punto2+spazio": "comando:x"}), encoding="utf-8")
    m = bt.key_map(f, COMMANDS | {"where_am_i"})
    assert m["dot1+dot4+space"] == "command:read_focus" and "dot8" not in m
    assert m["forward"] == "keys:pagedown" and m["back"] == "display:study"
    assert m["joystick_center"] == "keys:shift+enter" and m["key_home"] == "keys:ctrl+home"
    assert m["rocker_pressed"] == "display:back" and m["dot2+space_left"] == "command:where_am_i"
    assert "dot2+space" not in m
    # The same file with English names gives the same map.
    english = tmp_path / "braille_keys.json"
    english.write_text(json.dumps({"space+dot1+dot4": "command:read_focus", "dot8": None,
                                   "forward": "keys:pagedown", "back": "display:study",
                                   "joystick_center": "keys:shift+enter", "key_home": "keys:ctrl+home",
                                   "rocker_pressed": "display:back", "space_left+dot2": "command:where_am_i",
                                   "dot2+space": "command:x"}), encoding="utf-8")
    assert bt.key_map(english, COMMANDS | {"where_am_i"}) == m


def test_driver_names_become_english():
    assert bt.gesture_names({"punto1", "spazio", "joystick_su", "bilanciere_giu", "tasto_canc",
                             "instradamento2_5", "carattere:è", "avanti", "indietro", "b10"}) == {
        "dot1", "space", "joystick_up", "rocker_down", "key_delete", "routing2_5", "char:è", "forward", "back", "b10"}
    assert bt.gesture_names({"dot1", "space", "char:a"}) == {"dot1", "space", "char:a"}


def test_a_broken_file_leaves_the_base_map(tmp_path):
    f = tmp_path / "braille_keys.json"
    f.write_text("[1, 2", encoding="utf-8")
    assert bt.key_map(f, COMMANDS) == bt.key_map(None, COMMANDS)


def test_combinations_and_dots():
    assert bt.combination("shift+tab") == [(0x10, False), (0x09, False)]
    assert bt.combination("maiusc+tab") == [(0x10, False), (0x09, False)]  # the key names of 0.1.x
    assert bt.combination("win+d") == [(0x5B, True), (ord("D"), False)]
    assert bt.combination("ctrl+boh") is None
    assert bt.only_dots({"dot1", "dot2"}) and not bt.only_dots({"dot1", "space"}) and not bt.only_dots(set())
    assert bt.only_dots({"punto1", "punto2"}) and bt.dots({"punto1", "punto7"}) == 0x41
    assert bt.dots({"dot1", "dot7"}) == 0x41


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
