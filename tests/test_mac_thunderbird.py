# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Thunderbird on macOS (grillo/mac/thunderbird.py and app_modules/thunderbird_mac.py), on fake trees like the ones
Thunderbird 162 gave live: its window is made of web areas, and only the one of the message is a page to read. Only on
macOS."""

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "darwin":
    pytest.skip("solo su macOS", allow_module_level=True)
pytest.importorskip("ApplicationServices")

from test_mac_events import Node, fake_ax  # noqa: E402, F401  (a fixture)
from test_reader_web_mac import apps, card, mac, press  # noqa: E402, F401  (fixtures)
import test_reader_web_mac as whole  # noqa: E402

from grillo import web  # noqa: E402
from grillo.app_modules import Registry, programs  # noqa: E402
from grillo.mac import ax, events, thunderbird  # noqa: E402
from grillo.mac import web as mac_web  # noqa: E402

MAIL = 12  # the window of Thunderbird
MESSAGE = "mailbox:///Users/prova/Mail/Local%20Folders/Prova?number=0"


def window_with(address, inside):
    """Thunderbird's window: folders, list and, in the web area of the message pane, `inside` in a document with that
    address. Gives (list row, folder, document)."""
    row = Node("AXStaticText", AXValue="Marco Rossi, 10:00, Messaggio semplice, Non letto")
    folder = Node("AXRow", AXSubrole="AXOutlineRow", AXDescription="Prova")
    document = Node("AXWebArea", inside, AXURL=address, AXDescription="Messaggio semplice")
    pane = Node("AXWebArea", [Node("AXButton", AXTitle="Rispondi"), Node("AXScrollArea", [document])],
                AXURL="about:message")
    Node("AXWindow", [Node("AXWebArea", [Node("AXOutline", [folder]), Node("AXTable", [Node("AXList", [row])]),
                                         Node("AXScrollArea", [pane])], AXURL="about:3pane")])
    return row, folder, document


@pytest.fixture
def focused(fake_ax, monkeypatch):  # noqa: F811
    """focused(el): the card of the focus on el, in Thunderbird."""
    app = Node("AXApplication")
    monkeypatch.setattr(ax, "app", lambda pid: app)
    monkeypatch.setattr(programs, "name", lambda pid: "thunderbird")

    def look(el):
        app.values["AXFocusedUIElement"] = el
        return events._focus_now_here()

    return look


def test_only_the_message_is_a_page(focused):
    link = Node("AXLink", AXTitle="Scopri")
    row, folder, document = window_with(MESSAGE, [Node("AXGroup", [link])])
    for el in (link, document):
        d = focused(el)
        assert d["pagina_app"] == "pagina" and d["documento"] == ax.identity(document)
    for el in (row, folder, document.parent.parent, document.parent.parent.children[0]):
        assert focused(el)["pagina_app"] != "pagina"


@pytest.mark.parametrize("address", ["imap://io@example.com:993/fetch%3EUID%3E/INBOX%3E12", "ews://x/1", "file:///a.eml",
                                     "news://example.com/1", "https://www.thunderbird.net/", "MAILBOX:///x"])
def test_every_kind_of_message_is_recognized(focused, address):
    _row, _folder, document = window_with(address, [])
    assert focused(document)["pagina_app"] == "pagina"


@pytest.mark.parametrize("address", ["about:blank?compose", "about:blank", "chrome://messenger/content/x.xhtml", "", None,
                                     "moz-extension://1/a.html", "strano:cosa"])
def test_where_it_is_not_known_the_keys_are_thunderbird_s(focused, address):
    """The text being written, Thunderbird's own windows, and any document that does not say what it is."""
    _row, _folder, document = window_with(address, [])
    assert focused(document)["pagina_app"] == "applicazione"


def test_the_address_of_a_message_is_never_logged(focused, caplog):
    caplog.set_level("DEBUG")
    thunderbird._logged.clear()
    _row, _folder, document = window_with("strano://segreto@example.com/INBOX", [])
    focused(document)
    assert "strano" in caplog.text and "segreto" not in caplog.text


def test_the_page_read_is_the_message_alone(focused, monkeypatch):
    """Not the folders and the list around it: Grillo+Down read the whole window."""
    text = Node("AXStaticText", AXValue="Ciao a tutti")
    row, _folder, document = window_with(MESSAGE, [text])
    window = document
    while window.parent is not None:
        window = window.parent
    monkeypatch.setattr(ax, "element", lambda hwnd: window)
    monkeypatch.setattr(ax, "title", lambda hwnd: "Prova")
    monkeypatch.setattr(ax, "pid", lambda hwnd: 42)
    monkeypatch.setattr(ax, "awaken", lambda pid, again=False: False)
    focused(document)
    index = mac_web._read(7)
    assert [v.name for v in index.voices] == ["Ciao a tutti"]
    assert index.doc_rid == (ax.identity(document),) and index.of_focus
    focused(row)
    assert mac_web._read(7) is None


