# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""grillo/echo.py: a key typed in a terminal is echoed only when its character has appeared. The letters are made up."""

import pytest

from grillo import echo


class Screen:
    """A screen with its cursor at the end; type() gives the keys, write() is what the programs show."""

    def __init__(self, text="casa$ "):
        self.echo, self.text, self.now = echo.Echo(), text, 100.0
        self.look()

    def look(self, seconds=0.0):
        self.now += seconds
        begin = self.echo.start(len(self.text))
        return [(kind, ch) for kind, ch, _t in self.echo.look(begin, self.text[begin:], self.now)]

    def type(self, keys):
        """\\n Return, \\b Backspace."""
        for c in keys:
            self.now += 0.001
            kind = {"\n": echo.RETURN, "\b": echo.DELETE}.get(c, echo.LETTER)
            self.echo.press(kind, c if kind == echo.LETTER else "", self.now)

    def write(self, text, seconds=0.004):
        self.text += text
        return self.look(seconds)

    def wait(self, seconds=1.0):
        out = []
        for _i in range(round(seconds / 0.01)):
            out += self.look(0.01)
        return out


def letters(s):
    return [("letter", c) for c in s]


def empty(e):
    """Nothing of what was typed is left anywhere in it."""
    return not e.waiting and not any(ch in repr(vars(e)) for ch in "pqz")


def test_a_letter_is_told_when_it_appears():
    s = Screen()
    s.type("p")
    assert s.look(0.004) == []
    assert s.write("p") == letters("p")
    assert s.wait() == []


def test_a_letter_that_does_not_appear_is_forgotten():
    s = Screen("Domanda: ")
    s.type("pqz")
    assert s.wait() == [] and empty(s.echo)
    s.type("\n")
    assert s.write("\nbenvenuto\ncasa$ ") == [("end", "")]
    s.type("a")
    assert s.write("a") == letters("a")


def test_a_letter_is_forgotten_even_if_nobody_looks():
    """The thread that looks can be held by a program that does not answer."""
    import time

    e = echo.Echo()
    now = time.perf_counter()
    e.look(0, "Domanda: ", now)
    for c in "pqz":
        e.press(echo.LETTER, c, now)
    assert e.waiting
    time.sleep(echo.LIMIT + 0.3)
    assert empty(e)


def test_letters_typed_fast_are_told_in_order_and_none_waits_longer():
    s = Screen()
    s.type("pqz")
    assert s.write("p") == letters("p")
    s.type("a")
    assert s.write("qz") == letters("qz")
    assert s.write("a") == letters("a")
    s = Screen()   # a connection a quarter of a second slow: always some are waiting, each is told as it comes
    typed = "il gatto sale piano sul tetto di casa mia"
    for i, c in enumerate(typed):
        s.type(c)
        if i >= 3:
            assert s.write(typed[i - 3], 0.08) == letters(typed[i - 3])
    for c in typed[-3:]:
        assert s.write(c, 0.08) == letters(c)


def test_a_letter_already_there_when_its_key_is_heard():
    """The reader can hear the key after the screen has been looked at."""
    s = Screen()
    before = s.now
    s.write("p")
    s.echo.press(echo.LETTER, "p", before + 0.001)
    assert s.look(0.004) == letters("p")


def test_stars_in_place_of_the_letters():
    s = Screen("Domanda: ")
    s.type("p")
    assert s.write("*") == []
    assert s.wait(0.1) == [] and empty(s.echo)
    s.type("q")
    assert s.write("*") == [] and s.wait() == []


def test_what_a_program_writes_is_not_taken_for_a_letter():
    s = Screen("Domanda: ")
    s.type("pq")
    assert s.write("\nattendi: tempo scaduto") == [] and s.wait() == []
    s = Screen("Domanda: ")   # typed, with Return, and the output starts with the same letter
    s.type("p\n")
    assert s.write("\npronto\n") == []
    assert s.wait() == [("end", "")]


