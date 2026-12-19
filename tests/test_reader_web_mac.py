# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Browse mode in the macOS reader: the reader, the web module and web.Page together, on a page read beforehand (a fake
engine). Nothing is started: the jobs of the reader's queue are run by the tests. Only on macOS."""

import itertools
import sys
import threading
import time
from types import SimpleNamespace

import pytest
from conftest import _FakeVoice
from test_web_engine import FakeEngine, _entry

if sys.platform != "darwin":
    pytest.skip("solo su macOS", allow_module_level=True)
pytest.importorskip("ApplicationServices")

from test_mac_events import Node, fake_ax  # noqa: E402, F401  (a fixture)

from grillo import reader, web  # noqa: E402
from grillo.i18n import _  # noqa: E402
from grillo.keys import VK  # noqa: E402
from grillo.mac import ax, events  # noqa: E402
from grillo.mac.web import AxEngine  # noqa: E402

SAFARI, TEXTEDIT, OTHER_SAFARI, SLACK, TEAMS = 7, 8, 9, 10, 11  # windows
PROGRAMS = {SAFARI: "safari", TEXTEDIT: "textedit", OTHER_SAFARI: "safari", SLACK: "slack", TEAMS: "teams"}
DOCUMENT, MENU_ITEM = 50030, 50011


def make_engine(front, entries):
    """The page of test_web_engine, with the numbers of ax.identity; `reads` counts its readings, `beyond` has the
    elements that are in the page but not in the index."""
    for n, entry in enumerate(entries, 1):
        entry.rid = (n,)
    engine = FakeEngine(entries)
    engine.index.doc_rid, engine.beyond, engine.reads = (100,), set(), []
    engine.foreground = lambda: front[0]
    engine.build = engine.build_start = lambda hwnd, *limits: engine.reads.append(hwnd) or engine.index
    engine.in_page = lambda index, d: d["rid"] in engine.beyond
    engine.focus_kind = AxEngine().focus_kind
    return engine


def card(rid, kind, name="", **more):
    return {"rid": rid, "tipo": kind, "nome": name, "classe": "", "rect": (), "abilitato": True, **more}


PAGE = card(100, DOCUMENT, "Pagina", classe="AXWebArea")
ADDRESS = card(50, web._FIELD, "Indirizzo")
LINK = card(3, web._LINK, "Leggi")
NOTES = card(4, DOCUMENT, "Note", classe="AXTextArea")


@pytest.fixture
def mac(settings_tmp, monkeypatch):
    """The reader with Safari in front: focus(card, window) is a look of the reader at that focus, then the page's
    thread and what it gives to the reader."""
    front, now = [SAFARI], [None]
    monkeypatch.setattr(ax, "_identity_next", itertools.count(1000))  # never one of the numbers written here
    l = reader.Reader.for_tests(_FakeVoice(), window_name=lambda w: PROGRAMS.get(w, ""))
    l.voice.speak = lambda: False
    l.keys = SimpleNamespace(quick_ones=None)
    engine = make_engine(front, [_entry("Benvenuti", web._TEXT), _entry("Notizie", web._TEXT, level=2),
                                 _entry("Leggi", web._LINK, tab=True), _entry("Note", web._FIELD, tab=True)])
    l.web = web.Page(l.voice, l.keys, reader.phrase, reader.ROLES, l._q.put, engine=engine)
    monkeypatch.setattr(reader, "_foreground", lambda: front[0])
    monkeypatch.setattr(reader, "_title", lambda w: "Pagina")
    monkeypatch.setattr(reader, "_dialog_texts", lambda w, d: [])
    monkeypatch.setattr(reader.key_guard, "protection", lambda w: None)
    for name, answer in (("menu_open", False), ("menu_on_screen", False), ("line_and_position", None),
                         ("line_with_selection", None)):
        monkeypatch.setattr(events, name, lambda answer=answer: answer)
    monkeypatch.setattr(events, "focus_now", lambda: now[0])

    def pump():
        while l.web._in_progress or not l._q.empty():
            name, *args = l._q.get(timeout=5)
            if name in ("indice", "guarda", "menu"):
                getattr(l, reader._JOBS[name])(*args)

    def focus(d, window=SAFARI):
        front[0], now[0] = window, d
        l._look_again()
        pump()

    l.focus, l.pump, l.engine, l.front, l.now = focus, pump, engine, front, now
    return l


def said(d):
    """How a page says an element: name and role."""
    return f"{d['nome']}, {reader.ROLES[d['tipo']]}"


def press(l, key):
    l.voice.spoken.clear()
    l._quick(False, False, VK[key], 0.0)
    return list(l.voice.spoken)


# --- what is switched on ------------------------------------------------------------------

def test_the_mac_reader_has_a_web_page(settings_tmp, monkeypatch):
    from test_reader_platform import _Engine, _Voice

    monkeypatch.setattr(reader, "Keys", _Engine)
    monkeypatch.setattr(events, "Signals", _Engine)
    monkeypatch.setattr(events, "Announcements", _Engine)
    monkeypatch.setattr(events, "focus_now", lambda: None)
    monkeypatch.setattr(reader, "_foreground", lambda: 0)
    l = reader.Reader(voice=_Voice(), with_receivers=False)
    try:
        assert isinstance(l.web, web.Page) and isinstance(l.web.engine, AxEngine)
        l.keys.quick_ones = web._NAVIGATION_KEYS
        l.signals.on_window(0)  # another app: said by the notifications, not waiting for the reader's thread
        assert l.keys.quick_ones is None
        l.signals.on_menu_open(True)
        assert l.web.held
        l.signals.on_field(1)
        l.keys.on_secure()  # in the instance, not only in the class: something hears it
    finally:
        l.close()
        assert l.closed.wait(3)


