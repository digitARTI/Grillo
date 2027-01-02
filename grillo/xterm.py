# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The terminal that VS Code and other programs draw with xterm.js, as its accessibility shows it.

The focus is on a small field over the cell of the cursor. The field holds the keys typed, a password too: its value is
never used (hide). What is on the screen is in the rows, a list beside it, there only while the program knows that a
screen reader is on. They are written again at most once a second, while the field moves at once.

Here is what does not depend on the system; the elements are asked by mac/xterm.py and xterm_windows.py, which give a
screen: an object with look().
"""

import unicodedata
from typing import Callable, NamedTuple

from . import unexpected

CLASS = "xterm-helper-textarea"   # of the field with the focus
ROWS = 6                          # read at each look, the one of the cursor and those above it
FAILURES = 3                      # looks failed in a row after which the terminal is taken as gone
_WHOLE = 0.15                     # how far from a whole number a count of cells can be, for the rounding of the rectangles

Rect = tuple[float, float, float, float]   # left, top, width, height


class NoRows(LookupError):
    """The terminal is there, but it does not show its rows: the program does not know there is a screen reader."""


class Look(NamedTuple):
    rows: list[str]       # up to the one of the cursor, included, without the blanks never written
    column: int | None    # the cells before the cursor; None if they cannot be counted
    width: int            # cells in a row, 0 if not known


def hide(d: dict) -> dict:
    """The card of the field, without what it holds: the keys typed."""
    d.update(classe=CLASS, ha_valore=False, valore="")
    return d


def _whole(n: float) -> int | None:
    return round(n) if abs(n - round(n)) <= _WHOLE else None


def look(field: Rect, screen: Rect, rows: int, row: Callable[[int], str]) -> Look | None:
    """What the terminal shows: the field over the cursor, the rectangle of the screen and how many rows it has;
    row(i) gives the text of one."""
    if rows <= 0 or field[2] <= 0 or screen[3] <= 0:
        return None
    # The height of a row comes from all of them: that of the field is rounded.
    at = min(max(round((field[1] - screen[1]) * rows / screen[3]), 0), rows - 1)
    column, width = _whole((field[0] - screen[0]) / field[2]), _whole(screen[2] / field[2])
    texts = [row(i) for i in range(max(0, at - ROWS + 1), at + 1)]
    return Look(["" if t == "\xa0" else t for t in texts], column if width else None, width or 0)


def cells(text: str) -> int:
    return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def _up_to(text: str, column: int | None) -> str:
    """The part of a row before that cell. A row that ends before it has not been written again yet: all of it."""
    if column is None:
        return text
    taken = 0
    for i, c in enumerate(text):
        if taken >= column and not unicodedata.combining(c):
            return text[:i]
        taken += cells(c)
    return text


class BeforeCursor:
    """The text just before the cursor, for echo.Echo. The places are counted from the first row read; when the screen
    goes up the rows above the cursor tell by how many. If nothing matches the places start again, far away: what was
    awaited is then not found, and not said."""

    def __init__(self, screen):
        self._screen = screen
        self._rows: list[str] = []    # those of the last look, each with its end, and the last one up to the cursor
        self._begin = 0               # the place of the first
        self._line: tuple[str, int] | None = None
        self._failed = 0              # looks that failed, one after the other

    def read(self, waiting: bool = False) -> tuple[int, str] | None:
        """(the place where it begins, the text up to the cursor); None if the terminal does not show its rows."""
        try:
            seen = self._screen.look()
        except Exception:   # most often a row written again while it was read: the next look finds the new one
            self._failed += 1
            if self._failed >= FAILURES:
                raise
            unexpected.note()
            return None
        self._failed = 0
        if seen is None or not seen.rows:
            return None
        before = _up_to(seen.rows[-1], seen.column)
        self._line = seen.rows[-1], len(before)
        rows = [r if seen.width and cells(r) >= seen.width else r + "\n" for r in seen.rows[:-1]] + [before]
        self._begin += self._moved(rows)
        self._rows = rows
        return self._begin, "".join(rows)

    def _moved(self, rows: list[str]) -> int:
        """How far the first of these rows is from the first of the last look."""
        old = self._rows
        if not old:
            return 0
        for down in range(len(rows)):   # the rows the cursor has gone down
            first = len(old) + down - len(rows)     # of these rows, among the old ones
            same = old[max(first, 0):-1]
            if 0 <= first < len(old) and rows[:len(same)] == same and (
                    not down or rows[len(same)].startswith(old[-1])):
                return sum(len(r) for r in old[:first])
        return 1_000_000

    def row(self) -> int:
        """The place where the row of the cursor begins, at the last read."""
        return self._begin + sum(len(r) for r in self._rows[:-1])

    def line(self) -> tuple[str, int] | None:
        """The row of the cursor at the last read and how many characters come before it, for the braille display."""
        return self._line
