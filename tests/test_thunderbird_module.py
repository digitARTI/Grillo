# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the Thunderbird module: browse mode only in the text of a message, never in the list nor where one
writes, and another message is a new page. With the fake engine of test_web_engine nothing of the system is touched,
so they run on both systems."""

import threading
from types import SimpleNamespace

import pytest

from grillo import web
from grillo.i18n import _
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
    module = ThunderbirdModule(SimpleNamespace(web=page, keys=keys, voice=voice))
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

    def __init__(self, rid, name, kind, aria="", aria_values="", value=""):
        self.values = {30000: rid, 30005: name, 30003: kind, 30173: web._NO_HEADING, 30157: 0, 30101: aria, 30009: False,
                       30102: aria_values, 30045: value}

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


def test_a_gecko_heading_has_its_level_from_the_aria_properties():
    """Gecko gives a heading as a text with the ARIA role: H must find it, also when the level is not written."""
    index = web.Index(WINDOW, TITLE)
    web._add(index, _Cached((1,), "Titolo principale", web._TEXT, aria="heading", aria_values="level=1"))
    web._add(index, _Cached((2,), "Sottotitolo", web._TEXT, aria="heading"))
    web._add(index, _Cached((3,), "Introduzione", web._TEXT))
    assert [v.level for v in index.voices] == [1, web.NO_LEVEL, 0]


def test_an_image_link_without_a_description_is_called_by_its_address():
    index = web.Index(WINDOW, TITLE)
    for n, address in enumerate(("https://example.com/", "https://example.com/saldi/offerta%201.html",
                                 "mailto:info@example.com", "")):
        web._add(index, _Cached((n,), "", web._LINK, value=address))
    assert [v.name for v in index.voices] == ["example.com", "offerta 1.html", "info@example.com", ""]


def test_the_bullet_of_a_list_item_is_not_said_alone():
    voices = _voices(("• Primo punto", web._LIST_ITEM), ("•", web._TEXT), ("Primo punto", web._TEXT),
                     ("1. Uno", web._LIST_ITEM), ("1.", web._TEXT), ("Fine.", web._TEXT))
    assert [web._readable(voices, i) for i in range(len(voices))] == [True, False, False, True, False, True]


def test_a_text_inside_a_group_of_the_same_name_is_said_once():
    """A message made only of images: the group and its text had the same name, and each one gave way to the other:
    the arrows said "End of page" at once."""
    voices = _voices(("", web._LINK), ("", web._IMAGE), ("Saldi fino al 50 per cento", 50026),
                     ("Saldi fino al 50 per cento", web._TEXT))
    assert [web._readable(voices, i) for i in range(len(voices))] == [False, False, False, True]


@pytest.mark.parametrize("vk, said", [(web._HOME, "Inizio del messaggio lungo."), (web._END, "Scopri")])
def test_ctrl_home_and_ctrl_end_go_to_the_start_and_the_end(thunderbird, vk, said):
    module, page, engine = thunderbird
    module.on_focus(MESSAGE, WINDOW)
    module.read_back(MESSAGE)
    assert ("word", vk) in web._NAVIGATION_KEYS
    page.quick(False, False, web._DOWN, 0.0)
    page.quick(False, False, vk, 0.0, word=True)
    assert page.voice.spoken[-1].startswith(said)


STATUS = {"tipo": 50026, "nome": "", "padre": 50032}


def test_the_status_bar_is_quiet_and_other_live_regions_are_not(thunderbird):
    module = thunderbird[0]
    assert module.announcement(STATUS)
    assert not module.announcement({"tipo": 50026, "nome": "", "padre": 50030})  # a live region of the message
    assert not module.announcement({"tipo": 50020, "nome": "Salvato", "padre": 50032})
    assert not Module(SimpleNamespace()).announcement(STATUS)  # other programs: as before


def _row(name, rid=("riga 1",), classe="card-layout selected current"):
    return {"rid": rid, "tipo": 50007, "nome": name, "classe": classe}


@pytest.fixture
def clock(monkeypatch):
    from grillo.app_modules import thunderbird as tb
    now = [100.0]
    monkeypatch.setattr(tb.time, "perf_counter", lambda: now[0])
    return now


def test_a_row_marked_as_read_at_once_is_not_said_again(thunderbird, clock):
    module, page, engine = thunderbird
    assert not module.on_focus(_row("Mario Rossi, M17, Non letto"), WINDOW)  # the reader says it
    clock[0] += 0.3
    assert module.on_focus(_row("Mario Rossi, M17, Letto"), WINDOW)  # Thunderbird marks it as read: quiet
    assert page.voice.spoken == []
    clock[0] += 0.2
    assert module.on_focus(_row("Mario Rossi, M17, Letto"), WINDOW)


def test_a_row_that_changes_later_says_only_what_changed(thunderbird, clock):
    module, page, engine = thunderbird
    module.on_focus(_row("Mario Rossi, M17, Letto"), WINDOW)
    clock[0] += 5
    assert module.on_focus(_row("Mario Rossi, M17, Non letto"), WINDOW)  # M: marked as unread
    assert page.voice.spoken == ["Non letto"]


def test_another_row_or_the_same_after_leaving_it_is_said_whole(thunderbird, clock):
    module, page, engine = thunderbird
    module.on_focus(_row("Mario Rossi, M17, Letto"), WINDOW)
    clock[0] += 0.3
    assert not module.on_focus(_row("Mario Rossi, M16, Non letto", rid=("riga 2",)), WINDOW)
    module.on_focus(MESSAGE, WINDOW)
    clock[0] += 0.3
    assert not module.on_focus(_row("Mario Rossi, M16, Letto", rid=("riga 2",)), WINDOW)


@pytest.mark.parametrize("classe, said", [("card-layout children collapsed selected", "thread collapsed"),
                                          ("card-layout children selected", "thread expanded"),
                                          ("card-layout selected", None)])
def test_a_thread_says_whether_its_replies_are_hidden(thunderbird, classe, said):
    module = thunderbird[0]
    d = _row("Mario Rossi, M01, Non letto", classe=classe)
    module.on_focus(d, WINDOW)
    assert d["nome"] == ("Mario Rossi, M01, Non letto" + (f", {_(said)}" if said else ""))


def test_an_empty_page_on_the_way_is_not_said_and_an_internal_address_is_no_name(thunderbird):
    module = thunderbird[0]
    assert module.on_focus({"rid": ("vuota",), "tipo": DOCUMENT, "sola_lettura": True, "nome": "about:blank"}, WINDOW)
    account = {"rid": ("account",), "tipo": DOCUMENT, "sola_lettura": True,
               "nome": "chrome://messenger/content/msgAccountCentral.xhtml?folderURI=mailbox://nobody@Local%20Folders"}
    module.on_focus(account, WINDOW)
    assert account["nome"] == ""


def test_the_reader_leaves_to_the_module_a_live_region_it_keeps_quiet(monkeypatch):
    from grillo import reader as rd
    spoken = []
    r = SimpleNamespace(module=SimpleNamespace(announcement=lambda source: source is STATUS, name="thunderbird"),
                        voice=SimpleNamespace(say=lambda text, **kw: spoken.append(text)),
                        braille=SimpleNamespace(message=lambda *a: None), _announced={}, _spoken_by_apps={})
    monkeypatch.setattr(rd, "front_processes", lambda: {7})
    rd.Reader._announcement(r, "Stato attuale: collegato. Caricamento messaggio…", 7, 0.0, source=STATUS)
    assert spoken == []
    rd.Reader._announcement(r, "Salvato", 7, 0.0, source={"tipo": 50020, "nome": "Salvato", "padre": 50030})
    assert spoken == ["Salvato"]


class _El:
    """An element of the fake UI Automation of the remote content bar."""

    def __init__(self, kind, name="", children=()):
        self.CurrentControlType, self.CurrentName, self.children, self.parent = kind, name, list(children), None
        for c in self.children:
            c.parent = self

    def FindAll(self, scope, condition):
        found = []

        def walk(e):
            for c in e.children:
                if c.CurrentControlType in (50020, 50004):
                    found.append(c)
                walk(c)
        walk(self)
        return SimpleNamespace(Length=len(found), GetElement=found.__getitem__)


def _remote_content_bar(monkeypatch):
    from grillo.app_modules import thunderbird as tb
    options = _El(50000, "Opzioni")
    _El(50033, "M23", [_El(50026, "", [_El(50006, "Avviso"), _El(50026, "", [
        _El(50020, "Per proteggere la privacy, Thunderbird ha bloccato i contenuti remoti di questo messaggio.")]),
        _El(50026, "", [options])])])
    uia = SimpleNamespace(GetFocusedElement=lambda: options,
                          ControlViewWalker=SimpleNamespace(GetParentElement=lambda e: e.parent),
                          CreateOrCondition=lambda *a: None, CreatePropertyCondition=lambda *a: None)
    monkeypatch.setattr(tb.events, "uia", lambda: uia)


def _button(name="Opzioni", rid=("opzioni",)):
    return {"rid": rid, "tipo": 50000, "nome": name, "id_auto": "main-button"}


def test_the_text_of_the_remote_content_bar_is_said_with_its_button(thunderbird, monkeypatch, clock):
    module = thunderbird[0]
    _remote_content_bar(monkeypatch)
    said = []
    for _again in range(3):  # Thunderbird gives the same focus three times: all three the same, or the last covers
        d = _button()
        module.on_focus(d, WINDOW)
        said.append(d["nome"])
        clock[0] += 0.1
    assert said == ["Per proteggere la privacy, Thunderbird ha bloccato i contenuti remoti di questo messaggio. "
                    "Opzioni"] * 3
    clock[0] += 5
    d = _button("Chiudi", ("chiudi",))
    module.on_focus(d, WINDOW)
    assert d["nome"] == "Chiudi"  # the same bar: its text once


def test_the_job_of_a_live_region_ends_with_its_time():
    """The reader takes the last element of an event's job as its time (see reader._FROM_EVENT)."""
    from grillo import reader as rd
    assert "annuncio_da" in rd._FROM_EVENT
    heard = []
    r = SimpleNamespace(_announcement=lambda text, pid, t, source=None: heard.append((text, pid, t, source)))
    rd.Reader._announcement_from(r, "Fatto", 7, STATUS, 2.5)
    assert heard == [("Fatto", 7, 2.5, STATUS)]


def test_a_reading_of_the_old_message_ended_late_is_not_the_new_one(thunderbird):
    """The previous message was read while the focus was in the list: its index arrived when the focus was on
    another message, and the arrows read the old one."""
    module, page, engine = thunderbird
    requests = []
    page._request = requests.append
    module.on_focus(OTHER, WINDOW)
    page.ready_flag(WINDOW, _message_index(MESSAGE["rid"], "Vecchio"), LIST_ITEM)
    assert page.index is None or page.index.doc_rid != MESSAGE["rid"]
    page.ready_flag(WINDOW, _message_index(OTHER["rid"], "Nuovo"), OTHER)
    assert page.index.voices[0].name == "Nuovo"