@pytest.mark.parametrize("program", ["safari", "google chrome", "microsoft edge", "firefox"])
def test_the_web_module_is_for_the_browsers_of_the_mac(program):
    from grillo.app_modules import Registry

    assert Registry.stock(None, window_name=lambda w: program).for_device({}, 1).name == "web"


# --- the letters --------------------------------------------------------------------------

def test_letters_are_taken_only_inside_the_page(mac):
    mac.focus(PAGE)
    assert mac.module.name == "web" and mac.keys.quick_ones == web._NAVIGATION_KEYS
    mac.focus(ADDRESS)
    assert mac.keys.quick_ones is None
    mac.focus(LINK)
    assert mac.keys.quick_ones == web._NAVIGATION_KEYS


def test_switching_app_gives_the_letters_back(mac):
    mac.focus(PAGE)
    mac.focus(card(60, DOCUMENT, "Testo"), TEXTEDIT)
    assert mac.keys.quick_ones is None and not mac.web.inside
    mac.focus(PAGE)
    assert mac.keys.quick_ones == web._NAVIGATION_KEYS


@pytest.mark.parametrize("window", [TEXTEDIT, OTHER_SAFARI, 0])
def test_the_letters_go_back_even_if_the_new_window_does_not_say_its_focus(mac, window):
    mac.focus(PAGE)
    mac.focus(None, window)
    assert mac.keys.quick_ones is None and not mac.web.inside


def test_a_window_that_comes_in_front_gives_the_letters_back_before_any_look(mac):
    mac.focus(PAGE)
    mac._window_in_front(SAFARI)  # the page's own window: nothing changes
    assert mac.keys.quick_ones == web._NAVIGATION_KEYS
    mac._window_in_front(OTHER_SAFARI)
    assert mac.keys.quick_ones is None
    mac.pump()  # the look it asks for: the page was still in front
    assert mac.keys.quick_ones == web._NAVIGATION_KEYS


@pytest.mark.parametrize("readable", [True, False])
def test_a_window_reached_while_another_page_is_read_gets_its_page(mac, readable):
    """The reading under way is of the other window: nothing else would ask for this one."""
    other = web.Index(OTHER_SAFARI, mac.engine.index.title)
    other.voices, other.by_rid, other.doc_rid = mac.engine.index.voices, mac.engine.index.by_rid, (100,)
    started, go = threading.Event(), threading.Event()

    def build(hwnd, *_limits):
        if hwnd == SAFARI:
            started.set()
            assert go.wait(5)
            if not readable:
                raise web.Unanswered
            return mac.engine.index
        return other

    mac.engine.build = mac.engine.build_start = build
    mac.front[0], mac.now[0] = SAFARI, PAGE
    mac._look_again()
    assert started.wait(5)
    mac.front[0] = OTHER_SAFARI
    mac._look_again()  # its request is dropped
    go.set()
    mac.pump()
    assert mac.web.index is other and mac.keys.quick_ones == web._NAVIGATION_KEYS


def test_a_page_that_cannot_be_read_is_looked_for_once_more(mac):
    """Not for ever: a window may have no page. One read meanwhile starts the count again."""
    def build(hwnd, *_limits):
        reads.append(hwnd)
        if len(reads) not in answers:
            raise web.Unanswered
        return mac.engine.index

    mac.engine.build = mac.engine.build_start = build
    for answers, times in ((), 2), ((2,), 2), ((), 2):
        reads, mac.web.index = [], None
        mac.focus(PAGE)
        assert len(reads) == times
        assert (mac.keys.quick_ones == web._NAVIGATION_KEYS) == bool(answers)


def test_in_a_menu_the_keys_are_the_menu_s(mac, monkeypatch):
    """Ctrl+F2 in Safari: the focus stays on the page, the arrows and the letters are for the menu."""
    mac.focus(PAGE)
    mac._menu(card(70, MENU_ITEM, "File", menu=True), 0.0)
    assert mac.keys.quick_ones is None
    monkeypatch.setattr(events, "menu_open", lambda: True)
    mac._index(SAFARI, mac.engine.index)  # the page read again meanwhile
    assert mac.keys.quick_ones is None
    monkeypatch.setattr(events, "menu_open", lambda: False)
    mac.focus(PAGE)
    assert mac.keys.quick_ones == web._NAVIGATION_KEYS


def test_the_mode_changed_from_the_menu_bar_leaves_the_keys_to_it(mac, monkeypatch):
    """Ctrl+F2, then Grillo+Space: no menu has opened yet, but the bar is in use."""
    mac.focus(PAGE)
    mac._menu(card(70, MENU_ITEM, "File", menu=True), 0.0)
    monkeypatch.setattr(events, "menu_open", lambda: True)
    mac.change_mode()
    assert mac.voice.spoken[-1] == _("focus mode") and mac.keys.quick_ones is None
    monkeypatch.setattr(events, "menu_open", lambda: False)
    mac.focus(PAGE)
    assert mac.keys.quick_ones == web._TYPING_KEYS  # the mode chosen
    mac.change_mode()
    assert mac.keys.quick_ones == web._NAVIGATION_KEYS


@pytest.mark.parametrize("typing", [False, True])
def test_a_menu_that_never_says_it_closed_is_forgotten_with_grillo_space(browser, modes, typing):
    """Its AXMenuClosed is lost: the keys of the page stay off, and Grillo+Space brings back browse mode at once."""
    l = browser.l
    l.signals = browser.signals
    l.signals.notification = lambda element, name, info: later.append((element, name))
    later, l.web.typing = [], typing
    browser.send(browser.menu, "AXMenuOpened")
    assert l.web.held and l.keys.quick_ones is None
    l.change_mode()
    assert l.voice.spoken == [_("browse mode")] and l.keys.quick_ones == web._NAVIGATION_KEYS
    for element, name in later:  # the notifications' thread forgets it too
        browser.send(element, name)
    assert modes == [True, False] and not l._menu_up and l.keys.quick_ones == web._NAVIGATION_KEYS
    l.change_mode()  # from now on it changes mode as ever
    assert l.voice.spoken[-1] == _("focus mode")


