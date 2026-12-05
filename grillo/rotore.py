# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""La logica del rotore: quali modi valgono in ogni contesto e come si gira tra loro.

Le azioni dei modi non stanno qui: il lettore le collega per `chiave`.
"""

from dataclasses import dataclass
from typing import Literal

Contesto = Literal["web", "testo", "altro"]

_TUTTI = frozenset({"web", "testo", "altro"})


@dataclass(frozen=True)
class Modo:
    chiave: str
    nome: str
    contesti: frozenset[str]
    impostazione: bool = False


MODI: list[Modo] = [
    Modo("titoli", "Titoli", frozenset({"web"})),
    Modo("collegamenti", "Collegamenti", frozenset({"web"})),
    Modo("campi", "Campi", frozenset({"web"})),
    Modo("pulsanti", "Pulsanti", frozenset({"web"})),
    Modo("riferimenti", "Punti di riferimento", frozenset({"web"})),
    Modo("caratteri", "Caratteri", frozenset({"testo"})),
    Modo("parole", "Parole", frozenset({"testo"})),
    Modo("righe", "Righe", frozenset({"testo"})),
    Modo("velocita", "Velocità", _TUTTI, True),
    Modo("volume", "Volume", _TUTTI, True),
    Modo("eco_caratteri", "Eco dei caratteri", _TUTTI, True),
    Modo("eco_parole", "Eco delle parole", _TUTTI, True),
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
