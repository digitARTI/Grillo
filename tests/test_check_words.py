# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the part of tools/check_words.py that needs no voice."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

import check_words as p  # noqa: E402

VOICES = [{"written": "backup", "spoken": "becap"}, {"written": "cloud", "spoken": "claud"},
        {"written": "download", "spoken": "daunlod"}]


def test_arguments():
    assert p.arguments([]) == ("", False)
    assert p.arguments(["--elenco"]) == ("", True)
    assert p.arguments(["--da", "Cloud"]) == ("cloud", False)


def test_unknown_argument():
    with pytest.raises(SystemExit):
        p.arguments(["--boh"])


def test_from_where_resumes_from_the_word():
    assert p.index_from(VOICES, "") == 0
    assert p.index_from(VOICES, "cloud") == 1


def test_from_where_missing_word_resumes_from_the_next():
    assert p.index_from(VOICES, "c") == 1
    assert p.index_from(VOICES, "zzz") == 3


def test_list_prints_all_the_voices(capsys):
    assert p.main(["--elenco"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert "download -> daunlod" in lines
    assert len(lines) >= 500
