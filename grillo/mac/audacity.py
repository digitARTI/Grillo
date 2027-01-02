# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Start and End fields of Audacity's selection toolbar on macOS: a Source each (consequences.py) for
app_modules/audacity.py. What events.UiaField is on Windows.

Audacity 3.7.9 gives its fields no identifier to the accessibility of macOS. Each is a static text right inside the
window, whose title is the label and the value ("Start 00 h 00 m 01.062 s") and whose children are the digits. The
toolbar can show other pairs (start and length, length and center): what a field is, only its label says, so the
labels are those of Audacity in English and Italian. In another language nothing is read, rather than a length said
as a position. Seen on macOS 15.
"""

import logging
import time

from .. import unexpected
from . import ax

log = logging.getLogger("grillo.events")

LABELS = {"start": ("Start", "Inizia", "Inizio"), "end": ("End", "Fine")}
RETRY = 1.0  # seconds: a field that is not in the window is not looked for again before this
_now = time.perf_counter


def _which(title) -> str | None:
    """"start" or "end" from the title of a field; None for anything else."""
    label, _space, value = str(title or "").partition(" ")
    if not any(c.isdigit() for c in value):
        return None
    return next((key for key, labels in LABELS.items() if label in labels), None)


class SelectionField:
    """One of the two fields. read() never raises: None when it cannot be found or read. stalled: the last reading
    failed because the program did not answer, and the fields after it are not asked (consequences.snapshot)."""

    def __init__(self, window: int, key: str):
        self.window, self.key = window, key
        self.stalled = False
        self._element = None
        self._missed_at: float | None = None

    def read(self) -> str | None:
        self.stalled = False
        try:
            if self._element is not None:
                title = ax.answer(self._element, "AXTitle")
                if _which(title) == self.key:
                    return str(title)
                self._element = None  # the toolbar was closed, or shows another pair now: it is looked for again
            elif self._missed_at is not None and _now() - self._missed_at < RETRY:
                return None
            found = self._find()
        except ax.Hung:
            log.debug("Audacity's field %s: the program does not answer", self.key)
            self.stalled = True
            return None
        except Exception:
            unexpected.note()
            return None
        self._missed_at = _now() if found is None else None
        return found

    def _find(self) -> str | None:
        for el in ax.answer(ax.element(self.window), "AXChildren") or []:
            role, title, digits = ax.attrs(el, ["AXRole", "AXTitle", "AXChildren"], strict=True)
            if role == "AXStaticText" and digits and _which(title) == self.key:
                self._element = el
                return str(title)
        return None
