# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader asks the platform for the window in front, its title and process, the mouse and the idle time:
on Windows the user32 calls of always, on macOS grillo/desktop.py."""

import sys
import threading
import time

import pytest
from conftest import _FakeVoice


@pytest.fixture
def reader():
    return pytest.importorskip("grillo.reader")


def test_the_reader_asks_the_platform_for_the_window_in_front(fake_reader, reader, monkeypatch):
    monkeypatch.setattr(reader, "_foreground", lambda: 42)
    monkeypatch.setattr(reader, "_title", lambda w: f"window {w}")
    fake_reader.read_title()
    assert "window 42" in fake_reader.voice.spoken


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS")
def test_on_the_mac_the_window_comes_from_desktop(reader, monkeypatch):
    monkeypatch.setattr(reader.desktop, "foreground", lambda: 7)
    assert reader._foreground() == 7


@pytest.mark.skipif(sys.platform == "win32", reason="Windows uses a named mutex")
def test_a_second_reader_does_not_get_the_reader_lock(tmp_path):
    reader_start = pytest.importorskip("grillo.reader_start")
    first = reader_start._reader_lock(tmp_path)
    assert first is not None
    try:
        assert reader_start._reader_lock(tmp_path) is None  # another reader is open
        assert (tmp_path / "reader.lock").exists() and not (tmp_path / "grillo.lock").exists()
    finally:
        first.close()
    again = reader_start._reader_lock(tmp_path)  # the first one has gone: the lock is free again
    assert again is not None
    again.close()


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS")
def test_the_platform_picks_the_mac_engine():
    from grillo import platform
    import grillo.mac.events
    import grillo.mac.keys

    assert platform.events is grillo.mac.events
    assert platform.Keys is grillo.mac.keys.Keys


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
def test_the_platform_picks_the_windows_engine():
    from grillo import platform
    import grillo.events
    import grillo.keys

    assert platform.events is grillo.events
    assert platform.Keys is grillo.keys.Keys


def test_the_reader_uses_the_platform_engine(reader):
    from grillo import platform

    assert reader.events is platform.events and reader.Keys is platform.Keys


class _Voice(_FakeVoice):
    """The fake voice of the reader tests, with what the real Reader's start asks of it."""

    def __init__(self):
        super().__init__()
        self.pronunciation = object()
        self._ready = threading.Event()
        self._ready.set()

    def mark(self, now, event=None):
        pass

    def wait_for(self, seconds):
        pass


class _Engine:
    """A fake event tap, Signals or Announcements: it keeps its callbacks and is ready at once."""

    front = 0  # the process of the app in front (Signals)
    made = []

    def __init__(self, *callbacks, **options):
        self.callbacks = callbacks
        self.ready_flag = threading.Event()
        self.ready_flag.set()
        self._down = set()
        self.capture = None
        self.closed = False
        _Engine.made.append(self)

    def close(self):
        self.closed = True


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS")
def test_the_reader_starts_on_the_mac_with_fakes(reader, settings_tmp, monkeypatch):
    from grillo import platform

    class Keys(_Engine):
        pass

    class Signals(_Engine):
        pass

    class Announcements(_Engine):
        pass

    monkeypatch.setattr(reader, "Keys", Keys)  # the reader's name for platform.Keys
    monkeypatch.setattr(platform.events, "Signals", Signals)
    monkeypatch.setattr(platform.events, "Announcements", Announcements)
    monkeypatch.setattr(platform.events, "focus_now", lambda: {"nome": "OK", "tipo": 50000})
    monkeypatch.setattr(reader, "_foreground", lambda: 0)
    searches = []

    class Finder:
        def __init__(self, *a, **k):
            searches.append("on")

        def stop(self):
            searches.append("off")

    monkeypatch.setattr(reader.braille_hid, "Finder", Finder)
    voice = _Voice()
    l = reader.Reader(voice=voice, with_receivers=False)
    try:
        assert l.ready_flag(1)
        signals = next(e for e in _Engine.made if isinstance(e, Signals))
        signals.callbacks[0]("focus", time.perf_counter())  # on_signal, from the notifications' thread
        end = time.monotonic() + 3
        while "OK, pulsante" not in voice.spoken and time.monotonic() < end:
            time.sleep(0.02)
        assert "OK, pulsante" in voice.spoken
        # What macOS does not have stays off and does nothing (Java, NVDA/JAWS receivers).
        assert searches == ["on"]   # the braille displays are looked for, as on Windows
        l.intake.spoken()
    finally:
        l.close()
        assert l.closed.wait(3)
    assert searches == ["on", "off"]
    assert next(e for e in _Engine.made if isinstance(e, Keys)).closed


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS")
def test_on_the_mac_touchpad_mode_comes_from_mac_touchpad():
    from grillo import reader
    from grillo.mac import touchpad as mac_touchpad

    assert reader._touchpad_module() is mac_touchpad  # the reader's side: tests/test_mac_touchpad.py


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS")
@pytest.mark.parametrize("word", [True, False])
def test_the_rotor_arrow_on_the_mac(fake_reader, reader, monkeypatch, word):
    """By word it is Option+arrow (Ctrl+arrow changes Space). The user is holding Option: the arrow says by itself
    which modifiers it has, and no Option is let go in the user's place."""
    import Quartz as Q

    from types import SimpleNamespace

    posted = []
    monkeypatch.setattr(Q, "CGEventPost", lambda where, e: posted.append(
        (Q.CGEventGetIntegerValueField(e, Q.kCGKeyboardEventKeycode), Q.CGEventGetType(e) == Q.kCGEventKeyDown,
         Q.CGEventGetFlags(e))))
    fake_reader.keys = SimpleNamespace(_down={0x12})  # Option, held for Grillo+Option+arrow
    fake_reader._rotor_arrow(0x27, word)
    assert [(code, down) for code, down, flags in posted] == [(124, True), (124, False)]
    modifiers = (Q.kCGEventFlagMaskAlternate | Q.kCGEventFlagMaskControl | Q.kCGEventFlagMaskShift
                 | Q.kCGEventFlagMaskCommand)
    assert {flags & modifiers for code, down, flags in posted} == {Q.kCGEventFlagMaskAlternate if word else 0}


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS")
def test_each_turn_of_the_reader_frees_its_mac_objects(reader, monkeypatch):
    done = []

    class Pool:
        def __enter__(self):
            done.append("in")

        def __exit__(self, *error):
            done.append("out")

    monkeypatch.setattr(reader, "_pool", Pool)
    closed = threading.Event()
    for turn, __ in enumerate(reader._turns(closed)):
        done.append("turn")
        if turn == 1:
            closed.set()
    assert done == ["in", "turn", "out"] * 2
