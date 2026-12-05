# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Gesti del touchpad: dai contatti (id -> x, y normalizzati, y verso il basso) ai nomi dei gesti.

Logica pura: niente Windows, niente tempo letto da sé. Chi la usa passa i quadri con il loro
istante (`quadro`) e, quando nessun dito tocca, chiama `tempo` perché il tocco singolo in
attesa scada. Un «tocco» è l'insieme dei quadri dal primo dito che si appoggia all'ultimo che
si solleva (quadro vuoto).

Gesti emessi: "gira+" / "gira-" (un passo ogni PASSO_GRADI di rotazione di due dita, orario =
+, durante il gesto), "su" / "giu" / "destra" / "sinistra" (scorrimento a un dito, deciso al
sollevamento), "doppio_tocco" (due tocchi singoli ravvicinati), "tocco_due" (tocco breve con
due dita). Con tre o più dita contemporanee il tocco intero viene ignorato.
"""

import math
from typing import Callable

Dita = dict[int, tuple[float, float]]

PASSO_GRADI = 30      # gradi di rotazione per ogni passo del rotore
SCORRI_MIN = 0.12     # spostamento minimo (0..1) per contare come scorrimento
TOCCO_MAX_S = 0.25    # durata massima di un tocco
TOCCO_MAX_SPOSTA = 0.03   # spostamento massimo di un tocco
DOPPIO_S = 0.35       # tempo massimo tra la fine del primo tocco e l'inizio del secondo
SENZA_QUADRI_S = 0.3  # un tocco senza quadri da più di tanto è finito: il quadro vuoto si è perso

_EPS = 1e-6   # tolleranza sui gradi accumulati in virgola mobile


def _angolo(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))


class Gesti:
    def __init__(self, su_gesto: Callable[[str], None]):
        self._su_gesto = su_gesto
        self._scadenza: float | None = None   # fine attesa del tocco singolo in sospeso
        self._azzera_tocco()

    def _azzera_tocco(self) -> None:
        self._attivo = False
        self._ignorato = False
        self._inizio = 0.0
        self._ultimo_t = 0.0
        self._max_dita = 0
        self._partenza: Dita = {}
        self._ultime: Dita = {}
        self._sposta_max = 0.0
        self._coppia: tuple[int, int] | None = None
        self._angolo_prec: float | None = None
        self._ruotato = 0.0        # gradi accumulati (con segno)
        self._passi_emessi = 0     # passi già emessi (con segno)
        self._girato = False       # in questo tocco il rotore ha già girato

    def scadenza(self) -> float | None:
        """Istante in cui chiamare tempo(): scade il tocco singolo in attesa o, durante un tocco, quello in cui
        si chiude se non arrivano più quadri. None se non c'è niente da aspettare."""
        if self._attivo:
            return self._ultimo_t + SENZA_QUADRI_S
        return self._scadenza

    def tempo(self, t: float) -> None:
        """Lascia scadere ciò che è in attesa (un tocco singolo da solo non emette niente). Un tocco che non
        manda quadri da più di SENZA_QUADRI_S si chiude come se fosse arrivato il quadro vuoto."""
        if self._attivo and t - self._ultimo_t > SENZA_QUADRI_S:
            self._finisci()
        if self._scadenza is not None and t > self._scadenza:
            self._scadenza = None

    def quadro(self, dita: Dita, t: float) -> None:
        if not dita:
            if self._attivo:
                self._finisci()
            else:
                self.tempo(t)
            return
        if not self._attivo:
            self.tempo(t)
            self._azzera_tocco()
            self._attivo = True
            self._inizio = t
            self._partenza = dict(dita)
        self._ultimo_t = t
        if self._ignorato:
            return
        if len(dita) >= 3:
            self._ignorato = True
            self._scadenza = None
            return
        self._max_dita = max(self._max_dita, len(dita))
        for i, (x, y) in dita.items():
            x0, y0 = self._partenza.setdefault(i, (x, y))
            self._sposta_max = max(self._sposta_max, math.hypot(x - x0, y - y0))
        self._ultime = dict(dita)
        if len(dita) == 2:
            self._ruota(dita)
        else:
            self._coppia = None
            self._angolo_prec = None

    def _ruota(self, dita: Dita) -> None:
        coppia = tuple(sorted(dita))
        angolo = _angolo(dita[coppia[0]], dita[coppia[1]])
        if coppia == self._coppia and self._angolo_prec is not None:
            delta = (angolo - self._angolo_prec + 180.0) % 360.0 - 180.0
            self._ruotato += delta
            while self._ruotato - self._passi_emessi * PASSO_GRADI >= PASSO_GRADI - _EPS:
                self._passi_emessi += 1
                self._girato = True
                self._emetti("gira+")
            while self._ruotato - self._passi_emessi * PASSO_GRADI <= -PASSO_GRADI + _EPS:
                self._passi_emessi -= 1
                self._girato = True
                self._emetti("gira-")
        self._coppia = coppia
        self._angolo_prec = angolo

    def _emetti(self, nome: str) -> None:
        self._scadenza = None
        self._su_gesto(nome)

    def _finisci(self) -> None:
        inizio, fine = self._inizio, self._ultimo_t
        durata = fine - inizio
        ignorato, max_dita, girato = self._ignorato, self._max_dita, self._girato
        sposta, ultime, partenza = self._sposta_max, self._ultime, self._partenza
        self._azzera_tocco()
        if ignorato:
            return
        breve = durata <= TOCCO_MAX_S and sposta <= TOCCO_MAX_SPOSTA
        if max_dita == 2:
            if breve and not girato:  # un giro svelto non zittisce anche la voce
                self._emetti("tocco_due")
            else:
                self._scadenza = None
            return
        if breve:
            self._tocco_singolo(inizio, fine)
            return
        self._scadenza = None
        for i, (x, y) in ultime.items():
            x0, y0 = partenza.get(i, (x, y))
            dx, dy = x - x0, y - y0
            if max(abs(dx), abs(dy)) < SCORRI_MIN:
                return
            if abs(dy) >= abs(dx):
                self._emetti("su" if dy < 0 else "giu")
            else:
                self._emetti("destra" if dx > 0 else "sinistra")

    def _tocco_singolo(self, inizio: float, fine: float) -> None:
        if self._scadenza is not None and inizio <= self._scadenza:
            self._emetti("doppio_tocco")
        else:
            self._scadenza = fine + DOPPIO_S