def test_the_registry_gives_it_to_thunderbird(monkeypatch):
    monkeypatch.setattr(programs, "name", lambda pid: {5: "thunderbird", 6: "slack"}.get(pid, ""))
    r = Registry.stock(SimpleNamespace(web=None, keys=None), window_name=lambda h: "")
    assert type(r.for_device({"pid": 5, "pagina_app": "pagina"}, 1)).__name__ == "MacThunderbirdModule"
    assert r.for_device({"pid": 6, "pagina_app": "pagina"}, 1).name == "web"


# --- the keys, in the whole reader --------------------------------------------------------

@pytest.fixture
def mail(apps, monkeypatch):  # noqa: F811
    """The reader with Thunderbird in front; the page is the one of test_reader_web_mac (document 100)."""
    monkeypatch.setitem(whole.PROGRAMS, MAIL, "thunderbird")
    engine, index = apps.engine, apps.engine.index
    page = web.Index(MAIL, index.title)
    page.voices, page.by_rid, page.doc_rid, page.of_focus = index.voices, index.by_rid, index.doc_rid, True
    apps.pages = {100: page}
    engine.build = engine.build_start = lambda hwnd, *_l: (engine.reads.append(hwnd)
                                                           or apps.pages.get((apps.now[0] or {}).get("documento")))
    return apps


def in_message(d, document=100):
    return {**d, "pid": MAIL, "pagina_app": "pagina", "documento": document}


def outside(d):
    return {**d, "pid": MAIL, "pagina_app": "applicazione"}


ROW = outside(card(20, 50020, "Marco, Uno, Non letto", classe="AXStaticText"))
SECOND = outside(card(21, 50020, "Anna, Due, Non letto", classe="AXStaticText"))
WRITING = outside(card(30, 50030, "Corpo del messaggio", classe="AXWebArea"))


def test_in_the_list_the_arrows_are_thunderbird_s(mail):
    mail.focus(ROW, MAIL)
    assert mail.module.name == "thunderbird" and mail.keys.quick_ones is None and not mail.web.inside
    assert mail.engine.reads == []
    mail.focus(in_message(whole.PAGE), MAIL)
    assert mail.web.inside and mail.keys.quick_ones == web._NAVIGATION_KEYS
    assert press(mail, "h")
    for d in (SECOND, WRITING):
        mail.focus(d, MAIL)
        assert mail.keys.quick_ones is None and not mail.web.inside


def test_a_link_of_the_message_stays_in_browse_mode(mail):
    mail.focus(in_message(whole.PAGE), MAIL)
    mail.focus(in_message(whole.LINK), MAIL)
    assert mail.web.inside and mail.keys.quick_ones == web._NAVIGATION_KEYS


def test_another_message_in_the_same_window_is_a_new_page(mail):
    mail.focus(in_message(whole.PAGE), MAIL)
    first = mail.web.index
    other = web.Index(MAIL, first.title)
    other.voices, other.by_rid, other.doc_rid, other.of_focus = first.voices, first.by_rid, (200,), True
    mail.pages[200] = other
    press(mail, "h")
    assert mail.web.cursor >= 0
    mail.focus(ROW, MAIL)
    mail.focus(in_message({**whole.PAGE, "rid": 200}, 200), MAIL)
    assert mail.web.index is other and mail.web.cursor == -1 and mail.web.inside


def test_a_row_marked_as_read_is_not_said_again(mail):
    mail.focus(ROW, MAIL)
    mail.voice.spoken.clear()
    read = {**ROW, "nome": "Marco, Uno, Letto"}
    mail.focus(read, MAIL)
    assert mail.voice.spoken == []
    rid, name, when = mail.module._row
    mail.module._row = (rid, name, when - 10)
    mail.focus({**ROW, "nome": "Marco, Uno, Letto, Speciale"}, MAIL)
    assert mail.voice.spoken == ["Speciale"]


OTHER = outside(card(40, 50000, "Cerca", classe="AXButton"))


@pytest.mark.parametrize("where", ["another app", "another window", "a button", "the message"])
def test_a_row_reached_again_is_said_again(mail, where):
    """Out of the list and back a minute later, on the same row: nothing at all was heard."""
    mail.focus(ROW, MAIL)
    mail.focus(*{"another app": (whole.PAGE, whole.SAFARI), "another window": (OTHER, 77), "a button": (OTHER, MAIL),
                 "the message": (in_message(whole.PAGE), MAIL)}[where])
    mail.voice.spoken.clear()
    mail.focus(ROW, MAIL)
    assert any("Marco" in t for t in mail.voice.spoken)
