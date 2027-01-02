# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The real liblouis of nativo/liblouis, on Windows (liblouis.dll) and on macOS (liblouis.dylib)."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform not in ("win32", "darwin"), reason="serve Windows o macOS")


def test_liblouis_at_6_dots_puts_the_capital_sign_and_positions_match():
    from grillo.braille_translate import Louis

    t = Louis("it-it-comp6")
    assert t.version.startswith("3.")
    cells, since, a = t("Ciao")
    assert len(cells) == 5                    # the capital sign takes one more cell
    assert since == [0, 2, 3, 4]                 # the C comes after the sign
    assert a[0] == a[1] == 0 and a[2:] == [1, 2, 3]
    assert all(0 <= c <= 0x3F for c in cells)  # 6 dots: no dots 7 and 8


def test_liblouis_at_8_dots_is_one_character_one_cell_like_the_fallback_table():
    from grillo.braille_translate import Louis, table_8_dots

    t = Louis("it-it-comp8")
    text = "Grillo 2026, è già qui?"
    cells, since, a = t(text)
    assert cells == table_8_dots(text)[0]
    assert since == a == list(range(len(text)))


def test_liblouis_copes_with_characters_outside_the_basic_plane_and_empty_text():
    from grillo.braille_translate import Louis

    t = Louis("it-it-comp8")
    cells, since, _ = t("a\U0001F600b")
    assert len(since) == 3 and len(cells) >= 3
    assert t("") == ([], [], [])


# The cases of liblouis report #1783 (NVDA #18110): with 6 dots digits were written instead of a-j, with 8
# dots the letter after "h" vanished. Text -> cells -> text must come back equal, with the real liblouis.
ITALIAN_CASES = ["abcdefghij", "hai", "chiave", "(prova)", "è però più così perché città lunedì", "Ciao Mondo",
                 "perché?"]


@pytest.mark.parametrize("table", ["it-it-comp6", "it-it-comp8"])
@pytest.mark.parametrize("text", ITALIAN_CASES)
def test_liblouis_italian_round_trips(table, text):
    from grillo.braille_translate import Louis

    t = Louis(table)
    assert t.back(t(text)[0]) == text


@pytest.mark.parametrize("table", ["en-ueb-g1", "en-us-comp8"])
@pytest.mark.parametrize("text", ["abcdefghij", "Hello World", "the quick brown fox", "what's this?"])
def test_liblouis_english_loads_and_round_trips(table, text):
    from grillo.braille_translate import Louis, choose

    t = Louis(table)
    cells, since, _ = t(text)
    assert cells and len(since) == len(text)
    assert t.back(cells) == text
    assert isinstance(choose(table)[0], Louis)


@pytest.mark.parametrize("text", ITALIAN_CASES)
def test_writing_one_cell_at_a_time_ends_up_with_the_same_text(text):
    from grillo.braille_keys import Writing
    from grillo.braille_translate import Louis

    t = Louis("it-it-comp6")
    s, written = Writing(t.back), ""
    for word in text.split(" "):
        for c in t(word)[0]:
            delete, new = s.cell(c)
            written = written[:len(written) - delete] + new
        s.end()
        written += " "
    assert written.rstrip(" ") == text


def test_at_6_dots_a_symbol_with_an_accented_letter_cell_stays_a_symbol_at_word_start():
    from grillo.braille_translate import Louis

    t = Louis("it-it-comp6")
    assert t.back(t("[x] e /usr")[0]) == "[x] e /usr"
    assert t.back(t("città")[0]) == "città"
