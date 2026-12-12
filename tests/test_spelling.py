# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The pure spelling module: graphemes, the pieces to say, press counting."""

import pytest

from grillo import i18n
from grillo.i18n import _
from grillo.spelling import (ALPHABETS, PressCounter, all_pieces, character_code, character_mode, graphemes,
                             load, mode, pieces, pieces_marked)


@pytest.fixture
def italian():
    i18n.set_language("it")
    yield


@pytest.fixture
def english():
    i18n.set_language("en")
    try:
        yield
    finally:
        i18n.set_language("it")


def test_graphemes_keep_composed_characters_together():
    assert graphemes("éa") == ["é", "a"]
    assert graphemes("👨‍👩‍👧x") == ["👨‍👩‍👧", "x"]
    assert graphemes("🇮🇹👍🏽") == ["🇮🇹", "👍🏽"]


def test_italian_pieces(italian):
    sym = {" ": "spazio", "@": "chiocciola"}
    assert pieces("Bè 1@ ", "it", False, "traditional", sym) == [
        "bi", "maiuscola", "e accento grave", "spazio", "1", "chiocciola"]
    assert pieces("ab", "it", True, "traditional", sym) == ["Ancona", "Bologna"]
    assert pieces("hk", "it", True, "singers", sym) == ["acca", "cappa"]  # absent: the letter's name
    assert pieces("", "it", False, "traditional", sym) == [_("empty")]


def test_decomposed_accent_is_the_same_as_composed(italian):
    assert pieces("é", "it", False, "traditional", {}) == pieces("é", "it", False, "traditional", {})


def test_english_is_nato_and_capital_first(english):
    assert pieces("Ab", "en", True, "traditional", {}) == ["capital", "Alfa", "Bravo"]


def test_marks_only_capital_letter_names(italian):
    assert pieces_marked("Ab", "it", False, "traditional", {}) == [("a", True), ("maiuscola", False), ("bi", False)]


def test_unknown_characters(italian):
    assert pieces("€", "it", False, "traditional", {}) == ["euro sign"]
    assert pieces("a", "it", False, "unknown", {}) == ["a"]


def test_alphabet_words_start_with_their_letter():
    for name in ALPHABETS:
        for letter, word in load("it")["alphabets"][name].items():
            assert word[0].lower() == letter


def test_all_pieces_cover_pieces(italian):
    sym = {" ": "spazio", "@": "chiocciola"}
    every = set(all_pieces("it", "traditional", sym))
    assert set(pieces("Bè 1@z", "it", True, "traditional", sym)) <= every
    assert set(pieces("Bè 1@z", "it", False, "traditional", sym)) <= every


def test_modes():
    assert [mode(n, False, False) for n in (1, 2, 3, 4)] == ["read", "spell", "phonetic", "phonetic"]
    assert [mode(n, True, False) for n in (1, 2, 3)] == ["spell", "phonetic", "phonetic"]
    assert [mode(n, False, True) for n in (1, 2, 3)] == ["read", "phonetic", "phonetic"]
    assert [character_mode(n) for n in (1, 2, 3, 4)] == ["read", "phonetic", "code", "code"]


def test_press_counter():
    c = PressCounter()
    assert [c.press("read_line", t, 0.5) for t in (0.0, 0.3, 0.6)] == [1, 2, 3]
    assert c.press("read_line", 1.7, 0.5) == 1
    assert c.press("read_title", 1.8, 0.5) == 1


def test_character_code():
    assert character_code("é") == _("{decimal}, hexadecimal {hex}").format(decimal=233, hex="E9")


def test_alphabet_name(italian):
    from grillo.spelling import alphabet_name
    assert alphabet_name("singers") == "Cantanti"
    assert alphabet_name("nato") == "NATO"


# --- final review fixes ----------------------------------------------------------------------------------------

def test_carriage_return_and_crlf_are_one_new_line(italian):
    assert graphemes("ab\r\ncd") == ["a", "b", "\r\n", "c", "d"]
    sym = {"\n": "a capo", "\r": "a capo", "\r\n": "a capo"}
    assert pieces("a\rb", "it", False, "traditional", sym) == ["a", "a capo", "bi"]
    assert pieces("ab\r\ncd", "it", False, "traditional", sym) == ["a", "bi", "a capo", "ci", "di"]


def test_a_single_space_is_spelled_not_empty(italian):
    assert pieces(" ", "it", False, "traditional", {" ": "spazio"}) == ["spazio"]
    assert pieces("a  ", "it", False, "traditional", {" ": "spazio"}) == ["a"]   # trailing spaces still dropped


def test_the_beep_goes_on_the_first_piece_of_a_capital(italian):
    assert pieces_marked("B", "it", False, "traditional", {})[:2] == [("bi", True), ("maiuscola", False)]


def test_the_beep_goes_before_the_word_capital_in_english(english):
    assert pieces_marked("Ab", "en", True, "traditional", {}) == [("capital", True), ("Alfa", False),
                                                                   ("Bravo", False)]


def test_a_grapheme_of_several_code_points_is_named_by_its_base(italian):
    assert pieces("👍🏽", "it", False, "traditional", {}) == ["thumbs up sign"]
