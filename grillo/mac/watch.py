# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The default module on macOS: in a program without a module of its own, it says what a key changed. What is said, and
when, is decided in app_modules/watch.py as on Windows; here the fields are found with Apple's accessibility API.

- By itself it watches the short texts and the fields that the window shows outside its lists, tables, pages and
  toolbars. A window can hold thousands of elements, each a question to the program: the search runs on a thread of its
  own, only while the focus is on an element that says nothing by itself, and the reader takes what it found at its
  next turn (Module.watch, about once a second).
- An element followed with Grillo+Shift+P is known by its AXIdentifier. Many programs give none: then by its place in
  the window, as "/AXGroup:1/AXStaticText:0" (at each level the kind and which one of that kind).
"""

import logging
import threading
import time

import objc

from .. import unexpected
from ..app_modules import programs
from ..app_modules.watch import MAX_FIELDS, MAX_TEXT, WatchModule, as_is, says_nothing
from ..consequences import Field
from . import ax, events

log = logging.getLogger("grillo.watch")

READ_WAIT = 0.15      # seconds for each text, as on Windows
SEARCH_AGAIN = 10.0   # seconds between two searches of the same window, when a text found has gone
FIND_AGAIN = 2.0      # seconds between two searches of a followed element that is not there
SEARCH_ELEMENTS, SEARCH_TIME = 1500, 1.5  # elements looked at, and seconds, at most
PATH_LEVELS = 40
# Read in another way (rows, pages, documents), or not about what a key does.
_SKIPPED = {"AXWebArea", "AXTable", "AXOutline", "AXList", "AXGrid", "AXBrowser", "AXToolbar", "AXMenuBar", "AXMenu",
            "AXTextArea", "AXScrollBar"}
_WINDOWS = {"AXWindow", "AXSheet"}
_asker = events._PooledAsker("grillo-fields")  # its own: a slow text does not hold the questions about the focus


def _in_background(fn) -> None:
    def pooled() -> None:
        with objc.autorelease_pool():
            try:
                fn()
            except Exception:
                unexpected.note()

    threading.Thread(target=pooled, name="grillo-fields-search", daemon=True).start()


def _walk(window: int, skipped: set[str]):
    """(element, role, subrole) of what the window shows, in its order. Raises ax.Hung if the program hangs."""
    root = ax.element(window)
    if ax.answer(root, "AXRole") is None:
        return
    bounds = ax.frame(*ax.attrs(root, ["AXPosition", "AXSize"]))
    end, seen, stack = time.monotonic() + SEARCH_TIME, 0, [root]
    while stack and seen < SEARCH_ELEMENTS and time.monotonic() < end:
        el = stack.pop()
        seen += 1
        role, subrole, position, extent, children = ax.attrs(el, ["AXRole", "AXSubrole", "AXPosition", "AXSize",
                                                                  "AXChildren"])
        if role in skipped:
            continue
        place = ax.frame(position, extent)
        if el is not root and place and bounds and (place[2] <= bounds[0] or place[0] >= bounds[2]
                                                    or place[3] <= bounds[1] or place[1] >= bounds[3]):
            continue
        if el is not root:
            yield el, role, subrole
        stack += reversed(list(children or []))


def _text(el) -> str:
    """The value of an element, or its name."""
    value = ax.attr(el, "AXValue")
    if isinstance(value, (int, float)):
        return f"{value:g}"
    return ax.text(value) or ax.text(ax.attr(el, "AXTitle")) or ax.text(ax.attr(el, "AXDescription"))


def chosen(window: int) -> list:
    """The elements of the window worth watching, at most MAX_FIELDS."""
    out, title = [], ax.attr(ax.element(window), "AXTitleUIElement")
    for el, role, subrole in _walk(window, _SKIPPED):
        if title is not None and ax.same(el, title):
            continue
        field = role == "AXTextField" and subrole != "AXSecureTextField"
        if not field and role != "AXStaticText":
            continue
        text = _text(el)
        if len(text) <= MAX_TEXT and (field or text.strip()):
            out.append(el)
            if len(out) >= MAX_FIELDS:
                break
    return out


# --- an element known by its place --------------------------------------------------------------------------------

def _same_kind(parent, role: str) -> list:
    return [c for c in ax.attr(parent, "AXChildren") or [] if ax.attr(c, "AXRole") == role]


def path_of(el) -> str:
    """The place of an element in its window; "" if it is not in one."""
    steps: list[str] = []
    for _level in range(PATH_LEVELS):
        role, parent = ax.attrs(el, ["AXRole", "AXParent"]) if el is not None else (None, None)
        if role in _WINDOWS:
            return "".join(reversed(steps))
        if role is None or parent is None:
            return ""
        n = next((i for i, c in enumerate(_same_kind(parent, role)) if ax.same(c, el)), None)
        if n is None:
            return ""
        steps.append(f"/{role}:{n}")
        el = parent
    return ""


def _at(window: int, path: str):
    el = ax.element(window)
    for step in path.split("/")[1:]:
        role, _sep, n = step.partition(":")
        here = _same_kind(el, role)
        if not n.isdigit() or int(n) >= len(here):
            return None
        el = here[int(n)]
    return el


def find(window: int, identifier: str, kind: int | None):
    """The followed element, by its AXIdentifier and kind (the identifiers can repeat), or by its place."""
    if identifier.startswith("/AX"):
        return _at(window, identifier)
    return next((el for el, role, subrole in _walk(window, {"AXMenuBar"})
                 if ax.attr(el, "AXIdentifier") == identifier and kind in (None, ax.uia_type(role, subrole))), None)


# --- the fields ----------------------------------------------------------------------------------------------------

class _AxText:
    """The text of an element, as a Source (consequences.py): None if it cannot be read."""

    def __init__(self, module: "MacWatchModule", el=None, key: str = ""):
        self.module, self.el, self.key = module, el, key
        self.stalled = False

    def read(self) -> str | None:
        if self.module.is_restless(self.key):
            self.stalled = False
            return None
        return self.raw()

    def raw(self) -> str | None:
        if self.el is None:
            return None
        answer = events._ask(self._here, None, READ_WAIT, _asker)
        self.stalled = answer is None
        if self.stalled:
            return None
        there, text = answer
        if not there:
            self.gone()
        return text

    def _here(self) -> tuple[bool, str | None]:
        if ax.answer(self.el, "AXRole") is None:
            return False, None
        return True, None if ax.attr(self.el, "AXSubrole") == "AXSecureTextField" else _text(self.el)

    def gone(self) -> None:
        self.module.found_gone = True


class _Followed(_AxText):
    """A followed element: looked for again, on another thread, when it is not there."""

    def __init__(self, module: "MacWatchModule", window: int, item: dict):
        super().__init__(module)
        self.window, self.id, self.kind = window, str(item["id"]), item.get("tipo")
        self.looking, self.looked = False, float("-inf")

    def raw(self) -> str | None:
        self.search()
        return super().raw()

    def search(self) -> None:
        if self.el is None and not self.looking and time.monotonic() - self.looked >= FIND_AGAIN:
            self.looking, self.looked = True, time.monotonic()
            _in_background(self._look)

    def _look(self) -> None:
        try:
            self.el = find(self.window, self.id, self.kind)
            self.module.news = self.module.news or self.el is not None
        finally:
            self.looking = False

    def gone(self) -> None:
        self.el = None


class MacWatchModule(WatchModule):
    def __init__(self, reader, followed=None):
        super().__init__(reader, followed)
        self.news = False         # something was found: the reader must take the fields again
        self.found_gone = False   # a text found by itself is no longer there
        self._searching = False
        self._searched = float("-inf")   # when the window was last searched
        self._sources: dict[str, _Followed] = {}

    def fields(self, window: int) -> list[Field]:
        from ..settings import read

        if window != self._window:
            self._window, self._program = window, programs.for_window(window)
            self._moved, self._idle, self._auto, self._sources = {}, None, [], {}
            self._searched, self.found_gone, self.news = float("-inf"), False, False
        self._pinned = []
        for item in self.followed.of(self._program):
            key = f"f{item['id']}"
            source = self._sources.setdefault(key, _Followed(self, window, item))
            source.search()
            self._pinned.append(Field(key, str(item.get("nome") or ""), source, as_is))
        if not read("reader.watch_fields"):
            self._auto = []
        return self._pinned + self._auto

    def watch(self, now: float) -> list[str]:
        if self._search_due():
            self._searching, self._searched, self.found_gone = True, time.monotonic(), False
            window = self._window
            _in_background(lambda: self._search(window))
        if self.news:
            self.news = False
            if self.l.module is self:  # otherwise they are asked when the focus comes back to this program
                self.l.fields_again(self._window)
        return super().watch(now)

    def _front(self) -> int:
        return self.l._front()

    def _search_due(self) -> bool:
        from ..settings import read

        d = getattr(self.l, "_last_element", None)
        if self._searching or not self._window or not says_nothing(d) or self.can_write(d):
            return False
        since = time.monotonic() - self._searched
        if since < SEARCH_AGAIN or self._searched > float("-inf") and not self.found_gone:
            return False
        return self.l.module is self and bool(read("reader.watch_fields")) and self._front() == self._window

    def _search(self, window: int) -> None:
        """On its own thread."""
        try:
            began = time.monotonic()
            found = []
            for el in chosen(window):
                key = f"w{ax.identity(el)}"
                found.append(Field(key, "", _AxText(self, el, key), as_is))
            if window == self._window:
                self._auto, self.news = found, True
                log.debug("Fields found: %d, in %.0f ms", len(found), (time.monotonic() - began) * 1000)
        finally:
            self._searching = False

    def toggle_follow(self, d: dict, window: int) -> str:
        if not d.get("id_auto"):
            d = {**d, "id_auto": events._ask(lambda: path_of(self.l._object()), "")}
        return super().toggle_follow(d, window)
