# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""How a command is said before it is confirmed: two different ones never sound the same."""

import itertools
import re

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
    assert spelling_code.aloud("say ciao perché") == "say ciao perché"
    assert spelling_code.aloud("perche\u0301") == "perché"


def test_the_question_and_what_is_said(language, monkeypatch):
    monkeypatch.setattr(tools, "HEARD_WHOLE", {"run_shell", "run_powershell"})   # switched on: nothing else is needed
    args = {"command": "dir > a"}
    written, said = tools.describe_call("run_powershell", args), tools.describe_aloud("run_powershell", args)
    assert written.endswith("dir > a") and said.endswith(spelling_code.aloud("dir > a")) and said.split()[0] == written.split()[0]


def test_on_windows_nothing_changes():
    assert tools.HEARD_WHOLE == {"run_shell"} and tools.describe_aloud("run_powershell", {"command": "dir > a"}) == ""