def test_grillo_space_with_a_menu_open_leaves_it_the_keys(browser, monkeypatch):
    browser.send(browser.menu, "AXMenuOpened")
    monkeypatch.setattr(events, "menu_open", lambda: True)
    browser.l.change_mode()
    assert browser.l.web.held and browser.l.keys.quick_ones is None


def test_grillo_space_with_a_drop_down_of_safari_open_leaves_it_the_keys(browser, monkeypatch):
    """Seen live: the focus stays on the button, so only the window of the menu says that it is open."""
    l, modes = browser.l, [_("browse mode"), _("focus mode")]
    browser.send(browser.menu, "AXMenuOpened")
    monkeypatch.setattr(events, "menu_on_screen", lambda: True)
    before = l.web.typing
    l.change_mode()
    assert l.web.held and l.keys.quick_ones is None and l.voice.spoken == [modes[not before]]
    monkeypatch.setattr(events, "menu_on_screen", lambda: False)
    browser.send(browser.menu, "AXMenuClosed")
    assert l.keys.quick_ones == (web._NAVIGATION_KEYS if before else web._TYPING_KEYS)  # the mode chosen


@pytest.mark.parametrize("key", ["esc", "grillo+space"])
def test_a_menu_item_of_the_page_is_left_for_browse_mode(mac, key):
    """Tab onto a link with role=menuitem: focus mode, as on Windows, and the way back works."""
    item = card(5, MENU_ITEM, "Prodotti", menu=True, di_pagina=True, classe="AXMenuItem")
    entry = _entry("Prodotti", MENU_ITEM)
    entry.rid = (5,)
    mac.engine.index.by_rid[(5,)] = len(mac.engine.index.voices)
    mac.engine.index.voices.append(entry)
    mac.focus(PAGE)
    mac.voice.spoken.clear()
    mac.front[0], mac.now[0] = SAFARI, item
    mac._menu(item, time.perf_counter())
    assert mac.voice.spoken == [reader.phrase(item), _("focus mode")] and mac.keys.quick_ones == web._TYPING_KEYS
    if key == "esc":
        press(mac, "esc")
    else:
        mac.change_mode()
    assert mac.voice.spoken[-1] == _("browse mode") and mac.keys.quick_ones == web._NAVIGATION_KEYS
    mac.voice.spoken.clear()
    mac.focus({k: v for k, v in item.items() if k not in ("menu", "di_pagina")})  # looked at again after a key
    assert mac.voice.spoken == [] and mac.keys.quick_ones == web._NAVIGATION_KEYS


def test_the_next_item_of_a_menu_of_the_page_is_said_once(mac):
    """A look at the focus comes before the notification of the item, which says also its place."""
    first = card(5, MENU_ITEM, "Prodotti", menu=True, di_pagina=True, posizione=1, quanti=2)
    second = card(6, MENU_ITEM, "Prezzi", menu=True, di_pagina=True, posizione=2, quanti=2)
    mac.focus(PAGE)
    mac._menu(first, time.perf_counter())
    mac.voice.spoken.clear()
    mac.focus({k: v for k, v in second.items() if k not in ("menu", "di_pagina", "posizione", "quanti")})
    assert mac.voice.spoken == []
    mac._menu(second, time.perf_counter())
    assert mac.voice.spoken == [reader.phrase(second)]


def test_an_element_put_off_before_a_menu_is_put_off_again_after_it(mac):
    passing = card(90, 50032, "Finestra")
    mac.focus(passing)
    assert mac._verify and mac.voice.spoken == []
    mac._deferred = (passing, time.perf_counter() - 1)
    mac._menu(card(70, MENU_ITEM, "File", menu=True), 0.0)
    mac.voice.spoken.clear()
    mac.focus(passing)
    assert mac._verify and mac.voice.spoken == []


@pytest.mark.parametrize("over", [card(5, web._COMBO_BOX, "Paese", classe="AXPopUpButton"), PAGE])
def test_a_menu_open_over_the_page_has_the_keys(mac, over):
    """The menu of a listed pop-up button, or a context menu: the focus stays where it was."""
    mac.web.index = None
    mac.engine.index.by_rid[(5,)] = len(mac.engine.index.voices)
    mac.engine.index.voices.append(_entry("Paese", web._COMBO_BOX, tab=True))
    mac.engine.index.voices[-1].rid = (5,)
    mac.focus(over)
    before = mac.keys.quick_ones
    assert before
    mac._menu_over(True)
    assert mac.keys.quick_ones is None
    mac.focus(over)  # looked at again, and the page read again, with the menu open
    mac._index(SAFARI, mac.engine.index)
    assert mac.keys.quick_ones is None
    mac._menu_over(False)
    mac.pump()
    assert mac.keys.quick_ones == before


