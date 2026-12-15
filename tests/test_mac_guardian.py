# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")

from grillo.mac import guardian  # noqa: E402


def test_guardian_restores_when_the_reader_dies(tmp_path):
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.3)"])
    hb = tmp_path / "hb"
    guardian.beat(hb)
    calls = []
    assert guardian.watch(p.pid, hb, timeout=5, every=0.05, restore=lambda: calls.append(1)) == "dead"
    assert calls == [1]


def test_guardian_restores_when_the_heartbeat_stops(tmp_path):
    hb = tmp_path / "hb"
    guardian.beat(hb)
    calls = []
    assert guardian.watch(os.getpid(), hb, timeout=0.2, every=0.05, restore=lambda: calls.append(1)) == "silent"
    assert calls == [1]


def test_a_clean_exit_restores_nothing_more(tmp_path):
    hb = tmp_path / "hb"
    guardian.bye(hb)
    calls = []
    assert guardian.watch(os.getpid(), hb, timeout=5, every=0.05, restore=lambda: calls.append(1)) == "bye"
    assert calls == []


def test_a_missing_heartbeat_file_counts_as_silent(tmp_path):
    calls = []
    assert guardian.watch(os.getpid(), tmp_path / "none", timeout=0.2, every=0.05, restore=lambda: calls.append(1)) == "silent"
    assert calls == [1]


class Clock:
    """A fake time.time/time.sleep pair: sleep() advances it, a nap registered in naps simulates the Mac sleeping."""

    def __init__(self):
        self.now, self.naps = 1000.0, {}

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds + self.naps.pop(round(self.now, 3), 0)


def test_after_the_mac_wakes_up_the_guardian_waits_before_judging(tmp_path, monkeypatch):
    hb = tmp_path / "hb"
    guardian.beat(hb)
    clock = Clock()
    clock.naps[1000.0] = 3600  # the first sleep lasts an hour: the machine slept
    monkeypatch.setattr(guardian.time, "time", clock.time)
    monkeypatch.setattr(guardian.time, "sleep", clock.sleep)
    # Before the nap the beat is fresh; on waking it looks an hour old, until the reader beats again 1.5 s later.
    monkeypatch.setattr(guardian, "_age", lambda _: 3600.0 if 4600 <= clock.now < 4602 else 0.1)
    stop = iter([False] * 20 + [True])
    monkeypatch.setattr(guardian, "_said_bye", lambda _: next(stop))
    calls = []
    assert guardian.watch(os.getpid(), hb, timeout=5, every=0.5, restore=lambda: calls.append(1)) == "bye"
    assert calls == []


def test_without_a_fresh_beat_after_the_grace_the_guardian_restores(tmp_path, monkeypatch):
    hb = tmp_path / "hb"
    guardian.beat(hb)
    clock = Clock()
    clock.naps[1000.0] = 3600
    monkeypatch.setattr(guardian.time, "time", clock.time)
    monkeypatch.setattr(guardian.time, "sleep", clock.sleep)
    monkeypatch.setattr(guardian, "_age", lambda _: 0.1 if clock.now < 4600 else 3600.0)  # it never beats again
    calls = []
    assert guardian.watch(os.getpid(), hb, timeout=5, every=0.5, restore=lambda: calls.append(1)) == "silent"
    assert calls == [1]
    assert clock.now >= 1000.0 + 0.5 + 3600 + 5  # not before the grace period has passed


def test_beat_and_bye_write_atomically(tmp_path, monkeypatch):
    hb = tmp_path / "hb"
    replaced = []
    real = guardian.os.replace
    monkeypatch.setattr(guardian.os, "replace", lambda a, b: (replaced.append((str(a), str(b))), real(a, b)))
    guardian.beat(hb)
    guardian.bye(hb)
    assert [b for _, b in replaced] == [str(hb), str(hb)]
    assert all(str(a).startswith(str(tmp_path)) and a != str(hb) for a, _ in replaced)  # a temp file beside it
    assert hb.read_text() == "bye"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["hb"]  # no temp file left behind


def test_a_late_beat_does_not_undo_bye(tmp_path):
    hb = tmp_path / "hb"
    guardian.bye(hb)
    guardian.beat(hb)
    assert hb.read_text() == "bye"
    calls = []
    assert guardian.watch(os.getpid(), hb, timeout=5, every=0.05, restore=lambda: calls.append(1)) == "bye"
    assert calls == []


def test_a_new_start_is_watched_even_after_a_clean_exit(tmp_path, monkeypatch):
    # Seen live: the last run's "bye" stayed in the file, the guardian of the next run read it and left at once,
    # and a reader killed later left Caps Lock remapped.
    hb = tmp_path / "hb"
    guardian.bye(hb)  # the clean exit of the run before
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.3)"])  # the new reader, soon dead
    with monkeypatch.context() as m:
        m.setattr(guardian.subprocess, "Popen", lambda *a, **k: "guardian")
        assert guardian.start(hb) == "guardian"
    assert hb.read_text() == "beat"  # the new run is alive, not gone
    guardian.beat(hb)
    assert hb.read_text() == "beat"
    calls = []
    assert guardian.watch(p.pid, hb, timeout=5, every=0.05, restore=lambda: calls.append(1)) == "dead"
    assert calls == [1]
