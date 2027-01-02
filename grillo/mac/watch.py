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
from itertools import islice

import objc

from .. import unexpected
from ..app_modules import programs
from ..app_modules.watch import MAX_FIELDS, MAX_TEXT, WatchModule, as_is, says_nothing
from ..consequences import Field, Snapshot
from . import ax, events

log = logging.getLogger("grillo.watch")

READ_WAIT = 0.15      # seconds for each text, as on Windows
ROUND_WAIT = 0.3      # and for all of them: the reader waits
HUNG_FOR = 2.0        # seconds in which, at most, a question without an answer holds the next ones
SEARCH_AGAIN = 10.0   # seconds between two searches of the same window, when a text found has gone
FIND_AGAIN = 2.0      # seconds between two searches of a followed element that is not there
LONGEST = 60.0        # both grow up to this, each time nothing is found
SEARCH_ELEMENTS, SEARCH_TIME = 1500, 1.5  # elements looked at, and seconds, at most
PATH_LEVELS = 40
BROTHERS_MAX = 500    # elements of a parent among which one can be known by its place
PATH_TIME = 1.0       # seconds to find out the place of an element: the reader waits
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


def _pause(first: float, failures: int) -> float:
    return min(first * 3 ** min(failures, 9), LONGEST)


def _walk(window: int, skipped: set[str]):
    """(element, role, subrole, identifier) of what the window shows, in its order. Raises ax.Hung if the program does
    not answer, or is so slow that the time ends."""
    root = ax.element(window)
    if ax.answer(root, "AXRole") is None:
        raise ax.Hung
    bounds = ax.frame(*ax.attrs(root, ["AXPosition", "AXSize"]))
    end, seen, stack = time.monotonic() + SEARCH_TIME, 0, [root]
    while stack and seen < SEARCH_ELEMENTS:
        if time.monotonic() >= end:
            raise ax.Hung
        el = stack.pop()
        seen += 1
        role, subrole, identifier, position, extent, children = ax.attrs(
            el, ["AXRole", "AXSubrole", "AXIdentifier", "AXPosition", "AXSize", "AXChildren"], strict=True)
        if role in skipped:
            continue
        place = ax.frame(position, extent)
        if el is not root and place and bounds and (place[2] <= bounds[0] or place[0] >= bounds[2]
                                                    or place[3] <= bounds[1] or place[1] >= bounds[3]):
            continue
        if el is not root:
            yield el, role, subrole, identifier
        stack += reversed(list(children or []))


_TEXTS = ["AXValue", "AXTitle", "AXDescription"]


def _text(value, title, description) -> str:
    """The value of an element, or its name."""
    if isinstance(value, (int, float)):
        return f"{value:g}"
    return ax.text(value) or ax.text(title) or ax.text(description)


def chosen(window: int) -> tuple[list, bool]:
    """The elements of the window worth watching, at most MAX_FIELDS; False if the program has not answered to the end:
    there may be others."""
    out: list = []
    try:
        title = ax.answer(ax.element(window), "AXTitleUIElement")
        for el, role, subrole, _identifier in _walk(window, _SKIPPED):
            if title is not None and ax.same(el, title):
                continue
            field = role == "AXTextField" and subrole != "AXSecureTextField"
            if not field and role != "AXStaticText":
                continue
            text = _text(*ax.attrs(el, _TEXTS, strict=True))
            if len(text) <= MAX_TEXT and (field or text.strip()):
                out.append(el)
                if len(out) >= MAX_FIELDS:
                    break
    except ax.Hung:
        return out, False
    return out, True


# --- an element known by its place --------------------------------------------------------------------------------

def _same_kind(parent, role: str, end: float):
    """The children of that role, one question each: only the first BROTHERS_MAX are looked at. Raises ax.Hung at the
    time `end`, when nobody waits for the answer any more."""
    for child in islice(ax.answer(parent, "AXChildren") or [], BROTHERS_MAX):
        if time.monotonic() >= end:
            raise ax.Hung
        if ax.answer(child, "AXRole") == role:
            yield child


