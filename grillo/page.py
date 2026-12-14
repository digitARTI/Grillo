# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Reading the page of a browser window, as the page and not as the window around it.

`screen.read_screen` reads a window: in a browser that is the toolbar, the tabs and the
address bar mixed with what is written on the page. This module reads the page itself,
through the index of `web.py` (the same one browse mode uses), and answers in the same
numbered form `[N]` as `read_screen`, so `click` works on it unchanged.

The numbers are the ones of `screen`: each element of the page is registered with
`screen._number` and kept in `screen._where`, so the number a reading gives is the number
`click` resolves, and a number seen a few steps ago cannot point to another element.

The element itself is kept in `_elements` and handed to `click` through `screen.resolve`:
`screen._by_number` finds a control again by reading the window, which on a page is both
slow and ambiguous (a page has many links with the same name). Here the element is already
in hand, so it is used as it is.

The reading is the costly one (`web.build`: 0.4-1 s for 2000 elements, see `web.py`), so
it is not done at every call: the last reading of a window is kept and answered again
while it is fresh, and `find` narrows what is shown without reading again.
"""

import logging
import threading
import time

from .i18n import _
from . import screen, web

log = logging.getLogger("grillo.page")

FRESH = 5.0      # seconds within which the same page is answered again without reading it
SHOW = 150       # elements shown at most: the others are found with find
SHOW_TEXT = 1500  # characters of the page's text shown at most (everything with read_text)
ASK_TEXT = 12000  # characters of the page's text sent to the model with ask_page (understand.TEXT_MAX)

_last: dict[int, tuple] = {}  # hwnd -> (at, index)
_elements: dict[int, object] = {}  # number -> the UI Automation element of the page
_current: int = 0  # the last window whose page was read (see _window_to_read)
_lock = threading.Lock()

# web.Entry.kind is the UI Automation control type as a number (web.py caches property 30003);
# screen._TYPES is the same numbers in the words screen.kind_name speaks. The page is shown
# with those words, so a link of the page and a link of a window are named the same way.


def _type_of(entry) -> str:
    """The type in screen's words: the key screen._number and _by_number work with."""
    return screen._TYPES.get(entry.kind, "elemento")


def _kind(entry) -> str:
    return screen.kind_name(_type_of(entry))


def _say(entry) -> str:
    """How the model sees one element: "link «Contatti»", with the heading level when it has one."""
    name = " ".join(entry.name.split())
    kind = _kind(entry)
    if entry.level:
        return f"heading level {entry.level} «{name}»" if name else f"heading level {entry.level}"
    if entry.ref:
        where = {"form": "form", "main": "main", "navigation": "navigation", "search": "search",
                 "footer": "footer", "banner": "page header", "complementary": "complementary",
                 "region": "region"}.get(web._reference(entry.ref, entry.aria))
        if where:
            kind += f" in {where}"
    return f"{kind} «{name}»" if name else kind


def _words(phrase: str) -> list[str]:
    return [w for w in (phrase or "").lower().split() if len(w) > 2]


def _window_to_read() -> int:
    """The window whose page to read. Normally the one in the foreground; but after a click that
    navigated, the foreground is briefly not a window (GetForegroundWindow returns 0) while the
    browser window keeps its handle: the last window read is used, so the new page is read from it.
    The same when Grillo's own window is in front: after a request typed there Windows does not
    always give the foreground back to the browser, and Grillo's window is not a page."""
    import win32gui

    fg = win32gui.GetForegroundWindow()
    if fg and win32gui.IsWindow(fg) and win32gui.GetWindowText(fg) and not screen.is_own(fg):
        return fg
    if _current and win32gui.IsWindow(_current):
        return _current
    return fg


def index(hwnd: int = 0, force: bool = False):
    """The page of a window: the index of web.py, read again only when it is old or asked for."""
    import win32gui

    global _current
    hwnd = hwnd or _window_to_read()
    if not hwnd:
        return 0, None
    if win32gui.IsWindow(hwnd):
        _current = hwnd
    with _lock:
        kept = _last.get(hwnd)
    # A link click navigates in the same window: the handle does not change but the page does, so
    # the reading is answered again only while the window still shows the page that was read.
    if kept and not force and time.monotonic() - kept[0] < FRESH and kept[1].voices \
            and web.window_title(hwnd) == kept[1].title:
        return hwnd, kept[1]
    # build() is slow and must not run on the reader's thread (see web.py): it is read here,
    # on the thread that asked for it, and the result is kept for the next calls.
    idx = web._with_patience(lambda: web.build(hwnd))
    if idx is None or not idx.voices:
        return hwnd, None
    with _lock:
        _last[hwnd] = (time.monotonic(), idx)
    return hwnd, idx


