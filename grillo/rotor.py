# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""La logica del rotore: quali modi valgono in ogni contesto e come si gira tra loro.

Le azioni dei modi non stanno qui: il lettore le collega per `chiave`.
"""

from dataclasses import dataclass
from typing import Literal

from .i18n import _

Context = Literal["web", "testo", "altro"]

_ALL = frozenset({"web", "testo", "altro"})


def _names() -> dict[str, str]:
    """Come si dice ogni modo, nella lingua di adesso (le chiavi restano in italiano, sono interne)."""
    return {"titoli": _("Headings"), "collegamenti": _("Links"), "campi": _("Fields"),
            "pulsanti": _("Buttons"), "riferimenti": _("Landmarks"), "caratteri": _("Characters"),
            "parole": _("Words"), "righe": _("Lines"), "velocita": _("Speed"), "volume": _("Volume"),
            "eco_caratteri": _("Character echo"), "eco_parole": _("Word echo")}


@dataclass(frozen=True)
class Mode:
    key: str
    contexts: frozenset[str]
    setting: bool = False

    @property
    def name(self) -> str:
        """Il nome detto a voce: si traduce al momento, non quando il modulo viene importato."""
        return _names()[self.key]


MODES: list[Mode] = [
    Mode("titoli", frozenset({"web"})),
    Mode("collegamenti", frozenset({"web"})),
    Mode("campi", frozenset({"web"})),
    Mode("pulsanti", frozenset({"web"})),
    Mode("riferimenti", frozenset({"web"})),
    Mode("caratteri", frozenset({"testo"})),
    Mode("parole", frozenset({"testo"})),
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
        # Contesti in cui l'utente ha girato di persona (e non per ripiego).
        self._rotated: set[str] = set()
        self._fallback = False

    def context(self, c: Context) -> None:
        """Entra in un contesto: il modo scelto resta se vale, altrimenti si torna a quello ricordato."""
        self._context = c
        valid = self.valid()
        if self._chosen in valid and not self._fallback:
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