def test_backspace_is_told_when_the_character_goes():
    s = Screen("casa$ ls")
    s.type("\b")
    assert s.look(0.004) == []
    s.text = s.text[:-1]
    assert s.look(0.004) == [("deleted", "s")]
    s.type("\b")   # nothing to delete: a bell
    assert s.wait() == []
    s = Screen("Domanda: ")
    s.type("pq\b")
    assert s.wait() == [] and empty(s.echo)


def test_a_letter_and_its_backspace_before_anyone_looks():
    s = Screen()
    s.type("pq\bz")
    assert s.write("pz") == letters("pz")


def test_return_right_after_the_letters():
    s = Screen()
    s.type("ls\n")
    assert s.write("ls\na\nb\ncasa$ ") == [*letters("ls"), ("end", "")]
    s.type("p")
    assert s.write("p") == letters("p")


def test_letters_typed_before_the_question_are_known_but_not_said():
    s = Screen("casa$ crea\n")
    s.type("mario\nluigi\ndux\be\n")
    s.write("Nome: mario\nAltro: luigi\ndue\nfatto\n")
    got = s.wait(0.1)
    assert "".join({"end": "\n"}.get(kind, ch) for kind, ch in got) == "mario\nluigi\ndue\n"
    assert {kind for kind, _ch in got} == {"hidden", "end"}


def test_after_a_completion_it_starts_again():
    s = Screen()
    s.type("c")
    assert s.write("c") == letters("c")
    s.echo.other()    # Tab
    assert s.write("artella") == []
    s.type("/")
    assert s.write("/") == letters("/")


def test_another_key_forgets_what_was_waiting():
    s = Screen()
    s.type("pqz")
    s.echo.other()
    assert empty(s.echo) and s.write("pqz") == []


def test_a_row_that_ends():
    """A full-screen program goes to the next row with a line break, screen too."""
    s = Screen("x" * 79)
    s.type("pq")
    assert s.write("p\nq") == letters("pq")


def test_a_letter_in_the_middle_of_a_line():
    s = Screen("casa$ l")    # only what is before the cursor is looked at
    s.type("p")
    assert s.write("p") == letters("p")


def test_a_screen_redrawn_half_way():
    s = Screen("casa$ l")
    s.type("s")
    s.text = "casa$ "       # a shell that colours the command writes it again
    assert s.look(0.004) == []
    s.text = "casa$ ls"
    assert s.look(0.004) == letters("s")


def test_characters_of_two_units():
    s = Screen()
    s.echo.press(echo.LETTER, "\ud83d\ude00", s.now)
    assert s.write("\ud83d\ude00") == [("letter", "\ud83d\ude00")]
    s.type("\b")
    s.text = s.text[:-2]
    assert s.look(0.004) == [("deleted", "\ud83d\ude00")]


@pytest.mark.parametrize("seed", range(40))
def test_whatever_the_moments_the_letters_are_told_once_and_in_order(seed):
    import random

    chance = random.Random(seed)
    s, late, told, typed = Screen(), [], [], ""
    for _i in range(200):
        if chance.random() < 0.3:
            c = chance.choice("abc de")
            typed += c
            s.type(c)
            late.append(c)
        out = ""
        while late and (len(late) > 4 or chance.random() < 0.5):
            out += late.pop(0)
        told += s.write(out, chance.choice([0.001, 0.004, 0.02]))
    told += s.write("".join(late))
    assert told == letters(typed)


@pytest.mark.parametrize("seed", range(40))
def test_whatever_the_moments_without_an_echo_nothing_is_told(seed):
    import random

    chance = random.Random(seed)
    s = Screen("Domanda: ")
    for _i in range(150):
        if chance.random() < 0.3:
            s.type(chance.choice("pqz\b"))
        if chance.random() < 0.03:
            s.type("\n")
            s.text += "\nAncora.\nDomanda: "
        assert [k for k in s.look(chance.choice([0.001, 0.02, 0.1])) if k[0] != "end"] == []
    assert [k for k in s.wait() if k[0] != "end"] == [] and empty(s.echo)


