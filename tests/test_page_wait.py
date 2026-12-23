# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""When «no password fields» can be believed (grillo/page_wait.py), and for how long a picture is watched after it is
taken (grillo/passwords.py). The time is faked."""

from types import SimpleNamespace

import pytest
from PIL import Image

from conftest import import_or_skip

page_wait = import_or_skip("grillo.page_wait")
passwords = import_or_skip("grillo.passwords")
A, B = (10, 10, 40, 20), (10, 60, 40, 70)


@pytest.fixture
def clock(monkeypatch):
    class Clock:
        now = 0.0

        def sleep(self, seconds):
            self.now += seconds

    c = Clock()
    monkeypatch.setattr(page_wait.time, "monotonic", lambda: c.now)
    monkeypatch.setattr(page_wait.time, "sleep", c.sleep)
    monkeypatch.setattr(page_wait, "_settled", {})
    return c


def seen(fields=(), pages=(), dark=False):
    s = page_wait.Seen()
    s.fields, s.pages, s.dark = list(fields), set(pages), dark
    return s


def ask(look, browser=True, title="Posta"):
    try:
        return page_wait.fields(1, look, lambda: title, browser)
    except page_wait.Incomplete:
        return "no picture"


def test_a_program_that_shows_no_pages_is_believed_at_once(clock):
    assert ask(lambda: seen([A]), browser=False) == [A] and clock.now == 0


@pytest.mark.parametrize("moment, expected", [(0.3, [A]), (3.5, [A]), (30, "no picture")])
def test_a_browser_is_believed_when_its_page_is_there(clock, moment, expected):
    assert ask(lambda: seen([A], ["page"]) if clock.now >= moment else seen()) == expected


def test_a_browser_without_a_page_is_never_taken_for_ready(clock):
    for __ in range(3):
        assert ask(lambda: seen()) == "no picture"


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
