# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Version numbers said well: "Grillo 0.2.19" becomes, in Italian, "Grillo zero punto 2 punto 19".

Some Windows voices look for dates by themselves: one said "zero febbraio" for the "0.2" of "0.2.19", at every notice of
an update. Here the dots between the numbers become words before the voice gets them, and a zero in front is a word too
("22.04.3": "22 punto zero 4 punto 3"), so that no voice finds a date. On the screen and in braille nothing changes.

It comes after dates.py: what is a date or a time (12.03.24, 3.12.2024, "alle 10.15.22") is already in words. Then:
- three or more numbers joined by dots are a version, or an address of the network (192.168.1.1), which has the same
  form, runs the same risk ("10.0.0.2") and is said with its dots anyway;
- what can be a date in some country (23.12.2026 in an English text, 12.03.24 in a page of another language) stays as
  dates.py left it, unless a word says it is a version;
- groups of three digits (1.234.567) are a number with its thousands: it stays;
- two numbers (0.2, 10.30) are a decimal number, a price or a time, which every voice has its own way to say: they are a
  version only after a word that says so ("versione 0.2") or a "v" (v0.2).
"""

import re
from functools import lru_cache

from .languages import LanguageProfile, profile

_DATE = re.compile(r"(?P<y>[0-9]{4})\.(?P<a>[0-9]{1,2})\.(?P<b>[0-9]{1,2})"
                   r"|(?P<a2>[0-9]{1,2})\.(?P<b2>[0-9]{1,2})\.(?P<y2>[0-9]{4}|[0-9]{2})")
_THOUSANDS = re.compile(r"[1-9][0-9]{0,2}(?:\.[0-9]{3})+")


@lru_cache(maxsize=4)
def _pattern(language: str) -> re.Pattern:
    words = "|".join(map(re.escape, profile(language).version_words))
    return re.compile(rf"""
        (?<![0-9])(?<![0-9][.,:/])
        (?:(?P<said>(?<!\w)(?i:{words})\s{{1,3}}) | (?P<v>(?<!\w)[vV]))?
        (?P<number>[0-9]+(?:\.[0-9]+)+)
        (?P<letter>(?=[^\W\d_]))?
    """, re.X)


def _maybe_date(number: str) -> bool:
    """A day and a month, in one order or the other, with a year; the forms are those of dates.py (3.12.10: a version)."""
    m = _DATE.fullmatch(number)
    if not m:
        return False
    a, b, year = (m["a"], m["b"], m["y"]) if m["y"] else (m["a2"], m["b2"], m["y2"])
    if len(year) == 2 and len(a + b) < 4 and "0" not in (a[0], b[0]):
        return False
    low, high = sorted((int(a), int(b)))
    return 1 <= low <= 12 and high <= 31


def _group(digits: str, zero: str) -> str:
    """"04" -> "zero 4", "0" -> "zero", "10" -> "10"."""
    rest = digits.lstrip("0")
    return " ".join([zero] * (len(digits) - len(rest)) + ([rest] if rest else []))


def words(number: str, point: str, zero: str) -> str:
    """The numbers of "0.2.19", with the word for the dot between them."""
    return f" {point} ".join(_group(digits, zero) for digits in number.split("."))


def normalize(text: str, language: str | None = None) -> str:
    """The text with the version numbers in words; the rest does not change. In Grillo's language, or in the one given
    ("it", "en"); in one Grillo does not have words for, the text stays as it is."""
    if "." not in text:
        return text
    try:
        p: LanguageProfile = profile(language)
    except ValueError:
        return text

    def said(m: re.Match) -> str:
        number, announced = m["number"], m["said"] or m["v"]
        if not announced and (number.count(".") < 2 or _THOUSANDS.fullmatch(number) or _maybe_date(number)):
            return m.group()
        before = m["said"] or (f"{m['v']} " if m["v"] else "")
        return before + words(number, p.version_point, p.file_names.digits[0]) + (" " if m["letter"] is not None else "")

    return _pattern(p.code).sub(said, text)
