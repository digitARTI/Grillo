# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The assistant on web pages on macOS (the Mac branches of grillo/page.py and of the click in grillo/screen.py):
the page is read with mac.web.AxEngine, the engine of browse mode. The engine, the accessibility and the mouse are
faked: nothing touches the real desktop. Only on macOS (PyObjC)."""

import itertools
import re
import sys
import time

import pytest

if sys.platform != "darwin":
    pytest.skip("solo su macOS", allow_module_level=True)
pytest.importorskip("ApplicationServices")

from grillo import desktop, page, screen, tools, web  # noqa: E402
from grillo.mac import ax, keyboard  # noqa: E402
from grillo.mac import web as mac_web  # noqa: E402


def _entry(kind, name, el=None):
    v = web.Entry()
    v.el, v.rid, v.name, v.kind = (el if el is not None else object()), (), name, kind
    v.level, v.ref, v.aria, v.tab = 0, 0, "", True
    return v


class Engine:
    """mac.web.AxEngine with a page given by the test: build either answers it or raises what it is given."""

    pages: dict = {}
    raises: Exception | None = None
    built: list = []

    def window_title(self, w):
        index = self.pages.get(w)
        return index.title if index else ""

    def build(self, w):
        Engine.built.append(w)
        if Engine.raises:
            raise Engine.raises
        return self.pages.get(w)


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    """New numbers, no page kept, and a fake engine and desktop: window 5 is Safari, in front."""
    monkeypatch.setattr(screen, "_ids", {})
    monkeypatch.setattr(screen, "_where", {})
    monkeypatch.setattr(screen, "_next_id", itertools.count(1))
    monkeypatch.setattr(page, "_last", {})
    monkeypatch.setattr(page, "_elements", {})
    monkeypatch.setattr(page, "_current", 0)
    monkeypatch.setattr(Engine, "pages", {})
    monkeypatch.setattr(Engine, "raises", None)
    monkeypatch.setattr(Engine, "built", [])
    monkeypatch.setattr(mac_web, "AxEngine", Engine)
    monkeypatch.setattr(desktop, "foreground", lambda: 5)
    monkeypatch.setattr(desktop, "exists", lambda w: w in (5, 7, 8))
    monkeypatch.setattr(desktop, "title", lambda w: {5: "Safari", 7: "Safari", 8: "Grillo"}.get(w, ""))
    monkeypatch.setattr(screen, "is_own", lambda w: w == 8)
    monkeypatch.setattr(screen, "capture", lambda hwnd=None: pytest.fail("the page must not read the window"))


def _a_page(w=5):
    contatti, chi = object(), object()
    index = web.Index(w, "Sienipost.it")
    index.voices = [_entry(web._LINK, "Contatti", contatti), _entry(web._TEXT, "La vita di Massimo Vita"),
                    _entry(web._LINK, "Chi siamo", chi)]
    Engine.pages[w] = index
    return contatti, chi


def test_read_page_on_mac():
    contatti, chi = _a_page()
    out = page.read()
    assert out.startswith("Page «Sienipost.it»")
    assert "La vita di Massimo Vita" in out
    numbers = {name: int(n) for n, name in re.findall(r"\[(\d+)\] link «([^»]+)»", out)}
    assert set(numbers) == {"Contatti", "Chi siamo"}
    assert page.resolve(numbers["Contatti"]) is contatti and page.resolve(numbers["Chi siamo"]) is chi
    assert Engine.built == [5]


def test_unanswered_is_no_page():
    Engine.raises = web.Unanswered()
    out = page.read()
    assert out == page._("That window is not a web page: use read_screen to read it.")
    assert Engine.built == [5]  # a browser that hangs is not asked again and again


def test_own_window_reads_last_page(monkeypatch):
    _a_page(7)
    monkeypatch.setattr(desktop, "foreground", lambda: 8)  # Grillo's console is in front
    monkeypatch.setattr(page, "_current", 7)
    assert page._window_to_read() == 7
    assert page.read().startswith("Page «Sienipost.it»")
    assert Engine.built == [7]


def test_a_page_read_a_moment_ago_is_not_read_again():
    _a_page()
    page.read()
    page.read()
    assert Engine.built == [5]


def test_by_number_gives_the_page_element_with_its_name_of_now(monkeypatch):
    contatti, __ = _a_page()
    out = page.read()
    n = int(out.split("[", 1)[1].split("]", 1)[0])
    monkeypatch.setattr(ax, "attr", lambda el, name: {"AXTitle": "", "AXDescription": "Contatti"}.get(name))
    title, c, note = screen._by_number(n)
    assert not note and c.element is contatti and c.name == "Contatti" and c.kind == "link"


def test_by_number_takes_the_new_name_of_a_button_that_commits(monkeypatch):
    el = object()
    index = web.Index(5, "Negozio")
    index.voices = [_entry(web._BUTTON, "Avanti", el)]
    Engine.pages[5] = index
    out = page.read()
    n = int(out.split("[", 1)[1].split("]", 1)[0])
    monkeypatch.setattr(ax, "attr", lambda el, name: "Invia ordine" if name == "AXTitle" else None)
    __, c, __ = screen._by_number(n)
    assert c.name == "Invia ordine"  # the confirmation asks about what the button does now


def _page_control(monkeypatch, kind, el):
    """A control as read_page gives it: no rectangle of its own, in window 5."""
    rect = (0, 0, 0, 0)
    monkeypatch.setitem(screen._where, 1, (5, kind, "Cerca", rect))
    return screen.Control(1, kind, "Cerca", rect, el)


@pytest.fixture
def mouse(monkeypatch):
    clicks = []
    monkeypatch.setattr(keyboard, "click", lambda x, y: clicks.append((x, y)))
    monkeypatch.setattr(desktop, "rect", lambda w: (0, 0, 1000, 800))
    monkeypatch.setattr(ax, "gone", lambda el: False)  # these elements are not real ones: macOS would say so
    return clicks


def test_click_page_field_focuses(monkeypatch, mouse):
    el, focused = object(), []
    monkeypatch.setattr(ax, "set_value", lambda e, name, value: focused.append((e, name, value)) or True)
    monkeypatch.setattr(ax, "press", lambda e, kind: pytest.fail("a field of a page takes the focus"))
    assert screen._click(_page_control(monkeypatch, "campo di testo", el)) == "ax"
    assert focused == [(el, "AXFocused", True)] and mouse == []


def test_click_window_field_focuses(monkeypatch, mouse):
    """read_screen in Safari gives the page's search field with its rectangle: AXPress does nothing to it (seen on
    oldshark, Wikipedia), so a field takes the focus as on a page."""
    el, focused = object(), []
    monkeypatch.setattr(ax, "set_value", lambda e, name, value: focused.append((e, name, value)) or True)
    monkeypatch.setattr(ax, "press", lambda e, kind: pytest.fail("a field takes the focus"))
    assert screen._click(screen.Control(2, "campo di testo", "Cerca", (0, 0, 10, 20), el)) == "ax"
    assert focused == [(el, "AXFocused", True)] and mouse == []


def test_a_field_that_does_not_take_the_focus_is_clicked(monkeypatch, mouse):
    monkeypatch.setattr(ax, "set_value", lambda e, name, value: False)
    monkeypatch.setattr(ax, "press", lambda e, kind: False)
    assert screen._click(screen.Control(2, "campo di testo", "Cerca", (0, 0, 10, 20), object())) == "mouse"
    assert mouse == [(5, 10)]


class Node:
    """An AX element: its role, its parent and its place (left, top, right, bottom); places, if given, are the
    places it has one after the other, the last one kept."""

    def __init__(self, role, place=None, parent=None, places=()):
        self.AXRole, self.AXParent, self.places = role, parent, list(places) or [place]

    def where(self):
        return self.places.pop(0) if len(self.places) > 1 else self.places[0]


@pytest.fixture
def tree(monkeypatch):
    """Safari: window 0,0-1000,800 (tabs and address bar above 100), the page 0,100-1000,800 inside it."""
    window = Node("AXWindow", (0, 0, 1000, 800))
    area = Node("AXWebArea", (0, 100, 1000, 800), Node("AXScrollArea", (0, 100, 1000, 800), window))
    monkeypatch.setattr(ax, "attr", lambda e, name: getattr(e, name, None) if name != "AXPosition" else e)
    monkeypatch.setattr(ax, "frame", lambda node, size: node.where() if isinstance(node, Node) else None)
    monkeypatch.setattr(ax, "element", lambda w: window if w == 5 else None)
    monkeypatch.setattr(ax, "same", lambda a, b: a is b)
    monkeypatch.setattr(ax, "press", lambda e, kind: False)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    return area


def test_click_page_element_without_action_uses_its_rect(monkeypatch, mouse, tree):
    el = Node("AXLink", (10, 200, 30, 220), tree)
    assert screen._click(_page_control(monkeypatch, "link", el)) == "mouse"
    assert mouse == [(20, 210)]  # the center of the element, never the corner of the screen


def test_click_page_element_nowhere(monkeypatch, mouse, tree):
    monkeypatch.setattr(ax, "perform", lambda e, action: False)
    assert screen._click(_page_control(monkeypatch, "link", Node("AXLink", None, tree))) == screen._GONE
    assert mouse == []


def test_click_page_element_out_of_the_window_is_scrolled_to(monkeypatch, mouse, tree):
    el = Node("AXLink", parent=tree, places=[(10, 2000, 30, 2020)])
    asked = []

    def scroll(e, action):
        asked.append(action)
        # the browser scrolls a little later: two places on the way, then still
        e.places = [(10, 1500, 30, 1520), (10, 700, 30, 720), (10, 300, 30, 320), (10, 300, 30, 320)]
        return True

    monkeypatch.setattr(ax, "perform", scroll)
    assert screen._click(_page_control(monkeypatch, "link", el)) == "mouse"
    assert asked == ["AXScrollToVisible"] and mouse == [(20, 310)]


def test_click_page_element_above_the_page_is_not_clicked_in_the_toolbar(monkeypatch, mouse, tree):
    """Its center is in the window but in the address bar, above the page: scrolled to, and if it stays there,
    no click."""
    el = Node("AXLink", (10, 40, 30, 60), tree)
    asked = []
    monkeypatch.setattr(ax, "perform", lambda e, action: asked.append(action) or True)
    assert screen._click(_page_control(monkeypatch, "link", el)) == screen._GONE
    assert asked == ["AXScrollToVisible"] and mouse == []


def test_click_element_no_longer_in_the_window_is_not_clicked(monkeypatch, mouse, tree):
    el = Node("AXLink", (10, 200, 30, 220), Node("AXWebArea", (0, 100, 1000, 800)))  # its parents end elsewhere
    monkeypatch.setattr(ax, "perform", lambda e, action: True)
    assert screen._click(_page_control(monkeypatch, "link", el)) == screen._GONE
    assert mouse == []


def test_click_page_element_above_the_page_scrolled_into_it(monkeypatch, mouse, tree):
    el = Node("AXLink", parent=tree, places=[(10, 40, 30, 60)])
    monkeypatch.setattr(ax, "perform", lambda e, action: e.places.extend([(10, 140, 30, 160)] * 2) or True)
    assert screen._click(_page_control(monkeypatch, "link", el)) == "mouse"
    assert mouse == [(20, 150)]


def test_a_control_that_is_gone_is_not_clicked_in_its_place(monkeypatch, mouse):
    monkeypatch.setattr(ax, "set_value", lambda e, name, value: False)
    monkeypatch.setattr(ax, "press", lambda e, kind: False)
    monkeypatch.setattr(ax, "gone", lambda el: True)
    assert screen._click(screen.Control(2, "campo di testo", "Commento", (0, 0, 10, 20), object())) == screen._GONE
    assert mouse == []


def test_a_window_control_still_clicks_its_own_rect(monkeypatch, mouse):
    monkeypatch.setattr(ax, "press", lambda e, kind: False)
    assert screen._click(screen.Control(2, "pulsante", "Altro", (0, 0, 10, 20), object())) == "mouse"
    assert mouse == [(5, 10)]


def test_tools_on_mac():
    assert tools._NOT_ON_MAC == {"run_powershell"} and tools._ONLY_ON_MAC == {"run_shell"}
    for name in ("read_page", "ask_page", "browse_goal"):
        assert not tools.off(name)
    assert tools.off("run_powershell")


def test_a_window_ax_no_longer_knows_is_not_compared(monkeypatch, mouse, tree):
    """CFEqual with None kills the process: without the window's element there is no page to click in."""
    compared = []

    def same(a, b):
        compared.append(b)
        return a is b

    monkeypatch.setattr(ax, "same", same)
    monkeypatch.setattr(ax, "element", lambda w: None)
    el = Node("AXLink", (10, 200, 30, 220), tree)
    assert screen._click(_page_control(monkeypatch, "link", el)) == screen._GONE
    assert mouse == []
    assert None not in compared
