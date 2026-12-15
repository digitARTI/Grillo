# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of reading a web page as a page (grillo/page.py), without Windows.

The reading of a real page needs UI Automation and a browser, so it is tested on Windows
(tests/test_page_windows.py). Here the index of web.py is faked: what is checked is the part
that does not need a browser — which elements are shown, how they are named, that the numbers
are the ones of screen and that the element behind a number is the one that was read.
"""

import sys
import types

import pytest

from conftest import import_or_skip

if sys.platform != "win32":
    # page.py reads the pages through web.py and events.py, which load only on Windows (WINFUNCTYPE, UI Automation).
    pytest.skip("grillo.page si carica solo su Windows", allow_module_level=True)
page = import_or_skip("grillo.page")
screen = import_or_skip("grillo.screen")
web = import_or_skip("grillo.web")


class FakeEntry:
    """An element of the page, as web.Entry: the UI Automation type as a number."""

    def __init__(self, kind, name="", level=0, ref=0, aria="", el=None):
        self.el = el if el is not None else object()
        self.rid = ()
        self.name, self.kind, self.level, self.ref, self.aria, self.tab = name, kind, level, ref, aria, True


class FakeIndex:
    def __init__(self, voices, title="Sienipost.it", complete=True):
        self.hwnd, self.title, self.voices, self.complete = 1, title, voices, complete


@pytest.fixture
def reading(monkeypatch):
    """read() on a fake page: no browser, no UI Automation."""
    voices = [
        FakeEntry(web._LINK, "Contatti"),
        FakeEntry(web._LINK, "Contatti"),          # the same link twice: said once
        FakeEntry(web._LINK, "Chi siamo"),
        FakeEntry(50029, "Massimo Vita", level=2),  # a heading
        FakeEntry(web._TEXT, "La vita di Massimo Vita"),
        FakeEntry(web._FIELD, "Cerca"),
        FakeEntry(web._LINK, "", ),                 # a link without a name
    ]
    monkeypatch.setattr(page, "index", lambda hwnd=0, force=False: (1, FakeIndex(voices)))
    monkeypatch.setattr(screen, "capture", lambda hwnd=None: pytest.fail("the page must not read the window"))
    return voices


def test_the_page_is_shown_with_the_numbers_of_screen(reading):
    out = page.read()
    assert out.startswith("Page «Sienipost.it»")
    assert "[1] link «Contatti»" in out
    assert "link «Chi siamo»" in out


def test_a_heading_says_its_level(reading):
    assert "heading level 2 «Massimo Vita»" in page.read()


def test_the_writing_is_shown_apart_from_the_links(reading):
    out = page.read()
    assert "La vita di Massimo Vita" in out
    # the text is not a link: it has no number of its own here
    assert out.count("[") == out.count("]")


def test_find_narrows_the_page(reading):
    out = page.read("contatt")
    assert "Contatti" in out
    assert "Chi siamo" not in out


def test_find_that_matches_nothing_says_so(reading):
    out = page.read("zzznonostante")
    assert "nothing contains" in out


def test_the_number_keeps_the_element_for_the_click(reading):
    """The point of the module: the number read_page gives is the one click resolves, and the
    element behind it is the one that was read, not one found again by reading the window."""
    out = page.read("contatt")
    number = int(out.split("[")[1].split("]")[0])
    assert page.resolve(number) is not None
    assert screen._where.get(number) is not None


def test_a_partial_page_says_it_is_still_being_read(reading, monkeypatch):
    # index() is faked by the fixture, so the partial reading is what it answers, not what _last keeps
    monkeypatch.setattr(page, "index", lambda hwnd=0, force=False: (1, FakeIndex(reading, complete=False)))
    i18n = import_or_skip("grillo.i18n")
    i18n.set_language("en")  # the tests run in Italian: the message is checked in English
    try:
        out = page.read()
    finally:
        i18n.set_language("it")
    assert "still being read" in out
    assert f"{len(reading)} elements read" in out


def test_forget_drops_the_reading(reading):
    page.forget(1)
    assert 1 not in page._last


def test_goal_asks_the_model_from_the_page_text(reading, monkeypatch):
    """goal() reads the page (the kept reading) and asks the model whether the goal is reached:
    the text is the readable elements, each said once, and what was tried goes along."""
    from grillo import understand

    asked = {}
    monkeypatch.setattr(understand, "goal_from",
                        lambda title, goal, text, tried="": asked.update(
                            title=title, goal=goal, text=text, tried=tried) or "reached")
    assert page.goal("trovare il numero di telefono", "ho cliccato Contatti") == "reached"
    assert asked["title"] == "Sienipost.it"
    assert asked["goal"] == "trovare il numero di telefono"
    assert asked["tried"] == "ho cliccato Contatti"
    # the text is the readable elements of the reading, each said once
    assert "Contatti" in asked["text"]
    assert asked["text"].count("Contatti") == 1
    assert "Massimo Vita" in asked["text"]


def test_goal_without_a_page_says_so(reading, monkeypatch):
    from grillo import understand

    monkeypatch.setattr(page, "index", lambda hwnd=0, force=False: (0, None))
    monkeypatch.setattr(understand, "goal_from", lambda *a, **k: pytest.fail("must not ask the model"))
    assert page.goal("qualunque cosa") == "Non c'è nessuna pagina web da guardare: prima leggi una pagina."
