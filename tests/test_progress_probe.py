# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the thread that reads the progress bars (grillo/progress_probe.py), with fake windows: they run everywhere."""

import threading
import time
from types import SimpleNamespace

import pytest

from grillo import events, progress_probe
from grillo.events import percent
from grillo.progress import Bar

BAR = Bar((1,), "", 30.0, 100)


@pytest.fixture
def desk(monkeypatch):
    """Fake windows {hwnd: class}; asked: those whose program was asked for its bars."""
    d = SimpleNamespace(windows={7: "Setup"}, hung=set(), asked=[], bars=lambda hwnd: [BAR], got=[],
                        arrived=threading.Event())
    monkeypatch.setattr(progress_probe, "_alive", lambda h: h in d.windows)
    monkeypatch.setattr(progress_probe, "_class_name", lambda h: d.windows.get(h, ""))
    monkeypatch.setattr(progress_probe, "_title", lambda h: "Title")
    monkeypatch.setattr(progress_probe, "_hung", lambda h: h in d.hung)

    def bars(hwnd):
        d.asked.append(hwnd)
        return d.bars(hwnd)

    monkeypatch.setattr(events, "progress_bars", bars)
    monkeypatch.setattr(events, "window_texts", lambda hwnd: ("Copying",))
    monkeypatch.setattr(events, "focus_probed", lambda: {"nome": "Next"})

    def done(looks, focused, took):
        d.got.append((looks, focused, took))
        d.arrived.set()

    d.probe = progress_probe.Probe(done)

    def ask(windows, front=7, texts=False, focus=False):
        d.arrived.clear()
        assert d.probe.ask(windows, front, texts, focus)
        assert d.arrived.wait(2)
        return d.got[-1]

    d.ask = ask
    yield d
    d.probe.close()


def test_percent():
    assert percent(5, 0, 10) == 50.0
    assert percent(150, 100, 200) == 50.0
    assert percent(12, 0, 10) == 100.0
    assert percent(-3, 0, 10) == 0.0
    assert percent(0.7, 0, 1) == 70.0 and percent(0.55, 0, 1) == 55.0   # a hair below would lose its ten
    assert percent(5, 5, 5) is None
    assert percent("x", 0, 10) is None
    assert percent(None, 0, 10) is None
    assert percent(float("nan"), 0, 10) is None


def test_a_window_is_read(desk):
    (look,), focused, took = desk.ask([7])
    assert (look.window, look.title, look.front, look.alive, look.answered) == (7, "Title", True, True, True)
    assert look.bars == (BAR,) and focused is None and took >= 0


def test_texts_the_first_time_a_bar_is_seen(desk):
    desk.bars = lambda hwnd: []
    assert desk.ask([7])[0][0].texts == ()
    desk.bars = lambda hwnd: [BAR]
    assert desk.ask([7])[0][0].texts == ("Copying",)
    assert desk.ask([7])[0][0].texts == ()


def test_the_texts_wait_until_the_program_answers_quickly(desk, monkeypatch):
    """Windows's copy dialog takes seconds to answer when the copy starts: its texts would hold the percentage."""
    monkeypatch.setattr(progress_probe, "QUICK", 0.05)
    desk.bars = lambda hwnd: time.sleep(0.1) or [BAR]
    assert desk.ask([7])[0][0].texts == () and desk.got[-1][0][0].bars == (BAR,)
    desk.bars = lambda hwnd: [BAR]
    assert desk.ask([7])[0][0].texts == ("Copying",)
    assert desk.ask([7])[0][0].texts == ()


def test_texts_and_focus_only_when_asked(desk):
    assert desk.ask([7]) and desk.ask([7])[0][0].texts == ()
    (look,), focused, _took = desk.ask([7], texts=True, focus=True)
    assert look.texts == ("Copying",) and focused == {"nome": "Next"}


def test_texts_are_asked_also_when_the_bar_has_just_gone(desk):
    desk.ask([7])
    desk.bars = lambda hwnd: []
    (look,), *_rest = desk.ask([7])
    assert look.bars == () and look.texts == ("Copying",)


def test_a_second_question_is_refused_while_the_first_is_stuck(desk):
    release = threading.Event()
    desk.bars = lambda hwnd: release.wait(5) and [BAR]
    assert desk.probe.ask([7], 7, False, False)
    began = time.perf_counter()
    assert not desk.probe.ask([7], 7, False, False)
    assert time.perf_counter() - began < 0.05
    release.set()
    assert desk.arrived.wait(2)
    desk.ask([7])


def test_a_mistake_does_not_stop_the_thread(desk):
    def broken(hwnd):
        raise RuntimeError("x")

    desk.bars = broken
    assert desk.ask([7])[0] == []
    desk.bars = lambda hwnd: [BAR]
    assert desk.ask([7])[0][0].bars == (BAR,)


def test_no_answer_is_marked(desk):
    desk.bars = lambda hwnd: None
    (look,), *_rest = desk.ask([7])
    assert look.alive and not look.answered


def test_a_hung_program_is_not_asked(desk):
    desk.hung.add(7)
    (look,), *_rest = desk.ask([7])
    assert look.alive and not look.answered and desk.asked == []


def test_a_closed_window_is_marked(desk):
    (look,), *_rest = desk.ask([9])
    assert not look.alive and desk.asked == []


@pytest.mark.parametrize("name", ["TeraCopy3", "Chrome_WidgetWin_1", "MozillaWindowClass"])
def test_teracopy_and_browsers_are_skipped(desk, name):
    desk.windows[7] = name
    assert desk.ask([7])[0] == [] and desk.asked == []


def test_a_window_behind_is_not_in_front(desk):
    desk.windows[8] = "Other"
    looks, *_rest = desk.ask([7, 8], front=8)
    assert [look.front for look in looks] == [False, True]


def test_the_changes_of_value_state_and_name_are_told(monkeypatch):
    got = []
    s = events.Signals.__new__(events.Signals)
    s.on_signal, s.on_menu, s.on_choice, s.wants_choice = lambda kind, t: None, None, None, None
    s.on_change = lambda kind, hwnd: got.append((kind, hwnd))
    for kind in (0x800E, 0x800A, 0x800C, 0x8005):
        s._one(kind, 5, -4, 0, 1.0)
    assert got == [(0x800E, 5), (0x800A, 5), (0x800C, 5)]
