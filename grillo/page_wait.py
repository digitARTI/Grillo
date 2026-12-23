# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""When the search of the password fields of a window can be believed (see passwords.py), on Windows and on the Mac.

A browser describes its page only to who asks, and builds the description afterwards: at the first question, and for
a moment each time it goes to another page, it answers with its frame alone (measured: up to 0.5 s on the Mac, 3.9 s
in Edge with a page of 27 000 elements). «No password fields» then means only «not yet»."""

import time
from collections.abc import Callable, Hashable

PAGE_SECONDS = 4.0  # for the page of a browser to be there
DARK_SECONDS = 2.0  # for one to appear in a window that says nothing of itself, and may be only pixels
PAUSE = 0.5  # between two looks at a page not seen before
# After a picture, for how long a program can still give the old place of what moved. Measured with a page that scrolls
# every 0.7 s: Chrome on the Mac up to 0.61 s (it tells the places about twice a second), Edge 0.60 (once; mostly less
# than 0.28), Firefox 0.21, WebKit 0.11.
LATE_BROWSER, LATE = 0.75, 0.35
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


def fields(w: int, look: Callable[[], Seen], title: Callable[[], str], browser: bool) -> list:
    """The password fields of window w, searched with look(). What is met for the first time is searched until the
    answer is the same twice. Incomplete if it never is, or if a browser does not show its page. Nothing found is kept
    for the next time: only which pages do not have to be waited for."""

    def seen_now() -> Seen:
        s = look()
        s.dark = s.dark or (browser and not s.pages)
        return s

    end = time.monotonic() + (PAGE_SECONDS if browser else DARK_SECONDS)
    seen, name = seen_now(), title()
    while seen.dark or seen.pages:  # a window without pages, which describes itself, is not waited for
        if _settled.get(w) == seen.key(name) and not (browser and seen.dark):
            break
        if time.monotonic() >= end:
            if not seen.dark:
                raise Incomplete("the password fields keep changing")
            if browser:
                raise Incomplete("the page is not there")
            _settle(w, seen.key(name))  # only pixels: there is nothing to ask about
            break
        time.sleep(PAUSE)
        before, seen, name = seen, seen_now(), title()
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