class Browser:
    """Safari, Chrome or Firefox with the focus on a drop-down of the page: its notifications go through the real
    Signals to the reader, which looks after each one."""

    def __init__(self, l):
        self.l, self.popup, self.menu = l, Node("AXPopUpButton", AXTitle="Paese"), Node("AXMenu")
        self.item = Node("AXMenuItem", AXTitle="Francia")
        Node("AXMenu", children=[self.item])
        self.card = card(ax.identity(self.popup), web._COMBO_BOX, "Paese", classe="AXPopUpButton")
        entry = _entry("Paese", web._COMBO_BOX, tab=True)
        l.engine.index.voices.append(entry)
        entry.rid = (self.card["rid"],)
        l.engine.index.by_rid[entry.rid] = len(l.engine.index.voices) - 1
        self.signals = s = events.Signals.__new__(events.Signals)  # without its threads
        s.on_signal, s.on_menu = l._on_signal, lambda d, t: l._q.put(("menu", d, t))
        s.on_window, s.on_field, s.on_menu_open = l._window_in_front, l._field_in_focus, l._menu_over
        s._open_menus = {}

    def send(self, element, name):
        self.signals._one(name, element, None, time.perf_counter())
        self.l.pump()

    def focus(self, element):
        self.send(element, "AXFocusedUIElementChanged")

    def settle(self):
        """The looks the reader has put off."""
        while self.l._verify:
            time.sleep(max(0.0, self.l._verify - time.perf_counter()))
            self.l._verify = 0.0
            self.l._look_again()
            self.l.pump()


@pytest.fixture(params=["browse", "typing"])
def browser(request, mac, fake_ax, monkeypatch):  # noqa: F811
    """On the drop-down in browse mode, or in typing mode."""
    monkeypatch.setattr(ax, "foreground", lambda: SAFARI)
    b = Browser(mac)
    mac.focus(PAGE)
    mac.focus(b.card)
    assert mac.web.typing
    if request.param == "browse":
        press(mac, "esc")
    b.keys = mac.keys.quick_ones
    assert b.keys == (web._NAVIGATION_KEYS if request.param == "browse" else web._TYPING_KEYS)
    mac.voice.spoken.clear()
    return b


def _given_back_once(b, modes):
    """The keys are the page's again, in the mode of before; neither mode was said."""
    assert b.l.keys.quick_ones == b.keys and not b.l.web.held
    assert modes == [True, False]
    assert not {_("focus mode"), _("browse mode")} & set(b.l.voice.spoken)


@pytest.fixture
def modes(browser):
    """What the reader is told of the menus."""
    told, tell = [], browser.signals.on_menu_open
    browser.signals.on_menu_open = lambda opened: (told.append(opened), tell(opened))
    return told


def test_a_drop_down_of_safari(browser, modes):
    browser.send(browser.menu, "AXMenuOpened")
    browser.focus(Node("AXGroup"))  # the app's focus stays the button
    browser.settle()
    assert browser.l.keys.quick_ones is None and modes == [True] and browser.l.voice.spoken == []
    browser.send(browser.menu, "AXMenuClosed")
    browser.settle()
    _given_back_once(browser, modes)
    assert browser.l.voice.spoken == []


@pytest.mark.parametrize("focus_in_menu", [False, True])
def test_a_drop_down_of_chrome(browser, modes, monkeypatch, focus_in_menu):
    l, item = browser.l, events.menu_card(browser.item)
    browser.send(browser.menu, "AXMenuOpened")
    if focus_in_menu:  # the app's focus is already the item, when the reader looks for the button's event
        l.now[0] = events.describe(browser.item)
        monkeypatch.setattr(events, "menu_open", lambda: True)
    browser.focus(browser.popup)
    browser.focus(browser.item)
    browser.send(browser.item, "AXMenuItemSelected")
    browser.settle()
    assert l.keys.quick_ones is None and modes == [True]
    assert l.voice.spoken == [reader.phrase(item)]  # as a menu item, with its place, and once
    browser.focus(browser.item)
    browser.menu.values["AXRole"] = None
    browser.send(Node(None), "AXMenuClosed")
    l.now[0] = browser.card
    monkeypatch.setattr(events, "menu_open", lambda: False)
    browser.focus(browser.popup)
    browser.settle()
    _given_back_once(browser, modes)
    assert l.voice.spoken == [reader.phrase(item), reader.phrase(browser.card)]


def test_the_value_chosen_in_chrome_is_said_at_once(browser, modes):
    """The order seen live: the item of the page's own menu, "Italia", gets the focus again after each key."""
    l = browser.l
    native = [Node("AXMenuItem", AXValue=v) for v in ("Italia", "Francia")]
    stale = Node("AXMenuItem", AXValue="Italia")
    menu, in_page = Node("AXMenu", native), Node("AXMenu", [stale, Node("AXMenuItem", AXValue="Francia")])
    in_page.parent = browser.popup
    browser.send(menu, "AXMenuOpened")
    browser.focus(stale)
    l._key_at, l._vk = time.perf_counter(), VK["giu"]
    browser.focus(native[1])
    browser.focus(stale)
    l._key_at, l._vk = time.perf_counter(), VK["invio"]
    browser.focus(stale)
    browser.focus(stale)
    l.now[0] = {**browser.card, "ha_valore": True, "valore": "Francia"}
    browser.send(menu, "AXMenuClosed")
    assert l.voice.spoken == [reader.phrase(events.menu_card(stale)), reader.phrase(events.menu_card(native[1])),
                              reader.phrase(l.now[0])]  # without settle(): the value is not waited for
    _given_back_once(browser, modes)


def _choose_in_safari(b, value="Italia", key="invio"):
    """"Francia" under the arrows, then Enter: the focus goes through a group, the menu closes, and the button still has
    its old value."""
    l = b.l
    b.card = {**b.card, "ha_valore": True, "valore": "Italia"}
    b.send(b.menu, "AXMenuOpened")
    b.focus(b.item)
    assert l.voice.spoken == [reader.phrase(events.menu_card(b.item))]
    l.voice.spoken.clear()
    l._key_at, l._vk = time.perf_counter(), VK[key]
    l.now[0] = {**b.card, "valore": value}
    b.focus(Node("AXGroup"))
    b.send(b.menu, "AXMenuClosed")


