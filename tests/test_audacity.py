# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""grillo/app_modules/audacity.py: the fields, the command kinds, the phrases and the report (runs anywhere:
the fields are read from FakeSource, nothing of Windows is loaded)."""

import sys

import pytest

from grillo import i18n, platform
from grillo.app_modules import Module, Registry
from grillo.app_modules.audacity import AudacityModule, audacity_value
from grillo.consequences import Snapshot, Value, snapshot

CTRL, SHIFT, NONE = (True, False, False), (False, True, False), (False, False, False)
VK = {"X": 0x58, "K": 0x4B, "I": 0x49, "V": 0x56, "D": 0x44, "Z": 0x5A, "Y": 0x59, "J": 0x4A,
      "DELETE": 0x2E, "LEFT": 0x25, "RIGHT": 0x27, "HOME": 0x24, "END": 0x23, ",": 0xBC, ".": 0xBE}


class FakeSource:
    def __init__(self, text):
        self.text = text

    def read(self):
        return self.text


@pytest.fixture(autouse=True)
def windows(monkeypatch):
    """The keys and the fields of Windows, whatever runs the tests: those of the Mac are in test_mac_audacity.py."""
    monkeypatch.setattr(platform, "MAC", False)


@pytest.fixture
def language_it():
    i18n.set_language("it")
    yield


@pytest.fixture
def language_en():
    i18n.set_language("en")
    yield
    i18n.set_language("it")


def module(start="Start 00 h 00 m 00.000 s", end="End 00 h 00 m 00.000 s"):
    """An Audacity module whose fields read the given texts (None: the field cannot be read)."""
    m = AudacityModule(None)
    texts = {"2705": start, "2708": end}
    m._fields_from(lambda automation_id: FakeSource(texts[automation_id]))
    return m


def snap(**seconds) -> Snapshot:
    return {k: Value(f"{v}", v) if isinstance(v, float) else Value(v, None) for k, v in seconds.items()}


before, after = snap, snap
m = AudacityModule(None)


def kind(key, mods=NONE):
    return m.command_kind(VK[key], *mods)


# --- the program and the fields --------------------------------------------------------------------------

def test_audacity_is_chosen_by_its_program():
    r = Registry([AudacityModule(None)], Module(None), window_name=lambda h: "audacity")
    assert r.for_device({"classe": "wxWindowNR"}, 1).name == "audacity"


@pytest.mark.skipif(sys.platform != "win32", reason="the stock modules are built only on Windows")
def test_audacity_is_chosen_by_program():
    r = Registry.stock(None, window_name=lambda h: "audacity")
    assert r.for_device({"classe": "wxWindowNR"}, 1).name == "audacity"


def test_audacity_does_not_echo_shortcuts():
    assert m.echoes_shortcuts() is False


def test_fields_are_start_and_end_by_automation_id(language_en):
    asked = []
    fields = AudacityModule(None)._fields_from(lambda aid: asked.append(aid) or FakeSource(None))
    assert [f.key for f in fields] == ["start", "end"]
    assert [f.label for f in fields] == ["Start", "End"]
    assert asked == ["2705", "2708"]


def test_the_label_before_the_value_is_dropped():
    assert audacity_value("Inizia 00 h 01 m 23.456 s").seconds == pytest.approx(83.456)
    assert audacity_value("Start 00 h 01 m 23.456 s").seconds == pytest.approx(83.456)
    assert audacity_value("Posizione audio 00 h 00 m 10 s") == Value("00 h 00 m 10 s", 10)


def test_an_unknown_format_keeps_its_text_without_the_label():
    assert audacity_value("Fine 000,441,000 campioni") == Value("000,441,000 campioni", None)
    assert audacity_value("End 000,441,000 samples") == Value("000,441,000 samples", None)
    assert audacity_value("Fine") == Value("Fine", None)   # no digit: the text as it is


def test_the_fields_read_audacity_names():
    fields = module("Inizia 00 h 01 m 21.000 s", "Fine 00 h 01 m 23.400 s")._watched
    assert snapshot(fields) == {"start": Value("00 h 01 m 21.000 s", 81.0), "end": Value("00 h 01 m 23.400 s", 83.4)}


# --- the command kinds ----------------------------------------------------------------------------------

def test_cut_keys():
    assert kind("X", CTRL) == kind("K", CTRL) == kind("DELETE") == "cut"


def test_split_paste_duplicate():
    assert (kind("I", CTRL), kind("V", CTRL), kind("D", CTRL)) == ("split", "paste", "duplicate")


def test_undo_redo():
    assert (kind("Z", CTRL), kind("Y", CTRL)) == ("undo", "redo")


def test_move_keys():
    assert {kind(k) for k in ("LEFT", "RIGHT", "HOME", "END", ",", ".", "J", "K")} == {"move"}


def test_shift_with_move_keys_selects():
    assert {kind(k, SHIFT) for k in ("LEFT", "RIGHT", "HOME", "END", ",", ".", "J", "K")} == {"select"}


def test_other_keys_are_not_commands():
    assert kind("X") is None and kind("Z", (True, True, False)) is None and kind("LEFT", (False, False, True)) is None
    assert kind("HOME", CTRL) is None and kind("V") is None


# --- the phrases ----------------------------------------------------------------------------------------

def test_cut_says_how_much_and_where(language_it):
    assert m.consequence("cut", before(start=81.0, end=83.4), after(start=81.0, end=81.0)) == \
        "Tagliato 2,4 secondi. Cursore a 1:21,0"


def test_cut_in_english(language_en):
    assert m.consequence("cut", before(start=81.0, end=83.4), after(start=81.0, end=81.0)) == \
        "Cut 2.4 seconds. Cursor at 1:21.0"


def test_cut_without_a_selection_before_is_generic():
    assert m.consequence("cut", before(start=81.0, end=81.0), after(start=81.0, end=80.0)) is None


def test_split_says_where(language_en):
    assert m.consequence("split", before(start=5.0, end=5.0), after(start=5.0, end=5.0)) == "Split at 0:05.0"


def test_paste_says_how_much_and_where(language_en):
    assert m.consequence("paste", before(start=2.0, end=2.0), after(start=2.0, end=12.0)) == \
        "Pasted 10.0 seconds at 0:02.0"


def test_paste_over_a_selection_says_what_was_pasted(language_en):
    # Audacity selects what it pasted: 1 s replaced with 2 s leaves 2 s selected
    assert m.consequence("paste", before(start=1.0, end=2.0), after(start=1.0, end=3.0)) == \
        "Pasted 2.0 seconds at 0:01.0"


def test_paste_without_a_new_selection_says_only_where(language_en):
    assert m.consequence("paste", before(start=2.0, end=2.0), after(start=4.0, end=4.0)) == "Pasted at 0:04.0"


def test_undo_and_redo(language_en):
    assert m.consequence("undo", before(start=0.0, end=10.0), after(start=0.0, end=0.0)) == "Undone. Cursor at 0:00.0"
    assert m.consequence("redo", before(start=0.0, end=0.0), after(start=0.0, end=10.0)) == "Redone. Cursor at 0:00.0"


def test_undo_and_redo_in_italian(language_it):
    assert m.consequence("undo", before(start=0.0, end=10.0), after(start=0.0, end=0.0)) == \
        "Annullato. Cursore a 0:00,0"


def test_move_says_only_the_new_time(language_en):
    assert m.consequence("move", before(start=0.0, end=0.0), after(start=10.0, end=10.0)) == "0:10.0"


def test_select_says_the_selection(language_en):
    assert m.consequence("select", before(start=1.0, end=1.0), after(start=1.0, end=3.5)) == "Selection 2.5 seconds"


def test_duplicate_is_generic():
    assert m.consequence("duplicate", before(start=1.0, end=2.0), after(start=2.0, end=3.0)) is None


def test_an_unknown_format_is_said_as_written_in_the_phrase(language_en):
    samples = after(start="000,441,000 samples", end="000,441,000 samples")
    assert m.consequence("move", before(start="000,000,000 samples"), samples) == "000,441,000 samples"
    assert m.consequence("undo", before(), samples) == "Undone. Cursor at 000,441,000 samples"
    assert m.consequence("select", before(), samples) is None   # no seconds: no length, the generic phrase


def test_fields_already_said_are_missing_and_tolerated():
    # the reader drops from `after` a changed field whose value it has just said
    assert m.consequence("move", before(start=0.0, end=0.0), after(end=10.0)) == ""
    assert m.consequence("cut", before(start=1.0, end=3.0), after(end=1.0)) is None
    assert m.consequence("cut", before(), after(start=1.0)) is None
    for k in ("split", "paste", "undo", "redo", "select"):
        assert m.consequence(k, before(), after()) is None


# --- the report (Grillo+P) ------------------------------------------------------------------------------

def test_report_once_gives_the_cursor(language_en):
    assert module("Start 00 h 01 m 23.456 s", "End 00 h 01 m 23.456 s").report(1) == "Cursor at 1:23.4"


def test_report_once_with_a_selection(language_en):
    assert module("Start 00 h 00 m 01.000 s", "End 00 h 00 m 03.500 s").report(1) == \
        "Cursor at 0:01.0, selection 2.5 seconds"


def test_report_twice_gives_start_end_and_length(language_en):
    assert module("Start 00 h 00 m 01.000 s", "End 00 h 00 m 03.500 s").report(2) == \
        "Start 0:01.0, end 0:03.5, length 2.5 seconds"


def test_report_twice_in_italian(language_it):
    assert module("Inizia 00 h 00 m 01.000 s", "Fine 00 h 00 m 03.500 s").report(2) == \
        "Inizio 0:01,0, fine 0:03,5, durata 2,5 secondi"


def test_report_in_an_unknown_format(language_en):
    m2 = module("Start 000,000,000 samples", "End 000,441,000 samples")
    assert m2.report(1) == "Cursor at 000,000,000 samples"
    assert m2.report(2) == "Start 000,000,000 samples, end 000,441,000 samples"


def test_report_without_fields_is_none():
    assert module(None, None).report(1) is None and module(None, None).report(2) is None
    assert AudacityModule(None).report(1) is None   # no window watched yet


def test_split_undo_and_redo_are_confirmed_even_without_a_change():
    kinds = ("cut", "split", "paste", "duplicate", "undo", "redo", "move", "select")
    assert {k for k in kinds if m.confirms(k)} == {"split", "undo", "redo"}


def test_a_move_of_a_hundredth_says_hundredths(language_en):
    assert m.consequence("move", before(start=0.0, end=0.0), after(start=0.01, end=0.01)) == "0:00.01"


def test_a_move_of_a_millisecond_says_milliseconds(language_en):
    assert m.consequence("move", before(start=0.011, end=0.011), after(start=0.012, end=0.012)) == "0:00.012"


def test_a_move_of_a_second_still_says_tenths(language_en):
    assert m.consequence("move", before(start=1.0, end=1.0), after(start=2.0, end=2.0)) == "0:02.0"


def test_a_short_selection_is_not_zero(language_it):
    assert m.consequence("select", before(start=0.011, end=0.011), after(start=0.011, end=0.031)) == \
        "Selezione 0,02 secondi"
    assert module("Inizia 00 h 00 m 00.011 s", "Fine 00 h 00 m 00.031 s").report(2) == \
        "Inizio 0:00,01, fine 0:00,03, durata 0,02 secondi"


def test_a_selection_that_grows_by_a_hundredth_says_it(language_en):
    assert m.consequence("select", before(start=0.0, end=0.5), after(start=0.0, end=0.51)) == "Selection 0.51 seconds"


def test_audacity_fields_are_read_by_name_first(monkeypatch):
    import types

    import grillo

    built = []
    events = types.SimpleNamespace(UiaField=lambda *a, **kw: built.append((a, kw)) or FakeSource(None))
    monkeypatch.setitem(sys.modules, "grillo.events", events)   # the real one loads only on Windows
    monkeypatch.setattr(grillo, "events", events, raising=False)
    AudacityModule(None).fields(7)
    assert [(a, kw) for a, kw in built] == [((7, ("2705",), (), None), {"name_first": True}),
                                           ((7, ("2708",), (), None), {"name_first": True})]