def path_of(el) -> str:
    """The place of an element in its window; "" if it is not in one, or among too many, or the program is too slow."""
    try:
        return _path_of(el, time.monotonic() + PATH_TIME)
    except ax.Hung:
        return ""


def _path_of(el, end: float) -> str:
    steps: list[str] = []
    for _level in range(PATH_LEVELS):
        role, parent = ax.attrs(el, ["AXRole", "AXParent"]) if el is not None else (None, None)
        if role in _WINDOWS:
            return "".join(reversed(steps))
        if role is None or parent is None:
            return ""
        n = next((i for i, c in enumerate(_same_kind(parent, role, end)) if ax.same(c, el)), None)
        if n is None:
            return ""
        steps.append(f"/{role}:{n}")
        el = parent
    return ""


def _at(window: int, path: str):
    el, end = ax.element(window), time.monotonic() + SEARCH_TIME
    for step in path.split("/")[1:]:
        role, _sep, n = step.partition(":")
        el = next(islice(_same_kind(el, role, end), int(n), None), None) if n.isdigit() else None
        if el is None:
            return None
    return el


def find(window: int, identifier: str, kind: int | None):
    """The followed element, by its AXIdentifier and kind (the identifiers can repeat), or by its place.
    Raises ax.Hung."""
    if identifier.startswith("/AX"):
        return _at(window, identifier)
    return next((el for el, role, subrole, its in _walk(window, {"AXMenuBar"})
                 if its == identifier and kind in (None, ax.uia_type(role, subrole))), None)


# --- the fields ----------------------------------------------------------------------------------------------------

class _AxText:
    """The text of an element, as a Source (consequences.py): None if it cannot be read."""

    def __init__(self, module: "MacWatchModule", el=None, key: str = ""):
        self.module, self.el, self.key = module, el, key
        self.stalled = False

    def begin(self) -> None:
        self.module.begin_round()

    def read(self) -> str | None:
        if self.module.is_restless(self.key):
            self.stalled = False
            return None
        return self.raw()

    def raw(self) -> str | None:
        self.stalled = False
        if self.el is None:
            return None
        answer = self.module.ask(self._here)
        self.stalled = answer is None
        if self.stalled:
            return None
        there, text = answer
        if not there:
            self.gone()
        return text

    def _here(self) -> tuple[bool, str | None]:
        role, subrole, *texts = ax.attrs(self.el, ["AXRole", "AXSubrole", *_TEXTS], strict=True)
        if role is None:
            return False, None
        return True, None if subrole == "AXSecureTextField" else _text(*texts)

    def gone(self) -> None:
        self.module.found_gone = True


