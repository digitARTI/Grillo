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
import re
import sys
import threading
import time
from collections import Counter

from .i18n import _
from . import desktop, screen, tools, web
from .private_log import said

log = logging.getLogger("grillo.page")

MAC = sys.platform == "darwin"  # the page is read with mac.web.AxEngine, the engine of browse mode

FRESH = 5.0      # seconds within which the same page is answered again without reading it
SHOW = 150       # elements shown at most: the others are found with find
SHOW_TEXT = 1500  # characters of the page's text shown at most (everything with read_text)
NAME_MAX = 200   # characters of an element's label shown at most
_NOTES = 300     # room kept for the notes after the list, so that the answer fits in tools.RESULT_MAX
ASK_TEXT = 12000  # characters of the page's text sent to the model with ask_page (understand.TEXT_MAX)

_last: dict[int, tuple] = {}  # hwnd -> (at, index)
_elements: dict[int, object] = {}  # number -> the element of the page (UI Automation; on macOS the AX one)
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


_LANDMARKS = {80001: "form", 80002: "main", 80003: "navigation", 80004: "search",
              "contentinfo": "footer", "banner": "page header", "complementary": "complementary",
              "region": "region", "form": "form", "search": "search"}  # for the model: always in English


def _say(entry) -> str:
    """How the model sees one element: "link «Contatti»", with the heading level when it has one."""
    name = " ".join(entry.name.split())
    kind = _kind(entry)
    if entry.level == web.NO_LEVEL:
        return f"heading «{name}»" if name else "heading"
    if entry.level:
        return f"heading level {entry.level} «{name}»" if name else f"heading level {entry.level}"
    if entry.ref:
        # From the type and the role, not from web._reference: that one is in the user's language.
        where = _LANDMARKS.get(entry.ref) or _LANDMARKS.get(entry.aria)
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
    if MAC:  # the same choice, with the window numbers of mac/ax.py
        fg = desktop.foreground()
        if fg and desktop.exists(fg) and desktop.title(fg) and not screen.is_own(fg):
            return fg
        if _current and desktop.exists(_current):
            return _current
        return fg
    import win32gui

    fg = win32gui.GetForegroundWindow()
    if fg and win32gui.IsWindow(fg) and win32gui.GetWindowText(fg) and not screen.is_own(fg):
        return fg
    if _current and win32gui.IsWindow(_current):
        return _current
    return fg


def _engine():
    """On macOS the engine of browse mode (mac/web.py), asked on the thread that calls: the assistant's."""
    from .mac import web as mac_web

    return mac_web.AxEngine()


def index(hwnd: int = 0, force: bool = False):
    """The page of a window: the index of web.py, read again only when it is old or asked for."""
    global _current
    hwnd = hwnd or _window_to_read()
    if not hwnd:
        return 0, None
    if MAC:
        engine = _engine()
        alive, title_of, build = desktop.exists(hwnd), engine.window_title, engine.build
    else:
        import win32gui

        alive, title_of, build = win32gui.IsWindow(hwnd), web.window_title, web.build
    if alive:
        _current = hwnd
    with _lock:
        kept = _last.get(hwnd)
    # A link click navigates in the same window: the handle does not change but the page does, so
    # the reading is answered again only while the window still shows the page that was read.
    if kept and not force and time.monotonic() - kept[0] < FRESH and kept[1].voices and kept[1].complete \
            and title_of(hwnd) == kept[1].title:
        return hwnd, kept[1]
    # build() is slow and must not run on the reader's thread (see web.py): it is read here,
    # on the thread that asked for it, and the result is kept for the next calls.
    try:
        idx = web._with_patience(lambda: build(hwnd))
    except web.Unanswered:  # macOS: the browser hangs, asking again at once is no use
        log.info("The browser did not answer: the page of window %s is not read", hwnd)
        return hwnd, None
    if idx is None or not idx.voices:
        return hwnd, None
    with _lock:
        _last[hwnd] = (time.monotonic(), idx)
    return hwnd, idx


