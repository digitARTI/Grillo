# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What Grillo says in each of its two languages: no Italian for who uses English, no English for who uses Italian."""

from pathlib import Path

import pytest

from grillo import machine_policies, review, settings, spelling

ROOT = Path(__file__).resolve().parent.parent
WINDOW = (0, 0, 1000, 1000)


def at(x: int, y: int) -> tuple[int, int, int, int]:
    return (x - 5, y - 5, x + 5, y + 5)


@pytest.mark.parametrize(("x", "y", "english", "italian"), [
    (50, 50, "top left", "in alto a sinistra"), (500, 50, "top", "in alto"), (950, 50, "top right", "in alto a destra"),
    (50, 500, "left", "a sinistra"), (500, 500, "center", "al centro"), (950, 500, "right", "a destra"),
    (50, 950, "bottom left", "in basso a sinistra"), (500, 950, "bottom", "in basso"),
    (950, 950, "bottom right", "in basso a destra"),
])
def test_the_place_in_the_window_is_in_grillos_language(language, x, y, english, italian):
    assert review.zone(at(x, y), WINDOW) == (italian if language == "it" else english)


def test_the_rotor_label_is_not_written_in_the_code():
    assert '"Rotore"' not in (ROOT / "grillo" / "ui" / "disc.py").read_text(encoding="utf-8").replace('"""', "")


def test_the_phonetic_alphabet_is_offered_only_where_there_is_a_choice(language):
    spec = settings.SCHEMA["reader.spelling_alphabet"]
    assert settings.offered(spec) is (language == "it")


def spelled(text: str, language: str) -> list[str]:
    return spelling.pieces(text, language, False, "traditional", {})


@pytest.mark.parametrize(("letter", "english", "italian"), [
    ("ò", "o grave", "o accento grave"), ("ñ", "n tilde", "enne con tilde"), ("ü", "u umlaut", "u con dieresi"),
    ("â", "a circumflex", "a accento circonflesso"), ("ç", "c cedilla", "ci con cediglia"),
    ("š", "s caron", "esse con pipetta"), ("å", "a ring", "a con anello"), ("ß", "sharp s", "esse tedesca"),
    ("ø", "o slash", "o barrata"), ("é", "e acute", "e accento acuto"),
])
def test_letters_with_a_mark_have_a_name_in_both_languages(letter, english, italian):
    assert spelled(letter, "en") == [english]
    assert spelled(letter, "it") == [italian]


def test_a_capital_letter_with_a_mark_says_it():
    assert spelled("Ñ", "en") == ["capital", "n tilde"]
    assert spelled("Ñ", "it") == ["enne con tilde", "maiuscola"]


def test_what_has_no_name_of_ours_keeps_the_unicode_one():
    assert spelled("ж", "it") == ["cyrillic small letter zhe"]
    assert spelled("ế", "en") == ["latin small letter e with circumflex and acute"]   # two marks


def test_the_reason_why_the_policies_do_not_count_is_translated_and_the_log_stays_english(language):
    e = machine_policies.Untrusted(settings.N_("{path} is a link"), path="C:\\x")
    assert str(e) == "C:\\x is a link"
    assert e.text() == ("C:\\x è un collegamento" if language == "it" else "C:\\x is a link")