def read(find: str = "") -> str:
    """The page in front, numbered like the controls of read_screen, so click works on it."""
    import win32gui

    hwnd, idx = index()
    if idx is None:
        title = win32gui.GetWindowText(hwnd)
        return (_("That window is not a web page: use read_screen to read it.")
                if title else _("There is no window in front to read."))
    title = idx.title or win32gui.GetWindowText(hwnd)
    if not title:
        return _("The page is not read yet: try again in a moment.")

    words = _words(find)
    voices = idx.voices
    kept = []
    for i, v in enumerate(voices):
        if not web._readable(voices, i):
            continue
        if words and not any(w in v.name.lower() for w in words):
            continue
        kept.append(v)
        if len(kept) >= SHOW * 4:  # enough to choose: the rest is found with find
            break

    lines, seen, shown = [], set(), 0
    text = []
    for v in kept:
        name = " ".join(v.name.split())
        if v.kind == web._TEXT:
            if name and name not in seen:
                seen.add(name)
                text.append(name)
            continue
        label = _say(v)
        if label in seen:  # the same link twice on a page: said once, with how many
            continue
        seen.add(label)
        # The number of screen: the same element keeps it from one reading to the next, and click
        # resolves it back (screen._by_number matches on type, name and place; a page element has
        # no place of its own here, so the key carries no rectangle and _by_number falls back to
        # the elements with the same type and name).
        key = (hwnd, _type_of(v), name, (0, 0, 0, 0))
        number = screen._number(key)
        with _lock:
            _elements[number] = v.el
        lines.append(f"[{number}] {label}")
        shown += 1
        if shown >= SHOW:
            break

    if not lines and not text:
        return (f"In the page «{title}» nothing contains «{find}» "
                f"({len(idx.voices)} elements read): read the page without find, or read_text for all its text")

    out = f"Page «{title}»" + (f", {len(idx.voices)} elements read" if not idx.complete else "") + ":\n"
    out += "\n".join(lines) if lines else "(no link or field here)"
    if shown >= SHOW:
        out += f"\n… and more: use read_page with find to look for something"
    body = "\n".join(text)
    if body:
        cut = ""
        if len(body) > SHOW_TEXT:
            body, cut = body[:SHOW_TEXT], " (only the beginning, all the text with read_text)"
        out += f"\nText{cut}:\n{body}"
    if not idx.complete:
        out += _("\nThe page is still being read: the rest comes with the next reading.")
    log.info("Read the page «%s»: %d elements shown of %d", title, shown, len(idx.voices))
    return out


def forget(hwnd: int = 0) -> None:
    """Drops the reading kept of a window: after an action the page has changed."""
    import win32gui

    with _lock:
        _last.pop(hwnd or win32gui.GetForegroundWindow(), None)
        for n in [n for n, k in screen._where.items() if k and k[0] == (hwnd or win32gui.GetForegroundWindow())]:
            _elements.pop(n, None)


def resolve(number: int):
    """The element of the page behind a number, or None: click uses it before reading the window."""
    with _lock:
        return _elements.get(number)


def _page_text(idx) -> str:
    """The text of the page to answer a question from: what is written on it and the name of its links
    and fields, one per line, each said once. The reading is the one kept, so nothing is read again."""
    voices = idx.voices
    lines, seen = [], set()
    for i, v in enumerate(voices):
        if not web._readable(voices, i):
            continue
        name = " ".join(v.name.split())
        if name and name not in seen:
            seen.add(name)
            lines.append(name)
    return "\n".join(lines)[:ASK_TEXT]


def ask(question: str) -> str:
    """Answers a question about the page in front from the page's text, through the model: the page has
    already been read, so this does not read the screen again, it only asks what the text says."""
    hwnd, idx = index()
    if idx is None:
        return _("There is no web page to ask about: read a page first.")
    text = _page_text(idx)
    if not text.strip():
        return _("The page has no text to answer from.")
    from . import understand

    log.info("Asked about the page «%s»: %s", idx.title, question[:80])
    return understand.answer_from(idx.title, question, text)


def goal(goal: str, tried: str = "") -> str:
    """Where the mission stands: the page in front, whether the goal looks reached, and what was
    already tried. The page is read (or the reading kept is answered again), so the answer is about
    what is really on the page and not about a title that matches."""
    hwnd, idx = index()
    if idx is None:
        return _("There is no web page to look at: read a page first.")
    from . import understand

    log.info("Asked about the goal «%s» on the page «%s»", goal[:80], idx.title)
    return understand.goal_from(idx.title, goal, _page_text(idx), tried)
