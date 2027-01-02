# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The echo of what is typed in PuTTY, which gives no text at all: only where its cursor is, and the picture of the
window. A letter is told when the cursor has gone past a cell and the cell shows that very letter. In doubt, nothing:
a star in the place of a letter is not told either.

Nothing here belongs to Windows: the cursor and the cells come from glyphs_windows.py, on a thread of the module. A cell
is compared and forgotten; no picture is kept, and nothing of what is typed goes in the logs.
"""

import threading
import time
from typing import Callable, NamedTuple

LIMIT = 0.5      # seconds in which a letter must appear, as in echo.py
HELD = 5.0       # seconds in which a letter that could be a cover waits for the next one
REDRAW = 0.1     # seconds in which a cell that shows something else may still be drawn
_STATES = 1.0    # seconds of earlier cursors kept: the key can be heard after its letter has been seen

# What programs write in the place of each letter of a password. A key that is one of these looks the same as its cover:
# it is told only beside a letter that has been recognized and could not be a cover.
COVERS = "*\u2022\u25cf\u00b7\u25e6\u25cb\u25aa\u25a0\u2588\u2592.,-_+=#@%?xXoO0"


class Cursor(NamedTuple):
    left: int
    top: int
    width: int       # those of a cell
    height: int


class Letters:
    """press, other: a key. look: where the cursor is now; gives [(deleted, character, time of the key)], in order.
    shows(character, cursor) tells whether the cell there shows it."""

    def __init__(self, shows: Callable[[str, Cursor], bool]):
        self._shows = shows
        self._lock = threading.Lock()
        self._states: list[tuple[float, Cursor | None]] = []
        self._timer: threading.Timer | None = None
        self._clear()

    def _clear(self) -> None:
        self._waiting: list[tuple[str, float]] = []    # ("" is Backspace, when)
        self._at: Cursor | None = None                 # where the first of them should appear
        self._wrong = 0.0                              # since when the cell shows something else
        self._held: list[tuple[str, float]] = []       # recognized, but they could be a cover
        self._row: dict[int, str] = {}                 # what has been told, by its place on the row
        self._sure = False                             # a letter of this row could not be a cover
        self._settled = 0.0                            # when the last one was recognized

    @property
    def waiting(self) -> bool:
        return bool(self._waiting)

    def forget(self) -> None:
        self.other()

    def press(self, character: str, now: float) -> None:
        with self._lock:
            if not self._waiting:
                at = next((c for t, c in reversed(self._states) if t <= now), None)
                if self._at is not None and self._settled > now:
                    at = self._at     # the letter before has been recognized after this key, and before it was heard
                if at is None or at != self._at:
                    self._clear()
                self._at, self._wrong = at, 0.0
            self._waiting.append((character, now))
            if self._timer is None:
                self._arm(LIMIT)

    def other(self) -> None:
        """A key that is not awaited (Return, an arrow, a command), or another window: everything is forgotten."""
        with self._lock:
            self._clear()

    def _arm(self, wait: float) -> None:
        self._timer = threading.Timer(wait, self._expire)
        self._timer.daemon = True
        self._timer.start()

    def _expire(self) -> None:
        """What has not appeared is forgotten even if nobody looks any more."""
        now = time.perf_counter()
        with self._lock:
            self._timer = None
            if self._waiting and now - self._waiting[0][1] >= LIMIT:
                self._clear()
            if self._held and now - self._held[0][1] >= HELD:
                self._held = []
            if self._waiting or self._held:
                self._arm(max(LIMIT - (now - self._waiting[0][1]), 0.01) if self._waiting else LIMIT)

    def look(self, cursor: Cursor | None, now: float) -> list[tuple[bool, str, float]]:
        with self._lock:
            out: list[tuple[bool, str, float]] = []
            if self._waiting and now - self._waiting[0][1] >= LIMIT:
                self._clear()     # also what came after it: which key has written what can no longer be told
            while self._waiting and cursor is not None and self._at is not None:
                if not self._step(cursor, now, out):
                    break
                self._settled = now
            if not self._states or self._states[-1][1] != cursor:
                self._states.append((now, cursor))
            while len(self._states) > 1 and self._states[1][0] < now - _STATES:
                del self._states[0]
            return out

    def _step(self, cursor: Cursor, now: float, out: list) -> bool:
        """Looks at the first key that waits. True if it is settled and the next can be looked at."""
        at = self._at
        if cursor == at:
            return False
        moved = cursor.left - at.left
        if cursor[1:] != at[1:] or moved % at.width or abs(moved) > at.width * len(self._waiting):
            self._clear()         # another row, or farther than the keys: a program is writing
            return False
        character, when = self._waiting[0]
        if not character:
            if moved > 0:
                self._clear()
                return False
            self._at = at._replace(left=at.left - at.width)
            gone = self._row.pop(self._at.left, None)
            if self._held:
                self._held.pop()
            elif gone is not None:
                out.append((True, gone, when))
            del self._waiting[0]
            return True
        if moved < 0:
            self._clear()
            return False
        if not self._shows(character, at):
            self._wrong = self._wrong or now
            if now - self._wrong >= REDRAW:
                self._clear()
            return False
        self._wrong = 0.0
        del self._waiting[0]
        self._at = at._replace(left=at.left + at.width)
        told = [*self._held, (character, when)]
        # A blank is no proof that the program shows the letters, as a cover.
        self._sure = self._sure or character != " " and character not in COVERS
        if not self._sure:
            self._held = told
            return True
        self._held = []
        for i, (c, t) in enumerate(told):
            self._row[at.left - (len(told) - 1 - i) * at.width] = c
            out.append((False, c, t))
        return True
