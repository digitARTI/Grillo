# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""How a command is said before it is confirmed: two different ones never sound the same."""

import itertools
import re
import unicodedata

import pytest

from grillo import spelling_code, tools

ALIKE = ["cat a > b", "cat a >> b", "cat a | b", "cat a < b", "cat a b", "cat a; b", "cat a & b", "cat a && b", "cat a\nb", "cat a\tb",
         "cat 'a b'", 'cat "a b"', "cat `a b`", "cat $(a b)", "cat (a b)", "cat {a b}", "cat [a b]", "cat \u2019a b\u2019", "cat \u201ca b\u201d",
         "cat a\\ b", "cat a -b", "cat a-b", "cat /a b", "cat / a b", "cat ~/a b", "cat ~ /a b", "cat .a b", "cat . a b", "cat a. b",
         "cat a 2> b", "cat a2> b", "cat a  b", "cat #a b", "cat !a b", "cat a=b", "cat a ? b", "cat a? b",
         "rm foto*", "rm foto *", "rm *foto", "rm * foto", "rm foto 2", "rm foto2"]


def _ear(text):
    """What is left to who listens: the words."""
    return re.findall(r"\w+", text.lower())


def test_two_commands_never_sound_the_same(language):
    for a, b in itertools.combinations(ALIKE, 2):
        assert _ear(spelling_code.aloud(a)) != _ear(spelling_code.aloud(b)), (a, b)


@pytest.mark.parametrize("command", ALIKE)
def test_no_sign_is_left_to_the_voice(language, command):
    assert re.fullmatch(r"[\w ]+", spelling_code.aloud(command).replace("-", " ")) and "_" not in spelling_code.aloud(command)


def test_the_words_stay_words(language):
    assert spelling_code.aloud("say ciao 12") == "say ciao space 12".replace("space", spelling_code.aloud(" "))


# Letters that a voice skips, or reads like one of ours: h and b with a stroke, hv, Cyrillic a, em, en, es, Greek omicron,
# the Kelvin sign, a wide a, an Arabic digit, the Turkish i without the dot.
LOOKALIKES = "ħĥƕȟƀƃɓамнсο\u212a\uff41\u0661ıꜱ"


@pytest.mark.parametrize("c", LOOKALIKES)
def test_a_letter_of_another_alphabet_is_named(language, c):
    said = spelling_code.aloud(f"curl ban{c}a")
    assert said.isascii() and c not in said and _ear(said) != _ear(spelling_code.aloud("curl bana"))
    assert len(_ear(said)) > 4   # its name, not a letter in its place


def test_every_letter_is_of_the_alphabet_or_named(language):
    """All the letters and digits of Unicode: what is left as it is can only be of Grillo's language."""
    ours = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
    ours |= set("àèéìòùÀÈÉÌÒÙ") if language == "it" else set()
    for c in map(chr, range(0x80, 0x32000)):
        if unicodedata.category(c)[0] in "LN":
            said = spelling_code.aloud(f"a{c}a")
            assert set(said) - {" ", "-"} <= ours and said != "aa", c


def test_an_accent_that_changes_the_command_is_said(language):
    words = ["perche", "perché", "perchè", "pèrche", "città", "citta", "papà", "pàpa", "papa"]
    said = [spelling_code.aloud(f"rm {w}") for w in words]
    unaccented = [_ear(unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode()) for s in said]
    assert all(a != b for (x, a), (y, b) in itertools.combinations(zip(words, unaccented), 2)
               if {x, y} not in ({"perchè", "pèrche"}, {"papà", "pàpa"}))   # the same letters: the word itself tells them
    assert len({tuple(_ear(s)) for s in said}) == len(words)
    if language == "it":
        assert said[1] == "rm perché con e accento acuto"
    assert spelling_code.aloud("perche\u0301") == spelling_code.aloud("perché")


def test_the_question_and_what_is_said(language, monkeypatch):
    monkeypatch.setattr(tools, "HEARD_WHOLE", {"run_shell", "run_powershell"})   # switched on: nothing else is needed
    args = {"command": "dir > a"}
    written, said = tools.describe_call("run_powershell", args), tools.describe_aloud("run_powershell", args)
    assert written.endswith("dir > a") and said.endswith(spelling_code.aloud("dir > a")) and said.split()[0] == written.split()[0]


def test_on_windows_nothing_changes():
    assert tools.HEARD_WHOLE == {"run_shell"} and tools.describe_aloud("run_powershell", {"command": "dir > a"}) == ""
