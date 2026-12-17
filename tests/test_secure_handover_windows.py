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
    from grillo import braille, braille_hid, reader, reader_braille, reader_start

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
    for module in (reader, reader_braille, reader_start):
        monkeypatch.setattr(module, "read", lambda key: fake_reader.settings.get(key, real(key)))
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
    assert len([s for s in handover.voice.spoken if "OK" in s]) == 1


def test_return_clears_what_was_said_before_looking_again(handover):
    seen = []
    handover._look_again = lambda: seen.append((handover._window, handover._last_element))
    handover._window, handover._last_element = 1234, {"nome": "OK"}
    handover._secure_desktop(False)
    assert seen == [(0, None)]


def test_a_bar_that_does_not_stop_is_still_released(handover):
    handover._look_again = lambda: None

    def boom():
        raise OSError("x")

    handover.bars.stop = boom
    handover._secure_desktop(True)
    assert handover.bars is None and handover._bar_released and handover.connected == [None]


def test_settings_do_not_create_a_finder_while_the_bar_is_handed_over(handover):
    handover._look_again = lambda: None
    handover._secure_desktop(True)
    handover._settings_changed({"braille.enabled"})
    assert _FakeFinder.made == [] and handover.bars is None


def test_a_dead_watch_gives_the_bar_back(handover, monkeypatch):
    import threading
    from grillo import ease_of_access, input_desktop, install_mode, reader, reader_start

    handover._look_again = lambda: None
    handover._q = __import__("queue").Queue()
    monkeypatch.setattr(install_mode, "all_users", lambda: True)
    monkeypatch.setattr(ease_of_access, "registered", lambda root: True)
    handover.settings["reader.secure_desktop"] = True
    answers = iter([False, True])

    def probe():
        try:
            return next(answers)
        except StopIteration:
            raise OSError("probe failed")

    real = input_desktop.DesktopWatch
    ended = threading.Event()
    monkeypatch.setattr(input_desktop, "DesktopWatch", lambda on_change, **k: real(
        on_change, every=0.01, probe=probe, on_end=lambda: (k["on_end"](), ended.set())))
    reader_start._watch_secure_desktop(handover)
    jobs = []
    assert ended.wait(5)
    while not handover._q.empty():
        jobs.append(handover._q.get())
    assert jobs == [("desktop_protetto", True), ("desktop_protetto", False)]
    for job in jobs:
        getattr(handover, reader._JOBS[job[0]])(*job[1:])
    assert handover.bars is _FakeFinder.made[-1] and not handover._bar_released


@pytest.mark.parametrize("all_users,wanted,registered", [(False, True, True), (True, False, True),
                                                         (True, True, False)])
def test_no_watch_unless_all_three_conditions_hold(handover, monkeypatch, all_users, wanted, registered):
    from grillo import ease_of_access, input_desktop, install_mode, reader_start

    made = []
    monkeypatch.setattr(input_desktop, "DesktopWatch", lambda *a, **k: made.append(1))
    monkeypatch.setattr(install_mode, "all_users", lambda: all_users)
    monkeypatch.setattr(ease_of_access, "registered", lambda root: registered)
    handover.settings["reader.secure_desktop"] = wanted
    reader_start._watch_secure_desktop(handover)
    assert made == []


def test_a_failure_starting_the_watch_does_not_propagate(handover, monkeypatch):
    from grillo import ease_of_access, input_desktop, install_mode, reader_start

    monkeypatch.setattr(install_mode, "all_users", lambda: True)
    monkeypatch.setattr(ease_of_access, "registered", lambda root: True)
    handover.settings["reader.secure_desktop"] = True

    def boom(*a, **k):
        raise OSError("x")

    monkeypatch.setattr(input_desktop, "DesktopWatch", boom)
    reader_start._watch_secure_desktop(handover)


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
    monkeypatch.setattr(key_guard.input_desktop, "secure_in_front", lambda: True)
    for n in range(4):
        g.raw_count = 10 * n
        assert g.check() is False
    assert restored == []
    assert len(g._counts) == 0
    monkeypatch.setattr(key_guard.input_desktop, "secure_in_front", lambda: False)
    results = []
    for n in range(3):
        g.raw_count = 10 * n
        results.append(g.check())
    assert results[-1] is True
    assert restored == [1]
