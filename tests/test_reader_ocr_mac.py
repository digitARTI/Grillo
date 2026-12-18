# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Screen reading on the Mac (Grillo+Shift+B, Grillo+Shift+R, the fallback of Grillo+B): the permission and the
warm-up. Only on macOS."""

import queue
import sys
import threading
import time

import pytest
from conftest import _FakeVoice

if sys.platform != "darwin":
    pytest.skip("solo su macOS", allow_module_level=True)

from grillo import reader, reader_review, reader_start, understand  # noqa: E402
from grillo.i18n import _  # noqa: E402
from grillo.mac import permissions, vision_ocr  # noqa: E402

NO_PERMISSION = _("To read the screen Grillo needs the Screen Recording permission, in System Settings, "
                  "Privacy and Security.")


def _reader(monkeypatch, allowed: bool):
    r = reader.Reader.for_tests(_FakeVoice())
    monkeypatch.setattr(reader.platform, "MAC", True)
    monkeypatch.setattr(permissions, "screen_recording", lambda ask=False: allowed)
    return r


def test_without_screen_recording_shift_b_says_where_to_give_it(monkeypatch):
    r = _reader(monkeypatch, False)
    calls = []
    monkeypatch.setattr(understand, "ocr_text", lambda hwnd: calls.append(hwnd) or ["x"])
    monkeypatch.setattr(reader, "_foreground", lambda: 5)

    r.read_ocr()

    assert r.voice.spoken == [NO_PERMISSION]
    assert calls == []


def test_without_screen_recording_review_says_it_too(monkeypatch):
    r = _reader(monkeypatch, False)
    r._front = lambda: 5
    r._question_waiting = lambda: False
    r._open_request = 0
    started = []
    monkeypatch.setattr(reader_review.threading, "Thread", lambda *a, **k: started.append(k) or None)

    r.review()

    assert r.voice.spoken == [NO_PERMISSION]
    assert started == []


def test_with_the_permission_shift_b_reads_in_the_background(monkeypatch):
    r = _reader(monkeypatch, True)
    gate = threading.Event()

    def slow(hwnd):
        gate.wait(5)
        return ["first line", "second line"]

    monkeypatch.setattr(understand, "ocr_text", slow)
    monkeypatch.setattr(reader, "_foreground", lambda: 5)
    r._open_request = 0
    r._q = queue.Queue()
    r.voice.origin = None
    t = time.perf_counter()

    r.read_ocr()

    assert time.perf_counter() - t < 0.05
    assert r.voice.spoken == [_("Reading from the screen")]
    gate.set()
    event = r._q.get(timeout=5)
    assert "first line\nsecond line" in event


def test_the_fallback_of_grillo_b_reads_the_pixels(monkeypatch):
    r = _reader(monkeypatch, True)
    seen = []
    r._ocr = seen.append
    r._window_generation = 0

    r._say_window((7, []))

    assert seen == [7]


def test_the_warm_up_runs_off_the_reader_thread(monkeypatch, caplog):
    threads = []

    def warm():
        threads.append(threading.current_thread())
        raise RuntimeError("no Vision")

    monkeypatch.setattr(vision_ocr, "warm", warm)

    t = reader_start.warm_vision()
    t.join(5)

    assert threads and threads[0] is not threading.current_thread()
    assert threads[0].name == "vision" and threads[0].daemon
    assert not t.is_alive()
