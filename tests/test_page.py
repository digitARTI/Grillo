# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of reading a web page as a page (grillo/page.py), without Windows.

The reading of a real page needs UI Automation and a browser, so it is tested on Windows
(tests/test_page_windows.py). Here the index of web.py is faked: what is checked is the part
that does not need a browser — which elements are shown, how they are named, that the numbers
are the ones of screen and that the element behind a number is the one that was read.
"""

import itertools
import re
import sys
import types

import pytest

from conftest import import_or_skip

page = import_or_skip("grillo.page")
screen = import_or_skip("grillo.screen")
tools = import_or_skip("grillo.tools")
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


@pytest.fixture(autouse=True)
def new_numbers(monkeypatch):
    """The numbers start from 1 in every test, whatever ran before."""
    monkeypatch.setattr(screen, "_ids", {})
    monkeypatch.setattr(screen, "_where", {})
    monkeypatch.setattr(screen, "_next_id", itertools.count(1))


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


@pytest.fixture
def window(monkeypatch):
    """index() on a fake window: what it keeps and when it reads again."""
    monkeypatch.setitem(sys.modules, "win32gui", types.SimpleNamespace(IsWindow=lambda h: h == 7))
    monkeypatch.setattr(page, "MAC", False)  # the Windows branch, on every system (the Mac one: test_page_mac.py)
    state = {"builds": 0, "complete": True}

    def build(hwnd):
        state["builds"] += 1
        return FakeIndex([FakeEntry(web._LINK, "Contatti")], "Pagina", state["complete"])

    monkeypatch.setattr(web, "build", build)
    monkeypatch.setattr(web, "window_title", lambda h: "Pagina")
    monkeypatch.setattr(page, "_last", {})
    monkeypatch.setattr(page, "_current", 0)
    return state


def test_after_an_action_the_page_is_read_again_and_the_numbers_stay(window, monkeypatch):
    """The title does not change when a click opens a menu of the page: without changed() the old page was
    answered again for 5 seconds, as if the click had done nothing."""
    monkeypatch.setattr(page, "_elements", {3: "element"})
    page.index(7)
    page.index(7)
    assert window["builds"] == 1
    page.changed()
    assert page.resolve(3) == "element"
    page.index(7)
    assert window["builds"] == 2


def test_an_incomplete_reading_is_not_answered_again(window):
    window["complete"] = False
    page.index(7)
    page.index(7)
    assert window["builds"] == 2


def _shown(monkeypatch, voices):
    monkeypatch.setattr(page, "index", lambda hwnd=0, force=False: (1, FakeIndex(voices)))
    return page.read()


def test_the_text_after_many_links_is_read_and_comes_first(monkeypatch):
    """A page with a long menu: its text came after the 150th link, and was neither collected nor sent."""
    voices = [FakeEntry(web._LINK, f"Voce del menu numero {i} con un nome piuttosto lungo") for i in range(700)]
    out = _shown(monkeypatch, voices + [FakeEntry(web._TEXT, "L'ufficio apre alle nove")])
    assert "L'ufficio apre alle nove" in out
    assert out.index("L'ufficio apre alle nove") < out.index("[")
    assert len(out) <= tools.RESULT_MAX  # what llm.py sends: nothing is cut after the page is composed
    left = int(re.search(r"and (\d+) more", out).group(1))
    assert left + len(re.findall(r"^\[\d+\]", out, re.M)) == 700


def test_a_very_long_name_does_not_fill_the_answer(monkeypatch):
    voices = [FakeEntry(web._LINK, "parola " * 2000), FakeEntry(web._LINK, "Contatti")]
    out = _shown(monkeypatch, voices)
    assert "link «Contatti»" in out and len(out) <= tools.RESULT_MAX


def test_identical_links_say_how_many_they_are(monkeypatch):
    voices = [FakeEntry(web._LINK, "Leggi tutto", el=i) for i in range(3)] + [FakeEntry(web._LINK, "Contatti")]
    out = _shown(monkeypatch, voices)
    assert out.count("Leggi tutto") == 1
    number = int(re.search(r"\[(\d+)\] link «Leggi tutto» ×3", out).group(1))
    assert page.resolve(number) == 0  # the first one
    assert "the number is the first one" in out
    assert "×" not in re.search(r".*Contatti.*", out).group(0)


def test_find_numbers_the_identical_links_one_by_one(monkeypatch):
    voices = [FakeEntry(web._LINK, "Leggi tutto", el=f"el{i}") for i in range(3)]
    first = int(re.search(r"\[(\d+)\]", _shown(monkeypatch, voices)).group(1))
    out = page.read("leggi tutto")
    numbers = [int(n) for n in re.findall(r"\[(\d+)\] link «Leggi tutto» \(\d of 3\)", out)]
    assert len(set(numbers)) == 3 and numbers[0] == first
    assert [page.resolve(n) for n in numbers] == ["el0", "el1", "el2"]


def test_two_headings_with_one_name_have_two_numbers(monkeypatch):
    voices = [FakeEntry(50029, "Orari", level=2, el="h2"), FakeEntry(50029, "Orari", level=3, el="h3")]
    numbers = [int(n) for n in re.findall(r"\[(\d+)\]", _shown(monkeypatch, voices))]
    assert [page.resolve(n) for n in numbers] == ["h2", "h3"]


def test_find_of_a_short_word_still_narrows(monkeypatch):
    voices = [FakeEntry(web._BUTTON, "OK"), FakeEntry(web._LINK, "Contatti")]
    _shown(monkeypatch, voices)
    assert "Contatti" not in page.read("ok")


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


@pytest.mark.parametrize("ref, aria, where", [(80003, "", "navigation"), (80000, "contentinfo", "footer"),
                                              (80000, "banner", "page header")])
def test_the_landmark_is_said_to_the_model_in_every_language(language, ref, aria, where):
    from types import SimpleNamespace

    entry = SimpleNamespace(name="Menu", kind=50005, level=0, ref=ref, aria=aria)
    assert f" in {where} «Menu»" in page._say(entry)
