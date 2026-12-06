# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of navigation in web pages by type (H, K, ... and the rotor): web.py loads user32, so Windows is required.

Run them on Windows (python -m pytest tests/test_web_windows.py); elsewhere they are skipped.
"""

import sys
from types import SimpleNamespace

import pytest

from grillo.i18n import _

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


@pytest.fixture(scope="module")
def web():
    return pytest.importorskip("grillo.web")


def _title(name, level):
    return _("{name}, heading level {level}").format(name=name, level=level)


def _no_more(where):
    return _("There are no {things} {where}").format(things=_("more headings"), where=_(where))


def _voice(web, name, kind=50020, level=0):
    v = web.Entry()
    v.el, v.rid, v.name, v.kind, v.level, v.ref, v.aria, v.tab = (
        SimpleNamespace(GetCurrentPattern=lambda n: None), (name,), name, kind, level, 0, "", False)
    return v


@pytest.fixture
def fake_page(web):
    """A page without a reading thread: a paragraph and a heading, the cursor on the paragraph."""
    p = web.Page.__new__(web.Page)
    spoken = []
    p.voice = SimpleNamespace(spoken=spoken, say=lambda text, *a, **k: spoken.append(text))
    p.roles = {}
    p.index = web.Index(7, "Pagina")
    p.index.voices = [_voice(web, "Benvenuti"), _voice(web, "Notizie", level=2)]
    p.cursor = 0
    p._suspended = p._resume = None
    p._in_progress = True  # reading the rest is already under way: _request does nothing
    return p


def test_titles_beyond_the_read_part_waits(language, fake_page, web):
    from grillo.keys import VK

    fake_page.cursor = 1               # on the last heading read
    fake_page.index.complete = False   # no heading in the part read
    fake_page.go_kind(VK["h"], False, 0.0)
    assert fake_page._suspended is not None and not any(d.startswith(_("There are no {things} {where}").split("{")[0]) for d in fake_page.voice.spoken)
    assert fake_page.voice.spoken == [_("Reading the rest of the page")]


def test_title_found(language, fake_page):
    from grillo.keys import VK

    fake_page.go_kind(VK["h"], False, 0.0)
    assert fake_page.cursor == 1 and fake_page.voice.spoken == [_title("Notizie", 2)]
    if language == "it":  # anchor
        assert fake_page.voice.spoken == ["Notizie, titolo di livello 2"]


def test_backwards_is_not_waited_for(language, fake_page):
    from grillo.keys import VK

    fake_page.index.complete = False   # backwards everything is already there
    fake_page.go_kind(VK["h"], True, 0.0)
    assert fake_page._suspended is None and fake_page.voice.spoken == [_no_more("above")]
    if language == "it":  # anchor
        assert fake_page.voice.spoken == ["Non ci sono altri titoli prima"]


def test_the_h_key_goes_the_same_way(language, fake_page, web, monkeypatch):
    from grillo.keys import VK

    monkeypatch.setattr(web.user32, "GetForegroundWindow", lambda: 7)
    monkeypatch.setattr(web, "window_title", lambda hwnd: "Pagina")
    fake_page.cursor = 1
    fake_page.index.complete = False
    fake_page.quick(False, False, VK["h"], 0.0)
    assert fake_page._suspended is not None
    fake_page.index.voices.append(_voice(web, "Contatti", level=2))
    fake_page._suspended[2]()             # the rest of the page arrives: the key is redone
    assert fake_page.voice.spoken[-1] == _title("Contatti", 2)


def test_the_rotor_on_a_changed_page_does_not_use_the_old_index(language, fake_page, web, monkeypatch):
    from grillo.keys import VK

    monkeypatch.setattr(web.user32, "GetForegroundWindow", lambda: 7)
    monkeypatch.setattr(web, "window_title", lambda hwnd: "Un'altra pagina")
    arrived, requested = [], []
    fake_page._arrive = lambda pos, t, text=None: arrived.append(pos)
    fake_page._request = requested.append
    fake_page.keys = SimpleNamespace(quick_ones=None)
    fake_page.from_rotor(VK["h"], False, 0.0)
    assert fake_page.voice.spoken == [_("Page loading")] and arrived == []
    if language == "it":  # anchor
        assert fake_page.voice.spoken == ["Pagina in caricamento"]
    assert fake_page.index is None and requested == [7]


def test_the_rotor_goes_to_the_title_and_rereads_the_old_index(language, fake_page, web, monkeypatch):
    from grillo.keys import VK

    monkeypatch.setattr(web.user32, "GetForegroundWindow", lambda: 7)
    monkeypatch.setattr(web, "window_title", lambda hwnd: "Pagina")
    requested = []
    fake_page._request = requested.append
    fake_page.index.when -= web.OLD_VALUE + 1
    fake_page.from_rotor(VK["h"], False, 0.0)
    assert fake_page.voice.spoken == [_title("Notizie", 2)] and requested == [7]


def test_the_rotor_with_another_window_in_front_leaves_the_page(fake_page, web, monkeypatch):
    from grillo.keys import VK

    monkeypatch.setattr(web.user32, "GetForegroundWindow", lambda: 8)
    fake_page.keys = SimpleNamespace(quick_ones=None)
    fake_page.from_rotor(VK["h"], False, 0.0)
    assert fake_page.voice.spoken == [] and fake_page.cursor == 0
