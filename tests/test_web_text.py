# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Letters and words of the page with the arrows (web.Page.step), with the fake engine: the same on both systems."""

import threading
from types import SimpleNamespace

import pytest
from test_web_engine import TITLE, WINDOW, FakeEngine, _entry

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


def test_word_back_from_inside_a_word_goes_to_its_start(monkeypatch):
    """As Control+left arrow in a field (and in NVDA): from inside a word, the word back is that word, not the one
    before it. Seen live in Edge: from the last letter of «cinque» it said the word of the element before."""
    page = _make(monkeypatch, [_entry("tre quattro", web._LINK, tab=True), _entry(" cinque.", web._TEXT)])
    page.cursor, page._at = 1, len(" cinque") - 1
    assert _step(page, events.WORD, back=True) == ["cinque"]
    assert page.cursor == 1 and page._at == 1
    assert _step(page, events.WORD, back=True) == ["quattro"]
    assert page.cursor == 0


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


def _reindexed(page, entries):
    """The page read again, as the reader's thread hands it over: through ready_flag."""
    fresh = web.Index(WINDOW, TITLE)
    for entry in entries:
        fresh.by_rid[entry.rid] = len(fresh.voices)
        fresh.voices.append(entry)
    page.ready_flag(WINDOW, fresh, None)


def test_reindex_keeps_position_when_same_element_moves(monkeypatch):
    page = _make(monkeypatch, [_entry("abcdef", web._TEXT), _entry("xyz", web._TEXT)])
    page._at = 3
    _reindexed(page, [_entry("new", web._TEXT), _entry("abcdef", web._TEXT), _entry("xyz", web._TEXT)])
    assert page.cursor == 1 and page._at == 3


def test_reindex_resets_position_when_another_element_lands_there(monkeypatch):
    page = _make(monkeypatch, [_entry("abcdef", web._TEXT), _entry("xyz", web._TEXT)])
    page._at = 3
    _reindexed(page, [_entry("other", web._TEXT), _entry("xyz", web._TEXT)])
    assert page.cursor == 0 and page._at == 0


def test_page_change_resets_position(page, monkeypatch):
    page._at = 3
    monkeypatch.setattr(page, "_request", lambda hwnd: None)
    monkeypatch.setattr(page.engine, "window_title", lambda hwnd: "another page")
    assert page._changed(page.index, 0.0)
    assert page.index is None and page._at == 0


def test_focus_moved_by_someone_else_resets_position(page):
    page._at = 3
    page.on_focus({"rid": ("S\u00ec",), "tipo": web._LINK}, WINDOW)
    assert page.cursor == 2 and page._at == 0


def test_text_at_units(monkeypatch):
    page = _make(monkeypatch, [_entry("Ciao mondo", web._TEXT)])
    page._at = 5
    assert page.text_at(events.CHARACTER) == "m"
    assert page.text_at(events.WORD) == "mondo"
    assert page.text_at(events.LINE) == "Ciao mondo"
    page._at = 2  # inside a word: the whole word, without its spaces
    assert page.text_at(events.WORD) == "Ciao"


def test_text_at_empty_name_and_no_cursor(monkeypatch):
    page = _make(monkeypatch, [_entry("", web._IMAGE)])
    assert [page.text_at(u) for u in (events.CHARACTER, events.WORD, events.LINE)] == ["", "", ""]
    page.cursor = -1
    assert page.text_at(events.LINE) is None


def test_text_at_none_when_typing(page):
    page.typing = True
    assert page.text_at(events.WORD) is None


def test_text_at_none_outside_the_page(page):
    page.inside = False
    assert page.text_at(events.WORD) is None


def test_module_text_at_cursor_uses_page(page, monkeypatch):
    from grillo.app_modules import Module
    from grillo.app_modules.web import WebModule

    module = WebModule(SimpleNamespace(web=page))
    page._at = 5
    assert module.text_at_cursor({}, events.WORD) == "mondo"
    monkeypatch.setattr(page, "text_at", lambda unit: None)
    monkeypatch.setattr(Module, "text_at_cursor", lambda self, d, unit: ("base", unit))
    assert module.text_at_cursor({}, events.WORD) == ("base", events.WORD)


def test_app_page_typing_keys_and_memory(page):
    """A page of an app (Page.app, only on the Mac): in focus mode Esc is the app's, and Grillo+Space is remembered
    for the app until the page is entered again. In a browser (app "") Esc stays Grillo's and nothing is kept."""
    assert page.inside and page.keys.quick_ones == web._NAVIGATION_KEYS
    page.change()
    assert page.keys.quick_ones == web._TYPING_KEYS and page._typing_apps == set()
    page.change()
    page.app = "slack"
    page.change()
    assert page.typing and page.keys.quick_ones is None and page._typing_apps == {"slack"}
    page.outside()
    page.typing = False
    page.on_focus({"rid": ("Ciao mondo",), "tipo": web._TEXT}, WINDOW)
    assert page.inside and page.typing and page._a_mano and page.keys.quick_ones is None
    page.change()
    assert page._typing_apps == set() and page.keys.quick_ones == web._NAVIGATION_KEYS


@pytest.mark.parametrize("system, word_key", [("darwin", "Option plus left and right arrow"),
                                              ("win32", "Control plus left and right arrow")])
def test_the_commands_window_lists_letters_and_words(monkeypatch, system, word_key):
    """The keys of the pages in the commands window have the letters and the words, with each system's modifier."""
    from grillo import commands
    monkeypatch.setattr(commands.sys, "platform", system)
    keys = dict(commands._web_keys())
    assert _("Left and right arrow") in keys and _(word_key) in keys


def test_rotor_steps_with_the_page_checks(page, monkeypatch):
    """The rotor's letters and words in a page: the same checks as its headings and links (from_rotor)."""
    page.voice.spoken.clear()
    page.step_from_rotor(events.CHARACTER, False, 0.0)
    assert page.voice.spoken == [character("i")]
    page.voice.spoken.clear()
    monkeypatch.setattr(page.engine, "window_title", lambda hwnd: "Un'altra pagina")
    page.step_from_rotor(events.CHARACTER, False, 0.0)
    assert page.voice.spoken == [_("Page loading")] and page.index is None


def test_rotor_steps_nothing_when_the_page_is_not_in_front(page, monkeypatch):
    page.voice.spoken.clear()
    monkeypatch.setattr(page.engine, "foreground", lambda: 12345)
    page.step_from_rotor(events.WORD, False, 0.0)
    assert character("i") not in page.voice.spoken and "mondo" not in page.voice.spoken
    assert page._at == 0
