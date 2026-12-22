# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Waiting for the macOS permissions: one asked after the other, and the end of the wait. No real permission is looked
at: the looks are a list, and the clock is moved by the fake wait."""

import subprocess
import sys

import pytest

from grillo.i18n import _
from grillo.mac import permission_wait, permissions


class Run:
    """looks: what each look finds, the last one for ever. Each wait moves the clock by its seconds."""

    def __init__(self, looks, stop_after=None):
        self.looks, self.now, self.said, self.opened, self.waits = list(looks), 0.0, [], [], []
        self.stop_after = stop_after

    def look(self):
        return self.looks.pop(0) if len(self.looks) > 1 else self.looks[0]

    def wait(self, seconds):
        self.waits.append(seconds)
        self.now += seconds
        return self.stop_after is not None and len(self.waits) > self.stop_after

    def follow(self, first):
        return permission_wait.follow(first, self.look, self.said.append, self.opened.append, self.wait,
                                      clock=lambda: self.now)


def test_each_permission_is_asked_when_the_one_before_has_been_given():
    run = Run([["accessibility", "input", "screen"], ["input", "screen"], ["input", "screen"], ["screen"], []])
    assert run.follow(["accessibility", "input", "screen"]) == {"accessibility", "input", "screen"}
    assert run.opened == ["input", "screen"]
    assert run.said == [permissions.app_message("input"),
                        permissions.app_message("screen") + " "
                        + _("Without it, Grillo goes on all the same in one minute.")]


def test_the_first_one_is_not_said_again():
    run = Run([["accessibility"], []])
    assert run.follow(["accessibility"]) == {"accessibility"}
    assert run.said == [] and run.opened == []


def test_screen_recording_is_waited_for_one_minute_and_no_more():
    run = Run([["input", "screen"], ["screen"]])
    assert run.follow(["input", "screen"]) == {"input"}
    since = run.waits.index(2.0, 1)  # the second look finds only the screen missing
    assert sum(run.waits[since + 1:]) == permission_wait.SCREEN_WAIT


def test_only_the_screen_missing_and_never_given_is_nothing_given():
    run = Run([["screen"]])
    assert run.follow(["screen"]) == set()
    assert run.said == [] and sum(run.waits) == permission_wait.SCREEN_WAIT


def test_the_reader_permissions_are_waited_for_without_an_end_and_then_more_rarely():
    run = Run([["accessibility"]], stop_after=400)
    assert run.follow(["accessibility"]) is None
    assert run.waits[0] == permission_wait.EVERY and run.waits[-1] == permission_wait.LAZY_EVERY


def test_a_failed_look_changes_nothing():
    run = Run([None, None, []])
    assert run.follow(["accessibility"]) == {"accessibility"}


def test_closing_grillo_ends_the_wait():
    run = Run([["accessibility"]], stop_after=0)
    assert run.follow(["accessibility"]) is None and run.said == []


def test_the_look_reads_the_three_answers(monkeypatch):
    def fake(command, **kwargs):
        assert command[1:4] == ["-E", "-s", "-c"]
        return subprocess.CompletedProcess(command, 0, stdout=fake.out)

    monkeypatch.setattr(subprocess, "run", fake)
    fake.out = "1 0 0\n"
    assert permission_wait.probe() == ["input", "screen"]
    assert permission_wait.probe(keys=False) == ["screen"]
    fake.out = "1 1 1\n"
    assert permission_wait.probe() == []
    fake.out = "Traceback\n"
    assert permission_wait.probe() is None
    fake.out = ""
    assert permission_wait.probe() is None


def test_a_look_that_does_not_start_is_not_known(monkeypatch):
    def fail(*a, **k):
        raise OSError("no")

    monkeypatch.setattr(subprocess, "run", fail)
    assert permission_wait.probe() is None


@pytest.mark.skipif(sys.platform != "darwin", reason="the first-run guide waits only on the Mac")
@pytest.mark.parametrize("app, reader, missing, waits", [
    (True, True, ["accessibility", "input", "screen"], True),
    (True, True, ["input"], True),
    (True, True, ["screen"], False),      # the reader reads without it
    (True, True, [], False),
    (True, False, ["accessibility"], False),   # no reader: nothing would start again
    (False, True, ["accessibility"], False),   # from the sources nobody follows the permissions
])
def test_the_guide_waits_for_the_permissions_of_the_reader(monkeypatch, app, reader, missing, waits):
    ui = pytest.importorskip("grillo.ui")
    from grillo.mac import app_install

    monkeypatch.setattr(app_install, "is_app", lambda: app)
    monkeypatch.setattr(permissions, "missing", lambda ask=False, keys=True: missing)
    monkeypatch.setattr(ui, "read", lambda key: reader if key == "general.start_reader" else None)
    assert ui.Interface._waits_for_permissions() is waits
