# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of what is said of a progress bar over time (grillo/progress.py): they run everywhere."""

import pytest

from grillo import i18n
from grillo.progress import Bar, Look, ProgressWatch, new_texts

W = 100
GONE = "gone"   # in place of the percentage: the window is there, the bar is not


@pytest.fixture(autouse=True)
def english():
    i18n.set_language("en")
    yield
    i18n.set_language("it")


def look(percent, window=W, **changes):
    bars = () if percent == GONE else (Bar((window, 1), "", percent, 100),)
    return Look(**{"window": window, "title": "Setup", "front": True, "alive": True, "answered": True, "bars": bars,
                   **changes})


def run(watch, *steps, **common):
    """steps: (seconds, percent, None without percentage, or GONE; changes to the Look). All that is said."""
    out = []
    for t, percent, *changes in steps:
        one = look(percent, **{**common, **(changes[0] if changes else {})})
        out += [(t, s.kind, s.text) for s in watch.look([one], t)]
    return out


def ends(said):
    return [(t, text) for t, kind, text in said if kind == "end"]


CLOSED = {"alive": False, "bars": ()}


def test_every_ten_percent_is_said():
    assert run(ProgressWatch(), (0, 0), (1, 2), (6, 12), (12, 23)) == [
        (6, "progress", "10 percent"), (12, "progress", "20 percent")]


def test_skipped_tens_say_only_the_last():
    assert run(ProgressWatch(), (0, 0), (1, 5), (6, 47)) == [(6, "progress", "40 percent")]


def test_five_seconds_between_two():
    assert run(ProgressWatch(), (0, 0), (1, 5), (3, 11), (4, 21), (8, 31)) == [
        (3, "progress", "10 percent"), (8, "progress", "30 percent")]


def test_a_still_bar_is_not_a_wait():
    assert run(ProgressWatch(), (0, 60), (40, 60), (41, GONE)) == []


def test_one_change_is_not_a_wait():
    assert run(ProgressWatch(), (0, 60), (5, 70), (6, GONE)) == []


def test_a_short_operation_is_silent():
    assert run(ProgressWatch(), (0, 0), (1, 50), (2, 100), (3.5, 100), (5, GONE)) == []


def test_stalled_is_said_once():
    assert run(ProgressWatch(), (0, 0), (2, 20), (4, 41), (35, 41), (70, 41)) == [
        (4, "progress", "40 percent"), (35, "progress", "Stalled at 41 percent")]


def test_without_percentage():
    assert run(ProgressWatch(), (0, None), (3, None), (20, None), (33, None)) == [
        (3, "progress", "Operation in progress"), (33, "progress", "Operation in progress")]


def test_completed_after_one_second():
    assert run(ProgressWatch(), (0, 0), (4, 50), (8, 100), (9, 100), (10, 100), (11, GONE)) == [
        (9, "end", "Completed")]


def test_a_new_phase_is_not_the_end():
    assert run(ProgressWatch(), (0, 0), (4, 50), (8, 100), (8.5, 0), (14, 12)) == [(14, "progress", "10 percent")]


def test_a_new_operation_after_the_end_is_followed_again():
    said = run(ProgressWatch(), (0, 0), (4, 50), (8, 100), (9, 100), (20, 0), (22, 15), (26, 100), (27, 100))
    assert ends(said) == [(9, "Completed"), (27, "Completed")]


def test_gone_before_the_end():
    assert ends(run(ProgressWatch(), (0, 0), (4, 40), (8, 70), (9, GONE), (10, GONE))) == [
        (9, "Progress bar gone at 70 percent")]


def test_window_closed():
    assert ends(run(ProgressWatch(), (0, 0), (4, 40), (8, 70), (9, GONE, CLOSED))) == [
        (9, "The window of the operation closed")]


def test_closed_at_the_maximum_is_completed():
    assert ends(run(ProgressWatch(), (0, 0), (4, 50), (8, 100), (8.5, GONE, CLOSED))) == [(8.5, "Completed")]


def test_gone_at_the_maximum_is_completed():
    assert ends(run(ProgressWatch(), (0, 0), (4, 50), (8, 100), (8.5, GONE))) == [(8.5, "Completed")]


def test_wait_over_without_percentage():
    assert ends(run(ProgressWatch(), (0, None), (5, None), (6, GONE))) == [(6, "Wait over")]


def test_new_texts_take_the_place_of_the_outcome():
    said = run(ProgressWatch(), (0, 0, {"texts": ("Copying",)}), (4, 50), (8, 100, {"texts": ("Copying",)}),
               (9, 100, {"texts": ("Disk full",)}))
    assert ends(said) == [(9, "Disk full")]


def test_a_counter_is_not_a_new_text():
    said = run(ProgressWatch(), (0, 0, {"texts": ("4 s left",)}), (4, 50), (8, 100, {"texts": ("1 s left",)}),
               (9, 100, {"texts": ("0 s left",)}))
    assert ends(said) == [(9, "Completed")]


