# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Touchpad gestures: from the contacts (id -> x, y normalized, y downwards) to the gesture names.

Pure logic: no Windows, no reading the time on its own. Whoever uses it passes the frames with their
instant (`frame`) and, when no finger touches, calls `timestamp` so that the pending single tap
expires. A "touch" is the set of frames from the first finger that lands to the last that
lifts (empty frame).

Gestures emitted: "gira+" / "gira-" (one step every STEP_DEGREES of two-finger rotation,
clockwise = +, during the gesture), "su" / "giu" / "destra" / "sinistra" (up / down / right / left:
one-finger swipe, decided on lifting), "doppio_tocco" (double tap: two single taps close together),
"tocco_due" (two-finger tap: a short touch with two fingers). With three or more simultaneous fingers the whole touch
is ignored.
"""

import math
from typing import Callable

Fingers = dict[int, tuple[float, float]]

STEP_DEGREES = 30      # degrees of rotation for each rotor step
SCROLL_MIN = 0.12     # minimum movement (0..1) to count as a swipe
TAP_MAX_S = 0.25    # maximum duration of a tap
TAP_MAX_MOVE = 0.03   # maximum movement of a tap
DOUBLE_TAP_S = 0.35       # maximum time between the end of the first tap and the start of the second
NO_FRAMES_S = 0.3  # a touch with no frames for longer than this is over: the empty frame was lost

_EPS = 1e-6   # tolerance on the degrees accumulated in floating point


def _angle(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))


class Gestures:
    def __init__(self, on_gesture: Callable[[str], None]):
        self._on_gesture = on_gesture
        self._deadline: float | None = None   # end of the wait for the pending single tap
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
        self._rotated_degrees = 0.0        # degrees accumulated (signed)
        self._steps_emitted = 0     # steps already emitted (signed)
        self._has_rotated = False       # the rotor has already turned in this touch

    def deadline(self) -> float | None:
        """The instant to call timestamp(): the pending single tap expires or, during a touch, the one at which
        it closes if no more frames arrive. None if there is nothing to wait for."""
        if self._active:
            return self._last_t + NO_FRAMES_S
        return self._deadline

    def timestamp(self, t: float) -> None:
        """Lets what is pending expire (a single tap on its own emits nothing). A touch that sends
        no frames for longer than NO_FRAMES_S closes as if the empty frame had arrived."""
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
            if brief and not turned:  # a quick turn does not silence the voice too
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
