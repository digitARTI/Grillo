# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Start and End fields of Audacity's selection toolbar on macOS: a Source each (consequences.py) for
app_modules/audacity.py. What events.UiaField is on Windows.

Audacity 3.7.9 gives its fields no identifier to the accessibility of macOS. Each is a static text right inside the
window, whose title is the label and the value ("Start 00 h 00 m 01.062 s") and whose children are the digits. The
toolbar can show other pairs (start and length, length and center): what a field is, only its label says, so the
labels are those of Audacity in English and Italian. In another language nothing is read, rather than a length said
as a position. Seen on macOS 15, where one search takes 8 ms.
"""

import logging
import time

from . import ax, events

log = logging.getLogger("grillo.events")

LABELS = {"start": ("Start", "Inizia", "Inizio"), "end": ("End", "Fine")}
READ_WAIT = 0.3      # seconds the reader waits for an answer: after SETTLE_MAX (consequences.py) nothing is said anyway
SEARCH_TIME = 1.5    # seconds a search goes on, on the thread of the questions, when the reader no longer waits for it
RETRY, LONGEST = 1.0, 10.0  # seconds between two searches: three times as many after each that leaves a field out
HUNG_FOR = 1.0       # seconds without questions after two with no answer, one after the other
_now = time.perf_counter
_asker = events._PooledAsker("grillo-audacity")  # its own: a slow field does not hold the questions about the focus


def _which(title) -> str | None:
    """"start" or "end" from the title of a field; None for anything else."""
    label, _space, value = str(title or "").partition(" ")
    if not any(c.isdigit() for c in value):
        return None
    return next((key for key, labels in LABELS.items() if label in labels), None)


def _ask(fn):
    """(what fn gives,), or None if Audacity does not answer in time."""
    def asked():
        try:
            return (fn(),)
        except ax.Hung:
            return None

    return events._ask(asked, None, READ_WAIT, _asker)


class Toolbar:
    """The selection toolbar of a window: one search finds both its fields."""

    def __init__(self, window: int):
        self.window = window
        self._elements: dict = {}
        self._searching = False
        self._failures = 0                  # searches that left a field out, one after the other
        self._search_at = float("-inf")     # not before this
        self._silent = 0                    # questions without an answer, one after the other
        self._ask_at = float("-inf")        # not before this

    def field(self, key: str) -> "SelectionField":
        return SelectionField(self, key)

    def read(self, key: str) -> tuple[str | None, bool]:
        """The title of the field (None: it is not there), and whether the program has answered."""
        if _now() < self._ask_at:
            return None, False
        title = None
        if key in self._elements and not (title := self._title(key)):
            return None, False
        if title is None or _which(title[0]) != key:
            self._elements.pop(key, None)  # the toolbar was closed, or shows another pair now: it is looked for again
            if not self._search():
                return None, False
            if key not in self._elements:
                return None, True
            title = self._title(key)
        return (str(title[0]), True) if title else (None, False)

    def _title(self, key: str):
        el = self._elements[key]
        return self._heard(_ask(lambda: ax.answer(el, "AXTitle")))

    def _heard(self, answer):
        self._silent = 0 if answer else self._silent + 1
        if self._silent >= 2:
            self._silent, self._ask_at = 0, _now() + HUNG_FOR
            log.debug("Audacity's selection toolbar: the program does not answer")
        return answer

    def _search(self) -> bool:
        """Looks for the fields, if it is time. False if the program has not answered: the search goes on alone, and
        what it finds is there for the next reading."""
        if self._searching:
            return False
        if _now() < self._search_at:
            return True
        self._searching = True
        return bool(self._heard(_ask(self._look)))

    def _look(self) -> None:
        found, end = {}, time.monotonic() + SEARCH_TIME
        try:
            for el in ax.answer(ax.element(self.window), "AXChildren") or []:
                if time.monotonic() >= end:
                    raise ax.Hung
                role, title, digits = ax.attrs(el, ["AXRole", "AXTitle", "AXChildren"], strict=True)
                if role == "AXStaticText" and digits and (key := _which(title)):
                    found.setdefault(key, el)
                    if len(found) == len(LABELS):
                        break
        finally:
            self._elements = {**self._elements, **found}
            self._failures = 0 if len(self._elements) == len(LABELS) else self._failures + 1
            self._search_at = _now() + min(RETRY * 3 ** min(max(self._failures - 1, 0), 9), LONGEST)
            self._searching = False


class SelectionField:
    """One of the two fields. read() never raises: None when it cannot be found or read. stalled: the last reading
    failed because the program did not answer, and the fields after it are not asked (consequences.snapshot)."""

    def __init__(self, toolbar: Toolbar, key: str):
        self.toolbar, self.key = toolbar, key
        self.stalled = False

    def read(self) -> str | None:
        title, answered = self.toolbar.read(self.key)
        self.stalled = not answered
        return title
