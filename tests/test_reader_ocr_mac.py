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


@pytest.mark.parametrize("command", ["describe_screen", "describe_image"])
def test_without_screen_recording_the_model_is_not_sent_the_desktop(monkeypatch, command):
    """Grillo+D and Grillo+Shift+D without the permission: macOS gives the picture of the wallpaper alone, and the
    model described a forest instead of Safari (seen on oldshark)."""
    r = _reader(monkeypatch, False)
    monkeypatch.setattr(reader, "_foreground", lambda: 5)
    r._element_here = lambda: {"rect": (0, 0, 10, 10)}
    r._in_background = lambda *a, **k: pytest.fail("nothing is sent to the model")

    getattr(r, command)()

    assert r.voice.spoken == [NO_PERMISSION]


@pytest.mark.parametrize("command", ["describe_screen", "describe_image"])
def test_without_screen_recording_the_running_assistant_is_not_asked(monkeypatch, command):
    """With the whole Grillo the picture goes to the assistant's process: without the permission it is not sent."""
    r = _reader(monkeypatch, False)
    monkeypatch.setattr(reader, "_foreground", lambda: 5)
    r.assistant_alive = True
    r.channel = object()
    r._element_here = lambda: {"rect": (0, 0, 10, 10)}
    r._understand_remote = lambda kind: pytest.fail("nothing is sent to the assistant")
    r._in_background = lambda *a, **k: pytest.fail("nothing is sent to the assistant")

    getattr(r, command)()

    assert r.voice.spoken == [NO_PERMISSION]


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


def _in_review(monkeypatch, shift: bool, ctrl: bool = False):
    from grillo import review
    from grillo.keys import CTRL, SHIFT, VK

    r = _reader(monkeypatch, True)
    button = review.Element("Conferma", "scritta", (60, 170, 200, 210))
    r._rev = (7, (0, 0, 500, 300), [button], [0])
    r._rev_i = 0
    r._front = lambda: 7
    down = ({0xA0} if shift else set()) | ({0xA2} if ctrl else set())
    assert not down or down <= SHIFT | CTRL
    r.keys = type("Keys", (), {"_down": down})()
    r._leave_keys = lambda: None
    clicks = []
    monkeypatch.setattr(review, "click", lambda e, w, how_many=1, right=False: clicks.append((e.text, how_many, right))
                        or "")
    return r, clicks, VK


def test_shift_f10_is_the_right_click_of_the_review_on_the_mac(monkeypatch):
    # A Mac keyboard has no Applications key: Shift+F10 is its other name, as in the menus of Windows.
    r, clicks, VK = _in_review(monkeypatch, shift=True)

    r._review_key(0x79, "")   # F10

    assert clicks == [("Conferma", 1, True)]
    assert r.voice.spoken[-1] == _("Right click on") + " Conferma"


def test_f10_alone_does_not_click(monkeypatch):
    r, clicks, VK = _in_review(monkeypatch, shift=False)

    r._review_key(0x79, "")

    assert clicks == []


def test_ctrl_enter_is_the_right_click_of_the_review_on_the_mac(monkeypatch):
    # Ctrl+click is the Mac's own right click; Shift+F10 mutes the Mac on an Apple keyboard without Fn.
    r, clicks, VK = _in_review(monkeypatch, shift=False, ctrl=True)

    r._review_key(VK["invio"], "")

    assert clicks == [("Conferma", 1, True)]
    assert r.voice.spoken[-1] == _("Right click on") + " Conferma"


def test_enter_alone_is_still_the_left_click(monkeypatch):
    r, clicks, VK = _in_review(monkeypatch, shift=False)

    r._review_key(VK["invio"], "")

    assert clicks == [("Conferma", 1, False)]
