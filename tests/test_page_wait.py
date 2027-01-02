# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""When «no password fields» can be believed (grillo/page_wait.py), and for how long a picture is watched after it is
taken (grillo/passwords.py). The time is faked."""

import time
from types import SimpleNamespace

import pytest
from PIL import Image

from conftest import import_or_skip

page_wait = import_or_skip("grillo.page_wait")
passwords = import_or_skip("grillo.passwords")
REAL = time.sleep, time.monotonic
A, B = (10, 10, 40, 20), (10, 60, 40, 70)


@pytest.fixture
def clock(monkeypatch):
    class Clock:
        now = 0.0

        def sleep(self, seconds):
            self.now += seconds

        def monotonic(self):
            return self.now

    c = Clock()
    for module in (page_wait, passwords):   # their name `time`, not the functions of the time of everyone
        monkeypatch.setattr(module, "time", c)
    monkeypatch.setattr(page_wait, "_settled", {})
    return c


def seen(fields=(), pages=(), dark=False):
    s = page_wait.Seen()
    s.fields, s.pages, s.dark = list(fields), set(pages), dark
    return s


def ask(look, browser=True, title="Posta", **more):
    try:
        return page_wait.fields(1, look, lambda: title, browser, **more)
    except page_wait.Incomplete:
        return "no picture"


def test_only_the_modules_tried_here_have_the_fake_time(clock):
    """Faked for the whole process, the threads of other tests would move this clock, and never sleep."""
    assert time.sleep is REAL[0] and time.monotonic is REAL[1]
    page_wait.time.sleep(5)
    assert clock.now == passwords.time.monotonic() == 5


def test_a_program_that_shows_no_pages_is_believed_at_once(clock):
    assert ask(lambda: seen([A]), browser=False) == [A] and clock.now == 0


@pytest.mark.parametrize("moment, expected", [(0.3, [A]), (3.5, [A]), (30, "no picture")])
def test_a_browser_is_believed_when_its_page_is_there(clock, moment, expected):
    assert ask(lambda: seen([A], ["page"]) if clock.now >= moment else seen(dark=True)) == expected


def test_a_browser_without_a_page_is_never_taken_for_ready(clock):
    for __ in range(3):
        assert ask(lambda: seen(dark=True)) == "no picture"


def test_a_window_of_a_browser_that_has_no_page_is_believed_at_once(clock):
    """Its settings, the save window: they say what is in them."""
    assert ask(lambda: seen([A])) == [A] and clock.now == 0


def test_a_page_that_is_not_there_can_be_not_waited_for(clock):
    assert ask(lambda: seen(dark=True), wait=False) == "no picture" and clock.now == 0


WHOLE = (100, 100, 1100, 900)


@pytest.mark.parametrize("places, part", [
    ([], 1), ([WHOLE], 0), ([(0, 0, 5000, 5000)], 0), ([(100, 100, 1100, 200)], 0.875),  # a toolbar
    ([(590, 100, 610, 900)], 0.48), ([(2000, 100, 2100, 200), (200, 200, 100, 100)], 1)])
def test_the_biggest_part_that_nothing_describes(places, part):
    assert page_wait.blank(WHOLE, places) == pytest.approx(part, abs=0.03)


def test_an_icon_describes_its_place_and_a_big_image_does_not():
    assert page_wait.blank(WHOLE, [], [WHOLE]) == 1
    assert page_wait.blank(WHOLE, [], [(100, 450, 1100, 550)]) == pytest.approx(0.43, abs=0.03)


def test_a_window_without_a_size_says_nothing():
    assert page_wait.blank((5, 5, 5, 5), [WHOLE]) == 1


def test_a_page_known_is_not_waited_for_and_what_changes_is(clock):
    ask(lambda: seen([A], ["page"]))
    waited = clock.now
    assert ask(lambda: seen([B], ["page"])) == [B] and clock.now == waited
    assert ask(lambda: seen([B], ["page", "frame"])) == [B] and clock.now > waited
    waited = clock.now
    assert ask(lambda: seen([B], ["page", "frame"]), title="Accesso") == [B] and clock.now > waited


@pytest.mark.parametrize("browser, late", [(False, 0.0), (False, 0.21), (True, 0.21), (True, 0.61)])
def test_a_field_that_the_program_moves_late_is_covered(clock, monkeypatch, browser, late):
    """The page has scrolled just before the picture, and the program says it `late` seconds after (measured)."""
    monkeypatch.setattr(passwords, "fields", lambda hwnd: [B] if clock.now > late else [A])
    monkeypatch.setattr(passwords, "_system", lambda: SimpleNamespace(browser_shown=lambda hwnd: browser))
    monkeypatch.setattr(passwords.ocr, "grab", lambda r: Image.new("RGB", (100, 100), "white"))
    img = passwords.grab((0, 0, 100, 100), 1)
    assert img.getpixel((20, 65)) != (255, 255, 255)
