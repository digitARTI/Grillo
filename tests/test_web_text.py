# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Letters and words of the page with the arrows (web.Page.step), with the fake engine: the same on both systems."""

import threading
from types import SimpleNamespace

import pytest
from test_web_engine import WINDOW, FakeEngine, _entry

from grillo import events, text_units, web
from grillo.i18n import _
from grillo.keys import VK
from grillo.reader_text import character

RIGHT, LEFT = VK["destra"], VK["sinistra"]


def _make(monkeypatch, entries):
    monkeypatch.setattr(web, "user32", None)
    engine = FakeEngine(entries)
    voice = SimpleNamespace(spoken=[], speak=lambda: False)
    voice.say = lambda text, interrupt=True, since=None: voice.spoken.append(text)
    read_one, arrived = [], threading.Event()
    p = web.Page(voice, SimpleNamespace(quick_ones=None), lambda d: d["nome"], {web._LINK: "link"},
                 lambda event: (read_one.append(event), arrived.set()), engine=engine)
    focus = {"rid": (entries[0].name,), "tipo": web._TEXT}
    monkeypatch.setattr(web, "_rid", lambda value: value or ())
    p.on_focus(focus, WINDOW)
    assert arrived.wait(5)
    p.ready_flag(*read_one[0][1:], focus)
    p.cursor, p._at = 0, 0
    return p


@pytest.fixture
def page(monkeypatch):
    return _make(monkeypatch, [_entry("Ciao mondo", web._TEXT), _entry("", web._IMAGE), _entry("Sì", web._LINK, tab=True)])


def _step(page, unit, back=False):
    page.voice.spoken.clear()
    page.engine.done.clear()
    page.step(unit, back, 0.0)
    return list(page.voice.spoken)


def test_right_says_next_letter(page):
    assert _step(page, events.CHARACTER) == [character("i")]
    assert page.cursor == 0 and page._at == 1


def test_right_at_end_goes_to_next_with_text(page):
    page._at = len("Ciao mondo") - 1
    assert _step(page, events.CHARACTER) == [character("S")]
    assert page.cursor == 2 and page._at == 0
    assert page.engine.done == [("focus", "Sì")]


def test_left_at_start_goes_to_previous_last_letter(page):
    page.cursor, page._at = 2, 0
    assert _step(page, events.CHARACTER, back=True) == [character("o")]
    assert page.cursor == 0 and page._at == len("Ciao mondo") - 1
    assert page.engine.done == [("scroll", "Ciao mondo")]


def test_word_steps(page):
    assert _step(page, events.WORD) == ["mondo"]
    assert _step(page, events.WORD) == ["Sì"]
    assert page.cursor == 2


def test_end_of_page(page):
    page.cursor, page._at = 2, 1
    assert _step(page, events.CHARACTER) == [_("End of page")]
    page.cursor, page._at = 0, 0
    assert _step(page, events.CHARACTER, back=True) == [_("Start of page")]


def test_partial_index_waits(page, monkeypatch):
    page.cursor, page._at = 2, 1
    page.index.complete = False
    waited = []
    monkeypatch.setattr(page, "_wait_for", lambda index, t, redo: waited.append(redo))
    page.step(events.CHARACTER, False, 0.0)
    assert len(waited) == 1 and page.voice.spoken == []


def test_grapheme(monkeypatch):
    page = _make(monkeypatch, [_entry("a👍🏽b", web._TEXT)])
    assert _step(page, events.CHARACTER) == [character("👍🏽")]
    assert _step(page, events.CHARACTER) == [character("b")]


def test_down_resets_position(monkeypatch):
    page = _make(monkeypatch, [_entry("abc", web._TEXT), _entry("xyz", web._TEXT)])
    _step(page, events.CHARACTER)
    _step(page, events.CHARACTER)
    assert page._at == 2
    page.quick(False, False, VK["giu"], 0.0)
    assert page._at == 0
    assert _step(page, events.CHARACTER) == [character("y")]


def test_position_clamped_after_reindex(monkeypatch):
    page = _make(monkeypatch, [_entry("abcdefghij", web._TEXT), _entry("xyz", web._TEXT)])
    page._at = 8
    page.index.voices[0].name = "abc"
    assert _step(page, events.CHARACTER) == [character("x")]
    assert page.cursor == 1


def test_quick_routes_arrows(page, monkeypatch):
    calls = []
    monkeypatch.setattr(page, "step", lambda *a: calls.append(a))
    page.quick(False, False, RIGHT, 1.0)
    page.quick(False, False, LEFT, 2.0, word=True)
    assert calls == [(events.CHARACTER, False, 1.0), (events.WORD, True, 2.0)]


def test_navigation_keys_include_arrows():
    for key in (("bare", RIGHT), ("bare", LEFT), ("word", RIGHT), ("word", LEFT)):
        assert key in web._NAVIGATION_KEYS and key not in web._TYPING_KEYS


def test_text_units():
    assert text_units.char_starts("a👍🏽b") == [0, 1, 3]
    assert text_units.word_starts("  Ciao, mondo ") == [2, 6, 8]
