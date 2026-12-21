# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""grillo/consequences.py: times, fields, change detection and settling (pure Python, runs anywhere)."""

import pytest

from grillo import i18n
from grillo.consequences import (
    Field,
    Settler,
    Value,
    changed,
    digits_for,
    generic_phrase,
    hms_value,
    say_duration,
    say_time,
    snapshot,
    text_value,
)


class FakeSource:
    def __init__(self, readings):
        self.readings = list(readings)

    def read(self):
        return self.readings.pop(0)


@pytest.fixture
def english():
    i18n.set_language("en")
    yield
    i18n.set_language("it")


def test_audacity_times_become_seconds():
    assert hms_value("00 h 01 m 23.456 s").seconds == pytest.approx(83.456)
    assert hms_value("00 h 01 m 23 s").seconds == 83
    assert hms_value("1:02:03").seconds == 3723
    assert hms_value("01:23.456").seconds == pytest.approx(83.456)


def test_decimal_commas_are_understood():
    assert hms_value("00 h 01 m 23,456 s").seconds == pytest.approx(83.456)
    assert hms_value("01:23,5").seconds == pytest.approx(83.5)


def test_an_unknown_format_is_said_as_written():
    v = hms_value("  1234567  samples ")
    assert v.seconds is None and v.raw == "1234567 samples"
    assert text_value(" a  b ") == Value("a b", None)


def test_times_are_said_short_in_italian():
    assert say_time(83.456) == "1:23,4"
    assert say_time(2.4) == "0:02,4"
    assert say_time(3723) == "1:02:03,0"
    assert say_duration(2.4) == "2,4 secondi"
    assert say_duration(1.0) == "1,0 secondo"
    assert say_duration(75.0) == "1:15,0"


def test_times_are_said_short_in_english(english):
    assert say_time(83.456) == "1:23.4"
    assert say_time(3723) == "1:02:03.0"
    assert say_duration(2.4) == "2.4 seconds"
    assert say_duration(1.0) == "1.0 second"


def test_a_field_that_cannot_be_read_is_left_out():
    f = [Field("pos", "cursor", FakeSource([None]), hms_value)]
    assert snapshot(f) == {}


def test_snapshot_parses_each_field():
    f = [Field("pos", "cursor", FakeSource(["0:01"]), hms_value), Field("t", "track", FakeSource([" x "]))]
    assert snapshot(f) == {"pos": Value("0:01", 1.0), "t": Value("x", None)}


def test_changed_follows_the_order_of_after():
    before = {"a": Value("1", None), "b": Value("2", None), "c": Value("3", None)}
    after = {"c": Value("3", None), "b": Value("9", None), "a": Value("8", None)}
    assert changed(before, after) == ["b", "a"]


def test_the_generic_phrase_says_only_what_changed(english):
    fields = [Field("pos", "cursor", FakeSource([])), Field("start", "start", FakeSource([])),
              Field("name", "track", FakeSource([]))]
    before = {"pos": Value("1", 1.0), "start": Value("0", 0.0), "name": Value("A", None)}
    after = {"pos": Value("83.456", 83.456), "start": Value("0", 0.0), "name": Value("B", None)}
    assert generic_phrase(fields, before, after) == "cursor 1:23.4, track B"


def test_two_equal_readings_different_from_before_settle():
    s = Settler({"pos": Value("a", 1.0)}, 0.0)
    assert s.step({"pos": Value("b", 2.0)}, 0.05) is None
    assert s.step({"pos": Value("b", 2.0)}, 0.10) == {"pos": Value("b", 2.0)}


def test_a_field_that_moves_by_itself_is_not_waited_for():
    def at(position, selection):
        return {"position": hms_value(position), "selection": hms_value(selection)}

    s, moving = Settler(at("0:01", "0:00"), 0.0), {"position"}
    assert s.step(at("0:02", "0:00"), 0.05, moving) is None    # only the playback moved
    assert s.step(at("0:03", "0:09"), 0.10, moving) is None
    assert s.step(at("0:04", "0:09"), 0.15, moving) == at("0:04", "0:09")


def test_values_that_never_settle_say_nothing():
    s = Settler({"pos": Value("a", 1.0)}, 0.0)
    results = [s.step({"pos": Value(str(i), float(i))}, 0.05 * i) for i in range(1, 14)]
    assert results[-1] is False and all(r is None for r in results[:-1])


def test_no_change_within_the_limit_gives_up():
    s = Settler({"pos": Value("a", 1.0)}, 0.0)
    assert s.step({"pos": Value("a", 1.0)}, 0.7) is False


def test_an_unchanged_reading_keeps_waiting_until_the_limit():
    s = Settler({"pos": Value("a", 1.0)}, 0.0)
    assert s.step({"pos": Value("a", 1.0)}, 0.05) is None
    assert s.step({"pos": Value("a", 1.0)}, 0.10) is None


def test_times_and_durations_with_more_decimals(english):
    assert say_time(0.011, 2) == "0:00.01" and say_time(0.011, 3) == "0:00.011"
    assert say_time(3723.5, 3) == "1:02:03.500"
    assert say_duration(0.021 - 0.011, 2) == "0.01 seconds"   # float noise does not lose the hundredth
    assert say_duration(1.0, 3) == "1.000 second" and say_duration(75.25, 2) == "1:15.25"


def test_more_decimals_in_italian():
    assert say_time(0.011, 3) == "0:00,011" and say_duration(0.02, 2) == "0,02 secondi"


def test_digits_are_chosen_so_that_the_new_value_is_heard():
    assert digits_for(1.0, 0.0) == 1          # a move of a second: tenths
    assert digits_for(0.01, 0.0) == 2         # same in tenths: hundredths
    assert digits_for(0.011, 0.01) == 3       # same in hundredths too: milliseconds
    assert digits_for(0.02) == 2 and digits_for(0.002) == 3   # not empty, never "0,0"
    assert digits_for(0.0) == 1 and digits_for(2.4) == 1 and digits_for(5.0, 5.0) == 1


class StalledSource(FakeSource):
    stalled = True


def test_a_stalled_field_ends_the_snapshot():
    # a hung app: one read that timed out is enough, the others keep their last value (the reader merges)
    later = FakeSource(["0:02"])
    f = [Field("a", "a", FakeSource(["0:01"]), hms_value), Field("b", "b", StalledSource([None]), hms_value),
         Field("c", "c", later, hms_value)]
    assert snapshot(f) == {"a": hms_value("0:01")} and later.readings == ["0:02"]