@pytest.mark.parametrize("just_reached", [False, True])
def test_the_value_chosen_in_safari_is_said_once(browser, modes, just_reached):
    l = browser.l
    if just_reached:  # with its key, a moment before
        l.web.cursor = -1
        assert press(l, "c") and l.web.moved_by_us((browser.card["rid"],))
        l.voice.spoken.clear()
    _choose_in_safari(browser)
    assert l.voice.spoken == []  # not "Italia"
    _given_back_once(browser, modes)  # the keys do not wait for the value
    l.now[0] = {**browser.card, "valore": "Francia"}
    browser.send(browser.popup, "AXValueChanged")
    browser.settle()
    assert l.voice.spoken == [reader.phrase(l.now[0])]


@pytest.mark.parametrize("value, key", [("Francia", "invio"), ("Italia", "esc")])
def test_a_value_that_will_not_change_is_not_waited_for(browser, value, key):
    _choose_in_safari(browser, value, key)
    assert browser.l.voice.spoken == [reader.phrase(browser.l.now[0])]


def test_a_value_that_does_not_come_is_waited_for_a_moment(browser):
    _choose_in_safari(browser)
    begin = time.perf_counter()
    browser.settle()
    assert browser.l.voice.spoken == [reader.phrase(browser.card)] and time.perf_counter() - begin < 1


@pytest.mark.parametrize("gone", [False, True])
def test_a_drop_down_of_firefox(browser, modes, gone):
    browser.send(browser.menu, "AXMenuOpened")
    browser.focus(browser.popup)
    browser.settle()
    assert browser.l.keys.quick_ones is None and modes == [True]
    if gone:  # the menu, already when the button takes the focus
        browser.menu.values["AXRole"] = None
    browser.focus(browser.popup)
    assert browser.l.keys.quick_ones == (browser.keys if gone else None)
    browser.send(Node(None), "AXMenuClosed")
    browser.settle()
    _given_back_once(browser, modes)
    assert browser.l.voice.spoken == []


@pytest.mark.parametrize("program", ["safari", "chrome", "firefox"])
def test_a_context_menu(browser, modes, program):
    browser.l.focus(LINK)  # AXShowMenu on a link
    browser.keys = browser.l.keys.quick_ones
    browser.l.voice.spoken.clear()
    if program == "safari":
        browser.focus(Node("AXWebArea"))
    browser.send(browser.menu, "AXMenuOpened")
    browser.settle()
    assert browser.l.keys.quick_ones is None and modes == [True]
    browser.send(Node(None) if program == "firefox" else browser.menu, "AXMenuClosed")
    browser.settle()
    _given_back_once(browser, modes)


def test_a_field_takes_the_letters_before_any_look(mac):
    mac.focus(PAGE)
    mac._field_in_focus(50)  # the address bar, with Cmd+L
    assert mac.keys.quick_ones is None
    mac.focus(ADDRESS)
    assert mac.keys.quick_ones is None and not mac.web.inside


def test_a_field_reached_with_its_key_leaves_the_letters_to_the_page(mac):
    """E goes to the next field and stays in browse mode, as on Windows: the letters never go to the field."""
    mac.focus(PAGE)
    press(mac, "e")
    mac._field_in_focus(4)
    assert mac.keys.quick_ones == web._NAVIGATION_KEYS
    mac.focus(NOTES)
    assert mac.keys.quick_ones == web._NAVIGATION_KEYS and not mac.web.typing


# --- protected fields ---------------------------------------------------------------------

PASSWORD = card(6, web._FIELD, "Segreto", classe="AXTextField:AXSecureTextField", password=True)


@pytest.fixture
def secure(mac, monkeypatch):
    """Secure input: on[0] is what macOS answers; the page has a password field after its other entries."""
    from grillo.mac import keys

    mac.on = [True]
    monkeypatch.setattr(keys, "secure_input", lambda: mac.on[0])
    entry = _entry("Segreto", web._FIELD)
    entry.rid = (6,)
    mac.engine.index.by_rid[(6,)] = len(mac.engine.index.voices)
    mac.engine.index.voices.append(entry)
    return mac


def _protected():
    return _("Protected field: macOS keeps the keys for itself. Grillo's commands do not work until you leave it "
             "with Tab.")


def test_enter_on_a_password_field_says_that_the_keys_are_macos_s(secure):
    secure.focus(PAGE)
    press(secure, "e")
    assert press(secure, "e") == ["scheda di Segreto"] and secure.engine.done[-1] == ("scroll", "Segreto")
    assert not secure.web.typing
    assert press(secure, "invio") == [_("focus mode")] and secure.engine.done[-1] == ("focus", "Segreto")
    secure.now[0] = PASSWORD
    secure._keys_secured()
    assert secure.voice.spoken == [_("focus mode"), _protected()]
    secure.focus(PASSWORD)
    assert secure.voice.spoken == [_("focus mode"), _protected()] and not secure._secure_look


@pytest.mark.parametrize("window", [SAFARI, TEXTEDIT])
def test_any_password_field_is_named_before_the_sentence(secure, window):
    secure.front[0], secure.now[0] = window, PASSWORD  # secure input is on before the focus is looked at
    secure._keys_secured()
    assert secure.voice.spoken == [f"Pagina. {reader.phrase(PASSWORD)}", _protected()]


def test_the_sentence_waits_for_the_field(secure):
    secure.focus(card(60, web._BUTTON, "Entra"), TEXTEDIT)
    secure.voice.spoken.clear()
    secure._keys_secured()
    assert secure.voice.spoken == [] and secure._secure_look
    secure.focus(PASSWORD, TEXTEDIT)
    secure._say_secured()
    assert secure.voice.spoken == [reader.phrase(PASSWORD), _protected()] and not secure._secure_look


