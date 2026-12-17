# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Spelling: what to say, piece by piece, to spell a text letter by letter (pure, no speech here).

The data (letter names, accented letters, the word for capitals, the phonetic alphabets) are in
risorse/spelling/<language>.json. The language is Grillo's (general.language), not the voice's.
"""

import json
import unicodedata
from collections.abc import Mapping
from functools import cache
from pathlib import Path

from .i18n import _

DATA = Path(__file__).parent / "risorse" / "spelling"
ALPHABETS: tuple[str, ...] = ("traditional", "singers", "footballers", "politicians")
MAX_LENGTH = 500  # characters spelled at most in one go

_ZWJ = "‍"


@cache
def load(code: str) -> dict:
    """The parsed data of a language (English if there is none for it)."""
    f = DATA / f"{code}.json"
    if not f.exists():
        f = DATA / "en.json"
    return json.loads(f.read_text(encoding="utf-8"))


def _extends(c: str) -> bool:
    """True when c attaches to the character before it."""
    o = ord(c)
    return (unicodedata.combining(c) != 0 or 0xFE00 <= o <= 0xFE0F or 0x1F3FB <= o <= 0x1F3FF
            or unicodedata.category(c) in ("Me", "Mn", "Mc"))


def _regional(c: str) -> bool:
    return 0x1F1E6 <= ord(c) <= 0x1F1FF


def graphemes(text: str) -> list[str]:
    """The user-perceived characters: a base one plus combining marks, variation selectors, skin tones,
    ZWJ sequences, pairs of regional indicators (flags), and "\r\n" (one new line)."""
    out: list[str] = []
    join = False  # the previous character was a ZWJ: this one belongs to the same sequence
    for c in text:
        if out and (join or _extends(c) or c == _ZWJ or (c == "\n" and out[-1] == "\r")
                    or (_regional(c) and len(out[-1]) == 1 and _regional(out[-1]))):
            out[-1] += c
        else:
            out.append(c)
        join = c == _ZWJ
    return out


def _alphabet(data: dict, key: str) -> dict[str, str]:
    alphabets = data["alphabets"]
    return alphabets.get(key) or alphabets[data["default"]]


def _marked_name(c: str, data: dict) -> str | None:
    """"n tilde" for a letter with one accent or mark that has no name of its own in the table; None if it is not one."""
    base, mark = (unicodedata.normalize("NFD", c) + "  ")[:2]
    template = data["marks"].get(mark)
    if template is None or base not in data["letters"] or len(unicodedata.normalize("NFD", c)) != 2:
        return None
    return template.format(letter=base, name=data["letters"][base])


def _capital_parts(data: dict) -> tuple[str, bool]:
    """The word for capitals and whether it goes before the letter's name."""
    template: str = data["capital"]
    word = template.replace("{letter}", "").strip()
    return word, not template.startswith("{letter}")


def pieces_marked(text: str, language: str, phonetic: bool, alphabet: str,
                  symbols: Mapping[str, str]) -> list[tuple[str, bool]]:
    """Like pieces(), each with True when it is the first piece of a capital letter (for the beep, which so
    comes before "capital" in English and before the letter's name in Italian). A single character is
    spelled even when it is a space; a longer text loses its trailing spaces."""
    data = load(language)
    if len(graphemes(text)) > 1:
        text = text.rstrip()
    if not text:
        return [(_("empty"), False)]
    words = _alphabet(data, alphabet) if phonetic else {}
    capital, capital_first = _capital_parts(data)
    out: list[tuple[str, bool]] = []
    for g in graphemes(text):
        g = unicodedata.normalize("NFC", g)
        low = g.lower()
        name = data["letters"].get(low)
        if name is not None:
            name = words.get(low, name)
        else:
            name = data["accented"].get(low) or _marked_name(low, data)
        if name is not None:
            if low != g:
                if capital_first:
                    out += [(capital, True), (name, False)]
                else:
                    out += [(name, True), (capital, False)]
            else:
                out.append((name, False))
        elif g.isdecimal() and len(g) == 1:
            out.append((str(unicodedata.decimal(g)), False))
        elif g in symbols:
            out.append((symbols[g], False))
        else:
            try:
                out.append((unicodedata.name(g[0]).lower(), False))  # several code points: the base's name
            except ValueError:
                out.append((_("symbol"), False))
    return out


def pieces(text: str, language: str, phonetic: bool, alphabet: str, symbols: Mapping[str, str]) -> list[str]:
    """The phrases to say to spell text: one or two per grapheme."""
    return [p for p, _marked in pieces_marked(text, language, phonetic, alphabet, symbols)]


def all_pieces(language: str, alphabet: str, symbols: Mapping[str, str]) -> list[str]:
    """Every piece pieces() can give (to synthesize them in advance)."""
    data = load(language)
    capital, _first = _capital_parts(data)
    every = [_("empty"), _("symbol"), capital, *data["letters"].values(), *data["accented"].values(),
             *"0123456789", *symbols.values(), *_alphabet(data, alphabet).values()]
    return list(dict.fromkeys(p for p in every if p))


def character_code(c: str) -> str:
    return _("{decimal}, hexadecimal {hex}").format(decimal=ord(c), hex=f"{ord(c):X}")


def mode(presses: int, spell_first: bool, phonetic_second: bool) -> str:
    """What the nth press does: "read", "spell" or "phonetic"."""
    steps = ["read", "spell", "phonetic"]
    if spell_first:
        steps.remove("read")
    if phonetic_second:
        steps.remove("spell")
    return steps[min(max(presses, 1), len(steps)) - 1]


def character_mode(presses: int) -> str:
    """The same for a single character, which is already spelled: "read", "phonetic" or "code"."""
    return ("read", "phonetic", "code")[min(max(presses, 1), 3) - 1]


class PressCounter:
    """Counts the presses in a row of the same command within a time window."""

    def __init__(self) -> None:
        self._method = ""
        self._last = 0.0
        self._count = 0

    def press(self, method: str, t: float, window_s: float) -> int:
        if method != self._method or t - self._last > window_s:
            self._count = 1
        else:
            self._count += 1
        self._method, self._last = method, t
        return self._count


def alphabet_name(key: str) -> str:
    """The label of an alphabet, for the choices."""
    return {
        "traditional": _("Traditional"),
        "singers": _("Singers"),
        "footballers": _("Footballers"),
        "politicians": _("Politicians of the First Republic"),
    }.get(key, "NATO" if key == "nato" else key)
