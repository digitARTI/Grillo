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

Fingers = dict[int, tuple[float, float]]

STEP_DEGREES = 30      # gradi di rotazione per ogni passo del rotore
SCROLL_MIN = 0.12     # spostamento minimo (0..1) per contare come scorrimento
TAP_MAX_S = 0.25    # durata massima di un tocco
TAP_MAX_MOVE = 0.03   # spostamento massimo di un tocco
DOUBLE_TAP_S = 0.35       # tempo massimo tra la fine del primo tocco e l'inizio del secondo
NO_FRAMES_S = 0.3  # un tocco senza quadri da più di tanto è finito: il quadro vuoto si è perso

_EPS = 1e-6   # tolleranza sui gradi accumulati in virgola mobile


def _angle(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))


class Gestures:
    def __init__(self, on_gesture: Callable[[str], None]):
        self._on_gesture = on_gesture
        self._deadline: float | None = None   # fine attesa del tocco singolo in sospeso
        self._reset_tap()

    def _reset_tap(self) -> None:
        self._active = False
        self._ignored = False
        self._begin = 0.0
        self._last_t = 0.0
        self._max_fingers = 0
        self._start_positions: Fingers = {}
        self._last_fingers: Fingers = {}
        self._max_move = 0.0
        self._pair: tuple[int, int] | None = None
        self._previous_angle: float | None = None
        self._rotated_degrees = 0.0        # gradi accumulati (con segno)
        self._steps_emitted = 0     # passi già emessi (con segno)
        self._has_rotated = False       # in questo tocco il rotore ha già girato

    def deadline(self) -> float | None:
        """Istante in cui chiamare tempo(): scade il tocco singolo in attesa o, durante un tocco, quello in cui
        si chiude se non arrivano più quadri. None se non c'è niente da aspettare."""
        if self._active:
            return self._last_t + NO_FRAMES_S
        return self._deadline

    def timestamp(self, t: float) -> None:
        """Lascia scadere ciò che è in attesa (un tocco singolo da solo non emette niente). Un tocco che non
        manda quadri da più di SENZA_QUADRI_S si chiude come se fosse arrivato il quadro vuoto."""
        if self._active and t - self._last_t > NO_FRAMES_S:
            self._finish()
        if self._deadline is not None and t > self._deadline:
            self._deadline = None

    def frame(self, fingers: Fingers, t: float) -> None:
        if not fingers:
            if self._active:
                self._finish()
            else:
                self.timestamp(t)
            return
        if not self._active:
            self.timestamp(t)
            self._reset_tap()
            self._active = True
            self._begin = t
            self._start_positions = dict(fingers)
        self._last_t = t
        if self._ignored:
            return
        if len(fingers) >= 3:
            self._ignored = True
            self._deadline = None
            return
        self._max_fingers = max(self._max_fingers, len(fingers))
        for i, (x, y) in fingers.items():
            x0, y0 = self._start_positions.setdefault(i, (x, y))
            self._max_move = max(self._max_move, math.hypot(x - x0, y - y0))
        self._last_fingers = dict(fingers)
        if len(fingers) == 2:
            self._rotate(fingers)
        else:
            self._pair = None
            self._previous_angle = None

    def _rotate(self, fingers: Fingers) -> None:
        pair = tuple(sorted(fingers))
        angle = _angle(fingers[pair[0]], fingers[pair[1]])
        if pair == self._pair and self._previous_angle is not None:
            delta = (angle - self._previous_angle + 180.0) % 360.0 - 180.0
            self._rotated_degrees += delta
            while self._rotated_degrees - self._steps_emitted * STEP_DEGREES >= STEP_DEGREES - _EPS:
                self._steps_emitted += 1
                self._has_rotated = True
                self._emit("gira+")
            while self._rotated_degrees - self._steps_emitted * STEP_DEGREES <= -STEP_DEGREES + _EPS:
                self._steps_emitted -= 1
                self._has_rotated = True
                self._emit("gira-")
        self._pair = pair
        self._previous_angle = angle

    def _emit(self, name: str) -> None:
        self._deadline = None
        self._on_gesture(name)

    def _finish(self) -> None:
        begin, end = self._begin, self._last_t
        duration = end - begin
        ignored, max_fingers, turned = self._ignored, self._max_fingers, self._has_rotated
        move, last_ones, start_position = self._max_move, self._last_fingers, self._start_positions
        self._reset_tap()
        if ignored:
            return
        brief = duration <= TAP_MAX_S and move <= TAP_MAX_MOVE
        if max_fingers == 2:
            if brief and not turned:  # un giro svelto non zittisce anche la voce
                self._emit("tocco_due")
            else:
                self._deadline = None
            return
        if brief:
            self._single_tap(begin, end)
            return
        self._deadline = None
        for i, (x, y) in last_ones.items():
            x0, y0 = start_position.get(i, (x, y))
            dx, dy = x - x0, y - y0
            if max(abs(dx), abs(dy)) < SCROLL_MIN:
                return
            if abs(dy) >= abs(dx):
                self._emit("su" if dy < 0 else "giu")
            else:
                self._emit("destra" if dx > 0 else "sinistra")

    def _single_tap(self, begin: float, end: float) -> None:
        if self._deadline is not None and begin <= self._deadline:
            self._emit("doppio_tocco")
        else:
            self._deadline = end + DOUBLE_TAP_S