@pytest.mark.parametrize("on", [True, False])
def test_secure_input_without_a_password_field(secure, on):
    """Said all the same, after a moment, as the reader does hear nothing; not if it has already gone off."""
    secure.focus(card(60, web._BUTTON, "Entra"), TEXTEDIT)
    secure.voice.spoken.clear()
    secure._keys_secured()
    secure.on[0] = on
    secure._secure_since -= reader.SECURE_WAIT
    secure._say_secured()
    assert secure.voice.spoken == ([_protected()] if on else []) and not secure._secure_look


def test_a_look_at_the_old_page_under_way_is_followed_by_another(mac):
    """The new window arrives while the reader's thread is still judging the old page, its keys not yet taken."""
    mac.focus(PAGE)
    mac.keys.quick_ones = None
    mac._window_in_front(0)
    mac.web._keys()  # the old look ends
    mac.front[0], mac.now[0] = TEXTEDIT, None
    mac.pump()
    assert mac.keys.quick_ones is None


def test_a_field_that_has_just_become_one_is_typed_in(mac):
    mac.focus(PAGE)
    mac.focus(card(1, DOCUMENT, "Benvenuti", classe="AXTextArea"))  # a text when the page was read
    assert mac.keys.quick_ones == web._TYPING_KEYS
    mac.focus(card(4, web._TEXT, "Note", classe="AXStaticText"))  # a field then, a text now
    assert mac.keys.quick_ones == web._NAVIGATION_KEYS


def test_on_windows_a_look_asks_nothing_of_the_mac(monkeypatch):
    """The stand-in readers of the Windows tests do not have the Mac's attributes."""
    monkeypatch.setattr(reader.platform, "MAC", False)
    monkeypatch.setattr(reader, "_foreground", lambda: 7)
    l = SimpleNamespace(module=SimpleNamespace(menu_open=lambda last: False), _last_element=None, _window=7,
                        _focus_now=lambda: None, _mute_since=0.0, _stalled=0, _late_since=(0, 0.0), _verify=0.0)
    reader.Reader._look_again(l)
    assert l._verify


def test_with_voiceover_the_keys_are_voiceover_s(mac):
    mac.focus(PAGE)
    mac._voiceover_switched(True, True)
    assert mac.keys.quick_ones is None
    mac._index(SAFARI, mac.engine.index)
    mac.focus(LINK)
    assert mac.keys.quick_ones is None
    mac.with_voiceover = False
    mac._voiceover_switched(False, True)
    assert mac._verify  # the focus is looked at again: the page takes its keys back
    mac.focus(LINK)
    assert mac.keys.quick_ones == web._NAVIGATION_KEYS


# --- the two modes ------------------------------------------------------------------------

def test_a_text_area_turns_on_focus_mode(language, mac):
    mac.focus(PAGE)
    mac.voice.spoken.clear()
    mac.focus(NOTES)  # its card says document
    assert _("focus mode") in mac.voice.spoken and mac.keys.quick_ones == web._TYPING_KEYS
    assert mac.rotor_context() == "testo"
    assert press(mac, "esc") == [_("browse mode")] and mac.keys.quick_ones == web._NAVIGATION_KEYS
    mac.focus(NOTES)  # looked at again after a key: whoever left it with Esc stays in browse mode
    assert mac.keys.quick_ones == web._NAVIGATION_KEYS


def test_an_element_the_index_does_not_have_is_in_the_page(mac):
    """A text area that has just appeared: it is typed in at once, and the page is read again."""
    mac.focus(PAGE)
    mac.engine.beyond = {80}
    mac.engine.index.when -= 2
    reads = len(mac.engine.reads)
    mac.focus(card(80, DOCUMENT, "Commento", classe="AXTextArea"))
    assert mac.web.inside and mac.keys.quick_ones == web._TYPING_KEYS and len(mac.engine.reads) > reads


@pytest.mark.parametrize("moved", [False, True])
def test_the_cursor_goes_to_the_focus_when_the_rest_of_the_page_arrives(mac, moved):
    """The focus is beyond the part read: the cursor reaches it with the rest, unless the user has gone elsewhere."""
    whole = mac.engine.index
    start = web.Index(SAFARI, whole.title)
    start.voices, start.by_rid, start.complete = whole.voices[:2], {(1,): 0, (2,): 1}, False
    mac.engine.beyond = {3}
    mac.front[0], mac.now[0] = SAFARI, LINK
    mac.web.index = start
    mac.web._in_progress = True
    mac._look_again()
    assert mac.web.inside and mac.web.cursor == -1
    if moved:
        assert press(mac, "h") and mac.web.cursor == 1
        mac._look_again()
    mac._index(SAFARI, whole)
    assert mac.web.cursor == (1 if moved else 2)


# --- acting -------------------------------------------------------------------------------

def test_enter_on_a_link_presses_it(language, mac, monkeypatch):
    done = []
    monkeypatch.setattr(ax, "attr_actions", lambda el: ["AXPress", "AXShowMenu"])
    monkeypatch.setattr(ax, "perform", lambda el, action, late: done.append((el, action)) or True)
    monkeypatch.setattr(events, "describe", lambda el: card(3, web._LINK, "Leggi"))
    mac.focus(PAGE)
    assert press(mac, "k") == [said(LINK)]
    assert press(mac, "invio") == [] and done == [("Leggi", "AXPress")]
    mac._activated()
    assert mac.voice.spoken == []  # not "Done": what the page does is the answer