def test_the_first_texts_already_read_at_the_maximum_still_tell_the_new_ones():
    said = run(ProgressWatch(), (0, 0, {"texts": ("Copying",)}), (4, 50), (8, 100, {"texts": ("Disk full",)}),
               (9, 100, {"texts": ("Disk full",)}))
    assert ends(said) == [(9, "Disk full")]


def test_new_texts_are_few_and_short():
    assert new_texts(("a",), ("a", "", "b", "c", "d", "e")) == ["b", "c", "d"]
    assert new_texts(("File 1 of 9",), ("File 9 of 9",)) == []
    assert sum(map(len, new_texts((), ("x" * 200, "y" * 200)))) <= 300


def test_no_answer_concludes_nothing():
    said = run(ProgressWatch(), (0, 0), (4, 40), (8, GONE, {"answered": False}), (9, 45))
    assert ends(said) == []


def test_background_says_only_the_end():
    back = {"front": False}
    assert run(ProgressWatch(), (0, 0), (1, 5), (6, 30, back), (12, 60, back), (18, 100, back), (19, 100, back)) == [
        (19, "end", "Setup: Completed")]


def test_the_background_end_keeps_the_title_of_the_window_that_closed():
    said = run(ProgressWatch(), (0, 0), (1, 5), (6, 30, {"front": False}),
               (12, GONE, {**CLOSED, "front": False, "title": ""}))
    assert said == [(12, "end", "Setup: The window of the operation closed")]


def test_never_in_front_is_ignored():
    w = ProgressWatch()
    assert run(w, (0, 0), (4, 50), (8, 100), (9, 100), front=False) == [] and not w.tracked()


def test_at_most_four():
    w = ProgressWatch()
    for n in range(5):
        w.look([look(5, window=n)], float(n))
        w.look([look(6, window=n)], n + 0.5)
    assert w.tracked() == {1, 2, 3, 4}


def test_a_bar_that_stands_still_or_has_ended_is_not_tracked():
    w = ProgressWatch()
    run(w, (0, 60), (1, 60))
    assert not w.tracked()          # looked at only when its window is searched
    run(w, (2, 62))
    assert w.tracked() == {W}
    run(w, (6, 100), (7, 100))
    assert not w.tracked()


def test_a_window_without_bars_is_not_tracked():
    w = ProgressWatch()
    run(w, (0, GONE))
    assert not w.tracked()


def test_waiting_is_only_a_real_wait():
    w = ProgressWatch()
    run(w, (0, 10), (1, 10))
    assert not w.waiting()
    run(w, (2, 12), (3, 14))
    assert w.waiting()
    run(w, (9, GONE))
    assert not w.waiting()


def test_the_named_bar_wins_then_the_largest():
    small, large = Bar((1,), "", 10.0, 10), Bar((2,), "", 50.0, 900)
    named = Bar((3,), "Total", 20.0, 5)

    def said(bars):
        w, out = ProgressWatch(), []
        for t, more in ((0, 0), (1, 2), (6, 11)):
            moved = tuple(Bar(b.key, b.name, b.percent + more, b.area) for b in bars)
            out += [s.text for s in w.look([look(0, bars=moved)], t)]
        return out

    assert said((small, large, named)) == ["30 percent"]
    assert said((small, large)) == ["60 percent"]


def test_a_title_does_not_carry_its_old_percentage():
    said = run(ProgressWatch(), (0, 0), (1, 5), (6, 30, {"front": False}), (12, GONE, {**CLOSED, "front": False}),
               title="Copying files: 25%")
    assert ends(said) == [(12, "Copying files: The window of the operation closed")]


def test_a_bar_that_trembles_does_not_repeat_its_ten():
    assert run(ProgressWatch(), (0, 0), (2, 20), (5, 41), (11, 39), (17, 41)) == [(5, "progress", "40 percent")]


def test_a_level_that_goes_up_and_down_is_not_a_wait():
    """The bar of the microphone in the Windows settings: it follows the voice."""
    w = ProgressWatch()
    levels = (0, 30, 5, 45, 20, 60, 10, 35, 0, 50, 15, 70, 25)
    assert run(w, *enumerate(levels), (13, GONE)) == [] and not w.waiting()


def test_one_step_back_does_not_stop_a_long_operation():
    said = run(ProgressWatch(), *((t, p) for t, p in enumerate((0, 10, 20, 30, 40, 50, 30, 35, 45, 55, 65, 75, 85, 95,
                                                                100, 100))))
    assert (14, "progress", "90 percent") not in said and ends(said) == [(15, "Completed")]


def test_an_installer_of_many_phases_is_still_a_wait():
    phases = [p for _n in range(4) for p in (0, 25, 50, 75, 99)]
    assert ends(run(ProgressWatch(), *enumerate([*phases, 100, 100]))) == [(21, "Completed")]
