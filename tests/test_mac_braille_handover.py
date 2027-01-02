# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The braille display between Grillo and VoiceOver (Grillo+F5, macOS): left before VoiceOver starts, taken back after."""

import queue
import sys
from types import SimpleNamespace

import pytest

if sys.platform != "darwin":
    pytest.skip("solo su macOS", allow_module_level=True)
pytest.importorskip("ApplicationServices")

from grillo import braille_hid, reader  # noqa: E402
from grillo.mac import safety  # noqa: E402


@pytest.fixture
def r(monkeypatch):
    log = []
    monkeypatch.setattr(reader, "read", lambda k: {"braille.enabled": True, "braille.port": "auto", "board.port": "auto",
                                                   "braille.driver": "auto"}.get(k, True))
    monkeypatch.setattr(braille_hid, "Finder", lambda *a, **k: log.append("search") or SimpleNamespace(
        stop=lambda: log.append("left")))
    monkeypatch.setattr(safety, "voiceover", lambda on: log.append(f"voiceover {on}"))
    one = reader.Reader.__new__(reader.Reader)
    one._q, one.log, one.channel, one.web = queue.Queue(), log, None, None
    one.voice = SimpleNamespace(say=lambda *a, **k: None)
    one.braille = SimpleNamespace(connect=lambda b: log.append(f"bar {b}"))
    one.with_voiceover, one._voiceover_switch, one._bar_released = False, None, False
    one._leave_page = lambda *a: None
    one.bars = SimpleNamespace(stop=lambda: log.append("left"))
    return one


def _switch(r):
    r.hand_to_voiceover()
    r._voiceover_switch.join(2)
    _, on, done = r._q.get(timeout=2)
    r._voiceover_switched(on, done)


def test_the_display_goes_to_voiceover_and_comes_back(r):
    _switch(r)
    assert r.log == ["left", "bar None", "voiceover True"] and r.bars is None
    r.log.clear()
    _switch(r)
    assert r.log == ["voiceover False", "search"] and r.bars is not None and not r._bar_released


def test_voiceover_starts_when_the_display_is_free(r, monkeypatch):
    from grillo import braille_io

    monkeypatch.setattr(braille_io, "wait_closed", lambda seconds: r.log.append("free"), raising=False)
    _switch(r)
    assert r.log == ["left", "bar None", "free", "voiceover True"]


def test_if_voiceover_does_not_start_the_display_comes_back_at_once(r, monkeypatch):
    def broken(on):
        raise OSError
    monkeypatch.setattr(safety, "voiceover", broken)
    _switch(r)
    assert r.log[-1] == "search" and not r.with_voiceover


def test_without_a_search_there_is_nothing_to_hand_over(r):
    r.bars = None
    _switch(r)
    _switch(r)
    assert "search" not in r.log and "left" not in r.log


def test_if_voiceover_does_not_stop_the_display_is_looked_for_all_the_same(r, monkeypatch):
    _switch(r)

    def broken(on):
        raise OSError
    monkeypatch.setattr(safety, "voiceover", broken)
    r.log.clear()
    _switch(r)
    assert r.log == ["search"] and not r.with_voiceover
