# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""When the search of the password fields of a window can be believed (see passwords.py), on Windows and on the Mac.

A browser describes its page only to who asks, and builds the description afterwards: at the first question, and for
a moment each time it goes to another page, it answers with its frame alone (measured: up to 0.5 s on the Mac, 3.9 s
in Edge with a page of 27 000 elements). «No password fields» then means only «not yet»."""

import math
import time
from collections.abc import Callable, Hashable

PAGE_SECONDS = 4.0  # for the page of a browser to be there
DARK_SECONDS = 2.0  # for one to appear in a window that says nothing of itself, and may be only pixels
PAUSE = 0.5  # between two looks at a page not seen before
# After a picture, for how long a program can still give the old place of what moved. Measured with a page that scrolls
# every 0.7 s: Chrome on the Mac up to 0.61 s (it tells the places about twice a second), Edge 0.60 (once; mostly less
# than 0.28), Firefox 0.21, WebKit 0.11.
LATE_BROWSER, LATE = 0.75, 0.35
# A page is still to come where the biggest part of a window that nothing describes is more than this. Measured, in the
# windows of Chrome, Edge and Safari: 0.85 or more without their page; 0.35 at most in those that have none (settings,
# save, menus, bubbles).
BLANK = 0.4
_CELLS = 48  # of the grid blank() measures with, on each side
WINDOWS_MAX = 300  # windows remembered at most
_settled: dict[int, Hashable] = {}  # window -> what it showed (Seen.key) when the search gave the same twice


class Incomplete(Exception):
    """The search of the password fields did not see the whole window: what it found may not be all of them."""


class Seen:
    """What a search saw: the places of the password fields, the pages with their frames, and whether the window does
    not say (yet) what is in it."""

    def __init__(self):
        self.fields: list[tuple[int, int, int, int]] = []
        self.pages: set[Hashable] = set()
        self.dark = False

    def key(self, title: str) -> Hashable:
        return title, frozenset(self.pages)

    def same(self, other: "Seen") -> bool:
        return (len(self.fields), self.pages, self.dark) == (len(other.fields), other.pages, other.dark)


def blank(area: tuple[int, int, int, int], places: list, images: list = ()) -> float:
    """The biggest rectangle of area that nothing describes, as a part of it. An icon describes its place, a big image
    does not: it is only pixels."""
    left, top, right, bottom = area
    wide, high = (right - left) / _CELLS, (bottom - top) / _CELLS
    if wide <= 0 or high <= 0:
        return 1.0
    small = (right - left) * (bottom - top) / 4
    places = [*places, *(i for i in images if (i[2] - i[0]) * (i[3] - i[1]) <= small)]
    taken = [[False] * _CELLS for __ in range(_CELLS)]
    for x0, y0, x1, y1 in places:
        first, last = max(0, int((x0 - left) / wide)), min(_CELLS, math.ceil((x1 - left) / wide))
        if first < last:
            for y in range(max(0, int((y0 - top) / high)), min(_CELLS, math.ceil((y1 - top) / high))):
                taken[y][first:last] = [True] * (last - first)
    best, free = 0, [0] * _CELLS  # free: how many cells are free from this row up, in each column
    for row in taken:
        free = [0 if t else n + 1 for t, n in zip(row, free, strict=True)]
        for start in range(_CELLS):
            tall = _CELLS
            for end in range(start, _CELLS):
                tall = min(tall, free[end])
                if not tall:
                    break
                best = max(best, tall * (end - start + 1))
    return best / _CELLS ** 2


def fields(w: int, look: Callable[[], Seen], title: Callable[[], str], browser: bool,
           wait: bool = True) -> list:
    """The password fields of window w, searched with look(). What is met for the first time is searched until the
    answer is the same twice. Incomplete if it never is, or if the page of a browser is not there: at once without
    `wait`. Nothing found is kept for the next time: only which pages do not have to be waited for."""
    end = time.monotonic() + (PAGE_SECONDS if browser else DARK_SECONDS)
    seen, name = look(), title()
    while seen.dark or seen.pages:  # a window without pages, which describes itself, is not waited for
        if _settled.get(w) == seen.key(name) and not (browser and seen.dark):
            break
        if time.monotonic() >= end or (browser and seen.dark and not wait):
            if not seen.dark:
                raise Incomplete("the password fields keep changing")
            if browser:
                raise Incomplete("the page is not there")
            _settle(w, seen.key(name))  # only pixels: there is nothing to ask about
            break
        time.sleep(PAUSE)
        before, seen, name = seen, look(), title()
        if before.dark and not seen.dark:
            end = time.monotonic() + DARK_SECONDS  # here it is: its fields have their own time
        elif not seen.dark and seen.same(before):
            _settle(w, seen.key(name))
    return seen.fields


def _settle(w: int, key: Hashable) -> None:
    _settled.pop(w, None)
    _settled[w] = key
    while len(_settled) > WINDOWS_MAX:
        del _settled[next(iter(_settled))]
