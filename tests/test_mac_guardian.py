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
        real = subprocess.Popen
        m.setattr(guardian.subprocess, "Popen", lambda args, **k: real([sys.executable, "-c", "print('ready')"], **k))
        guardian.start(hb).wait()
    assert hb.read_text() == "beat"  # the new run is alive, not gone
    guardian.beat(hb)
    assert hb.read_text() == "beat"
    calls = []
    assert guardian.watch(p.pid, hb, timeout=5, every=0.05, restore=lambda: calls.append(1)) == "dead"
    assert calls == [1]


@pytest.fixture
def started(monkeypatch):
    """guardian.start with a process of the test's in place of the real guardian, which would touch VoiceOver: what it
    runs is code[0], how it was asked is in asked."""
    asked, code, made = [], ["print('ready', flush=True); import time; time.sleep(20)"], []
    real = subprocess.Popen

    def popen(args, **options):
        asked.append((args, options))
        made.append(real([sys.executable, "-c", code[0]], **options))
        return made[-1]

    monkeypatch.setattr(guardian.subprocess, "Popen", popen)
    yield asked, code
    for p in made:
        if p.poll() is None:
            p.kill()
        p.wait()


def test_the_guardian_starts_from_any_folder(started, tmp_path, monkeypatch):
    asked, code = started
    monkeypatch.chdir(tmp_path)
    assert guardian.start(tmp_path / "hb").poll() is None
    args, options = asked[0]
    monkeypatch.undo()  # the real Popen: --help does nothing but load the module
    out = subprocess.run([*args[:3], "--help"], cwd=options["cwd"] or tmp_path, capture_output=True, text=True)
    assert out.returncode == 0 and "--heartbeat" in out.stdout


@pytest.mark.parametrize("flags, options", [(1, ["-E", "-s"]), (0, [])])
def test_the_guardian_gets_the_flags_of_this_python(started, tmp_path, monkeypatch, flags, options):
    """The app's launcher passes -E -s: the guardian, another start of the same Python, too."""
    from types import SimpleNamespace

    asked, code = started
    monkeypatch.setattr(guardian.sys, "flags", SimpleNamespace(ignore_environment=flags, no_user_site=flags))
    guardian.start(tmp_path / "hb")
    assert asked[0][0][1:1 + len(options) + 2] == [*options, "-m", "grillo.mac.guardian"]


def test_a_guardian_that_leaves_at_once_is_not_started(started, tmp_path):
    asked, code = started
    code[0] = "raise SystemExit(1)"
    with pytest.raises(OSError):
        guardian.start(tmp_path / "hb")


def test_the_guardian_says_ready_and_leaves_no_file_behind(tmp_path, monkeypatch, capsys):
    hb = tmp_path / "hb"
    guardian.beat(hb)
    said = []
    monkeypatch.setattr(guardian, "watch", lambda *a, **k: said.append(capsys.readouterr().out) or "bye")
    guardian.main(["--pid", "1", "--heartbeat", str(hb)])
    assert said == ["ready\n"] and not hb.exists()


def test_the_guardian_of_a_process_is_found_by_its_command_line():
    """The supervisor's way to the guardian of a core that fell before saying its PID."""
    me = os.getpid()
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "-m", "grillo.mac.guardian",
                          "--pid", str(me), "--heartbeat", "x"])
    try:
        import time

        end = time.monotonic() + 5
        while guardian.watching(me) != p.pid and time.monotonic() < end:
            time.sleep(0.05)
        assert guardian.watching(me) == p.pid
        assert guardian.watching(me + 100000) == 0
    finally:
        p.kill()
        p.wait()
    assert guardian.watching(me) == 0
