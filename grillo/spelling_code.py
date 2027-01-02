# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""A command said so that two different ones never sound the same.

A voice skips the signs or turns them into pauses: «cat a > b», «cat a | b» and «cat a b» are one sentence to the ear, and
so are «rm foto*» and «rm foto *». Here every sign becomes its name, and a space is named where it can be lost: beside a
sign, a digit or another space.
"""

import unicodedata

from .i18n import _
from .reader_text import _spelling_symbols


def _letter(c: str) -> bool:
    """A character that every voice says as part of a word, or as a number."""
    return unicodedata.category(c) in ("Lu", "Ll", "Lt", "Lo", "Nd")


def _names(c: str, names: dict[str, str]) -> str:
    if name := names.get(c) if c.isascii() else "":
        return name
    # The others by the name Unicode gives them: a curved quote is not the one the shell knows.
    return f"{_('symbol')} {unicodedata.name(c, f'U {ord(c):X}').lower()}"


def aloud(command: str) -> str:
    """The command with its signs in words, in Grillo's language."""
    command = unicodedata.normalize("NFC", command)
    names = _spelling_symbols()
    out = []
    for i, c in enumerate(command):
        if _letter(c):
            out.append(c)
        elif c == " " and all(side and _letter(side) and not side.isdigit() for side in (command[i - 1:i], command[i + 1:i + 2])):
            out.append(" ")
        else:
            out.append(f" {_names(c, names)} ")
    return " ".join("".join(out).split())
