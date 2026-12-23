# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""grillo/app_modules/mp3directcut.py: the field values, the command kinds, the phrases and the report (runs
anywhere: the fields are read from FakeSource, nothing of Windows is loaded). The texts are those of
mp3DirectCut 2.40 seen on the test PC, in Italian and in English."""

import sys
from types import SimpleNamespace

import pytest

from grillo import i18n
from grillo.app_modules import Module, Registry
from grillo.app_modules.mp3directcut import (PLAY_BUTTONS, Mp3DirectCutModule, PlayButton, position_value,
                                             selection_value, times)
from grillo.consequences import snapshot

CTRL, SHIFT, NONE = (True, False, False), (False, True, False), (False, False, False)
VK = {"B": 0x42, "N": 0x4E, "C": 0x43, "E": 0x45, "A": 0x41, "K": 0x4B, "R": 0x52, "X": 0x58, "V": 0x56,
      "Z": 0x5A, "P": 0x50, "S": 0x53, "1": 0x31, "6": 0x36, "7": 0x37, "SPACE": 0x20, "DELETE": 0x2E,
      "LEFT": 0x25, "UP": 0x26, "RIGHT": 0x27, "DOWN": 0x28, "PRIOR": 0x21, "NEXT": 0x22, "HOME": 0x24, "END": 0x23}

POS_IT = " Totale: 0'23.01   Attuale: 0'02.24   (9%)"
POS_EN = " Total: 0'23.01   Current: 0'14.56   (63%)"
SEL_IT = " Selezione: 0'02.24 - 0'14.56 (0'12.32)"
SEL_EN = " Selection: 0'00.00 - 0'23.01 (0'23.01)"
PART_IT = " Sezione (1 / 1): 0'00.00 - 0'23.01 (0'23.01)"
PART_EN = " Part (2 / 3): 0'10.00 - 0'23.01 (0'13.01)"


class FakeSource:
    def __init__(self, text):
        self.text = text

    def read(self):
        return self.text


@pytest.fixture(autouse=True)
def language_it():
    i18n.set_language("it")
    yield
    i18n.set_language("it")


def module(position=POS_IT, selection=PART_IT, playing="stopped"):
    m = Mp3DirectCutModule(None)
    texts = {"161": position, "160": selection}
    m._fields_from(lambda control_id: FakeSource(texts[control_id]), FakeSource(playing))
    return m


def snap(position=POS_IT, selection=PART_IT, playing="stopped"):
    return snapshot(module(position, selection, playing)._watched)


m = Mp3DirectCutModule(None)


def kind(key, mods=NONE):
    return m.command_kind(VK[key], *mods)


# --- the program and the fields --------------------------------------------------------------------------------

def test_chosen_by_its_program():
    r = Registry([Mp3DirectCutModule(None)], Module(None), window_name=lambda h: "mp3directcut")
    assert r.for_device({"classe": "mp3DCWndClass"}, 1).name == "mp3directcut"


@pytest.mark.skipif(sys.platform != "win32", reason="the stock modules are built only on Windows")
def test_in_the_stock_modules():
    r = Registry.stock(None, window_name=lambda h: "mp3directcut")
    assert r.for_device({"classe": "mp3DCWndClass"}, 1).name == "mp3directcut"


def test_letters_are_commands_not_echoed():
    assert m.echoes_shortcuts() is False


def test_fields_are_position_and_selection_by_control_id():
    asked = []
    Mp3DirectCutModule(None)._fields_from(lambda cid: asked.append(cid) or FakeSource(None), FakeSource(None))
    assert asked == ["161", "160"]


def test_times_with_hours_and_comma():
    assert times("Totale: 1:02'03.50 Attuale: 0'00,25") == [3723.5, 0.25]
    assert times("nothing here") == []


def test_position_value_is_the_current_time():
    assert position_value(POS_IT).seconds == pytest.approx(2.24)
    assert position_value(POS_EN).seconds == pytest.approx(14.56)
    assert position_value(" ").seconds is None


def test_selection_value_is_the_length_or_none_for_a_part():
    assert selection_value(SEL_IT).seconds == pytest.approx(12.32)
    assert selection_value(SEL_EN).seconds == pytest.approx(23.01)
    assert selection_value(PART_IT).seconds is None
    assert selection_value(PART_EN).seconds is None
    assert selection_value(" Selezione: 0'00.00 - 0'00.00 (0'00.00)").seconds == 0


# --- the command kinds -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("key", ["LEFT", "RIGHT", "PRIOR", "NEXT", "HOME", "END"])
def test_moves(key):
    assert kind(key) == "move"
    assert kind(key, SHIFT) == "move"   # Shift+Left/Right: one frame


def test_up_and_down_go_to_the_edges_and_are_confirmed():
    assert kind("UP") == "to_begin" and kind("DOWN") == "to_end"
    assert m.confirms("to_begin") and m.confirms("to_end")   # also when the cursor was already there


@pytest.mark.parametrize("key, expected", [("B", "begin"), ("1", "begin"), ("N", "end"), ("6", "select")])
def test_selection_keys(key, expected):
    assert kind(key) == expected


@pytest.mark.parametrize("key", ["SPACE", "P", "S"])
def test_play_and_stop_keys(key):
    assert kind(key) == "play"


@pytest.mark.parametrize("key,expected", [("A", "select"), ("K", "select"), ("R", "select"), ("HOME", "select"),
                                          ("END", "select"), ("LEFT", "move"), ("RIGHT", "move"), ("X", "cut"),
                                          ("V", "paste"), ("Z", "undo"), ("P", None), ("S", None)])
def test_ctrl_keys(key, expected):
    assert kind(key, CTRL) == expected


def test_cut_restore_and_silent_keys():
    assert kind("DELETE") == kind("C") == "cut"
    assert kind("E") == "restore"
    assert kind("7") is None
    assert kind("B", SHIFT) is None
    assert m.command_kind(VK["LEFT"], False, False, True) is None   # Alt+Left moves a cue: not followed
    assert m.confirms("undo") and not m.confirms("move")


# --- the phrases -----------------------------------------------------------------------------------------------

def test_move_says_the_new_position():
    after = snap(" Totale: 0'23.01   Attuale: 0'14.56   (63%)")
    assert m.consequence("move", snap(), after) == "0:14,5"


def test_move_close_to_before_gets_more_decimals():
    before = snap(" Totale: 0'23.01   Attuale: 0'02.24   (9%)")
    after = snap(" Totale: 0'23.01   Attuale: 0'02.27   (9%)")
    assert m.consequence("move", before, after) == "0:02,27"


def test_a_move_to_an_edge_of_the_selection_says_which():
    at = " Totale: 0'23.01   Attuale: {}   (9%)".format
    assert m.consequence("move", snap(at("0'20.00"), SEL_IT), snap(at("0'02.24"), SEL_IT)) == "Inizio selezione 0:02,2"
    assert m.consequence("move", snap(at("0'20.00"), SEL_IT), snap(at("0'14.56"), SEL_IT)) == "Fine selezione 0:14,5"
    assert m.consequence("move", snap(at("0'20.00"), SEL_IT), snap(at("0'14.58"), SEL_IT)) == "0:14,5"
    assert m.consequence("move", snap(at("0'20.00")), snap(at("0'00.00"))) == "0:00,0"   # the edge of a part is not one


def test_begin_and_end_say_which_edge_was_set():
    empty = " Selezione: 0'02.24 - 0'02.24 (0'00.00)"
    assert m.consequence("begin", snap(), snap(selection=empty)) == "Inizio selezione 0:02,2"
    assert m.consequence("end", snap(selection=empty), snap(selection=SEL_IT)) == \
        "Fine selezione 0:14,5, durata 12,3 secondi"
    assert m.consequence("begin", snap(), snap()) == "Nessuna selezione"
    assert m.confirms("begin") and m.confirms("end")   # also when the edge was already there


def test_an_edge_moved_by_a_frame_gets_more_decimals():
    moved = " Selezione: 0'02.26 - 0'14.56 (0'12.30)"
    assert m.consequence("begin", snap(selection=SEL_IT), snap(selection=moved)).startswith("Inizio selezione 0:02,26")


def test_stop_says_where_playback_got_and_start_is_silent():
    assert m.consequence("play", snap(playing="playing"), snap(playing="stopped")) == "Fermo a 0:02,2"
    assert m.consequence("play", snap(playing="stopped"), snap(playing="playing")) == ""
    assert m.consequence("play", snap(playing=None), snap(playing=None)) == ""   # not known: better silent


def test_only_while_playing_the_position_moves_by_itself():
    assert m.moving(snap(playing="playing")) == {"position"}
    assert not m.moving(snap(playing="stopped")) and not m.moving(snap(playing=None))


def test_restore_does_not_say_the_play_button():
    said = module().consequence("restore", snap(playing="playing"), snap(selection=SEL_IT, playing="stopped"))
    assert said.startswith("Selezione ") and "," in said and "stopped" not in said


def test_select_says_start_end_and_length():
    assert m.consequence("select", snap(), snap(selection=SEL_IT)) == \
        "Inizio 0:02,2, fine 0:14,5, durata 12,3 secondi"


def test_select_that_empties_the_selection():
    assert m.consequence("select", snap(selection=SEL_IT), snap(selection=PART_IT)) == "Nessuna selezione"


def test_cut_of_a_selection():
    before = snap(selection=SEL_IT)
    after = snap(" Totale: 0'10.69   Attuale: 0'02.24   (20%)", PART_IT)
    assert m.consequence("cut", before, after) == \
        "Tagliato da 0:02,2 a 0:14,5, durata 12,3 secondi. Cursore a 0:02,2"


def test_cut_without_selection_is_a_cue_and_says_the_new_part():
    after = snap(selection=" Sezione (2 / 2): 0'02.24 - 0'23.01 (0'20.77)")
    assert m.consequence("cut", snap(), after) == "Sezione (2 / 2): 0'02.24 - 0'23.01 (0'20.77)"


def test_cut_with_only_the_beginning_set_is_a_cue_too():
    point = snap(selection=" Selezione: 0'02.24 - 0'02.24 (0'00.00)")
    after = snap(selection=" Sezione (2 / 2): 0'02.24 - 0'23.01 (0'20.77)")
    assert m.consequence("cut", point, after) == "Sezione (2 / 2): 0'02.24 - 0'23.01 (0'20.77)"


def test_up_and_down_say_the_edge_even_when_already_there():
    at = " Totale: 0'23.01   Attuale: {}   (9%)".format
    begin, end = snap(at("0'02.24"), SEL_IT), snap(at("0'14.56"), SEL_IT)
    assert m.consequence("to_begin", begin, begin) == "Inizio selezione 0:02,2"
    assert m.consequence("to_end", end, end) == "Fine selezione 0:14,5"
    assert m.consequence("to_end", begin, end) == "Fine selezione 0:14,5"
    assert m.consequence("to_end", begin, begin) == ""   # not arrived yet: the wrong edge is not said
    assert m.consequence("to_begin", snap(), snap()) == ""   # no selection, nothing moved
    assert m.consequence("to_begin", end, snap(at("0'01.00"))) == "0:01,0"   # no selection: a move like the others
    playing = snap(at("0'02.24"), SEL_IT, "playing")
    assert m.consequence("to_begin", playing, playing) == ""   # not over the audio


@pytest.mark.parametrize("pressed", PLAY_BUTTONS)
def test_every_play_and_prelisten_button_means_playing(pressed):
    b = PlayButton(1)
    b._bars = {button: 7 for button in PLAY_BUTTONS}
    b._ask = lambda bar, message, button: 5 if button == pressed else 4
    assert b.read() == "playing"
    b._ask = lambda bar, message, button: 4
    assert b.read() == "stopped"


def test_play_button_without_buttons_or_answer():
    b = PlayButton(1)
    b._bars = {}
    assert b.read() is None

    def silent(bar, message, button):
        b.stalled = True
        return -1
    b._bars, b._ask = {134: 7}, silent
    assert b.read() is None and b._bars is None   # looked for again at the next reading


def _with_focus(d):
    return Mp3DirectCutModule(SimpleNamespace(_last_element=d))


def test_in_an_open_menu_the_keys_are_not_commands():
    menu = _with_focus({"menu": True, "nome": "Taglia"})
    assert menu.command_kind(VK["DOWN"], *NONE) is None and menu.command_kind(VK["SPACE"], *NONE) is None
    assert menu.command_kind(0x0D, *NONE) == menu.command_kind(ord("T"), *NONE) == "menu"
    assert _with_focus({"tipo": 50011}).command_kind(VK["DOWN"], *NONE) is None   # the menu bar
    assert not menu.confirms("menu")   # a letter that only moves in the menu changes nothing: silent
    assert _with_focus({"tipo": 50032}).command_kind(0x0D, *NONE) is None


def test_in_the_position_and_selection_fields_the_digits_are_not_commands():
    field = _with_focus({"tipo": 50004})
    assert field.command_kind(VK["1"], *NONE) is None and field.command_kind(VK["UP"], *NONE) is None


def test_a_command_chosen_in_a_menu_is_told_from_what_changed():
    selected, cut = snap(selection=SEL_IT), snap(" Totale: 0'10.69   Attuale: 0'02.24   (20%)", PART_IT)
    assert m.consequence("menu", selected, cut) == "Tagliato da 0:02,2 a 0:14,5, durata 12,3 secondi. Cursore a 0:02,2"
    assert m.consequence("menu", selected, snap()) == "Nessuna selezione"
    assert m.consequence("menu", snap(), selected) == "Inizio 0:02,2, fine 0:14,5, durata 12,3 secondi"
    assert m.consequence("menu", snap(), snap("Totale: 0'23.01   Attuale: 0'05.00   (20%)")) == ""


def test_undo_and_paste():
    assert m.consequence("undo", snap(), snap()) == "Annullato. Cursore a 0:02,2"
    assert m.consequence("paste", snap(), snap()) == "Incollato a 0:02,2"


def test_english():
    i18n.set_language("en")
    assert m.consequence("select", snap(POS_EN, PART_EN), snap(POS_EN, SEL_EN)) == \
        "Start 0:00.0, end 0:23.0, length 23.0 seconds"


# --- the report, the selection and the status bar ----------------------------------------------------------------

def test_report_without_selection():
    assert module().report(1) == "Cursore a 0:02,2"
    assert module().report(2) == "Cursore a 0:02,2. Totale 23,0 secondi"


def test_report_with_selection():
    assert module(selection=SEL_IT).report(1) == "Cursore a 0:02,2, selezione 12,3 secondi"
    assert module(selection=SEL_IT).report(2) == \
        "Inizio 0:02,2, fine 0:14,5, durata 12,3 secondi. Totale 23,0 secondi"


def test_report_without_fields():
    assert Mp3DirectCutModule(None).report(1) is None
    assert module(position=None).report(1) is None


def test_read_selection_on_the_graph():
    graph = {"classe": "mp3DCWndClass"}
    assert module(selection=SEL_IT).selection(graph) == "Inizio 0:02,2, fine 0:14,5, durata 12,3 secondi"
    assert module().selection(graph) == ""            # «No selection»
    assert module(selection=None).selection(graph) is None