class Tick:
    """A check box or a radio button of the page, after the entries of `mac`: the browser changes it when it is pressed
    (`late`: only with arrives()), and the reader says what is in `after`."""

    def __init__(self, l, monkeypatch, role, before, after, late):
        self.l, self.box = l, Node(role, AXTitle="Accetto", AXValue=before)
        self.after, self.late, self.focused = after, late, False
        monkeypatch.setattr(events, "focus_now", lambda: events.describe(self.box) if self.focused else l.now[0])
        entry = _entry("Accetto", ax.uia_type(role, None), tab=True)
        entry.el, entry.rid = self.box, (ax.identity(self.box),)
        l.engine.index.voices.append(entry)
        l.engine.index.by_rid[entry.rid] = len(l.engine.index.voices) - 1
        monkeypatch.setattr(ax, "attr_actions", lambda el: ["AXPress"])
        monkeypatch.setattr(ax, "perform", lambda el, action, late: self.late or self.arrives() or True)

    def arrives(self):
        self.box.values["AXValue"] = self.after

    def look(self):
        """A notification about it: the reader looks at the focus."""
        self.focused = True
        self.l._on_signal("focus", time.perf_counter())
        self.l.pump()

    def settle(self):
        """What the reader has put off, as its thread does."""
        l = self.l
        while l._verify or l._active or l._pressed:
            time.sleep(0.01)
            now = time.perf_counter()
            if l._active and now >= l._active[0] + reader.AFTER_KEY:
                l._activated()
            if l._pressed and now >= l._pressed_look:
                l._after_press()
            if l._verify and now >= l._verify:
                l._verify = 0.0
                l._look_again()
                l.pump()


@pytest.fixture(params=[("AXCheckBox", 1, 0, "not checked"), ("AXCheckBox", 0, 1, "checked"),
                        ("AXRadioButton", 0, 1, "selected")], ids=lambda p: p[-1].replace(" ", "-"))
def tick(request, mac, fake_ax, monkeypatch):  # noqa: F811
    """The cursor of the page is on it, the focus is still on the page."""
    role, before, after, state = request.param
    mac.focus(PAGE)
    t = Tick(mac, monkeypatch, role, before, after, late=False)
    t.state = _(state)
    mac.web.cursor = len(mac.engine.index.voices) - 1
    return t


@pytest.mark.parametrize("focused", ["already", "before", "after", "never"])
def test_a_tick_changed_in_chrome_is_said_once(tick, focused):
    """It changes at once, and only a focus event comes, if any."""
    if focused == "already":
        tick.l.web.expect_focus((ax.identity(tick.box),))
        tick.look()
    assert press(tick.l, "spazio") == []
    if focused == "before":
        tick.look()
    tick.settle()
    if focused == "after":
        tick.look()
        tick.settle()
    assert tick.l.voice.spoken == [tick.state]
    assert tick.l.keys.quick_ones == web._NAVIGATION_KEYS


def test_a_tick_that_changes_late_is_said_once(tick):
    """Safari and Firefox: a notification says it, when the reader may have looked already."""
    tick.late = True
    tick.l.web.expect_focus((ax.identity(tick.box),))
    tick.look()
    press(tick.l, "invio")
    tick.look()
    assert tick.l.voice.spoken == []
    tick.arrives()
    tick.look()
    tick.settle()
    assert tick.l.voice.spoken == [tick.state]


def test_a_tick_that_does_not_change_is_not_said(tick):
    tick.late = True
    press(tick.l, "spazio")
    begin = time.perf_counter()
    tick.settle()
    assert tick.l.voice.spoken == [] and time.perf_counter() - begin < 1


def test_a_tick_that_moves_the_focus_says_only_where_it_went(tick):
    tick.late = True
    press(tick.l, "spazio")
    tick.l.focus(LINK)
    tick.arrives()
    tick.settle()
    assert tick.l.voice.spoken == [said(LINK)]


def test_a_key_after_a_tick_takes_its_place(tick):
    tick.late = True
    press(tick.l, "spazio")
    tick.arrives()
    spoken = press(tick.l, "su")
    tick.settle()
    assert tick.l.voice.spoken == spoken


def test_a_tick_that_cannot_be_pressed(tick, monkeypatch):
    monkeypatch.setattr(events, "activate", lambda el: False)
    assert press(tick.l, "spazio") == [_("I can't activate it")]
    assert tick.l._pressed is None


def test_a_browser_that_hangs_does_not_hold_enter(mac, monkeypatch):
    stuck = threading.Event()
    monkeypatch.setattr(events, "FOCUS_WAIT", 0.1)
    monkeypatch.setattr(ax, "attr_actions", lambda el: stuck.wait(5) and [])
    mac.focus(LINK)
    begin = time.monotonic()
    try:
        assert press(mac, "invio") == [_("I can't activate it")]
    finally:
        stuck.set()
    assert time.monotonic() - begin < 2


def test_the_rotor_moves_by_headings_and_links(mac):
    mac.focus(PAGE)
    assert mac.rotor_context() == "web"
    mac.voice.spoken.clear()
    mac.rotor_down()
    mac.rotor_right()
    mac.rotor_down()
    assert mac.voice.spoken == [_("{name}, heading level {level}").format(name="Notizie", level=2), _("Links"),
                                said(LINK)]


def test_the_page_already_read_is_the_text_of_the_window(mac):
    from grillo import understand

    heading = _("{name}, heading level {level}").format(name="Notizie", level=2)
    mac.focus(PAGE)
    assert understand.text(SAFARI, mac.web) == (
        f"Benvenuti\n{heading}\n{said(LINK)}\nNote, {reader.ROLES[web._FIELD]}", "uia")
    assert mac.context()["pagina"]["titoli"] == [heading]


def test_rotor_move_in_page_steps_by_words_without_arrows(mac, monkeypatch):
    mac.focus(PAGE)
    arrows, steps = [], []
    monkeypatch.setattr(reader, "_mac_tap", lambda *a: arrows.append(a))
    monkeypatch.setattr(mac.web, "step_from_rotor", lambda *a: steps.append(a))
    mac.rotor.context("web")
    for _turn in range(len(mac.rotor.valid())):
        if mac.rotor.chosen().key == "parole":
            break
        mac.rotor.run(+1)
    assert mac.rotor.chosen().key == "parole"
    mac._rotor_move(False)
    mac._rotor_move(True)
    assert [(unit, back) for unit, back, _t in steps] == [(events.WORD, False), (events.WORD, True)]
    assert arrows == []


