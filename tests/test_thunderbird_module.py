# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the Thunderbird module: browse mode only in the text of a message, never in the list nor where one
writes, and another message is a new page. With the fake engine of test_web_engine nothing of the system is touched,
so they run on both systems."""

import threading
from types import SimpleNamespace

import pytest

from grillo import web
from grillo.app_modules import DOCUMENT, Module, Registry
from grillo.app_modules.thunderbird import ThunderbirdModule
from grillo.app_modules.web import WebModule
from test_web_engine import TITLE, WINDOW, FakeEngine, _entry

MESSAGE = {"rid": ("messaggio",), "tipo": DOCUMENT, "sola_lettura": True, "nome": "M19 HTML molto lungo"}
OTHER = {"rid": ("altro messaggio",), "tipo": DOCUMENT, "sola_lettura": True, "nome": "M02 Testo lungo"}
LIST_ITEM = {"rid": ("riga",), "tipo": 50021, "nome": "Mario Rossi, M19 HTML molto lungo, 22 di 23"}
WRITING = {"rid": ("scrittura",), "tipo": DOCUMENT, "sola_lettura": False, "nome": "Corpo del messaggio"}


@pytest.fixture
def thunderbird(monkeypatch):
    """The module with a real Page on a fake engine: the message has a paragraph and a link."""
    monkeypatch.setattr(web, "user32", None)
    monkeypatch.setattr(web, "events", None)
    monkeypatch.setattr(web, "_rid", lambda value: value or ())  # the fake identifiers are names, not numbers
    engine = FakeEngine([_entry("Inizio del messaggio lungo.", web._TEXT), _entry("Scopri", web._LINK, tab=True)])
    engine.index.doc_rid = MESSAGE["rid"]
    voice = SimpleNamespace(spoken=[], speak=lambda: False)
    voice.say = lambda text, interrupt=True, since=None: voice.spoken.append(text)
    events, arrived = [], threading.Event()
    keys = SimpleNamespace(quick_ones=None)
    page = web.Page(voice, keys, lambda d: d["nome"], {web._LINK: "link"},
                    lambda event: (events.append(event), arrived.set()), engine=engine)
    module = ThunderbirdModule(SimpleNamespace(web=page, keys=keys))
    module.read_back = lambda d: (arrived.wait(5), page.ready_flag(*events[-1][1:], d), arrived.clear())
    return module, page, engine


def test_the_thunderbird_window_chooses_the_thunderbird_module():
    reader = SimpleNamespace(web=None, keys=None)
    browser, thunderbird = WebModule(reader), ThunderbirdModule(reader)
    r = Registry([browser, thunderbird], Module(reader), lambda h: "thunderbird")
    assert r.for_device({"classe": "", "tipo": DOCUMENT}, 1).name == "thunderbird"
    a_browser = sorted(browser.programs)[0]  # Edge on Windows, Safari on the Mac
    assert Registry([browser, thunderbird], Module(reader), lambda h: a_browser).for_device({}, 1).name == "web"


def test_in_the_message_the_arrows_are_the_readers(thunderbird):
    module, page, engine = thunderbird
    module.on_focus(MESSAGE, WINDOW)
    module.read_back(MESSAGE)
    assert page.inside and not page.typing and page.keys.quick_ones == web._NAVIGATION_KEYS
    page.quick(False, False, web._DOWN, 0.0)
    assert page.voice.spoken[-1] == "Inizio del messaggio lungo."


def test_a_link_of_the_message_stays_in_browse_mode(thunderbird):
    module, page, engine = thunderbird
    module.on_focus(MESSAGE, WINDOW)
    module.read_back(MESSAGE)
    module.on_focus({"rid": ("Scopri",), "tipo": web._LINK, "nome": "Scopri"}, WINDOW)
    assert page.inside and page.keys.quick_ones == web._NAVIGATION_KEYS


@pytest.mark.parametrize("where", [LIST_ITEM, WRITING])
def test_the_list_and_the_message_being_written_keep_thunderbirds_keys(thunderbird, where):
    module, page, engine = thunderbird
    module.on_focus(MESSAGE, WINDOW)
    module.read_back(MESSAGE)
    requests = []
    page._request = requests.append
    page.index.when -= 5  # an old index: the web page would read it again at a focus it does not know
    module.on_focus(where, WINDOW)
    assert not page.inside and page.keys.quick_ones is None
    assert requests == []  # the message is not read again at every move in the list


def test_without_a_page_the_list_asks_nothing():
    page = SimpleNamespace(index=None, inside=False, outside=lambda: pytest.fail("nothing to leave"))
    module = ThunderbirdModule(SimpleNamespace(web=page, keys=SimpleNamespace(quick_ones=None)))
    assert module.on_focus(LIST_ITEM, WINDOW) is False


def test_another_message_is_a_new_page_read_from_its_start(thunderbird):
    module, page, engine = thunderbird
    module.on_focus(MESSAGE, WINDOW)
    module.read_back(MESSAGE)
    page.quick(False, False, web._DOWN, 0.0)
    page.quick(False, False, web._DOWN, 0.0)
    assert page.cursor == 1
    engine.index = web.Index(WINDOW, engine.index.title)  # same window title: Thunderbird does not change it
    engine.index.doc_rid = OTHER["rid"]
    for e in (_entry("Primo paragrafo.", web._TEXT), _entry("Paragrafo 2.", web._TEXT)):
        engine.index.by_rid[e.rid] = len(engine.index.voices)
        engine.index.voices.append(e)
    module.on_focus(OTHER, WINDOW)
    module.read_back(OTHER)
    assert page.index is engine.index and page.cursor == -1 and page.inside
    page.voice.spoken.clear()
    page.quick(False, False, web._DOWN, 0.0)
    assert page.voice.spoken == ["Primo paragrafo."]


def test_on_the_secure_desktop_leaving_is_harmless():
    ThunderbirdModule(SimpleNamespace(web=None, keys=None)).released()


class _Element:
    def __init__(self, kind, parent=None):
        self.CurrentControlType, self.parent = kind, parent


def _uia_with_focus(focus):
    walker = SimpleNamespace(GetParentElement=lambda el: el.parent)
    return SimpleNamespace(GetFocusedElement=lambda: focus, ControlViewWalker=walker)


def test_the_page_is_the_document_of_the_focus_not_the_first_one():
    window = _Element(50032)
    message = _Element(web._DOCUMENT, _Element(50033, window))
    link = _Element(web._LINK, _Element(web._TEXT, message))
    assert web._focus_document(_uia_with_focus(link)) is message
    assert web._focus_document(_uia_with_focus(message)) is message
    assert web._focus_document(_uia_with_focus(_Element(50021, window))) is None  # the list: no page


class _Cached:
    """An element as UI Automation gives it with the cache of the index."""

    def __init__(self, rid, name, kind):
        self.values = {30000: rid, 30005: name, 30003: kind, 30173: web._NO_HEADING, 30157: 0, 30101: "", 30009: False}

    def GetCachedPropertyValue(self, pid):
        return self.values[pid]


def test_a_text_on_many_lines_is_one_entry_per_line():
    """A plain text message is a single element: the arrows go through it line by line, as in the message."""
    index = web.Index(WINDOW, "Prove")
    web._add(index, _Cached([1], "Primo paragrafo.\nSeconda riga  con spazi.\n\n> Citazione.\n", web._TEXT))
    web._add(index, _Cached([2], "Scopri", web._LINK))
    assert [v.name for v in index.voices] == ["Primo paragrafo.", "Seconda riga con spazi.", "> Citazione.", "Scopri"]
    assert index.by_rid[(1,)] == 0 and index.by_rid[(2,)] == 3  # the focus on the element is on its first line
    assert all(v.el is index.voices[0].el for v in index.voices[:3])


def test_a_heading_on_many_lines_stays_one_entry():
    index = web.Index(WINDOW, "Prove")
    web._add(index, _Cached([1], "Titolo\nsu due righe", 50033))
    assert [v.name for v in index.voices] == ["Titolo su due righe"]


def _voices(*pairs):
    return [_entry(name, kind) for name, kind in pairs]


def test_a_cell_named_as_what_it_holds_is_said_once():
    """Gecko names a cell (and a group) with its content: the arrows say the content only."""
    voices = _voices(("Logo Negozio", 50029), ("Logo Negozio", 50026), ("Offerta 1 Descrizione. Scopri", 50029),
                     ("Offerta 1", web._TEXT), ("Scopri", web._LINK))
    assert [web._readable(voices, i) for i in range(len(voices))] == [False, True, True, True, True]


def test_a_link_named_as_its_text_is_still_said():
    voices = _voices(("Contatti", web._LINK), ("Contatti", web._TEXT))
    assert web._readable(voices, 0)


def test_a_cell_that_holds_other_cells_is_not_read_whole():
    voices = _voices(("Prodotto 1 Offerta 1 Scopri Prodotto 2", 50029), ("Prodotto 1", 50029),
                     ("Prodotto 1", 50026), ("Offerta 1 Descrizione. Scopri", 50029), ("Offerta 1", web._TEXT))
    assert [web._readable(voices, i) for i in range(len(voices))] == [False, False, True, True, True]


def _message_index(doc, *lines):
    index = web.Index(WINDOW, TITLE)
    index.doc_rid, index.of_focus = doc, True
    for n, text in enumerate(lines):
        web._add(index, _Cached((n + 1,), text, web._TEXT))
    return index


def test_a_reread_keeps_the_line_of_a_plain_text_message(thunderbird):
    module, page, engine = thunderbird
    engine.index = _message_index(MESSAGE["rid"], "Ciao,\nseconda riga\nterza riga")
    module.on_focus(MESSAGE, WINDOW)
    module.read_back(MESSAGE)
    page.quick(False, False, web._DOWN, 0.0)
    page.quick(False, False, web._DOWN, 0.0)
    assert page.voice.spoken[-1] == "seconda riga"
    page.ready_flag(WINDOW, _message_index(MESSAGE["rid"], "Ciao,\nseconda riga\nterza riga"), MESSAGE)
    page.quick(False, False, web._DOWN, 0.0)
    assert page.voice.spoken[-1] == "terza riga"  # not "seconda riga" again


def test_the_index_of_the_message_left_behind_is_not_used(thunderbird):
    module, page, engine = thunderbird
    requests = []
    page._request = requests.append
    page.ready_flag(WINDOW, _message_index(MESSAGE["rid"], "Vecchio"), OTHER)
    assert page.index is None and requests == [WINDOW]
    for _again in range(5):
        page.ready_flag(WINDOW, _message_index(MESSAGE["rid"], "Vecchio"), OTHER)
    assert len(requests) == web._REREADS  # it does not read forever
    page.ready_flag(WINDOW, _message_index(OTHER["rid"], "Nuovo"), OTHER)
    assert page.index.voices[0].name == "Nuovo"


def test_without_gecko_ui_automation_a_paragraph_is_a_text():
    """Through MSAA a paragraph of the message is a field that cannot be reached with Tab: it is read as a text, not
    as "edit, empty"."""
    index = web.Index(WINDOW, TITLE)
    index.of_focus = True
    web._add(index, _Cached((1,), "Ciao,\nA presto", web._FIELD))
    assert [(v.name, v.kind) for v in index.voices] == [("Ciao,", web._TEXT), ("A presto", web._TEXT)]
    page_index = web.Index(WINDOW, TITLE)  # in a browser a field stays a field
    web._add(page_index, _Cached((1,), "Cerca", web._FIELD))
    assert page_index.voices[0].kind == web._FIELD
