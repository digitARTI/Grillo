# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The user's Grillo while a Windows prompt is on the secure desktop: the braille bar is handed over and taken
back, the keyboard guard keeps quiet, the focus is said again on return."""

import collections
import sys
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


class _FakeFinder:
    made: list = []

    def __init__(self, *args, **kwargs):
        self.args, self.kwargs, self.stopped = args, kwargs, False
        self.bar = None
        _FakeFinder.made.append(self)

    def stop(self):
        self.stopped = True


@pytest.fixture
def handover(fake_reader, monkeypatch):
    from grillo import braille, braille_hid, reader

    _FakeFinder.made = []
    monkeypatch.setattr(braille_hid, "Finder", _FakeFinder)
    connected = []
    fake_reader.braille = braille.Braille(None)
    monkeypatch.setattr(fake_reader.braille, "connect", connected.append)
    fake_reader.bars = _FakeFinder(print)
    fake_reader._bar_released = False
    _FakeFinder.made = []
    fake_reader.connected = connected
    fake_reader.settings = {"braille.enabled": True}
    real = reader.read
    monkeypatch.setattr(reader, "read", lambda key: fake_reader.settings.get(key, real(key)))
    return fake_reader


def test_bar_released_and_taken_back(handover):
    first = handover.bars
    handover._look_again = lambda: None
    handover._secure_desktop(True)
    assert first.stopped
    assert handover.bars is None
    assert handover.connected == [None]
    assert handover.voice.spoken == []
    handover._secure_desktop(False)
    assert len(_FakeFinder.made) == 1
    assert handover.bars is _FakeFinder.made[0]
    assert handover._bar_released is False


def test_bar_not_taken_back_when_braille_is_off(handover):
    handover._look_again = lambda: None
    handover._secure_desktop(True)
    handover.settings["braille.enabled"] = False
    handover._secure_desktop(False)
    assert _FakeFinder.made == []
    assert handover.bars is None


def test_no_bar_released_when_there_was_none(handover):
    handover._look_again = lambda: None
    handover.bars = None
    handover._secure_desktop(True)
    assert handover.connected == []
    handover._secure_desktop(False)
    assert _FakeFinder.made == []


def test_return_from_secure_desktop_announces_focus(handover, monkeypatch):
    from grillo import reader

    button = {"nome": "OK", "tipo": 50000, "rid": [1, 2], "stati": []}
    handover._focus_now = lambda: dict(button)
    handover._last_element = dict(button)   # what was said last
    handover._window = 1234
    monkeypatch.setattr(reader.user32, "GetForegroundWindow", lambda: 1234)
    handover._secure_desktop(False)
    assert any("OK" in s for s in handover.voice.spoken)


def _guard(keys):
    from grillo import key_guard

    g = key_guard.Guard.__new__(key_guard.Guard)
    g.keys, g.raw_count = keys, 0
    g._counts = collections.deque(maxlen=3)
    return g


def test_guard_quiet_on_secure_desktop(monkeypatch):
    from grillo import key_guard

    restored = []
    keys = SimpleNamespace(seen_ones=0, detached=lambda *a: True, restore=lambda: restored.append(1))
    g = _guard(keys)
    monkeypatch.setattr(key_guard, "normal_foreground", lambda: True)
    monkeypatch.setattr(key_guard.desktop, "secure_in_front", lambda: True)
    for n in range(4):
        g.raw_count = 10 * n
        assert g.check() is False
    assert restored == []
    assert len(g._counts) == 0
    monkeypatch.setattr(key_guard.desktop, "secure_in_front", lambda: False)
    results = []
    for n in range(3):
        g.raw_count = 10 * n
        results.append(g.check())
    assert results[-1] is True
    assert restored == [1]
