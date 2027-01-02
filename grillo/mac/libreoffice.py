# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Which paragraph of LibreOffice Writer has the cursor, on macOS.

Seen live (LibreOffice 26.8.4, macOS 15): the app goes on giving as its focused element the paragraph where the focus
came in, whatever the arrows do. That one answers AXFocused false and a cursor at an impossible place
(kCFNotFound); the right one is another paragraph, with AXFocused true, whose text, cursor and selection are right.

The one of the last time is asked first, then the paragraphs around it, then the rest of the document (a table, a
header or a note have their paragraphs elsewhere). All of it within SEARCH seconds: the reader waits for it at every
key. Not found: None, which is silence, rather than the text of a paragraph where the cursor is not.
"""

import logging
import time

from . import ax

PROGRAM = "soffice"
SEARCH = 0.25   # seconds for looking for the paragraph, at most
_LEVELS = 6     # containers climbed from the paragraph given: cell, row, table, document...
_CONTAINERS = {"AXGroup", "AXCell", "AXRow", "AXTable", "AXScrollArea", "AXTextArea", "AXLayoutArea", "AXUnknown"}
_now = time.perf_counter
log = logging.getLogger("grillo.mac")

_last = None   # the paragraph found last


def paragraph(el):
    """The paragraph that has the cursor, from the one the app gives as focused (el); None if it is not found."""
    global _last
    if ax.answer(el, "AXFocused") is not False:
        _last = el
        return el   # the right one, or an app that does not say it
    if _last is not None and ax.answer(_last, "AXFocused") is True:
        return _last
    end = _now() + SEARCH
    found = _beside(_last, end) if _last is not None else None
    if found is None:
        found = _around(el, end)
    if found is None:
        log.debug("LibreOffice: no paragraph with the focus was found")
    else:
        _last = found
    return found


def current() -> int:
    """The identity of the paragraph found last (ax.identity), 0 if none."""
    return ax.identity(_last) if _last is not None else 0


def _index(brothers: list, el) -> int | None:
    return next((i for i, b in enumerate(brothers) if ax.same(b, el)), None)


def _beside(el, end: float):
    """Among the brothers of el, the nearest first: an arrow goes to the next one."""
    brothers = list(ax.answer(ax.answer(el, "AXParent"), "AXChildren") or [])
    at = _index(brothers, el)
    if at is None:
        return None
    for distance in range(1, len(brothers)):
        for i in (at + distance, at - distance):
            if 0 <= i < len(brothers):
                if ax.answer(brothers[i], "AXFocused") is True and ax.attr(brothers[i], "AXRole") == "AXTextArea":
                    return brothers[i]
                if _now() > end:
                    return None
    return None


def _around(el, end: float):
    """Everywhere in the containers of el, one level up at a time, without going twice into the same one."""
    done = el
    for _level in range(_LEVELS):
        container = ax.answer(done, "AXParent")
        if container is None or ax.attr(container, "AXRole") not in _CONTAINERS:
            return None
        waiting = [c for c in ax.answer(container, "AXChildren") or [] if not ax.same(c, done)]
        while waiting:
            if _now() > end:
                return None
            one = waiting.pop(0)
            role, focused, children = ax.attrs(one, ["AXRole", "AXFocused", "AXChildren"], strict=True)
            if role == "AXTextArea":
                if focused is True:
                    return one
            elif role in _CONTAINERS:
                waiting += list(children or [])
        done = container
    return None


def after(el, limit: int) -> str:
    """The text of the paragraphs that follow el, one per line, for continuous reading: at most limit characters, and
    what can be read within SEARCH seconds. ax.Hung if the app does not answer."""
    brothers = list(ax.answer(ax.answer(el, "AXParent"), "AXChildren") or [])
    at, end, lines, length = _index(brothers, el), _now() + SEARCH, [], 0
    for one in brothers[at + 1:] if at is not None else []:
        if length >= limit:
            break
        waiting, seen = [one], 0
        while waiting and seen < 400:   # a table between the paragraphs: its cells in order
            if _now() > end:
                log.info("LibreOffice: the continuous reading stops before the end, the paragraphs took too long")
                return "\n".join(lines)[:limit]
            seen += 1
            role, value, children = ax.attrs(waiting.pop(0), ["AXRole", "AXValue", "AXChildren"], strict=True)
            if role == "AXTextArea":
                lines.append(value if isinstance(value, str) else "")
                length += len(lines[-1]) + 1
            elif role in _CONTAINERS:
                waiting = list(children or []) + waiting
    return "\n".join(lines)[:limit]
