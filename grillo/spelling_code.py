# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""A command said so that two different ones never sound the same.

A voice skips the signs or turns them into pauses: «cat a > b», «cat a | b» and «cat a b» are one sentence to the ear, and
so are «rm foto*» and «rm foto *». Here every sign becomes its name, and a space is named where it can be lost: beside a
sign, a digit or another space.

A letter that is not of the alphabet of Grillo's language is named too: a voice may skip it, or read it like one of ours
(a Cyrillic «с» in an address). The accented letters of Italian stay in their word, and are named after it.
"""

import string
import unicodedata

from . import spelling
from .i18n import _, current_language
from .reader_text import _spelling_symbols

_PLAIN = frozenset(string.ascii_letters + string.digits)
_ACCENTED = {"it": frozenset("àèéìòùÀÈÉÌÒÙ")}


def _letter(c: str) -> bool:
    """A character that the voice of Grillo's language says as part of a word, or as a number."""
    return c in _PLAIN or c in _ACCENTED.get(current_language(), ())


def _letter_name(c: str) -> str:
    """"e acute", "acca con pipetta"; "" if our data have no name for it."""
    data, low = spelling.load(current_language()), c.lower()
    return data["accented"].get(low) or (spelling._marked_name(low, data) if len(low) == 1 else None) or ""


def _names(c: str, names: dict[str, str]) -> str:
    if name := names.get(c) if c.isascii() else "":
        return name
    # The others by the name Unicode gives them: a curved quote is not the one the shell knows.
    return f"{_('symbol')} {_letter_name(c) or unicodedata.name(c, f'U {ord(c):X}').lower()}"


def _composed(command: str) -> str:
    """The letters with their accents in one character. What Unicode calls the same as another character stays as it is:
    the Kelvin sign is not a K to the shell."""
    out, part = [], ""
    for c in command:
        if len(one := unicodedata.normalize("NFC", c)) == 1 and one != c:
            out += [unicodedata.normalize("NFC", part), c]
            part = ""
        else:
            part += c
    return "".join(out) + unicodedata.normalize("NFC", part)


def aloud(command: str) -> str:
    """The command with its signs in words, in Grillo's language."""
    command = _composed(command)
    names = _spelling_symbols()
    out, accents = [], []
    for i, c in enumerate(command):
        if _letter(c):
            out.append(c)
            if c not in _PLAIN:
                accents.append(_letter_name(c))
            if accents and not _letter(command[i + 1:i + 2] or " "):
                out.append(f" {_('with {letters}').format(letters=' '.join(accents))} ")
                accents = []
        elif c == " " and all(side and _letter(side) and not side.isdigit() for side in (command[i - 1:i], command[i + 1:i + 2])):
            out.append(" ")
        else:
            out.append(f" {_names(c, names)} ")
    return " ".join("".join(out).split())