def read(find: str = "") -> str:
    """The page in front, numbered like the controls of read_screen, so click works on it."""
    hwnd, idx = index()
    if idx is None:
        title = desktop.title(hwnd)
        return (_("That window is not a web page: use read_screen to read it.")
                if title else _("There is no window in front to read."))
    title = idx.title or desktop.title(hwnd)
    if not title:
        return _("The page is not read yet: try again in a moment.")

    # A word too short for _words ("OK") is searched as it is, not ignored.
    words = _words(find) or ([find.strip().lower()] if find.strip() else [])
    voices = idx.voices
    controls, text = [], []
    for i, v in enumerate(voices):
        if not web._readable(voices, i):
            continue
        if words and not any(w in v.name.lower() for w in words):
            continue
        if v.kind == web._TEXT:
            text.append(" ".join(v.name.split()))
        else:
            controls.append(v)
    if not controls and not text:
        return (f"In the page «{title}» nothing contains «{find}» "
                f"({len(voices)} elements read): read the page without find, or read_text for all its text")

    # The text goes before the list: what does not fit is cut from the end, and a page with a long menu
    # would lose what is written on it.
    out = f"Page «{title}»" + (f", {len(voices)} elements read" if not idx.complete else "") + ":\n"
    body = "\n".join(t for t in dict.fromkeys(text) if t)
    if body:
        cut = ""
        if len(body) > SHOW_TEXT:
            body, cut = body[:SHOW_TEXT], " (only the beginning, all the text with read_text)"
        out += f"Text{cut}:\n{body}\n"
    end = "" if idx.complete else _("\nThe page is still being read: the rest comes with the next reading.")
    lines, left = _numbered(hwnd, controls, bool(words), tools.RESULT_MAX - len(out) - len(end) - _NOTES)
    if body:
        out += "Links, fields and headings:\n"
    out += "\n".join(lines) if lines else "(no link or field here)"
    if any(re.search(r" ×\d+$", line) for line in lines):
        out += ("\n×N: N elements have that same name, the number is the first one; "
                "read_page with find numbers them all")
    if left:
        out += f"\n… and {left} more: use read_page with find to look for something"
    out += end
    log.info("Read the page «%s»: %d elements shown of %d", said(title), len(lines), len(voices))
    return out


def _numbered(hwnd: int, controls: list, one_by_one: bool, room: int) -> tuple[list[str], int]:
    """(the lines "[N] link «Contatti»" that fit in room characters, how many are left out).

    Elements with the same label are one line with their count; one_by_one gives each its own number, or
    the second «Read more» of a page could not be reached (read_screen groups them too)."""
    labels = [_say(v) for v in controls]
    counts, met, same = Counter(labels), Counter(), Counter()
    lines, used, left = [], 0, 0
    for v, label in zip(controls, labels):
        nth = met[label]
        met[label] += 1
        # The number of screen: the same element keeps it from one reading to the next, and click
        # resolves it back with resolve(). A page element has no place of its own here: the key carries an
        # empty rectangle, whose last value tells apart the elements with the same type and name.
        key = (hwnd, _type_of(v), " ".join(v.name.split()))
        place = (0, 0, 0, same[key])
        same[key] += 1
        if nth and not one_by_one:
            continue
        shown = label if len(label) <= NAME_MAX else label[:NAME_MAX] + "…»"
        if counts[label] > 1:
            shown += f" ({nth + 1} of {counts[label]})" if one_by_one else f" ×{counts[label]}"
        if left or len(lines) >= SHOW or used + len(shown) + 12 > room:  # 12: the number and the line break
            left += 1
            continue
        number = screen._number((*key, place))
        with _lock:
            _elements[number] = v.el
        lines.append(f"[{number}] {shown}")
        used += len(lines[-1]) + 1
    return lines, left


def changed() -> None:
    """Something was done on the PC: the pages kept may no longer be what is on the screen, even with the same
    title (a menu that opens, a search in the page). The numbers already given stay valid."""
    with _lock:
        _last.clear()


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

    log.info("Asked about the page «%s»: %s", said(idx.title), said(question))
    return understand.answer_from(idx.title, question, text)


def goal(goal: str, tried: str = "") -> str:
    """Where the mission stands: the page in front, whether the goal looks reached, and what was
    already tried. The page is read (or the reading kept is answered again), so the answer is about
    what is really on the page and not about a title that matches."""
    hwnd, idx = index()
    if idx is None:
        return _("There is no web page to look at: read a page first.")
    from . import understand

    log.info("Asked about the goal «%s» on the page «%s»", said(goal), said(idx.title))
    return understand.goal_from(idx.title, goal, _page_text(idx), tried)
