# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The focus question asked on a thread of its own (events._Asker): an app that never answers must not hold
the reader. They need the events module, which loads only on Windows; elsewhere they are skipped."""

import sys
import threading

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


@pytest.fixture
def events():
    from grillo import events

    return events


def test_the_answer_comes_back(events):
    asker = events._Asker("prova")
    assert asker.ask(lambda: {"nome": "OK"}, 1.0) == {"nome": "OK"}
    assert asker.ask(lambda: 7, 1.0) == 7  # the same thread answers again


def test_the_exception_of_the_question_comes_back(events):
    asker = events._Asker("prova")
    with pytest.raises(ValueError):
        asker.ask(lambda: (_ for _ in ()).throw(ValueError("x")), 1.0)
    assert asker.ask(lambda: 1, 1.0) == 1


def test_an_app_that_does_not_answer_does_not_hold_the_caller(events):
    asker = events._Asker("prova")
    stuck = threading.Event()
    assert asker.ask(lambda: stuck.wait(10), 0.1) is None
    # The next question goes to a new thread and is answered at once.
    assert asker.ask(lambda: "dopo", 1.0) == "dopo"
    stuck.set()


def test_when_the_app_comes_back_the_abandoned_thread_ends(events):
    asker = events._Asker("prova")
    stuck = threading.Event()
    asker.ask(lambda: stuck.wait(10), 0.1)
    old = asker._abandoned[0]
    stuck.set()
    old.join(2)
    assert not old.is_alive()


def test_with_too_many_stuck_threads_it_stops_asking(events, monkeypatch):
    monkeypatch.setattr(events, "_ABANDONED_MAX", 2)
    asker = events._Asker("prova")
    stuck = threading.Event()
    asked = []
    for _ in range(2):
        assert asker.ask(lambda: stuck.wait(10), 0.05) is None
    assert asker.ask(lambda: asked.append(1), 1.0) is None and asked == []
    stuck.set()
    for t in list(asker._abandoned):
        t.join(2)
    assert asker.ask(lambda: "di nuovo", 1.0) == "di nuovo"  # once they are back, it asks again


def test_focus_now_gives_none_when_the_app_does_not_answer(events, monkeypatch):
    stuck = threading.Event()
    monkeypatch.setattr(events, "_asker", events._Asker("prova"))
    monkeypatch.setattr(events, "FOCUS_WAIT", 0.1)
    monkeypatch.setattr(events, "_focus_now_here", lambda: stuck.wait(10))
    assert events.focus_now() is None
    stuck.set()
