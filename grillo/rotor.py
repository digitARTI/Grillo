# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The rotor logic: which modes are valid in each context and how to turn between them.

The actions of the modes are not here: the reader attaches them by `key`.
"""

from dataclasses import dataclass
from typing import Literal

from .i18n import _

Context = Literal["web", "testo", "altro"]

_ALL = frozenset({"web", "testo", "altro"})


def _names() -> dict[str, str]:
    """How each mode is said, in the current language (the keys stay in Italian, they are internal)."""
    return {"titoli": _("Headings"), "collegamenti": _("Links"), "campi": _("Fields"),
            "pulsanti": _("Buttons"), "riferimenti": _("Landmarks"), "caratteri": _("Characters"),
            "parole": _("Words"), "righe": _("Lines"), "velocita": _("Rate"), "volume": _("Volume"),
            "eco_caratteri": _("Character echo"), "eco_parole": _("Word echo")}


@dataclass(frozen=True)
class Mode:
    key: str
    contexts: frozenset[str]
    setting: bool = False

    @property
    def name(self) -> str:
        """The name said aloud: translated at the moment, not when the module is imported."""
        return _names()[self.key]


MODES: list[Mode] = [
    Mode("titoli", frozenset({"web"})),
    Mode("collegamenti", frozenset({"web"})),
    Mode("campi", frozenset({"web"})),
    Mode("pulsanti", frozenset({"web"})),
    Mode("riferimenti", frozenset({"web"})),
    Mode("caratteri", frozenset({"web", "testo"})),
    Mode("parole", frozenset({"web", "testo"})),
    Mode("righe", frozenset({"testo"})),
    Mode("velocita", _ALL, True),
    Mode("volume", _ALL, True),
    Mode("eco_caratteri", _ALL, True),
    Mode("eco_parole", _ALL, True),
]


class Rotor:
    def __init__(self, modes: list[Mode] = MODES):
        self._modes = list(modes)
        self._context: Context = "altro"
        self._chosen: Mode | None = None
        self._remembered: dict[str, Mode] = {}
        # Contexts where the user turned the rotor in person (and not as a fallback).
        self._rotated: set[str] = set()
        self._fallback = False

    def context(self, c: Context) -> None:
        """Enters a context: a setting stays if it is valid, any other mode goes back to the one remembered for this
        context (the modes of the page and of the text do not carry over, even those valid in both)."""
        self._context = c
        valid = self.valid()
        if self._chosen in valid and not self._fallback and self._chosen.contexts == _ALL:
            self._remembered[c] = self._chosen
            return
        remembered = self._remembered.get(c)
        if remembered in valid:
            self._chosen = remembered
            self._fallback = c not in self._rotated and self._chosen.contexts == _ALL
        else:
            self._chosen = valid[0]
            self._remembered[c] = self._chosen
            self._fallback = self._chosen.contexts == _ALL
        self._remembered[c] = self._chosen

    def valid(self) -> list[Mode]:
        return [m for m in self._modes if self._context in m.contexts]

    def chosen(self) -> Mode:
        if self._chosen is None:
            self._chosen = self.valid()[0]
            self._remembered[self._context] = self._chosen
        return self._chosen

    def run(self, step: int) -> Mode:
        valid = self.valid()
        i = valid.index(self.chosen())
        self._chosen = valid[(i + step) % len(valid)]
        self._remembered[self._context] = self._chosen
        self._rotated.add(self._context)
        self._fallback = False
        return self._chosen