def test_a_star_in_the_place_of_a_letter_is_told_as_a_star_where_asked():
    """Read-Host -AsSecureString: what is told is what is on the screen, never the key."""
    s = Screen("Domanda: ")
    s.echo = echo.Echo(masks=True)
    s.look()
    s.type("p")
    assert s.write("*") == letters("*")
    s.type("qz")
    assert s.write("**") == letters("**") and empty(s.echo)
    s.type("\b")
    s.text = s.text[:-1]
    assert s.look(0.004) == [("deleted", "*")]


def test_more_stars_than_letters_tell_nothing():
    s = Screen("Domanda: ")
    s.echo = echo.Echo(masks=True)
    s.look()
    s.type("p")
    assert s.write("***") == [] and s.wait() == [] and empty(s.echo)


def test_a_star_that_was_typed_is_a_letter_as_the_others():
    s = Screen()
    s.echo = echo.Echo(masks=True)
    s.look()
    s.type("p*")
    assert s.write("p*") == letters("p*")


@pytest.mark.parametrize("length", [40, 70, 130])
def test_a_long_line_redrawn_half_way(length):
    """PSReadLine and zsh write the line again at each letter: the cursor is for a moment before what is compared."""
    line = "casa$ " + "x" * (length - 6)
    s = Screen(line)
    for c in "pq":
        s.type(c)
        s.text = "casa$ "
        assert s.look(0.004) == []
        line += c
        s.text = line
        assert s.look(0.004) == letters(c)
    s.type("z")
    s.text = "casa$ "
    assert s.wait(0.1) == [] and not s.echo.waiting and "z" not in repr(vars(s.echo))   # it stays so: not a redraw


def test_a_return_that_nobody_looks_for_does_not_wait_for_ever():
    """A console that is not followed: whoever looks does so all the time while something is waiting."""
    import time

    e = echo.Echo()
    now = time.perf_counter()
    e.look(0, "casa$ ", now)
    e.press(echo.LETTER, "p", now)
    e.press(echo.RETURN, "", now)
    time.sleep(echo.LIMIT + 0.3)
    assert empty(e)
    assert e.look(0, "casa$ ", time.perf_counter()) == [(echo.END, "", now)]   # known all the same, once
    assert e.look(0, "casa$ ", time.perf_counter()) == []
    for _i in range(100):
        e.press(echo.RETURN, "", now)
    e.forget()
    assert e.look(0, "casa$ ", time.perf_counter()) == []


def test_a_letter_with_an_accent_made_with_two_keys():
    """On Windows the key after the accent is heard as the letter alone."""
    s = Screen("casa$ perch")
    s.echo.other()
    s.type("e")
    assert s.write("é") == letters("é")
    s.echo.other()
    s.type("er")
    assert s.write("ér") == letters("ér")


@pytest.mark.parametrize("typed, shown", [("p", "é"), ("e", "É"), ("e", "éa"), ("é", "e"), ("pe", "é"), ("\b", "é")])
def test_another_letter_with_an_accent_is_not_the_one_typed(typed, shown):
    s = Screen("Domanda: ")
    s.type(typed)
    assert s.write(shown) == [] and s.wait() == [] and empty(s.echo)


def test_a_letter_is_forgotten_after_the_limit_and_not_after_twice_it():
    """The timer of the first letter found the second one still young, and started again for the whole limit."""
    import time

    e = echo.Echo()
    now = time.perf_counter()
    e.press(echo.LETTER, "a", now - echo.LIMIT)
    e.press(echo.LETTER, "b", now + 0.05)
    end = now + echo.LIMIT + 0.3
    while e.waiting and time.perf_counter() < end:
        time.sleep(0.01)
    assert not e.waiting


def test_a_screen_that_comes_late_can_ask_for_more_time():
    s = Screen()
    s.echo = echo.Echo(limit=1.6, still=1.2)
    s.look()
    s.type("a")
    assert s.wait(1.4) == []
    assert s.write("a") == [(echo.LETTER, "a")]
    s.type("b")
    assert s.wait(2) == [] and not s.echo.waiting
