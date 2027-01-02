# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Which paragraph of LibreOffice Writer has the cursor, on macOS.

Seen live (LibreOffice 26.8.4, macOS 15): the app goes on giving as its focused element the paragraph where the focus
came in, whatever the arrows do. That one answers AXFocused false and a cursor at an impossible place
(kCFNotFound); the right one is another paragraph, with AXFocused true, whose text, cursor and selection are right.

Often, when a document is opened, it gives no focused element at all until the cursor goes far, and the right paragraph
is there all the same (in_window). Only the paragraphs on the screen are exposed, also of a long document: some tens,
0.2 ms each.

The one of the last time is asked first, then the paragraphs around it, the two ends of the text, the others, and the
rest of the document (a table, a header or a note have their paragraphs elsewhere). The reader waits for it at every
key, and looks again every 0.1 seconds when it is not found: so a search has SEARCH seconds, then AGAIN seconds for each
look that follows, and goes on from where it was. Not found: None, which is silence, rather than the text of a
paragraph where the cursor is not.
"""

import logging
import time
from collections import deque

from . import ax

PROGRAM = "soffice"
SEARCH = 0.25   # seconds for looking for the paragraph, at most
AGAIN = 0.04    # and for each look after one that did not find it,
RETRYING = 1.0  # within these seconds
NEAR = 60       # paragraphs on each side looked at before the two ends of the text
NOT_FOUND = 2 ** 62  # kCFNotFound comes as 2^63-1: no text has so many characters
_LEVELS = 6     # containers climbed from the paragraph given: cell, row, table, document...
_DEPTH = 9      # containers from the window to a cell of a table inside a table
_CONTAINERS = {"AXGroup", "AXCell", "AXRow", "AXTable", "AXScrollArea", "AXTextArea", "AXLayoutArea", "AXUnknown"}
_ROWS = {"AXTable", "AXRow"}   # a text field straight inside one is a cell of a table of Writer, with its paragraphs
_EVERYWHERE = object()
_now = time.perf_counter
log = logging.getLogger("grillo.mac")

_lasts: dict[int, object] = {}   # for each paragraph given by the app (a document has its own), the right one found last
_found = None      # the paragraph found last
_search = None     # the search not finished: (the paragraph or the window given, _places or _inside)
_failed = -1e9     # when a search last ran out of time, or found nothing


def forget() -> None:
    global _found, _search, _failed
    _lasts.clear()
    _found, _search, _failed = None, None, -1e9


def paragraph(el):
    """The paragraph that has the cursor, from the one the app gives as focused (el); None if it is not found."""
    end = _end()
    focused, place = ax.attrs(el, ["AXFocused", "AXSelectedTextRange"], strict=True)
    if focused is not False and not _nowhere(place):
        return _keep(el, el)   # the right one, or an app that does not say it
    last = _lasts.get(ax.identity(el))
    if last is not None and not ax.same(last, el) and _now() < end and _has_cursor(last):
        return _keep(el, last)
    found = _look(el, end, lambda: _places(last if last is not None else el))
    if found is _EVERYWHERE:
        # Nobody else has the cursor: what the app says, if it says where the cursor is, or that it has the focus.
        return el if focused is True or ax.text_range(place) is not None and not _nowhere(place) else None
    return _keep(el, found) if found is not None else None


def in_window(window):
    """The paragraph that has the cursor in this window, when the app gives no focused element; None if none has it
    (before the first key none does)."""
    end = _end()
    last = _lasts.get(ax.identity(window))
    if last is not None and _has_cursor(last):
        return _keep(window, last)
    found = _look(window, end, lambda: _inside(window, last))
    return _keep(window, found) if found not in (None, _EVERYWHERE) else None


def _end() -> float:
    """When a look that starts now must be over."""
    now = _now()
    return now + (AGAIN if now - _failed < RETRYING else SEARCH)


def _look(given, end: float, places):
    """Goes on with the search for given, or starts places(), until end: the paragraph, None if the time
    is over, _EVERYWHERE if there is none (the next look starts again)."""
    global _search, _failed
    key = ax.identity(given)
    if _search is None or _search[0] != key:
        _search = (key, places())
    going, _search = _search[1], None   # one that fails with Hung is not gone on with
    while _now() < end:
        found = next(going, _EVERYWHERE)
        if found is None:
            continue
        _failed = _now() if found is _EVERYWHERE else -1e9
        if found is _EVERYWHERE:
            log.debug("LibreOffice: no paragraph with the focus was found")
        return found
    _search, _failed = (key, going), _now()
    return None


def _keep(given, found):
    global _found, _search
    if len(_lasts) > 20:
        _lasts.clear()
    _lasts[ax.identity(given)] = _found = found
    _search = None
    return found


def current() -> int:
    """The identity of the paragraph found last (ax.identity), 0 if none."""
    return ax.identity(_found) if _found is not None else 0


def _nowhere(place) -> bool:
    found = ax.text_range(place)
    return found is not None and found[0] >= NOT_FOUND


def _has_cursor(el) -> bool:
    focused, place = ax.attrs(el, ["AXFocused", "AXSelectedTextRange"], strict=True)
    return focused is True and not _nowhere(place)


def _index(brothers: list, el) -> int | None:
    return next((i for i, b in enumerate(brothers) if ax.same(b, el)), None)


def _order(at: int, many: int):
    """The places of the brothers of the one at `at`: the nearest (an arrow, a page), the two ends (Command+Down, Up),
    then the others, always from the nearest."""
    near = [i for d in range(1, NEAR + 1) for i in (at + d, at - d) if 0 <= i < many]
    yield from near
    seen = {at, *near}
    for i in (many - 1, 0):
        if 0 <= i < many and i not in seen:
            seen.add(i)
            yield i
    for d in range(NEAR + 1, many):
        for i in (at + d, at - d):
            if 0 <= i < many and i not in seen:
                yield i


def _holds(role, parent) -> bool:
    """True if an element with this role, inside one with the role parent, may have paragraphs of the text inside. A
    text field may only as a cell of a table: elsewhere it is a field of a dialog."""
    return role in _CONTAINERS or role == "AXTextField" and parent in _ROWS


def _paragraphs(waiting: deque):
    """Looks for the paragraph with the cursor in these elements, (element, role of its parent, level), and in what
    they hold. Gives it when it finds it, and None after each question: who asks may stop there, and go on later."""
    while waiting:
        one, parent, level = waiting.popleft()
        role, focused, children, place = ax.attrs(
            one, ["AXRole", "AXFocused", "AXChildren", "AXSelectedTextRange"], strict=True)
        if role == "AXTextArea":
            yield one if focused is True and not _nowhere(place) else None
        else:
            if level < _DEPTH and _holds(role, parent):
                waiting.extend((c, role, level + 1) for c in children or [])
            yield None


def _places(el):
    """Looks for the paragraph in the containers of el, one level up at a time, without going twice into the same one;
    as _paragraphs."""
    done, container = el, ax.answer(el, "AXParent")
    yield None
    for _level in range(_LEVELS):
        role, above, brothers = (ax.attrs(container, ["AXRole", "AXParent", "AXChildren"], strict=True)
                                 if container is not None else (None, None, None))
        yield None
        if role == "AXTextField" and above is not None:
            parent = ax.attr(above, "AXRole")
            yield None
        else:
            parent = None
        if not _holds(role, parent):
            return
        brothers = list(brothers or [])
        at = _index(brothers, done)
        yield None
        yield from _paragraphs(deque((brothers[i], role, 0) for i in _order(-NEAR - 1 if at is None else at, len(brothers))))
        done, container = container, above


def _inside(window, last):
    """Looks for the paragraph around the last one, then in the whole window; as _paragraphs."""
    if last is not None:
        yield from _places(last)
    children = ax.answer(window, "AXChildren")
    yield None
    yield from _paragraphs(deque((c, None, 0) for c in children or []))


def after(el, limit: int) -> str:
    """The text of the paragraphs that follow el, one per line, for continuous reading: at most limit characters, and
    what can be read within SEARCH seconds. ax.Hung if the app does not answer."""
    brothers = list(ax.answer(ax.answer(el, "AXParent"), "AXChildren") or [])
    at, end, lines, length = _index(brothers, el), _now() + SEARCH, [], 0
    for one in brothers[at + 1:] if at is not None else []:
        if length >= limit:
            break
        waiting, seen = [(one, None)], 0
        while waiting and seen < 400:   # a table between the paragraphs: its cells in order
            if _now() > end:
                log.info("LibreOffice: the continuous reading stops before the end, the paragraphs took too long")
                return "\n".join(lines)[:limit]
            seen += 1
            part, parent = waiting.pop(0)
            role, value, children = ax.attrs(part, ["AXRole", "AXValue", "AXChildren"], strict=True)
            if role == "AXTextArea":
                lines.append(value if isinstance(value, str) else "")
                length += len(lines[-1]) + 1
            elif _holds(role, parent):
                waiting = [(c, role) for c in children or []] + waiting
    return "\n".join(lines)[:limit]