class _Followed(_AxText):
    """A followed element: looked for again, on another thread, when it is not there."""

    def __init__(self, module: "MacWatchModule", window: int, item: dict):
        super().__init__(module)
        self.window, self.id, self.kind = window, str(item["id"]), item.get("tipo")
        self.looking = False
        self.looked = self.tried = float("-inf")   # the last search at its time, and the last of all
        self.failures = 0      # searches at their time that have not found it, one after the other
        self.focus = None      # the element with the focus at the last look
        self.moved = False     # the focus moved since the last search
        self.early = False     # the search ahead of time of this pause is already spent
        self.absent = False    # it was not there since the fields were last taken: its text will be new

    def raw(self) -> str | None:
        self.search()
        self.absent = self.absent or self.el is None
        return super().raw()

    def search(self, now: bool = False) -> None:
        """now: without waiting for the pause, which grows with the searches that find nothing. When the focus moves the
        window may have changed: one search ahead of time, once in each pause, or moving in a list would search the
        window all the time."""
        focus = (getattr(self.module.l, "_last_element", None) or {}).get("rid")
        if focus != self.focus:
            self.focus, self.moved = focus, True
        if self.el is not None or self.looking:
            return
        t = time.monotonic()
        due = now or t - self.looked >= _pause(FIND_AGAIN, max(0, self.failures - 1))
        if not due and (self.early or not self.moved or t - self.tried < FIND_AGAIN):
            return
        self.looking, self.tried, self.moved, self.early = True, t, False, not due
        if due:
            self.looked = t
        _in_background(lambda: self._look(due))

    def _look(self, due: bool) -> None:
        try:
            self.el = find(self.window, self.id, self.kind)
            self.module.news = self.module.news or self.el is not None
        except ax.Hung:
            pass
        finally:
            self.failures = 0 if self.el is not None else self.failures + due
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
        self._unanswered = 0             # the last searches to which the program has not answered
        self._round_end = float("inf")   # when the time of this round of readings ends
        self._waiting: tuple[threading.Event, float] | None = None   # the question without an answer, and since when
        self._sources: dict[str, _Followed] = {}

    def fields(self, window: int) -> list[Field]:
        from ..settings import read

        if window != self._window:
            self._window, self._program = window, programs.for_window(window)
            self._moved, self._idle, self._auto, self._sources = {}, None, [], {}
            self._searched, self.found_gone, self.news = float("-inf"), False, False
            self._unanswered, self._waiting = 0, None
        self._pinned = []
        for item in self.followed.of(self._program):
            key = f"f{item['id']}"
            source = self._sources.setdefault(key, _Followed(self, window, item))
            source.search()
            source.absent = False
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

    # The reader waits for these readings: a round of them has a limit of its own, and while a question has no answer
    # no other is asked. Not a pause: a program often is busy for a moment after a key, and its change is said only if
    # it is read soon.

    def begin_round(self) -> None:
        self._round_end = time.monotonic() + ROUND_WAIT

    def ask(self, question):
        """The answer of question(), None if the program does not give it in time."""
        now = time.monotonic()
        left = self._round_end - now
        if left <= 0 or self._waiting and not self._waiting[0].is_set() and now - self._waiting[1] < HUNG_FOR:
            return None
        answered = threading.Event()

        def asked():
            try:
                return question()
            finally:
                answered.set()

        answer = events._ask(asked, None, min(READ_WAIT, left), _asker)
        self._waiting = (answered, now) if answer is None else None
        return answer

    def _read_idle(self) -> dict[str, str | None]:
        self.begin_round()
        texts: dict[str, str | None] = {}
        for f in self._auto:
            texts[f.key] = f.source.raw()
            if f.source.stalled:
                break
        return texts

    def consequence(self, kind: str, before: Snapshot, after: Snapshot) -> str | None:
        """A field without a text before was not read in time: it is not new, unless it was followed and not there."""
        def known(key: str) -> bool:
            return key in before or key in self._sources and self._sources[key].absent

        return super().consequence(kind, before, {k: v for k, v in after.items() if known(k)})

    def report(self, level: int) -> str | None:
        for source in self._sources.values():
            source.search(now=True)
        return super().report(level)

    def _front(self) -> int:
        return self.l._front()

    def _search_due(self) -> bool:
        from ..settings import read

        d = getattr(self.l, "_last_element", None)
        if self._searching or not self._window or not says_nothing(d) or self.can_write(d):
            return False
        since = time.monotonic() - self._searched
        if since < _pause(SEARCH_AGAIN, max(0, self._unanswered - 1)):
            return False
        if self._searched > float("-inf") and not self.found_gone and not self._unanswered:
            return False
        return self.l.module is self and bool(read("reader.watch_fields")) and self._front() == self._window

    def _search(self, window: int) -> None:
        """On its own thread."""
        whole = False
        try:
            began = time.monotonic()
            elements, whole = chosen(window)
            found = []
            for el in elements:
                key = f"w{ax.identity(el)}"
                found.append(Field(key, "", _AxText(self, el, key), as_is))
            if window == self._window and (whole or found) and [f.key for f in found] != [f.key for f in self._auto]:
                self._auto, self.news = found, True
            log.debug("Fields found: %d, in %.0f ms%s", len(found), (time.monotonic() - began) * 1000,
                      "" if whole else ", the program has not answered to the end")
        finally:
            if window == self._window:
                self._unanswered = 0 if whole else self._unanswered + 1
            self._searching = False

    def toggle_follow(self, d: dict, window: int) -> str:
        if not d.get("id_auto"):
            d = {**d, "id_auto": events._ask(lambda: path_of(self.l._object()), "", 2 * PATH_TIME)}
        return super().toggle_follow(d, window)
