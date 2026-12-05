# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""La logica del rotore: quali modi valgono in ogni contesto e come si gira tra loro.

Le azioni dei modi non stanno qui: il lettore le collega per `chiave`.
"""

from dataclasses import dataclass
from typing import Literal

from .i18n import _

Contesto = Literal["web", "testo", "altro"]

_TUTTI = frozenset({"web", "testo", "altro"})


def _nomi() -> dict[str, str]:
    """Come si dice ogni modo, nella lingua di adesso (le chiavi restano in italiano, sono interne)."""
    return {"titoli": _("Headings"), "collegamenti": _("Links"), "campi": _("Fields"),
            "pulsanti": _("Buttons"), "riferimenti": _("Landmarks"), "caratteri": _("Characters"),
            "parole": _("Words"), "righe": _("Lines"), "velocita": _("Speed"), "volume": _("Volume"),
            "eco_caratteri": _("Character echo"), "eco_parole": _("Word echo")}


@dataclass(frozen=True)
class Modo:
    chiave: str
    contesti: frozenset[str]
    impostazione: bool = False

    @property
    def nome(self) -> str:
        """Il nome detto a voce: si traduce al momento, non quando il modulo viene importato."""
        return _nomi()[self.chiave]


MODI: list[Modo] = [
    Modo("titoli", frozenset({"web"})),
    Modo("collegamenti", frozenset({"web"})),
    Modo("campi", frozenset({"web"})),
    Modo("pulsanti", frozenset({"web"})),
    Modo("riferimenti", frozenset({"web"})),
    Modo("caratteri", frozenset({"testo"})),
    Modo("parole", frozenset({"testo"})),
    Modo("righe", frozenset({"testo"})),
    Modo("velocita", _TUTTI, True),
    Modo("volume", _TUTTI, True),
    Modo("eco_caratteri", _TUTTI, True),
    Modo("eco_parole", _TUTTI, True),
]


class Rotore:
    def __init__(self, modi: list[Modo] = MODI):
        self._modi = list(modi)
        self._contesto: Contesto = "altro"
        self._scelto: Modo | None = None
        self._ricordati: dict[str, Modo] = {}
        # Contesti in cui l'utente ha girato di persona (e non per ripiego).
        self._girati: set[str] = set()
        self._di_ripiego = False

    def contesto(self, c: Contesto) -> None:
        """Entra in un contesto: il modo scelto resta se vale, altrimenti si torna a quello ricordato."""
        self._contesto = c
        validi = self.validi()
        if self._scelto in validi and not self._di_ripiego:
            self._ricordati[c] = self._scelto
            return
        ricordato = self._ricordati.get(c)
        if ricordato in validi:
            self._scelto = ricordato
            self._di_ripiego = c not in self._girati and self._scelto.contesti == _TUTTI
        else:
            self._scelto = validi[0]
            self._ricordati[c] = self._scelto
            self._di_ripiego = self._scelto.contesti == _TUTTI
        self._ricordati[c] = self._scelto

    def validi(self) -> list[Modo]:
        return [m for m in self._modi if self._contesto in m.contesti]

    def scelto(self) -> Modo:
        if self._scelto is None:
            self._scelto = self.validi()[0]
            self._ricordati[self._contesto] = self._scelto
        return self._scelto

    def gira(self, passo: int) -> Modo:
        validi = self.validi()
        i = validi.index(self.scelto())
        self._scelto = validi[(i + passo) % len(validi)]
        self._ricordati[self._contesto] = self._scelto
        self._girati.add(self._contesto)
        self._di_ripiego = False
        return self._scelto
