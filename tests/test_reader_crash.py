# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""A crash of the reader's main still gives an exit code (the caller then ends through _end(at_once=True))."""

import logging

import pytest

pytest.importorskip("psutil")  # grillo.__main__ imports it; the CI does not have it

from grillo.__main__ import _run_reader  # noqa: E402


def test_a_crash_is_logged_and_gives_a_non_zero_code(caplog):
    def boom(with_channel):
        raise RuntimeError("boom")

    with caplog.at_level(logging.ERROR):
        assert _run_reader(boom, False) == 1
    assert any("crashed" in r.message for r in caplog.records)


def test_a_normal_return_and_an_exit_keep_their_codes():
    def ok(with_channel):
        assert with_channel is True

    def leave(with_channel):
        raise SystemExit(3)

    assert _run_reader(ok, True) == 0
    assert _run_reader(leave, False) == 3


# --- the core's own guard against a stuck reader (uiAccess: the supervisor can no longer stop it) ---

import threading  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from grillo.core import Core  # noqa: E402


def _core(last_alive):
    core = Core.__new__(Core)  # no channel, no voice: only the guard is under test
    core.l = SimpleNamespace(last_alive=last_alive, closed=threading.Event())
    return core


def test_watchdog_terminates_when_reader_stuck():
    core, called = _core(100.0), threading.Event()
    calls = []

    def terminate():
        calls.append(1)
        core.l.closed.set()  # the real one ends the process; here it stops the thread
        called.set()

    t = core.watchdog(clock=lambda: 131.5, terminate=terminate, every=0.01)
    assert called.wait(2)
    t.join(2)
    assert calls == [1]


def test_watchdog_quiet_when_alive():
    core, now = _core(0.0), [0.0]
    ticks = threading.Event()

    def clock():
        now[0] += 5.0
        core.l.last_alive = now[0]  # the reader's loop keeps turning
        if now[0] > 200:
            ticks.set()
        return now[0]

    def terminate():
        raise AssertionError("must not terminate")

    t = core.watchdog(clock=clock, terminate=terminate, every=0.0)
    assert ticks.wait(5)
    core.l.closed.set()
    t.join(2)
    assert not t.is_alive()
