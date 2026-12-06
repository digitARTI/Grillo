# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della navigazione nelle pagine web per tipo (H, K, ... e il rotore): web.py carica user32, quindi serve Windows.

Si lanciano su Windows (python -m pytest tests/test_web_windows.py); altrove si saltano.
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
    """Una pagina senza thread di lettura: un paragrafo e un titolo, il cursore sul paragrafo."""
    p = web.Page.__new__(web.Page)
    spoken = []
    p.voice = SimpleNamespace(spoken=spoken, say=lambda text, *a, **k: spoken.append(text))
    p.roles = {}
    p.index = web.Index(7, "Pagina")
    p.index.voices = [_voice(web, "Benvenuti"), _voice(web, "Notizie", level=2)]
    p.cursor = 0
    p._suspended = p._resume = None
    p._in_progress = True  # la lettura del resto è già in corso: _richiedi non fa niente
    return p


def test_titles_beyond_the_read_part_waits(language, fake_page, web):
    from grillo.keys import VK

    fake_page.cursor = 1               # sull'ultimo titolo letto
    fake_page.index.complete = False   # nessun titolo nella parte letta
    fake_page.go_kind(VK["h"], False, 0.0)
    assert fake_page._suspended is not None and not any(d.startswith(_("There are no {things} {where}").split("{")[0]) for d in fake_page.voice.spoken)
    assert fake_page.voice.spoken == [_("Reading the rest of the page")]


def test_title_found(language, fake_page):
    from grillo.keys import VK

    fake_page.go_kind(VK["h"], False, 0.0)
    assert fake_page.cursor == 1 and fake_page.voice.spoken == [_title("Notizie", 2)]
    if language == "it":  # ancora
        assert fake_page.voice.spoken == ["Notizie, titolo di livello 2"]


def test_backwards_is_not_waited_for(language, fake_page):
    from grillo.keys import VK

    fake_page.index.complete = False   # all'indietro c'è già tutto
    fake_page.go_kind(VK["h"], True, 0.0)
    assert fake_page._suspended is None and fake_page.voice.spoken == [_no_more("above")]
    if language == "it":  # ancora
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
    fake_page._suspended[2]()             # arriva il resto della pagina: il tasto si rifà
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
    if language == "it":  # ancora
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
