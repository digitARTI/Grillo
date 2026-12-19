# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Where the letters and the words of a text begin: the same on every system. A word is taken with the spaces after
it, as UI Automation does it."""

import re

from . import spelling

WORDS = re.compile(r"\w+[^\S\n]*|[^\w\s]+[^\S\n]*|\s+")


def char_starts(text: str) -> list[int]:
    """Where each character a person sees begins (an emoji with its skin tone is one), in Python characters."""
    out, at = [], 0
    for g in spelling.graphemes(text):
        out.append(at)
        at += len(g)
    return out


def word_starts(text: str) -> list[int]:
    """Where each word begins: the stretches of spaces are not words."""
    return [m.start() for m in WORDS.finditer(text) if not m.group().isspace()]