# --- the web pages of the apps ------------------------------------------------------------

def in_app(d, window, place="pagina"):
    """The card of the focus in an app that is not a browser: its place (events.web_place) and its process."""
    return {**d, "pid": window, "pagina_app": place}


SIDEBAR = card(70, 50007, "Generale", classe="AXRow:AXOutlineRow")  # the app's own list, outside the page


@pytest.fixture
def apps(mac, monkeypatch):
    """Slack and Teams: each window has the page of Safari's; the program of a process is that of its window."""
    from grillo.app_modules import programs

    monkeypatch.setattr(programs, "name", lambda pid: PROGRAMS.get(pid, ""))
    whole, pages = mac.engine.index, {}
    for w in (SLACK, TEAMS):
        pages[w] = page = web.Index(w, whole.title)
        page.voices, page.by_rid, page.doc_rid = whole.voices, whole.by_rid, whole.doc_rid
    pages[SAFARI] = whole
    mac.engine.build = mac.engine.build_start = lambda hwnd, *limits: mac.engine.reads.append(hwnd) or pages.get(hwnd)
    return mac


def test_app_page_uses_web_module(language, apps):
    apps.focus(in_app(PAGE, SLACK), SLACK)
    assert apps.module.name == "web" and apps.web.app == "slack" and apps.web.inside
    assert apps.keys.quick_ones == web._NAVIGATION_KEYS
    assert press(apps, "h") == [_("{name}, heading level {level}").format(name="Notizie", level=2)]


def test_app_application_part_takes_no_keys(apps):
    """A list box, a tree, a toolbar of the app drawn in its page: the arrows and the letters are the app's."""
    apps.focus(in_app(PAGE, SLACK), SLACK)
    apps.focus(in_app(LINK, SLACK, "applicazione"), SLACK)
    assert apps.module.name != "web" and apps.keys.quick_ones is None and not apps.web.inside


def test_app_typing_esc_goes_to_app(apps):
    """In an app Esc closes a thread, a menu, the emoji: in focus mode it is the app's. In a browser it is Grillo's."""
    apps.focus(in_app(PAGE, SLACK), SLACK)
    apps.focus(in_app(NOTES, SLACK), SLACK)
    assert apps.web.inside and apps.web.typing and apps.keys.quick_ones is None
    apps.focus(PAGE)
    apps.focus(NOTES)
    assert apps.web.typing and apps.keys.quick_ones == web._TYPING_KEYS


def test_app_typing_remembered(language, apps):
    """Grillo+Space in an app's page: the app keeps focus mode while Grillo runs, also after the focus has been
    outside the page; the other apps do not."""
    apps.focus(in_app(PAGE, SLACK), SLACK)
    apps.change_mode()
    assert apps.voice.spoken[-1] == _("focus mode") and apps.keys.quick_ones is None
    apps.focus(in_app(SIDEBAR, SLACK, ""), SLACK)  # Mail's or Slack's sidebar: the reader of the app
    assert apps.module.name != "web" and apps.keys.quick_ones is None and not apps.web.inside
    apps.focus(in_app(LINK, SLACK), SLACK)
    assert apps.module.name == "web" and apps.web.inside and apps.web.typing and apps.keys.quick_ones is None
    apps.focus(in_app(PAGE, TEAMS), TEAMS)
    assert apps.web.inside and not apps.web.typing and apps.keys.quick_ones == web._NAVIGATION_KEYS
    apps.focus(in_app(LINK, SLACK), SLACK)
    assert apps.web.typing
    apps.change_mode()  # back to browse mode: forgotten
    apps.focus(in_app(SIDEBAR, SLACK, ""), SLACK)
    apps.focus(in_app(LINK, SLACK), SLACK)
    assert not apps.web.typing and apps.keys.quick_ones == web._NAVIGATION_KEYS


def test_browser_unchanged(apps):
    apps.focus(PAGE)
    assert apps.module.name == "web" and apps.web.app == "" and apps.keys.quick_ones == web._NAVIGATION_KEYS
    apps.change_mode()
    assert apps.keys.quick_ones == web._TYPING_KEYS and apps.web._typing_apps == set()
    apps.focus(card(60, DOCUMENT, "Testo"), TEXTEDIT)
    apps.focus(LINK)
    assert not apps.web.typing and apps.keys.quick_ones == web._NAVIGATION_KEYS


def test_app_index_arriving_in_application_part_takes_no_keys(apps):
    """The first reading ends after the person has gone to a toolbar of the page: the letters stay the app's."""
    apps.focus(in_app(PAGE, SLACK), SLACK)
    apps.focus(in_app(LINK, SLACK, "applicazione"), SLACK)
    assert apps.module.name != "web" and apps.keys.quick_ones is None
    apps.now[0] = in_app(LINK, SLACK, "applicazione")
    apps._index(SLACK, apps.web.index)
    assert apps.module.name != "web" and apps.keys.quick_ones is None and not apps.web.inside


def test_app_page_read_again_in_application_part_takes_no_keys(apps):
    """The page is read again (its title changed) while the focus is in a part with its own keys."""
    apps.focus(in_app(PAGE, SLACK), SLACK)
    apps.focus(in_app(LINK, SLACK, "applicazione"), SLACK)
    apps.web._request(SLACK)
    apps.pump()
    assert apps.keys.quick_ones is None and not apps.web.inside
    apps.focus(in_app(LINK, SLACK), SLACK)  # back in the page: its keys again
    assert apps.keys.quick_ones == web._NAVIGATION_KEYS
