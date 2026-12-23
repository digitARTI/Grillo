# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of classic menus that need Windows: how the Reader says a menu item.

Run them on Windows (python -m pytest tests/test_menu_windows.py); elsewhere they are skipped.
"""

import sys
import time
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

from grillo import menu as m  # noqa: E402
from grillo.i18n import _ as tr  # noqa: E402


def pos(position, amount):
    """"2 di 12" in Italian, "2 of 12" in English: how the Reader says the position."""
    return tr("{position} of {total}").format(position=position, total=amount)

FILE = {"nome": "File", "tipo": 50011, "rect": (0, 0, 40, 20), "hwnd": 1, "pid": 1, "ha_espansione": True,
        "espansione": 1, "posizione": 1, "quanti": 8}


class FakeVoice:
    def __init__(self):
        self.spoken_texts = []

    def say(self, text, interrupt=True, since=None, force=False, generation=None, written=False):
        self.spoken_texts.append(text)


@pytest.fixture
def reader(monkeypatch):
    module = pytest.importorskip("grillo.reader")
    L = module.Reader
    fake = SimpleNamespace(voice=FakeVoice(), web=SimpleNamespace(on_focus=lambda d, f: False), _last_element=None,
                            _last_at=0.0, _key_at=0.0, _verify=0.0, _nav=None, _line=None,
                            _window=module.user32.GetForegroundWindow(), _deferred=None, _tab=None,
                            _spoken_choice=None, _mute_since=0.0, _stalled=0, _late_since=(0, 0.0), _vk=0, _read=None, _col_focus=None,
                            _consequence_said=False,
                            _fields_window=0, _protected=0)
    fake._focus = lambda d, t: L._focus(fake, d, t)
    fake._focus_now = lambda: L._focus_now(fake)
    fake.braille = module.braille.Braille(None)
    fake._line_to_braille = lambda: L._line_to_braille(fake)
    fake._element_to_braille = lambda d, **k: L._element_to_braille(fake, d, **k)
    fake._typing, fake._header = SimpleNamespace(end=lambda: None), ""
    fake._formats_of = lambda *a, **k: None
    fake.java = SimpleNamespace(focus_now=lambda hwnd: None, menu_open=lambda: False, ready_since=0.0)
    from grillo.app_modules import Registry

    fake.app_modules = Registry.stock(fake, window_name=lambda hwnd: "")
    fake.module = fake.app_modules.default
    fake._focus_module = lambda d: L._focus_module(fake, d)
    fake._spun_value = lambda d: L._spun_value(fake, d)
    fake._moved_part = lambda d: L._moved_part(fake, d)
    monkeypatch.setattr(module.events, "focus_now", lambda: dict(FILE))
    monkeypatch.setattr(module.events, "line_and_position", lambda: None)
    return module, L, fake


def test_menu_item_sentence(language, reader):
    module, _, _ = reader
    if language == "it":  # anchor: the Italian catalog
        assert module.phrase(m.voice("File recenti", m.HAS_SUBMENU, 10, 12)) == "File recenti, sottomenu, 10 di 12"
        assert module.phrase(m.voice("Dividi documento", m.UNAVAILABLE, 5, 12)) == \
            "Dividi documento, non disponibile, 5 di 12"
    assert module.phrase(m.voice("Nuovo\tCtrl+N", 0, 1, 12)) == f"Nuovo, Ctrl+N, {pos(1, 12)}"
    assert module.phrase(m.voice("Dividi documento", m.UNAVAILABLE, 5, 12)) == f"Dividi documento, {tr('unavailable')}, {pos(5, 12)}"
    assert module.phrase(m.voice("File recenti", m.HAS_SUBMENU, 10, 12)) == f"File recenti, {tr('submenu')}, {pos(10, 12)}"


def test_the_reader_says_the_menu_item_voice(language, reader):
    _, L, fake = reader
    d = m.voice("Apri...\tCtrl+O", 0, 2, 12)
    L._menu(fake, d, time.perf_counter())
    assert fake.voice.spoken_texts == [f"Apri..., Ctrl+O, {pos(2, 12)}"] and fake._last_element is d


def test_the_same_voice_arrived_twice_is_said_once(language, reader):
    _, L, fake = reader
    t = time.perf_counter()
    L._menu(fake, m.voice("Apri", 0, 2, 12), t)
    L._menu(fake, m.voice("Apri", 0, 2, 12), t + 0.01)
    assert fake.voice.spoken_texts == [f"Apri, {pos(2, 12)}"]


def test_two_voices_with_the_same_name_are_both_said(language, reader):
    _, L, fake = reader
    t = time.perf_counter()
    L._menu(fake, m.voice("Vuoto", 0, 2, 5), t)
    L._menu(fake, m.voice("Vuoto", 0, 3, 5), t + 0.01)
    assert fake.voice.spoken_texts == [f"Vuoto, {pos(2, 5)}", f"Vuoto, {pos(3, 5)}"]


def test_with_the_menu_open_it_does_not_go_back_to_the_bar_voice(language, reader, monkeypatch):
    # UI Automation, with a menu open, keeps saying the focus is on "File": it must not be repeated at every arrow.
    module, L, fake = reader
    monkeypatch.setattr(module.menu, "opened", lambda class_name=None: True)
    L._menu(fake, m.voice("Nuovo", 0, 1, 12), time.perf_counter())
    L._look_again(fake)
    assert fake.voice.spoken_texts == [f"Nuovo, {pos(1, 12)}"]


def test_menu_closed_focus_is_read_again(reader, monkeypatch):
    module, L, fake = reader
    monkeypatch.setattr(module.menu, "opened", lambda class_name=None: False)
    L._menu(fake, m.voice("Nuovo", 0, 1, 12), time.perf_counter())
    L._look_again(fake)
    assert fake.voice.spoken_texts[-1].startswith("File")


def test_no_open_menu_on_a_stopped_pc():
    assert m.opened() is False and m.opened(m.DROPDOWN) is False


def test_the_voice_of_a_dropdown_is_said_with_the_position(language, reader):
    _, L, fake = reader
    L._menu(fake, m.voice("Bahnschrift", 0, 3, 250, kind=m.LIST_ITEM, class_name=m.DROPDOWN), time.perf_counter())
    assert fake.voice.spoken_texts == [f"Bahnschrift, {pos(3, 250)}"]


def test_with_the_dropdown_open_the_checkbox_is_not_repeated(language, reader, monkeypatch):
    module, L, fake = reader
    views = []
    monkeypatch.setattr(module.menu, "opened", lambda class_name=None: views.append(class_name) or True)
    L._menu(fake, m.voice("Arial", 0, 1, 250, kind=m.LIST_ITEM, class_name=m.DROPDOWN), time.perf_counter())
    L._look_again(fake)
    assert fake.voice.spoken_texts == [f"Arial, {pos(1, 250)}"] and views == [m.DROPDOWN]


def test_the_same_element_that_moves_is_not_repeated(language, reader):
    # A menu that appears with an animation: same element, different rectangle, a few hundredths apart.
    _, L, fake = reader
    t = time.perf_counter()
    voice = {"nome": "App installate", "tipo": 50011, "hwnd": 5, "pid": 7, "posizione": 1, "quanti": 17}
    L._focus(fake, dict(voice, rect=(10, 500, 200, 30)), t)
    L._focus(fake, dict(voice, rect=(10, 480, 200, 30)), t + 0.1)
    L._focus(fake, dict(voice, rect=(10, 470, 200, 30)), t + 0.2)
    assert fake.voice.spoken_texts == [f"App installate, {pos(1, 17)}"]


def test_the_same_element_after_a_while_is_repeated(reader):
    _, L, fake = reader
    t = time.perf_counter()
    voice = {"nome": "App installate", "tipo": 50011, "hwnd": 5, "pid": 7}
    L._focus(fake, dict(voice, rect=(10, 500, 200, 30)), t)
    L._focus(fake, dict(voice, rect=(10, 480, 200, 30)), t + 2.0)
    assert len(fake.voice.spoken_texts) == 2


def test_the_window_hosting_a_modern_menu_is_not_announced(reader):
    _, L, fake = reader
    L._focus(fake, {"nome": "Popup", "tipo": 50032, "classe": "Popup", "hwnd": 5, "pid": 7, "rect": ()},
             time.perf_counter())
    assert fake.voice.spoken_texts == []


def test_read_does_not_break_on_a_window_that_is_not_a_menu():
    import ctypes

    assert m.is_popup(ctypes.windll.user32.GetDesktopWindow()) is False
    assert m.read(ctypes.windll.user32.GetDesktopWindow(), -4, 1) is None


CHECKBOX = {"nome": "Tipo di carattere:", "tipo": 50003, "rect": (0, 0, 100, 20), "hwnd": 9, "pid": 1,
           "ha_valore": True, "valore": "Arial Black", "ha_espansione": True, "espansione": 0}


def test_choice_a_dropdown_voice_closed_the_checkbox_is_not_repeated(language, reader, monkeypatch):
    # With the arrows on a closed box the chosen item arrives: the box, which now has that value, must not be read again.
    module, L, fake = reader
    monkeypatch.setattr(module.menu, "opened", lambda class_name=None: False)
    monkeypatch.setattr(module.events, "focus_now", lambda: dict(CHECKBOX))
    L._menu(fake, m.voice("Arial Black", 0, 2, 146, kind=m.LIST_ITEM, class_name=m.DROPDOWN), time.perf_counter())
    L._look_again(fake)
    assert fake.voice.spoken_texts == [f"Arial Black, {pos(2, 146)}"] and fake._last_element["tipo"] == 50003


def test_dropdown_closed_without_choosing_the_checkbox_is_read_again(language, reader, monkeypatch):
    module, L, fake = reader
    monkeypatch.setattr(module.menu, "opened", lambda class_name=None: False)
    monkeypatch.setattr(module.events, "focus_now", lambda: {**CHECKBOX, "valore": "Arial"})
    L._menu(fake, m.voice("Arial Black", 0, 2, 146, kind=m.LIST_ITEM, class_name=m.DROPDOWN), time.perf_counter())
    L._look_again(fake)
    assert fake.voice.spoken_texts[-1].startswith("Tipo di carattere:") and "Arial" in fake.voice.spoken_texts[-1]


def test_the_menu_bar_alone_is_not_announced(reader):
    # Opening the system menu the focus passes for a moment on the bar: right after, the item arrives.
    _, L, fake = reader
    L._focus(fake, {"nome": "applicazione", "tipo": 50010, "hwnd": 5, "pid": 7, "rect": ()}, time.perf_counter())
    assert fake.voice.spoken_texts == []
