# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""PuTTY, on Windows: what is typed is never echoed, so a password is not read aloud. It gives no text at all: only
where its cursor is, which moves in the same way for a letter and for the star that covers it. Comparing the picture of
the cell was tried and left: with some fonts a covering sign looks like another letter."""

from . import Module

WINDOW = "PuTTY"    # the class of its terminal; that of its settings only begins like this


class PuttyModule(Module):
    name = "putty"

    def applies_to(self, d: dict) -> bool:
        return d.get("classe") == WINDOW

    def typed(self, vk: int, character: str, t: float) -> bool:
        return bool(character) or vk == 0x08
