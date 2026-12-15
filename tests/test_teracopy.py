# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the TeraCopy module: what it says from the window titles over time (they run everywhere)."""

import pytest

from grillo import i18n
from grillo.app_modules.teracopy import CopyWatch, progress

W = 100


@pytest.fixture(autouse=True)
def english():
    i18n.set_language("en")
    yield
    i18n.set_language("it")


def run(watch, *steps, asking=(), status=lambda h: ""):
    """steps: (seconds, title or None for a closed window); everything said, in order."""
    said = []
    for t, title in steps:
        said += watch.look({} if title is None else {W: title}, set(asking), t, status)
    return said


def test_the_percentage_is_read_with_the_comma_or_the_point():
    assert progress("54,0% done (1,0 GB/s) - TeraCopy") == 54.0
    assert progress("7.5% done (1 MB/s) - TeraCopy") == 7.5
    assert progress("TeraCopy 4") is None and progress("") is None


def test_while_copying_nothing_is_said():
    assert run(CopyWatch(), (0, "0,0% done (0 B/s) - TeraCopy"), (1, "4,7% done (1,2 MB/s) - TeraCopy"),
               (2, "9,3% done (1,4 MB/s) - TeraCopy")) == []


def test_the_end_says_how_it_went_as_teracopy_writes_it():
    said = run(CopyWatch(), (0, "54,0% done (1,0 GB/s) - TeraCopy"), (1, "98,5% done (1 GB/s) - TeraCopy"),
               (2, "TeraCopy 4"), (3, "TeraCopy 4"), status=lambda h: "Copio: completato")
    assert said == ["TeraCopy: Copio: completato"]


def test_without_the_status_the_end_is_still_said():
    assert run(CopyWatch(), (0, "54,0% done (1,0 GB/s) - TeraCopy"), (1, "TeraCopy 4")) == ["Copy over"]


def test_a_window_already_idle_says_nothing():
    assert run(CopyWatch(), (0, "TeraCopy 4"), (1, "TeraCopy 4"), (2, None)) == []


def test_a_pause_is_said_once_after_a_few_seconds_and_the_restart_too():
    said = run(CopyWatch(), (0, "9,3% done (1,4 MB/s) - TeraCopy"), (1, "9,3% done (0 B/s) - TeraCopy"),
               (2, "9,3% done (0 B/s) - TeraCopy"), (4, "9,3% done (0 B/s) - TeraCopy"),
               (5, "9,3% done (0 B/s) - TeraCopy"), (6, "13,2% done (1,5 MB/s) - TeraCopy"))
    assert said == ["Copy standing still at 9 percent", "Copy resumed"]


def test_a_copy_waiting_for_an_answer_is_not_said_standing_still():
    said = run(CopyWatch(), (0, "9,3% done (1,4 MB/s) - TeraCopy"), (1, "9,3% done (0 B/s) - TeraCopy"),
               (6, "9,3% done (0 B/s) - TeraCopy"), asking=(W,))
    assert said == []


def test_the_start_at_zero_is_not_a_pause():
    assert run(CopyWatch(), (0, "0,0% done (0 B/s) - TeraCopy"), (5, "0,0% done (0 B/s) - TeraCopy")) == []


def test_a_window_that_closes_during_a_copy_is_said():
    assert run(CopyWatch(), (0, "50,0% done (1 MB/s) - TeraCopy"), (1, None)) == ["TeraCopy closed"]


def test_in_italian():
    i18n.set_language("it")
    said = run(CopyWatch(), (0, "9,3% done (1,4 MB/s) - TeraCopy"), (1, "9,3% done (0 B/s) - TeraCopy"),
               (4, "9,3% done (0 B/s) - TeraCopy"), (5, "TeraCopy 4"), (6, None))
    assert said == ["Copia ferma al 9 per cento", "Copia terminata"]
