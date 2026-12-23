# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""grillo/app_modules/mp3directcut.py: the field values, the command kinds, the phrases and the report (runs
anywhere: the fields are read from FakeSource, nothing of Windows is loaded). The texts are those of
mp3DirectCut 2.40 seen on the test PC, in Italian and in English."""

import sys
from types import SimpleNamespace

import pytest

from grillo import i18n
from grillo.app_modules import Module, Registry, mp3directcut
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
def language_it(monkeypatch):
    monkeypatch.setattr(mp3directcut, "_gui", lambda: None)   # Windows is not asked: the last element said counts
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


# The Edit menu of mp3DirectCut 2.40, as GetMenuString gives it: text, command id, unavailable
EDIT_MENU = [("Tag &ID3 and file info...\tCtrl+I", 1027, False), ("", 0, False), ("&Undo\tCtrl+Z", 1022, False),
             ("Cu&t (clipboard)\tCtrl+X", 1031, False), ("&Copy\tCtrl+C", 1032, False),
             ("&Paste\tCtrl+V", 1033, True), ("Select &all\tCtrl+A", 1024, False),
             ("&Remove selection\tCtrl+R", 1023, False), ("&Level...", 1021, False), ("&Last", 1019, False)]
FILE_MENU = [("&Open...\tCtrl+O", 1010, False), ("&Close\tCtrl+F4", 1011, False)]
ENTER, ESC = 0x0D, 0x1B
CUT_ITEM = {"menu": True, "classe_menu": "#32768", "nome": "Cut (clipboard)", "tipo": 50011, "di_menu": ["Ctrl+X"],
            "abilitato": True, "posizione": 3, "quanti": 9, "rect": (), "hwnd": 9, "pid": 1}


@pytest.fixture
def menus(monkeypatch):
    monkeypatch.setattr(mp3directcut, "_menus", lambda window: [FILE_MENU, EDIT_MENU])


def _item(name, **more):
    return _with_focus({**CUT_ITEM, "nome": name, **more})


def test_the_command_chosen_in_a_menu_is_known_by_its_id(menus):
    assert _item("Cut (clipboard)").command_kind(ENTER, *NONE) == "cut"
    assert _item("Undo").command_kind(ENTER, *NONE) == "undo"
    assert _item("Select all").command_kind(ENTER, *NONE) == "select"
    assert _item("Paste").command_kind(ENTER, *NONE) is None   # unavailable
    assert _item("Open...").command_kind(ENTER, *NONE) is None   # another file: not a cut
    assert _item("gone").command_kind(ENTER, *NONE) is None
    letters = _item("Undo")   # the letters are those of the menu the item is in
    assert letters.command_kind(ord("T"), *NONE) == "cut"
    assert letters.command_kind(ord("L"), *NONE) is None   # two items with this letter: it only moves


def test_in_an_open_menu_the_keys_are_not_commands(menus):
    menu = _with_focus(CUT_ITEM)
    for key in ("DOWN", "SPACE", "DELETE", "1", "B"):
        assert menu.command_kind(VK[key], *NONE) is None
    assert _with_focus({"tipo": 50011}).command_kind(VK["DOWN"], *NONE) is None   # the menu bar
    assert _with_focus({"tipo": 50032}).command_kind(ENTER, *NONE) is None


def test_when_the_menu_has_closed_the_keys_are_commands_again(menus, monkeypatch):
    """The last element said is still the item for a while: what counts is what Windows says."""
    monkeypatch.setattr(mp3directcut, "_gui", lambda: (False, "mp3DCWndClass"))
    menu = _with_focus(CUT_ITEM)
    assert menu.command_kind(ENTER, *NONE) == "cut"   # the key that closed it
    assert menu.command_kind(ENTER, *NONE) is None
    for key, expected in (("LEFT", "move"), ("SPACE", "play"), ("DELETE", "cut"), ("1", "begin"), ("B", "begin"),
                          ("C", "cut"), ("UP", "to_begin")):
        assert menu.command_kind(VK[key], *NONE) == expected
    menu = _with_focus(CUT_ITEM)
    assert menu.command_kind(ord("T"), *NONE) == "cut"   # read after the letter has already closed the menu
    menu = _with_focus(CUT_ITEM)
    assert menu.command_kind(ESC, *NONE) is None and menu.command_kind(VK["C"], *NONE) == "cut"
    bar = _with_focus({"tipo": 50011, "nome": "Edit"})
    assert bar.command_kind(VK["DOWN"], *NONE) == "to_end"


def test_a_menu_open_but_not_said_yet_takes_the_keys(monkeypatch):
    monkeypatch.setattr(mp3directcut, "_gui", lambda: (True, "mp3DCWndClass"))   # Alt+E and at once a letter
    graph = _with_focus({"tipo": 50032})
    for key in ("B", "N", "DOWN", "DELETE"):
        assert graph.command_kind(VK[key], *NONE) is None


def test_the_focus_of_windows_tells_the_two_fields(monkeypatch):
    graph = _with_focus({"tipo": 50032})
    monkeypatch.setattr(mp3directcut, "_gui", lambda: (False, "Edit"))   # Control+P, and its focus not said yet
    assert graph.command_kind(VK["1"], *NONE) is None
    field = _with_focus({"tipo": 50004})
    monkeypatch.setattr(mp3directcut, "_gui", lambda: (False, "mp3DCWndClass"))   # Esc: back to the graph
    assert field.command_kind(VK["LEFT"], *NONE) == "move"


def test_in_the_position_and_selection_fields_the_digits_are_not_commands():
    field = _with_focus({"tipo": 50004})
    assert field.command_kind(VK["1"], *NONE) is None and field.command_kind(VK["UP"], *NONE) is None


def test_a_very_short_selection_has_two_different_ends():
    short = snap(selection=" Selezione: 0'02.24 - 0'02.27 (0'00.03)")
    assert m.consequence("select", snap(), short) == "Inizio 0:02,24, fine 0:02,27, durata 0,03 secondi"
    after = snap(" Totale: 0'22.98   Attuale: 0'02.24   (9%)")
    assert m.consequence("cut", short, after) == \
        "Tagliato da 0:02,24 a 0:02,27, durata 0,03 secondi. Cursore a 0:02,2"


def test_a_cut_is_settled_only_when_something_was_cut():
    selected, playing = snap(selection=SEL_IT), snap(selection=SEL_IT, playing="playing")
    cut = snap(" Totale: 0'10.69   Attuale: 0'02.24   (20%)", PART_IT)
    assert m.settled("cut", selected, cut, 0.05)
    assert not m.settled("cut", playing, selected, 0.05)   # the prelistening had ended by itself: nothing cut yet
    assert not m.settled("cut", playing, selected, 0.5)
    cue = snap(selection=" Sezione (2 / 2): 0'02.24 - 0'23.01 (0'20.77)")
    assert m.settled("cut", snap(), cue, 0.05)
    assert m.settled("cut", snap(selection=" Selezione: 0'02.24 - 0'02.24 (0'00.00)"), cue, 0.05)
    other = snap(selection=" Sezione (1 / 2): 0'00.00 - 0'02.24 (0'02.24)")
    assert not m.settled("cut", cue, other, 0.05)   # playback had only gone into another part


# --- through the reader's engine -----------------------------------------------------------------------------------

MAIN = {"nome": "prova.mp3 - mp3DirectCut", "tipo": 50032, "classe": "mp3DCWndClass", "rid": (1,), "pid": 1, "hwnd": 1,
        "abilitato": True}
AT = " Totale: 0'23.01   Attuale: {}   (9%)".format


class Engine:
    """The real Reader on a clock of its own: keys at their times, and the program that changes at its times."""

    def __init__(self, reader, monkeypatch, l):
        from grillo import platform

        self.l, self.reader, self.now, self.said = l, reader, 100.0, []
        clock = SimpleNamespace(perf_counter=lambda: self.now, monotonic=lambda: self.now, time=lambda: self.now)
        monkeypatch.setattr(reader, "time", clock)
        monkeypatch.setattr(platform, "MAC", False)
        monkeypatch.setattr(reader, "_foreground", lambda: 1)
        monkeypatch.setattr(reader, "key_guard", SimpleNamespace(protection=lambda w: None))
        monkeypatch.setattr(reader, "snapshot", lambda fields: self.snap_now())
        l.voice.say = lambda text, interrupt=True, **k: self.said.append((round(self.now - 100, 2), text, interrupt))
        l.braille = SimpleNamespace(message=lambda *a, **k: None, with_cursor=lambda: True, version=0)
        l._element_to_braille = lambda *a, **k: None
        l._line_to_braille = lambda *a, **k: True
        self.module = l.module = Mp3DirectCutModule(l)
        self.module.menu_open = lambda last: False   # the menu has closed at the key
        self.module.line_and_position = lambda d: None
        l.app_modules = SimpleNamespace(for_device=lambda d, w: l.module, app_modules=[], default=l.module)
        l._focus_now = lambda: dict(MAIN)
        l._window = l._fields_window = 1
        l._fields = [1]

    def snap_now(self):
        return [s for since, s in self.timeline if self.now - 100 >= since - 1e-9][-1]

    def run(self, keys, timeline, last=MAIN, stable=None, until=1.2):
        self.timeline, l = timeline, self.l
        l._stable, l._last_element, l._last_at = stable or timeline[0][1], dict(last), 90.0
        keys = list(keys)
        while self.now < 100 + until:
            while keys and self.now - 100 >= keys[0][0] - 1e-9:
                l._key(keys.pop(0)[1], "", self.now)
            while not l._q.empty():
                job = l._q.get_nowait()
                getattr(l, self.reader._JOBS[job[0]])(*job[1:])
            if l._verify and self.now >= l._verify - 1e-9:
                l._verify = 0.0
                l._look_again()
            if l._settle_next and self.now >= l._settle_next[0] - 1e-9:
                l._consequence(*l._settle_next[1:])
            self.now = round(self.now + 0.01, 4)
        return self.said


@pytest.fixture
def engine(fake_reader, monkeypatch, menus):
    from grillo import reader

    monkeypatch.setattr(mp3directcut, "_gui", lambda: (False, "mp3DCWndClass"))   # no menu open, the focus on the graph
    return Engine(reader, monkeypatch, fake_reader)


SELECTED = snap(selection=SEL_IT)
CUT = snap(" Totale: 0'10.69   Attuale: 0'02.24   (20%)", PART_IT)
CUT_SAID = "Tagliato da 0:02,2 a 0:14,5, durata 12,3 secondi. Cursore a 0:02,2"


def test_the_focus_back_from_the_menu_does_not_cover_what_was_cut(engine):
    said = engine.run([(0, ENTER)], [(0, SELECTED), (.05, CUT)], CUT_ITEM)
    assert [(text, interrupt) for __, text, interrupt in said] == [
        (CUT_SAID, False), ("prova.mp3 - mp3DirectCut, finestra", False)]


def test_the_focus_back_from_the_menu_still_interrupts_when_nothing_was_said(engine, monkeypatch):
    monkeypatch.setattr(mp3directcut, "_gui", lambda: (True, "mp3DCWndClass"))
    said = engine.run([(0, ESC)], [(0, SELECTED)], CUT_ITEM)
    assert [(text, interrupt) for __, text, interrupt in said] == [("prova.mp3 - mp3DirectCut, finestra", True)]


def test_an_arrow_right_after_the_menu_is_said(engine):
    moved = snap(" Totale: 0'10.69   Attuale: 0'03.24   (30%)", PART_IT)
    said = engine.run([(0, ENTER), (.2, VK["RIGHT"])], [(0, SELECTED), (.05, CUT), (.22, moved)], CUT_ITEM)
    assert "0:03,2" in [text for __, text, __i in said]


def test_another_file_opened_from_the_menu_is_not_a_cut(engine):
    other = snap(" Totale: 0'05.00   Attuale: 0'00.00   (0%)", " Sezione (1 / 1): 0'00.00 - 0'05.00 (0'05.00)")
    said = engine.run([(0, ENTER)], [(0, SELECTED), (.05, other)], {**CUT_ITEM, "nome": "altro.mp3"})
    assert [text for __, text, __i in said] == ["prova.mp3 - mp3DirectCut, finestra"]


def test_undo_from_the_menu_is_said(engine):
    said = engine.run([(0, ENTER)], [(0, CUT), (.05, SELECTED)], {**CUT_ITEM, "nome": "Undo"})
    assert said[0][1] == "Annullato. Cursore a 0:02,2"


def test_cut_from_the_menu_without_a_selection_says_nothing_of_its_own(engine):
    """mp3DirectCut answers «Not possible» with a dialog of its own: no cue is made from the menu."""
    said = engine.run([(0, ENTER)], [(0, snap())], CUT_ITEM)
    assert [text for __, text, __i in said] == ["prova.mp3 - mp3DirectCut, finestra"]


def test_a_cue_is_said(engine):
    point = snap(selection=" Selezione: 0'02.24 - 0'02.24 (0'00.00)")
    cue = snap(selection=" Sezione (2 / 2): 0'02.24 - 0'23.01 (0'20.77)")
    said = engine.run([(0, VK["DELETE"])], [(0, point), (.05, cue)])
    assert [text for __, text, __i in said] == ["Sezione (2 / 2): 0'02.24 - 0'23.01 (0'20.77)"]


@pytest.mark.parametrize("late", [.05, .1, .2, .4])
def test_up_is_said_also_when_the_program_is_slow(engine, late):
    said = engine.run([(0, VK["UP"])], [(0, snap(AT("0'10.00"), SEL_IT)), (late, snap(AT("0'02.24"), SEL_IT))])
    assert [text for __, text, __i in said] == ["Inizio selezione 0:02,2"]


def test_up_where_the_edge_already_is_is_said_once(engine):
    assert [text for __, text, __i in engine.run([(0, VK["UP"])], [(0, SELECTED)])] == ["Inizio selezione 0:02,2"]


PRELISTENED = snap(AT("0'14.00"), SEL_IT, "playing")   # the last reading, before the prelistening ended by itself
ENDED = snap(AT("0'14.00"), SEL_IT)


@pytest.mark.parametrize("late", [.03, .08, .3])
def test_a_cut_after_the_prelistening_ended_by_itself(engine, late):
    said = engine.run([(0, VK["DELETE"])], [(0, ENDED), (late, CUT)], stable=PRELISTENED)
    assert [text for __, text, __i in said] == [CUT_SAID]


def test_nothing_cut_after_the_prelistening_is_not_said(engine):
    assert engine.run([(0, VK["DELETE"])], [(0, ENDED)], stable=PRELISTENED) == []
    assert engine.l._stable == ENDED


OTHER = " Totale: 0'09.00   Attuale: 0'04.00   (44%)"   # a shorter file, opened slowly: the reader has not read it


@pytest.mark.parametrize("late", [.0, .05, .2])
def test_a_cue_in_a_file_the_reader_has_not_read_is_not_a_cut(engine, late):
    opened = snap(OTHER, " Selezione: 0'04.00 - 0'04.00 (0'00.00)")
    cue = snap(OTHER, " Sezione (2 / 2): 0'04.00 - 0'09.00 (0'05.00)")
    said = engine.run([(0, VK["C"])], [(0, opened), (late, cue)], stable=SELECTED)
    assert [text for __, text, __i in said] == ["Cursore a 0:04,0"]


@pytest.mark.parametrize("late", [.0, .05, .2])
@pytest.mark.parametrize("old", [SEL_IT, PART_IT, " Selezione: 0'02.24 - 0'02.24 (0'00.00)"])
def test_a_cut_of_a_selection_changed_with_the_mouse_does_not_say_the_old_one(engine, late, old):
    """What the reader knows is old: the only thing said is where the cursor is, which is true."""
    now = snap(AT("0'05.00"), " Selezione: 0'05.00 - 0'08.00 (0'03.00)")
    cut = snap(" Totale: 0'20.01   Attuale: 0'05.00   (25%)", " Sezione (2 / 2): 0'05.00 - 0'20.01 (0'15.01)")
    said = engine.run([(0, VK["DELETE"])], [(0, now), (late, cut)], stable=snap(selection=old))
    assert [text for __, text, __i in said] == ["Cursore a 0:05,0"]


@pytest.mark.parametrize("start, end, length, left", [
    ("0'02.04", "0'12.05", "0'10.02", "0'12.99"),   # as read on Windows: the difference is not always the same
    ("0'00.00", "0'00.03", "0'00.03", "0'22.98"),   # one frame, at the beginning
    ("0'00.99", "0'01.04", "0'00.05", "0'22.96"),
    ("0'22.98", "0'23.01", "0'00.03", "0'22.98"),   # one frame, at the end
    ("0'12.05", "0'23.01", "0'10.96", "0'12.05")])
def test_true_cuts_are_still_said(engine, start, end, length, left):
    before = snap(AT(start), f" Selezione: {start} - {end} ({length})")
    after = snap(f" Totale: {left}   Attuale: {start}   (9%)", f" Sezione (1 / 1): 0'00.00 - {left} ({left})")
    said = engine.run([(0, VK["DELETE"])], [(0, before), (.05, after)])
    assert len(said) == 1 and said[0][1].startswith("Tagliato da ")


def test_space_after_the_prelistening_ended_starts_and_is_silent(engine):
    started = snap(AT("0'14.10"), SEL_IT, "playing")
    assert engine.run([(0, VK["SPACE"])], [(0, ENDED), (.08, started)], stable=PRELISTENED) == []


def test_space_that_stops_says_where(engine):
    said = engine.run([(0, VK["SPACE"])], [(0, PRELISTENED), (.03, ENDED)])
    assert [text for __, text, __i in said] == ["Fermo a 0:14,0"]


def test_an_arrow_after_the_prelistening_ended_says_the_new_position(engine):
    said = engine.run([(0, VK["LEFT"])], [(0, ENDED), (.08, snap(AT("0'13.00"), SEL_IT))], stable=PRELISTENED)
    assert [text for __, text, __i in said] == ["0:13,0"]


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
