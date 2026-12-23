# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The click on an element of a web page (grillo/page.py gives it without a rectangle) when no UI Automation
command works: never the corner of the screen. UI Automation, the mouse and the window are fakes, so it runs
everywhere."""

import sys
import types
from types import SimpleNamespace

import pytest

from conftest import import_or_skip

screen = import_or_skip("grillo.screen")
llm = import_or_skip("grillo.llm")

NOWHERE = (0, 0, 0, 0)


class Element:
    """A UI Automation element with no command of its own: at most it scrolls into view."""

    def __init__(self, rect=(100, 200, 140, 220), offscreen=False, scrolls=False, dead=False):
        self.rect, self.offscreen, self.scrolls, self.dead, self.focused = rect, offscreen, scrolls, dead, False

    def _alive(self):
        if self.dead:
            raise OSError("element not available")

    def GetCurrentPattern(self, pid):
        self._alive()
        if pid != screen._SCROLL_ITEM or not self.scrolls:
            return None
        return SimpleNamespace(QueryInterface=lambda iface: self)

    def ScrollIntoView(self):
        self.offscreen, self.rect = False, (100, 300, 140, 320)

    def SetFocus(self):
        self._alive()
        self.focused = True

    @property
    def CurrentBoundingRectangle(self):
        self._alive()
        return SimpleNamespace(**dict(zip(("left", "top", "right", "bottom"), self.rect)))

    @property
    def CurrentIsOffscreen(self):
        self._alive()
        return self.offscreen


class Interfaces(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return name


@pytest.fixture
def mouse(monkeypatch):
    """The points clicked with the mouse. The window goes from (0, 0) to (800, 600)."""
    points = []
    uia = Interfaces("comtypes.gen.UIAutomationClient")
    gen = types.ModuleType("comtypes.gen")
    gen.UIAutomationClient = uia
    comtypes = types.ModuleType("comtypes")
    comtypes.gen = gen
    for name, module in (("comtypes", comtypes), ("comtypes.gen", gen), ("comtypes.gen.UIAutomationClient", uia)):
        monkeypatch.setitem(sys.modules, name, module)
    user32 = SimpleNamespace(SetCursorPos=lambda x, y: points.append((x, y)), mouse_event=lambda *a: None)
    monkeypatch.setattr(screen, "ctypes", SimpleNamespace(windll=SimpleNamespace(user32=user32)))
    monkeypatch.setattr(screen, "MAC", False)
    monkeypatch.setattr(screen, "before_mouse", [])
    monkeypatch.setattr(screen.time, "sleep", lambda s: None)
    monkeypatch.setattr(screen.desktop, "rect", lambda w: (0, 0, 800, 600))
    monkeypatch.setattr(screen.desktop, "foreground", lambda: 7)
    monkeypatch.setattr(screen.desktop, "title", lambda w: "Pagina")
    monkeypatch.setattr(screen.command_gate, "input_allowed", lambda: True)
    return points


def control(element, kind="link", rect=NOWHERE):
    return screen.Control(1, kind, "Contatti", rect, element)


def test_the_mouse_goes_where_the_element_is_now(mouse):
    assert screen._click(control(Element())) == "mouse"
    assert mouse == [(120, 210)]


def test_an_element_out_of_view_is_scrolled_first(mouse):
    assert screen._click(control(Element(offscreen=True, scrolls=True))) == "mouse"
    assert mouse == [(120, 310)]


@pytest.mark.parametrize("element", [
    Element(dead=True),
    Element(rect=NOWHERE),
    Element(offscreen=True),                  # it does not scroll
    Element(rect=(100, 5000, 140, 5020)),     # out of the window: another window is there, or nothing
])
def test_an_element_that_is_not_there_is_not_clicked(mouse, element):
    assert screen._click(control(element)) == screen._GONE
    assert mouse == []


def test_a_field_of_the_page_gets_the_focus(mouse):
    field = Element()
    assert screen._click(control(field, "campo di testo")) == "uia"
    assert field.focused and mouse == []


def test_a_control_of_a_window_that_is_gone_is_not_clicked_in_its_place(mouse):
    """A field that went away after the reading: in its place there could be another one."""
    class Gone(Element):
        @property
        def CurrentBoundingRectangle(self):
            error = OSError("not available")
            error.hresult = -2147220991  # UIA_E_ELEMENTNOTAVAILABLE
            raise error

    assert screen._click(control(Gone(), "campo di testo", rect=(10, 10, 30, 30))) == screen._GONE
    assert mouse == []


def test_a_control_of_a_window_is_clicked_where_it_was_read(mouse):
    assert screen._click(control(Element(), rect=(10, 10, 30, 30))) == "mouse"
    assert mouse == [(20, 20)]


def test_the_click_tool_says_the_element_is_gone(mouse, monkeypatch):
    from grillo import page

    number = screen._number((7, "link", "Link sparito", NOWHERE))
    monkeypatch.setattr(page, "_elements", {number: Element(dead=True)})
    out = screen.click(number)
    assert out.startswith(f"Control [{number}]") and "read_page" in out
    assert out.startswith(llm._FAILED)
    assert mouse == []
