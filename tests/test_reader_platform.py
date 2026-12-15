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
def test_a_second_reader_does_not_get_the_reader_lock(reader, tmp_path):
    first = reader._reader_lock(tmp_path)
    assert first is not None
    try:
        assert reader._reader_lock(tmp_path) is None  # another reader is open
        assert (tmp_path / "reader.lock").exists() and not (tmp_path / "grillo.lock").exists()
    finally:
        first.close()
    again = reader._reader_lock(tmp_path)  # the first one has gone: the lock is free again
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
        # What macOS does not have stays off and does nothing (Java, NVDA/JAWS receivers, web pages, bars).
        assert l.bars is None
        assert l.web.index is None and l.web.quick(False, False, 0x4E, 0.0) is None
        l.intake.spoken()
    finally:
        l.close()
        assert l.closed.wait(3)
    assert next(e for e in _Engine.made if isinstance(e, Keys)).closed


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS")
def test_on_the_mac_touchpad_mode_stays_off(fake_reader):
    from grillo.i18n import _

    fake_reader.touchpad_mode()
    assert fake_reader.touchpad is None
    assert _("Touchpad mode is not available on the Mac yet") in fake_reader.voice.spoken
