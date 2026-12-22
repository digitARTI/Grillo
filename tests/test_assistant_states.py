# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What the assistant knows of a check box after a click (grillo/screen.py): ticking one changes neither its name nor
the texts, and the Effect said that the action had not worked, so the model could click it again and undo it."""

import pytest

from conftest import import_or_skip

screen = import_or_skip("grillo.screen")
llm = import_or_skip("grillo.llm")


def snap(state, kind="casella", number=1):
    c = screen.Control(number, kind, "Remember me", (0, 0, 10, 10), None, state)
    return screen.Snapshot(1, "Sign in", (0, 0, 100, 100), [c], "", ["Welcome"])


def test_ticking_a_check_box_is_an_effect():
    before, after = snap("not checked"), snap("checked")
    effect = screen.effect(before, after)
    assert "no visible change" not in effect
    assert "[1] check box «Remember me»: now checked" in effect
    assert screen._changed(before, after)


def test_the_same_state_is_no_effect():
    assert "no visible change" in screen.effect(snap("checked"), snap("checked"))
    assert not screen._changed(snap("checked"), snap("checked"))


def test_a_state_that_could_not_be_read_is_not_a_change():
    assert "no visible change" in screen.effect(snap("checked"), snap(""))
    assert not screen._changed(snap("checked"), snap(""))


def test_the_journal_sees_the_change_of_state():
    new, gone = screen.delta(snap("not checked"), snap("checked"))
    assert new == {"check box «Remember me» checked"} and gone == {"check box «Remember me» not checked"}
    assert screen.delta(snap("checked"), snap("")) == (set(), set())


def test_the_model_reads_the_state_with_the_control():
    s = snap("checked")
    assert screen._lines(s, s.controls, 10) == ["[1] check box «Remember me» (checked) · top left"]


def test_two_boxes_with_the_same_name_and_different_states_are_both_listed():
    s = snap("checked")
    s.controls.append(screen.Control(2, "casella", "Remember me", (0, 50, 10, 60), None, "not checked"))
    assert len(screen._lines(s, s.controls, 10)) == 2


def test_a_reading_saved_with_its_states_comes_back_the_same():
    assert screen.Snapshot.from_dict(snap("checked").to_dict()).controls[0].state == "checked"
    assert "state" not in snap("").to_dict()["controls"][0]  # the saved screens of the test bench do not change


class Failed(Exception):
    def __init__(self, code):
        super().__init__(code, "", None)
        self.hresult = code


@pytest.mark.parametrize("code", [0x80131505, 0x80040201, 0x800706BE, 0x80010108])
def test_an_error_that_can_come_after_the_press_counts_as_a_press(code):
    """A time-out, a button that disappears with its window: pressing again another way could send twice."""
    assert screen._may_have_acted(Failed(code)) and screen._may_have_acted(Failed(code - (1 << 32)))


@pytest.mark.parametrize("error", [Failed(0x80040200), Failed(0x80131509), Failed(0x80004005), AttributeError("x")])
def test_a_refusal_lets_the_next_way_try(error):
    assert not screen._may_have_acted(error)
