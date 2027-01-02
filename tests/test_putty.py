# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""PuTTY: a letter is said only when its cell shows it, and no sign that covers a password is taken for a letter. The
letters are made up."""

import time

import pytest

from grillo import glyphs_windows, putty

START = putty.Cursor(70, 32, 7, 16)


class Screen:
    """One row of cells: type() gives the keys, write() what the server sends."""

    def __init__(self):
        self.cells, self.at, self.now = {}, START, 100.0
        self.letters = putty.Letters(lambda ch, at: self.cells.get(at.left, " ") == ch)
        self.look()

    def look(self, seconds=0.01):
        self.now += seconds
        return [("-" if gone else "") + ch for gone, ch, _t in self.letters.look(self.at, self.now)]

    def type(self, keys):
        for c in keys:
            self.now += 0.001
            self.letters.press("" if c == "\b" else c, self.now)

    def write(self, text):
        for c in text:
            if c == "\b":
                self.at = self.at._replace(left=self.at.left - 7)
                self.cells.pop(self.at.left, None)
            else:
                self.cells[self.at.left] = c
                self.at = self.at._replace(left=self.at.left + 7)
        return self.look()


def one_by_one(s, keys, shown):
    out = []
    for k, c in zip(keys, shown):
        s.type(k)
        out += s.write(c)
        for _i in range(20):
            out += s.look()
    return out


def test_a_letter_is_said_when_it_appears():
    s = Screen()
    s.type("l")
    assert s.look() == []
    assert s.write("l") == ["l"]


def test_letters_in_a_hurry():
    s = Screen()
    s.type("dir")
    assert s.write("d") + s.write("ir") == ["d", "i", "r"]


def test_a_password_without_echo_is_never_said():
    s = Screen()
    s.type("pkz")
    assert [x for _i in range(100) for x in s.look()] == [] and not s.letters.waiting


@pytest.mark.parametrize("cover", sorted(putty.COVERS))
@pytest.mark.parametrize("secret", ["pkz", "xxk", "X0o", "**k", ".-x", "  k", "a*b"])
def test_a_cover_is_never_said(cover, secret):
    """Not even when a letter of the password is the sign that covers it."""
    if cover in secret and len(set(secret)) == 1:
        return
    assert one_by_one(Screen(), secret, cover * len(secret)) == []
    s = Screen()
    s.type(secret)
    assert s.write(cover * len(secret)) + [x for _i in range(80) for x in s.look()] == []


def test_what_could_be_a_cover_waits_for_a_letter_that_could_not():
    s = Screen()
    assert one_by_one(s, "xc", "xc") == ["x", "c"]
    assert one_by_one(s, " -x", " -x") == [" ", "-", "x"]
    s.letters.other()     # Return
    assert one_by_one(s, ".", ".") == []


def test_backspace_says_only_what_was_said():
    s = Screen()
    one_by_one(s, "ab", "ab")
    s.type("\b")
    assert s.write("\b") == ["-b"]
    s.letters.other()
    s.type("k")
    s.write("*")
    for _i in range(20):
        s.look()
    s.type("\b")
    assert s.write("\b") == []


def test_a_program_that_writes_meanwhile():
    s = Screen()
    s.type("p")
    assert s.write("Permesso") == [] and not s.letters.waiting
    s.type("p")
    s.at = s.at._replace(top=48, left=0)
    assert s.look() == [] and not s.letters.waiting


def test_a_late_letter_is_not_given_to_a_later_key():
    s = Screen()
    s.type("a")
    for _i in range(60):
        s.look()
    s.type("a")
    s.write("a")          # that of the first
    s.type("b")
    assert "b" not in s.write("a")


def test_what_waits_is_forgotten_by_itself():
    letters = putty.Letters(lambda ch, at: False)
    letters.look(START, time.perf_counter())
    letters.press("k", time.perf_counter())
    time.sleep(putty.LIMIT + 0.2)
    assert not letters.waiting and "k" not in repr(letters._held)


def test_a_cell_is_compared_whatever_its_colors():
    numpy = pytest.importorskip("numpy")
    ink = numpy.zeros((16, 7), float)
    ink[3:12, 2:4] = 1
    ink[3:12, 4] = 0.5

    def painted(back, front):
        b, f = numpy.array(back, float), numpy.array(front, float)
        return (b + (f - b) * ink[:, :, None]).round().astype(numpy.uint8)

    for back, front in (((0, 0, 0), (187, 187, 187)), ((255, 255, 255), (0, 0, 0)), ((54, 43, 0), (150, 148, 131))):
        cell = painted(back, front)
        assert glyphs_windows.colors(cell) == (back, front)
        assert glyphs_windows.alike(glyphs_windows.cover(cell, back), ink) > 0.97
    assert glyphs_windows.cover(painted((9, 9, 9), (9, 9, 9)), (9, 9, 9)) is None


def test_in_doubt_between_a_letter_and_a_cover_it_is_silent():
    numpy = pytest.importorskip("numpy")
    a = numpy.zeros((4, 4))
    a[1:3] = 1
    other = numpy.ones((4, 4)) - a
    assert glyphs_windows.judge(a, "k", lambda f, s: a if s == "k" else other, [1]) == (True, 1)
    assert glyphs_windows.judge(a, "k", lambda f, s: a, [1])[0] is False
    assert glyphs_windows.judge(a, "k", lambda f, s: other, [1]) == (False, None)


def test_only_the_terminal_of_putty_has_the_module():
    from grillo.app_modules.putty import PuttyModule

    m = PuttyModule(None)
    assert m.applies_to({"classe": "PuTTY"}) and not m.applies_to({"classe": "PuTTYConfigBox"})
    assert not m.applies_to({"classe": "#32770"})
