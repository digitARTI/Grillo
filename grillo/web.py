# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Web pages for the screen reader (phase C): browse mode in Edge and Chrome.

Inside a page the letters do not go to the browser but to the reader, as in NVDA: H the next
heading, K the link, F the field, T the table, D the landmark, with Shift
for backwards; up and down arrows to move through the page one element at a time; Enter to activate.
When the focus enters a field it switches by itself to typing mode, and the keys go back
to the page.

Reading a page's tree is costly (measured: about half a millisecond per element, one second
for 2000 elements), so it is not done at every key: the page is read once, in a separate
thread, and the keys search in that index. The index is rebuilt when the window title changes
and, if it is old, after each key: the key answers right away with what is there.

A new page is read in two steps. Almost all the time goes into the single question to the browser
(FindAllBuildCache: 400-900 ms in Edge, about one second in Chrome for 2000 elements; the loop in
Python weighs 150-200), and that question cannot be stopped halfway. So the first step reads
only the start of the page with the TreeWalker, one element per question (more costly per element, but it
can stop whenever it wants): the keys work after 0.1-0.3 s instead of 0.4-1.3 (tools/measure_page.py,
cold). The second step is the usual reading, and its index takes the place of the first
staying on the same element; while it is being read the browser answers the other questions. A key
that reaches the end of the partial index waits for the rest instead of saying "there are no more".
A short page is read whole by the first step, and that is enough. When the index is reread for the
same page the first step is not needed: the old one is already there.

`Page` holds the keys, the cursor, the two modes and the phrases, the same on every system; whatever is asked of the
browser goes through its engine (`UiaEngine`: UI Automation, on Windows; `AxEngine` of mac/web.py on macOS).
"""

import bisect
import ctypes
import logging
import queue
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable

from . import command_gate, events, text_units, unexpected, voice_language
from .i18n import _, ngettext
from .private_log import said
from .reader_text import character
from .settings import read
from .keys import VK

log = logging.getLogger("grillo.web")
WINDOWS = sys.platform == "win32"
user32 = ctypes.WinDLL("user32", use_last_error=True) if WINDOWS else None  # on macOS: not there, not called

BROWSER = {"msedge.exe", "chrome.exe"}
# Programs whose window holds more than one document (Thunderbird: the list, the message, the account page): their page
# is the document with the focus, not the first one in the window (app_modules/thunderbird.py).
SEVERAL_DOCUMENTS = {"thunderbird"}
_DOCUMENT_DEPTH = 40  # levels climbed from the focus looking for its document
_REREADS = 3  # times the page is read again when it was the wrong document, before waiting for the next focus
OLD_VALUE = read("web.reread_after")  # seconds after which, at a key, the index is rebuilt (in the background)
REREAD_SHARE = 5  # a page is reread after at least this many times the time its reading takes
MINE = 1.5       # seconds within which a focus on the element just reached is the reader's doing
_PARTS_AHEAD = 2  # a focus this many elements after the one reached is still on it (its first part)
_PARTS_DEPTH = 3  # or this many levels inside it
FIRST_COUNT = 200     # elements read by the first step: more than the first screen, for the first keys
FIRST_STEP = 0.2  # seconds at most for the first step, even if it has not reached FIRST_COUNT
# Seconds that a key that reached the end of the partial index waits for the rest. Another key or
# the focus moving already cancel it; this is only a common-sense limit.
WAIT = 30.0

_NO_HEADING = 80050  # HeadingLevel: 80050 none, 80051 level 1, ...
_PROPERTIES = {"rid": 30000, "nome": 30005, "tipo": 30003, "titolo": 30173, "rif": 30157, "aria": 30101,
              "tab": 30009, "aria_valori": 30102, "valore": 30045, "lingua": 30015}
_DOCUMENT, _TEXT, _LINE, _TABLE, _FIELD, _COMBO_BOX = 50030, 50020, 50029, 50036, 50004, 50003
_LIST_ITEM = 50007
NO_LEVEL = 10  # the level of a heading whose level the browser does not give (Gecko): above those of HTML
_LINK, _BUTTON, _CHECKBOX, _RADIO, _IMAGE, _LIST = 50005, 50000, 50002, 50013, 50006, 50008
# Elements that, to work, want the arrows or the letters: arriving there with Tab you type.
_WRITES = {_FIELD, _COMBO_BOX, _LIST, 50007, 50015, 50016, 50019, 50011, 50024, _RADIO}
# Their announcement depends on how they are now. Slider and spin box: the value (the day, month and year of a date
# field are spin boxes: without it, reading them with the arrows said "Day, spin button" and nothing else).
_WITH_STATE = {_FIELD, _COMBO_BOX, _CHECKBOX, _RADIO, 50015, 50016}


def _reference(ref: int, aria: str) -> str:
    """How an entry's landmark is said: from the UI Automation type, otherwise from the ARIA role."""
    by_kind = {80001: _("form"), 80002: _("main"), 80003: _("navigation"), 80004: _("search")}
    by_aria = {"contentinfo": _("footer"), "banner": _("page header"), "complementary": _("complementary"),
                "region": _("region"), "form": _("form"), "search": _("search")}
    return by_kind.get(ref) or by_aria.get(aria, "")


def _per_level(n: int) -> Callable[[], str]:
    return lambda: _("more level {level} headings").format(level=n)


# key -> (how "there are no more" is said, condition on the index entry); the text is
# translated when needed, not at import
WHICH: dict[int, tuple[Callable[[], str], Callable]] = {
    VK["h"]: (lambda: _("more headings"), lambda v: v.level > 0),
    VK["k"]: (lambda: _("more links"), lambda v: v.kind == _LINK),
    VK["f"]: (lambda: _("more fields"), lambda v: v.kind in _WITH_STATE),
    VK["e"]: (lambda: _("more edit fields"), lambda v: v.kind == _FIELD),
    VK["b"]: (lambda: _("more buttons"), lambda v: v.kind == _BUTTON),
    VK["x"]: (lambda: _("more check boxes"), lambda v: v.kind == _CHECKBOX),
    VK["c"]: (lambda: _("more combo boxes"), lambda v: v.kind == _COMBO_BOX),
    VK["r"]: (lambda: _("more radio buttons"), lambda v: v.kind == _RADIO),
    VK["t"]: (lambda: _("more tables"), lambda v: v.kind == _TABLE),
    VK["d"]: (lambda: _("more landmarks"), lambda v: v.ref != 0),
    VK["g"]: (lambda: _("more images"), lambda v: v.kind == _IMAGE),
    VK["l"]: (lambda: _("more lists"), lambda v: v.kind == _LIST),
    **{VK[str(n)]: (_per_level(n), lambda v, n=n: v.level == n) for n in range(1, 7)},
}
_UP, _DOWN, _LEFT, _RIGHT, _ENTER, _SPACE, _ESC = (VK["su"], VK["giu"], VK["sinistra"], VK["destra"],
                                                         VK["invio"], VK["spazio"], VK["esc"])
_HOME, _END = VK["inizio"], VK["fine"]
# (with Ctrl+Alt, key): what the reader takes in a page, in the two modes
# ("bare", key): the arrow alone, a letter; ("word", key): the arrow with the word modifier (Option on the Mac, Ctrl on Windows)
_NAVIGATION_KEYS = frozenset({(False, vk) for vk in (*WHICH, _UP, _DOWN, _ENTER, _SPACE)}
                               | {(True, vk) for vk in (_UP, _DOWN, _LEFT, _RIGHT)}
                               | {(kind, vk) for kind in ("bare", "word") for vk in (_LEFT, _RIGHT)}
                               | {("word", vk) for vk in (_HOME, _END)})  # Ctrl+Home, Ctrl+End: the start, the end
_CHARACTER, _WORD = events.CHARACTER, events.WORD  # read at import: the test fixtures set web.events to None
_TYPING_KEYS = frozenset({(False, _ESC)})


def _in_language(v: "Entry", words: str) -> dict:
    """What voice.say needs to say the words of an entry in their language; nothing if the page gives none."""
    return {"language": v.lang, "name": words} if v.lang else {}


class Unanswered(Exception):
    """Raised by the engine's build and build_start (on macOS): the browser hangs, trying again at once is no use."""


class Entry:
    """An index entry: an element of the page with the little that is needed to look it up and say it."""
    __slots__ = ("el", "rid", "name", "kind", "level", "ref", "aria", "tab", "lang")

    def __init__(self):
        self.lang = ""  # the language of its text, if the page says one (voice_language.code)


class Index:
    def __init__(self, hwnd: int, title: str):
        # ms: how long we waited before being able to use the keys (with two steps, the first);
        # ms_tutto (ms_all): how much it cost to read the whole page (with two steps, the sum; 0 if not yet known).
        self.hwnd, self.title, self.when, self.ms, self.ms_total = hwnd, title, time.perf_counter(), 0.0, 0.0
        self.voices: list[Entry] = []
        self.by_rid: dict[tuple, int] = {}
        self.doc_rid: tuple = ()
        self.complete = True  # False: only the start of the page (the first step), the rest is coming
        self.of_focus = False  # the document of the focus, in a window with more than one (SEVERAL_DOCUMENTS)


@dataclass(frozen=True)
class Cell:
    """A table cell where Ctrl+Alt+arrows arrived. header: the column header, only when the column has changed."""

    rid: tuple
    text: str
    header: str
    row: int  # from zero, like column
    column: int


def window_title(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value.strip()


_open_request = None


def _cache():
    global _open_request
    if _open_request is None:
        r = events.uia().CreateCacheRequest()
        for pid in _PROPERTIES.values():
            r.AddProperty(pid)
        _open_request = r
    return _open_request


def _rid(value) -> tuple:
    """The identifier of an element as the index keeps it: on macOS it is a plain number (ax.identity)."""
    if isinstance(value, int):
        return (value,)
    try:
        return tuple(int(x) for x in value) if value is not None else ()
    except (TypeError, ValueError):
        return ()


def _add(index: Index, el) -> None:
    """An element read with the _PROPERTIES cache, at the end of the index. A text on many lines (the text of a plain
    message, which Gecko gives as a single element) becomes one entry per line: the arrows go through it line by
    line, as they do through the paragraphs of a page."""
    value = {}
    for name, pid in _PROPERTIES.items():
        try:
            value[name] = el.GetCachedPropertyValue(pid)
        except Exception:
            unexpected.note()
            value[name] = None
    rid, raw = _rid(value["rid"]), str(value["nome"] or "")
    kind = value["tipo"]
    if index.of_focus and kind == _FIELD and not value["tab"]:
        kind = _TEXT  # Thunderbird without its own UI Automation: a paragraph of the message comes as a read-only field
    title = value["titolo"] if isinstance(value["titolo"], int) else _NO_HEADING
    level = title - _NO_HEADING if _NO_HEADING < title <= _NO_HEADING + 9 else 0
    if not level and str(value["aria"] or "") == "heading":
        level = _aria_level(value["aria_valori"])  # Gecko: the heading level is only among the ARIA properties
    if kind == _LINK and not raw.strip():
        raw = _link_name(value["valore"])  # an image link without a description: where it goes, as the reader's own
    lines = [" ".join(line.split()) for line in raw.splitlines()] if kind == _TEXT and not level else []
    lines = [line for line in lines if line]
    index.by_rid[rid] = len(index.voices)
    for name in lines if len(lines) > 1 else [" ".join(raw.split())]:
        v = Entry()
        v.el, v.rid, v.name = el, rid, name
        v.kind, v.aria, v.tab = kind, str(value["aria"] or ""), bool(value["tab"])
        v.level = level
        v.lang = voice_language.code(value["lingua"])
        v.ref = value["rif"] if isinstance(value["rif"], int) else 0
        index.voices.append(v)


def _link_name(address) -> str:
    """What a link without a name is called: the last part of its address, or the site, or the address written in
    it (an e-mail)."""
    from urllib.parse import unquote, urlsplit

    address = str(address or "").strip()
    try:
        parts = urlsplit(address)
    except ValueError:
        return ""
    if parts.scheme == "mailto":
        return unquote(parts.path)
    last = unquote(parts.path.rstrip("/").rpartition("/")[2])
    return last or parts.hostname or ""


def _aria_level(properties) -> int:
    """The level of a heading from the ARIA properties ("level=2;..."); NO_LEVEL if they do not say it (Gecko): H
    finds it all the same, and it is said as a heading without a number."""
    for part in str(properties or "").split(";"):
        name, _sep, number = part.partition("=")
        if name.strip() == "level" and number.strip().isdigit():
            return min(max(int(number), 1), 9)
    return NO_LEVEL


def _another_document(index: Index, focus: dict | None) -> bool:
    """The focus is on a document that is not the one of the index, nor inside it."""
    if not focus or focus.get("tipo") != _DOCUMENT or not index.doc_rid:
        return False
    rid = _rid(focus.get("rid"))
    return bool(rid) and rid != index.doc_rid and rid not in index.by_rid


def _focus_document(u):
    """The document the element with the focus is in (or the focus itself, if it is one); None if it is in none."""
    el, walker = u.GetFocusedElement(), u.ControlViewWalker
    for _level in range(_DOCUMENT_DEPTH):
        if not el:
            return None
        if el.CurrentControlType == _DOCUMENT:
            return el
        el = walker.GetParentElement(el)
    return None


def _document(u, index: Index):
    from .app_modules import programs

    if programs.for_window(index.hwnd) in SEVERAL_DOCUMENTS:
        doc, index.of_focus = _focus_document(u), True
    else:
        doc = u.ElementFromHandle(index.hwnd).FindFirst(4, u.CreatePropertyCondition(30003, _DOCUMENT))
    if doc:
        index.doc_rid = _rid(doc.GetRuntimeId())
    return doc


def build(hwnd: int) -> Index | None:
    """Reads the whole page of the window. Slow (see the top): it must be called outside the reader's thread."""
    try:
        u = events.uia()
        index = Index(hwnd, window_title(hwnd))
        t0 = time.perf_counter()
        doc = _document(u, index)
        if not doc:
            return None
        found_ones = doc.FindAllBuildCache(4, u.CreateTrueCondition(), _cache())
        for i in range(found_ones.Length):
            _add(index, found_ones.GetElement(i))
        index.ms = index.ms_total = (time.perf_counter() - t0) * 1000
        index.when = time.perf_counter()
        return index
    except Exception as e:
        log.info("Page not read in window %s: %s", hwnd, e)
        return None


def build_start(hwnd: int, amount: int = FIRST_COUNT, seconds: float = FIRST_STEP) -> Index | None:
    """The first step: the first elements of the page, in the same order as build (the document's,
    in the control view), read with the TreeWalker one question to the browser at a time.
    It stops at `amount` elements or after `seconds`: then the index has complete=False. If it reaches
    the end of the page sooner, the index is complete and the second step is not needed."""
    try:
        u = events.uia()
        index = Index(hwnd, window_title(hwnd))
        t0 = time.perf_counter()
        doc = _document(u, index)
        if not doc:
            return None
        w, c, t1 = u.ControlViewWalker, _cache(), time.perf_counter()
        # depth: how many levels below the document we are. Back at zero, the page is over: it is not
        # compared with the document at every climb, and we never get out into the browser's interface.
        el, down = w.GetFirstChildElementBuildCache(doc, c), 1
        while el:
            n = len(index.voices)
            # At least one element: an empty index means "the page is not there yet" (see _with_patience).
            if n >= amount or (n and time.perf_counter() - t1 > seconds):
                index.complete = False
                break
            _add(index, el)
            child = w.GetFirstChildElementBuildCache(el, c)
            if child:
                el, down = child, down + 1
                continue
            while True:  # no children: the next sibling, or that of the first ancestor that has one
                sibling = w.GetNextSiblingElementBuildCache(el, c)
                if sibling:
                    el = sibling
                    break
                down -= 1
                if down == 0:
                    el = None
                    break
                el = w.GetParentElementBuildCache(el, c)
                if not el:  # the element is no longer there: the second step reads the rest
                    index.complete = False
                    break
        index.ms = (time.perf_counter() - t0) * 1000
        if index.complete:
            index.ms_total = index.ms
        index.when = time.perf_counter()
        return index
    except Exception as e:
        log.info("Start of the page not read in window %s: %s", hwnd, e)
        return None


def _with_patience(read: Callable[[], Index | None]) -> Index | None:
    """Browsers turn accessibility on at the first question, and a page just opened is not
    there yet: the answer comes later (measured: 0.1-0.8 s). It is retried often, for a couple of seconds
    in all: an empty attempt costs a few milliseconds."""
    index = read()
    for __ in range(24):
        if index is not None and index.voices:
            break
        time.sleep(0.1)
        index = read()
    return index


_CONTAINERS = {_LINE, 50026, 50033, 50025}  # data item (a cell), group, pane, custom: named by Gecko with their content


def _readable(voices: list[Entry], i: int) -> bool:
    """What the arrows stop on: everything that has something to say, only once."""
    v = voices[i]
    if v.ref:
        return True
    if not v.name or (v.kind == _LINE and v.aria == "row"):
        return False
    if v.kind in _CONTAINERS and not v.level:
        # A cell or a group that only holds what comes next (an image, a nested table): that one says it. A cell named
        # with more than the elements inside it (a text Gecko does not give apart) is kept.
        after = next((o for o in voices[i + 1:i + 6] if o.name), None)
        if after is not None and (after.name == v.name
                                  or after.kind in _CONTAINERS and v.name.startswith(f"{after.name} ")):
            return False
    if v.kind == _TEXT:
        # The label written next to a field and the caption of a table: the element already says them. (Not a cell or
        # a group named like the text: that one gives way to the text, see above.)
        neighbors = [voices[j] for j in (i - 1, i + 1) if 0 <= j < len(voices)]
        if any(o.name == v.name and o.kind != _TEXT and o.kind not in _CONTAINERS for o in neighbors):
            return False
        # The bullet or the number of a list item, and its words, that the item has just said (Gecko).
        for o in reversed(voices[max(i - 3, 0):i]):
            if o.kind == _LIST_ITEM:
                if v.name in o.name:
                    return False
                break
            if o.kind != _TEXT:
                break  # something else in between: the text is not the item's
    return True


class UiaEngine:
    """What Page asks of the browser and of the system, with UI Automation (Edge and Chrome on Windows). The engine
    of another system has the same methods. `el` is the `el` of an index entry; build and build_start are called in
    the page's thread, the others in the reader's. If a question fails they may raise: Page knows what to say.
    focus and scroll_to act in the browser: Page calls them only if command_gate.input_allowed()."""

    browsers = frozenset(b.removesuffix(".exe") for b in BROWSER)  # the names of app_modules.programs.for_window

    # user32, window_title, build, build_start and events are looked up in the module at every call: the tests
    # and the tools put others in their place.
    def foreground(self) -> int:
        return user32.GetForegroundWindow()

    def window_title(self, hwnd: int) -> str:
        return window_title(hwnd)

    def build(self, hwnd: int) -> Index | None:
        """The whole page of the window; None if it cannot be read."""
        return build(hwnd)

    def build_start(self, hwnd: int, amount: int, seconds: float) -> Index | None:
        """The start of the page: see build_start of the module."""
        return build_start(hwnd, amount, seconds)

    def card(self, el) -> dict | None:
        """The element as it is now (value, tick), as events.describe gives it; None if it is not known."""
        return events.describe(el.BuildUpdatedCache(events.cache()))

    def focus(self, el) -> None:
        el.SetFocus()

    def scroll_to(self, el) -> None:
        from comtypes.gen.UIAutomationClient import IUIAutomationScrollItemPattern

        scroll = el.GetCurrentPattern(10017)
        if scroll:
            scroll.QueryInterface(IUIAutomationScrollItemPattern).ScrollIntoView()

    def focused_element(self):
        return events.focus_element()

    def holds(self, el) -> bool:
        """True if the element with the focus is inside el, a few levels down (the day of a date field)."""
        f = events.focus_element()
        for _ in range(_PARTS_DEPTH):
            f = events.walk(f, "su") if f is not None else None
            if f is None:
                return False
            if events.uia().CompareElements(f, el):
                return True
        return False

    def in_page(self, index: Index, d: dict) -> bool | None:
        """Whether the browser says that the element with the focus (d: its card), that the index does not have, is in
        the page; None if it is not known. Never asked here: the index alone decides."""
        return None

    def focus_kind(self, d: dict) -> int | None:
        """The kind of the element with the focus (d: its card), which decides between browsing and typing."""
        return d.get("tipo")

    def opens(self, entry: Entry) -> bool:
        """True if Enter on this field or combo box activates it instead of switching to typing."""
        return False

    def table_size(self, el) -> tuple[int, int] | None:
        """Rows and columns of a table; None if it does not say them."""
        lines, columns = el.GetCurrentPropertyValue(30062), el.GetCurrentPropertyValue(30063)
        return (lines, columns) if lines and columns else None

    def table_cell(self, el, motion: tuple[int, int]) -> Cell | str:
        """The cell reached from `el` by moving of (rows, columns), one step; from the table itself the first cell,
        whatever the motion. "outside": `el` is not in a table; "edge": there is no cell on that side."""
        from comtypes.gen import UIAutomationClient as U

        u = events.uia()
        if el.GetCachedPropertyValue(_PROPERTIES["tipo"]) == _TABLE:  # from the index's cache: not a question
            grid = el.GetCurrentPattern(10006).QueryInterface(U.IUIAutomationGridPattern)
            line, column, motion = 0, 0, (0, 0)
        else:
            cell = None
            for __ in range(6):  # the cell is the element itself or one of its containers
                if el is None:
                    break
                schema = el.GetCurrentPattern(10007)
                if schema:
                    cell = schema.QueryInterface(U.IUIAutomationGridItemPattern)
                    break
                el = u.ControlViewWalker.GetParentElement(el)
            if cell is None:
                return "outside"
            line, column = cell.CurrentRow, cell.CurrentColumn
            grid = cell.CurrentContainingGrid.GetCurrentPattern(10006).QueryInterface(U.IUIAutomationGridPattern)
        line, column = line + motion[0], column + motion[1]
        if not (0 <= line < grid.CurrentRowCount and 0 <= column < grid.CurrentColumnCount):
            return "edge"
        new_one = grid.GetItem(line, column)
        header = ""
        if motion[1] and line > 0:  # when the column changes, which column it is is said first
            head = grid.GetItem(0, column)
            if head and (head.CurrentAriaRole or "") == "columnheader":
                header = self._text(head)
        text = self._text(new_one)
        return Cell(_rid(new_one.GetRuntimeId()), text, header, line, column)

    @staticmethod
    def _text(el) -> str:
        name = " ".join((el.CurrentName or "").split())
        if name:
            return name
        inside = el.FindAll(4, events.uia().CreateTrueCondition())
        chunks = [" ".join((inside.GetElement(i).CurrentName or "").split()) for i in range(min(inside.Length, 20))]
        return " ".join(dict.fromkeys(p for p in chunks if p))


class Page:
    """The state of the navigation in the page in front of you. All in the reader's thread,
    except the index reading, which has its own thread and notifies with queue_up(("indice", ...))."""

    engine = UiaEngine()  # it has no state: one for all the pages built without an engine
    held = False  # macOS: a menu is open over the page, and the keys are the menu's (set from another thread)
    _elsewhere = False  # the engine has just said that the focus is outside the page (only on macOS: see in_page)
    _unlisted: tuple = ()  # the element with the focus, if it is in the page but not in the index (see _evaluate)
    _cell: Cell | None = None  # the last one said by Ctrl+Alt+arrows
    _refused = 0  # indexes in a row of another document than the focus's (see ready_flag)
    document: tuple = ()  # the document the page must be, where a window has several (set by the Thunderbird module)
    app = ""  # macOS: the program of a page drawn by an app that is not a browser (Mail, Slack), set by the web module

    def __init__(self, voice, keys, phrase: Callable[[dict], str], roles: dict, queue_up: Callable, engine=None):
        if engine is not None:
            self.engine = engine
        self.voice, self.keys, self.phrase, self.roles, self.queue_up = voice, keys, phrase, roles, queue_up
        self.index: Index | None = None
        self.cursor = -1          # the index entry where we arrived (-1: nowhere)
        self._at = 0              # where we are in its text (Entry.name): the arrows go on from there
        self.inside = False        # the focus is in the page (not in the browser's bar)
        self.typing = False
        self._a_mano = False       # the mode was chosen with the key: the focus does not change it
        # The apps (Page.app) put in focus mode with Grillo+Space: their pages start in it, until Grillo closes.
        self._typing_apps: set[str] = set()
        self._mine: tuple = ((), 0.0, None)  # element the reader gave the focus to (rid, when, the element itself)
        self._focus_rid: tuple = ()  # the element that had the focus at the last look
        self._requests: queue.Queue = queue.Queue()
        self._in_progress = False     # a reading is under way: valid until the complete index (or None)
        # With the partial index: what waits for the rest of the page (index, when, what to redo
        # when it arrives), and the Grillo+A reading to continue (rid of the last entry said, how many remain).
        self._suspended: tuple[Index, float, Callable] | None = None
        self._resume: tuple[tuple, int] | None = None
        threading.Thread(target=self._reads, name="pagina", daemon=True).start()

    # --- the index -----------------------------------------------------------------------------

    def _reads(self) -> None:
        while True:
            hwnd, first = self._requests.get()
            while not self._requests.empty():  # only the last request counts
                hwnd, first = self._requests.get()
            index = begin = None
            try:
                if first:
                    # New page: first the start, so that the keys work at once (see the top).
                    begin = _with_patience(lambda: self.engine.build_start(hwnd, FIRST_COUNT, FIRST_STEP))
                    if begin is None or begin.complete:
                        index, begin = begin, None  # no page, or a short page already read whole
                    else:
                        self.queue_up(("indice", hwnd, begin))
                if index is None and (begin is not None or not first):
                    index = _with_patience(lambda: self.engine.build(hwnd))
                    if index is not None and begin is not None:
                        index.ms, index.ms_total = begin.ms, begin.ms + index.ms
            except Unanswered:
                log.info("The browser of window %s does not answer", hwnd)
                index = None
            except Exception:
                log.exception("Error reading the page of window %s", hwnd)
                index = None
            if index is None:
                log.info("No readable page in window %s", hwnd)
            self.queue_up(("indice", hwnd, index))  # always: it closes the reading (_in_progress)

    def _request(self, hwnd: int) -> None:
        if not self._in_progress:
            self._in_progress = True
            old_value = self.index
            first = old_value is None or old_value.hwnd != hwnd or old_value.title != self.engine.window_title(hwnd)
            self._requests.put((hwnd, first))

    def ready_flag(self, hwnd: int, index: Index | None, focus: dict | None) -> None:
        """A new index has arrived: only the start of the page (complete False, and then the
        reading continues), the whole page, or None (the page cannot be read)."""
        partial = index is not None and not index.complete
        if not partial:
            self._in_progress = False
        if index is None or hwnd != self.engine.foreground():
            if not partial:
                self._suspended = self._resume = None
            return
        if self.engine.window_title(hwnd) != index.title:
            if not partial:
                self._suspended = self._resume = None
                self._request(hwnd)  # in the meantime the page has changed
            return  # (with the start we wait for the rest: at that point it is reread)
        if index.of_focus and ((self.document and index.doc_rid != self.document) or _another_document(index, focus)):
            # Thunderbird: the message read is no longer the one in front (another one chosen in the list while it was
            # being read). The window title is the same: only the document tells. Read again, a few times at most.
            if not partial:
                self._suspended = self._resume = None
                self._refused += 1
                if self._refused <= _REREADS:
                    self._request(hwnd)
            return
        self._refused = 0
        old_value = self.index
        same_word = bool(old_value) and old_value.hwnd == hwnd and old_value.title == index.title
        if partial and same_word and old_value.complete:
            return  # the whole page is already there (even if old): the start is not needed
        if same_word and 0 <= self.cursor < len(old_value.voices):
            # Same page reread, or completed after the start: we stay on the same element.
            # The position in the text stays only if it is the same element (it may have moved); otherwise the
            # number may now be another element's. (A position beyond a shorter text is brought back inside it
            # when it is used: see step.)
            here = old_value.voices[self.cursor]
            pos = index.by_rid.get(here.rid)
            if pos is None:
                self.cursor, self._at = min(self.cursor, len(index.voices) - 1), 0
            else:
                # The same line of an element on many lines (see _add), if it is still there.
                line = self.cursor - old_value.by_rid.get(here.rid, self.cursor)
                same_line = 0 < line and pos + line < len(index.voices) and index.voices[pos + line].rid == here.rid
                self.cursor = pos + line if same_line else pos
        else:
            self.cursor, self._at = -1, 0
        self.index = index
        if partial:
            log.info('Page %s: first %d elements in %.0f ms', said(index.title, 60), len(index.voices), index.ms)
        else:
            log.info('Page %s: %d elements in %.0f ms (whole page in %.0f ms)', said(index.title, 60),
                     len(index.voices), index.ms, index.ms_total)
        if focus:
            self._evaluate(focus)  # (if the focus went elsewhere, here the waiting key and reading are forgotten)
        if partial:
            return
        suspended, resume = self._suspended, self._resume
        self._suspended = self._resume = None
        if not same_word:
            return
        # The page is complete: what was waiting for the rest starts again (if nothing else was done meanwhile).
        if suspended and suspended[0].hwnd == hwnd and suspended[0].title == index.title \
                and time.perf_counter() - suspended[1] < WAIT:
            suspended[2]()
        elif resume and self.voice.speak():
            after = index.by_rid.get(resume[0])
            if after is not None:
                for i in [i for i in range(after + 1, len(index.voices)) if _readable(index.voices, i)][:resume[1]]:
                    v = index.voices[i]
                    self.voice.say(self._spoken(v), interrupt=False, **_in_language(v, v.name))

    def outside(self) -> None:
        self.inside, self._a_mano, self._focus_rid, self._unlisted = False, False, (), ()
        self._suspended = self._resume = None
        self.keys.quick_ones = None

    def _keys(self) -> None:
        # In focus mode in an app's page Esc is the app's (it closes a thread, a menu, the emoji): Grillo+Space
        # goes back to browse mode.
        typing = None if self.app else _TYPING_KEYS
        self.keys.quick_ones = None if not self.inside else typing if self.typing else _NAVIGATION_KEYS
        if self.held:  # looked at after: it may have been set meanwhile
            self.keys.quick_ones = None

    def expect_focus(self, rid: tuple = ()) -> None:
        """From now a focus on that element is the reader's doing (see moved_by_us); without one, no focus is."""
        self._mine = (rid, time.perf_counter(), None)

    def moved_by_us(self, rid: tuple) -> bool:
        """True if the focus on that element is the reader's doing, navigating in the page."""
        mine, when, el = self._mine
        if not rid or not mine or time.perf_counter() - when >= MINE:
            return False
        if rid == mine:
            return True
        # A field made of parts (a date: day, month, year) hands the focus it gets to its first part: the browser
        # moves it there by itself. Without this, reading the page with the arrows would enter focus mode there, and
        # the next arrow would change the day. The part is one of the elements right after it in the page (Edge), or
        # further on or not in the index, but inside it (Safari): then the browser is asked.
        by_rid = self.index.by_rid if self.index is not None else {}
        at, there = by_rid.get(mine), by_rid.get(rid)
        if at is not None and there is not None and 0 < there - at <= _PARTS_AHEAD:
            return True
        if el is None:
            return False
        try:
            return bool(self.engine.holds(el))
        except Exception:
            unexpected.note()
            return False

    def _evaluate(self, d: dict) -> bool:
        """Where the focus is relative to the page, and which mode we are in. True if the focus was
        put there by the reader navigating (then it has already been said)."""
        if self.held:
            return False  # the focus goes through the menu: place and mode stay those of before it
        if d.get("pagina_app", "pagina") != "pagina":
            # macOS: in an app, a part of the page with its own keys (a toolbar, a list box) or outside it: the web
            # module does not apply, also when an index arrives or is read again meanwhile.
            self.outside()
            return False
        index, rid = self.index, _rid(d.get("rid"))
        mine = self.moved_by_us(rid)
        before = (self.inside, self.typing)
        pos = index.by_rid.get(rid) if rid else None
        known = pos is not None or (bool(rid) and rid == index.doc_rid)
        # Not in the index (partial, or old): the engine may know that it is in the page all the same.
        answer = self.engine.in_page(index, d) if rid and not known else None
        unlisted, self._elsewhere = bool(answer), answer is False
        self.inside = known or unlisted
        if self.inside and not before[0] and self.app in self._typing_apps:
            self.typing, self._a_mano = True, True  # an app put in focus mode by hand: its page starts in it
        # Cursor and mode are reviewed only when the focus really goes to another element. The
        # reader looks at the focus after every key too: if each time it brought the cursor back there, the
        # arrows would restart from the focus instead of from where we arrived; and the same field that
        # changes value must not bring back to typing whoever left it with Esc.
        moved = rid != self._focus_rid
        if index.complete or self.inside:
            # With only the start of the page, a focus that is not there may be further on: it is looked at
            # again, as new, when the whole page arrives.
            self._focus_rid = rid
        if moved and not mine:
            self._suspended = self._resume = None  # the focus went elsewhere: the waiting key no longer applies
        if moved:
            self._unlisted = rid if unlisted else ()
        found_late = pos is not None and rid == self._unlisted  # the index that has it has arrived
        if pos is not None and (moved or found_late) and not mine:
            self.cursor, self._at = pos, 0
        if found_late:
            self._unlisted = ()
        if self.inside and moved and not mine and not self._a_mano:
            self.typing = self.engine.focus_kind(d) in _WRITES  # as it is now: the index may be old
        self._keys()
        if self.inside and before[0] and before[1] != self.typing:
            self.voice.say(_("focus mode") if self.typing else _("browse mode"), interrupt=False)
        return mine

    def on_focus(self, d: dict, window: int) -> bool:
        """Called every time the reader looks at the focus in a browser (app_modules/web.py). True if the announcement
        is to be skipped (see _evaluate)."""
        index = self.index
        if index is None or index.hwnd != window or index.title != self.engine.window_title(window):
            self.outside()
            self.index, self.cursor, self._at = None, -1, 0
            self._request(window)
            return False
        if self.held:
            return False
        mine = self._evaluate(d)
        unknown = self._unlisted or not (self.inside or self._elsewhere)
        if unknown and time.perf_counter() - index.when > 1.0:
            self._request(window)  # an element the index does not know: maybe the page has changed
        return mine

    # --- the keys -------------------------------------------------------------------------------

    def _announcement(self, v: Entry) -> str:
        if v.level == NO_LEVEL:
            return _("{name}, heading").format(name=v.name)
        if v.level:
            return _("{name}, heading level {level}").format(name=v.name, level=v.level)
        if v.ref:
            which_one = _reference(v.ref, v.aria)
            return ", ".join(p for p in (v.name, which_one, _("landmark")) if p)
        if v.kind in _WITH_STATE:
            try:  # a question to the browser (5-30 ms): the value and the tick are those of now
                card = self.engine.card(v.el)
                if card is not None:
                    return self.phrase(card)
            except Exception:
                unexpected.note()
        if v.kind == _TABLE:
            try:
                size = self.engine.table_size(v.el)
                if size:
                    lines, columns = size
                    if columns == 1:
                        spoken = ngettext("{name}, table, {n} row, 1 column", "{name}, table, {n} rows, 1 column", lines)
                    else:
                        spoken = ngettext("{name}, table, {n} row, {columns} columns",
                                         "{name}, table, {n} rows, {columns} columns", lines)
                    return spoken.format(name=v.name, n=lines, columns=columns).lstrip(", ")
            except Exception:
                unexpected.note()
        return ", ".join(p for p in (v.name, self.roles.get(v.kind, "")) if p) or _("unnamed item")

    def _arrive(self, pos: int, t: float, text: str | None = None, spelled: bool = False) -> None:
        v = self.index.voices[pos]
        self.cursor, self._unlisted = pos, ()  # the user has gone elsewhere: the focus no longer takes the cursor
        if text is None:
            self._at = 0  # (with a text, the arrows have set the position in it)
        # A character is said by its name ("comma", "capital a"), which is in Grillo's language.
        language = {} if spelled else _in_language(v, text or v.name)
        self.voice.say(text or self._announcement(v), since=t, **language)
        # After the voice, not before: the focus follows the cursor (so Tab restarts from here and the page
        # scrolls), but it is a question to the browser and must not delay the sound.
        if not command_gate.input_allowed():
            return  # a refused channel command: neither the focus nor the scroll move
        try:
            if v.tab:
                self._mine = (v.rid, time.perf_counter(), v.el)
                self.engine.focus(v.el)
            else:
                self.engine.scroll_to(v.el)
        except Exception as e:
            log.debug('Focus not moved to %s: %s', said(v.name, 40), e)

    def _find(self, applies: Callable[[int], bool], back: bool) -> int | None:
        n = len(self.index.voices)
        turn = range(self.cursor - 1, -1, -1) if back else range(self.cursor + 1, n)
        return next((i for i in turn if applies(i)), None)

    def quick(self, ctrl_alt: bool, shift: bool, vk: int, t: float, word: bool = False) -> object | None:
        """A key taken by the reader inside a page. Returns the element to activate, if the
        key was Enter or Space: the activation and its outcome are told by the reader."""
        self._suspended = self._resume = None  # a new key takes the place of the waiting one
        index = self._in_front()
        if index is None:
            return None
        if vk == _ESC:
            self.typing, self._a_mano = False, False
            self._keys()
            self.voice.say(_("browse mode"), since=t)
            return None
        if self._changed(index, t):
            return None
        voices = index.voices
        to_activate = None
        if ctrl_alt:
            self._table(vk, t)
        elif vk in (_ENTER, _SPACE):
            v = voices[self.cursor] if 0 <= self.cursor < len(voices) else None
            if v is not None and v.kind in (_FIELD, _COMBO_BOX) and not self.engine.opens(v):
                self.typing, self._a_mano = True, False
                self._keys()
                self._mine = (v.rid, time.perf_counter(), v.el)
                try:
                    if command_gate.input_allowed():
                        self.engine.focus(v.el)
                except Exception:
                    unexpected.note()
                self.voice.say(_("focus mode"), since=t)
            else:
                to_activate = v.el if v is not None else self.engine.focused_element()
        elif vk in (_UP, _DOWN):
            already = self._said_of_cell() if vk == _DOWN else ()
            pos = self._find(lambda i: i not in already and _readable(voices, i), vk == _UP)
            if pos is not None:
                self._arrive(pos, t)
            elif vk == _DOWN and not index.complete:
                self._wait_for(index, t, lambda: self.quick(ctrl_alt, shift, vk, t, word))
            else:
                self.voice.say(_("Start of page") if vk == _UP else _("End of page"), since=t)
        elif vk in (_LEFT, _RIGHT):
            self.step(_WORD if word else _CHARACTER, vk == _LEFT, t)
        elif vk in (_HOME, _END):
            self._edge(index, vk == _HOME, t)
        elif vk in WHICH:
            self.go_kind(vk, shift, t)
        self._if_stale(index)
        return to_activate

    def _edge(self, index: Index, start: bool, t: float) -> None:
        """Ctrl+Home and Ctrl+End: the first or the last element that has something to say."""
        voices = index.voices
        if not start and not index.complete:
            self._wait_for(index, t, lambda: self._edge(self.index, start, t))
            return
        turn = range(len(voices)) if start else range(len(voices) - 1, -1, -1)
        pos = next((i for i in turn if _readable(voices, i)), None)
        if pos is None:
            self.voice.say(_("Start of page") if start else _("End of page"), since=t)
        else:
            self._arrive(pos, t)

    def step(self, unit: int, back: bool, t: float) -> None:
        """The next (or previous) letter or word of the element where we are; at its end, the first (last) of the next
        (previous) one that has a text. At the end of the page, as Up and Down do."""
        self._suspended = self._resume = None
        index = self.index
        voices = index.voices
        starts_of = text_units.word_starts if unit == _WORD else text_units.char_starts
        text = voices[self.cursor].name if 0 <= self.cursor < len(voices) else ""
        starts = starts_of(text)
        # Where we are in the text: a position left beyond a text that has become shorter is brought back inside it.
        now = bisect.bisect_right(starts, self._at) - 1
        goal = now - 1 if back else now + 1
        if back and unit == _WORD and now >= 0 and self._at > starts[now]:
            goal = now  # from inside a word, back is its start: as Control+left arrow in a field, and in NVDA
        if 0 <= goal < len(starts):
            self._at = starts[goal]
            word = self._unit_said(text, starts, goal, unit)
            language = _in_language(voices[self.cursor], word) if unit == _WORD else {}
            self.voice.say(word, since=t, **language)
            return
        pos = self._find(lambda i: _readable(voices, i) and bool(starts_of(voices[i].name)), back)
        if pos is None:
            if not back and not index.complete:
                self._wait_for(index, t, lambda: self.step(unit, back, t))
            else:
                self.voice.say(_("Start of page") if back else _("End of page"), since=t)
            return
        text = voices[pos].name
        starts = starts_of(text)
        goal = len(starts) - 1 if back else 0
        self._at = starts[goal]
        self._arrive(pos, t, text=self._unit_said(text, starts, goal, unit), spelled=unit == _CHARACTER)

    def text_at(self, unit: int) -> str | None:
        """The letter, word (without its spaces) or whole text of the element where we are, at the position the arrows
        have reached in it. None outside the page, when typing, or with no element: the caller asks the application."""
        index = self.index
        if index is None or not self.inside or self.typing or not 0 <= self.cursor < len(index.voices):
            return None
        text = index.voices[self.cursor].name
        if unit not in (_CHARACTER, _WORD):
            return text
        starts = (text_units.word_starts if unit == _WORD else text_units.char_starts)(text)
        if not starts:
            return ""
        i = max(bisect.bisect_right(starts, self._at) - 1, 0)  # (beyond a shorter text: brought back inside it)
        if unit == _WORD:
            return text_units.WORDS.match(text, starts[i]).group().strip()
        return text[starts[i]:starts[i + 1] if i + 1 < len(starts) else len(text)]

    @staticmethod
    def _unit_said(text: str, starts: list[int], i: int, unit: int) -> str:
        """The letter (as the reader says it) or the word, without its spaces, that begins at starts[i]."""
        if unit == _WORD:
            return text_units.WORDS.match(text, starts[i]).group().strip()
        c = text[starts[i]:starts[i + 1] if i + 1 < len(starts) else len(text)]
        return _("new line") if c in "\r\n" else character(c)

    # The quick-nav controls, which also count for the rotor (from_rotor).
    def _in_front(self) -> Index | None:
        """The index, if it is of the window in front; otherwise we leave the page."""
        index = self.index
        if index is None or self.engine.foreground() != index.hwnd:
            self.outside()
            return None
        return index

    def _changed(self, index: Index, t: float) -> bool:
        """The window title has changed (we went to another page): the index is no longer valid."""
        if self.engine.window_title(index.hwnd) == index.title:
            return False
        self.voice.say(_("Page loading"), since=t)
        self.index, self.cursor, self._at = None, -1, 0
        self.outside()
        self._request(index.hwnd)
        return True

    def _if_stale(self, index: Index) -> None:
        # A page that takes long to read (10,000 elements: seconds) is reread less often, or the browser and the
        # reader would do nothing else.
        if time.perf_counter() - index.when > max(OLD_VALUE, REREAD_SHARE * index.ms_total / 1000):
            self._request(index.hwnd)

    def from_rotor(self, vk_kind: int, back: bool, t: float) -> None:
        """The rotor on a type (headings, links...): like the key, with the same page controls."""
        self._suspended = self._resume = None
        index = self._in_front()
        if index is None or self._changed(index, t):
            return
        self.go_kind(vk_kind, back, t)
        self._if_stale(index)

    def step_from_rotor(self, unit: int, back: bool, t: float) -> None:
        """The rotor on letters or words: step, with the same page controls as from_rotor."""
        self._suspended = self._resume = None
        index = self._in_front()
        if index is None or self._changed(index, t):
            return
        self.step(unit, back, t)
        self._if_stale(index)

    def go_kind(self, vk_kind: int, back: bool, t: float) -> None:
        """To the next (or previous) element of a type: the key of WHICH (H, K, ...), or the rotor.
        Going forward, beyond the part of the page already read, it waits for the rest instead of saying "there are none"."""
        self._suspended = self._resume = None
        index = self.index
        others, applies = WHICH[vk_kind]
        pos = self._find(lambda i: applies(index.voices[i]), back)
        if pos is not None:
            self._arrive(pos, t)
        elif not back and not index.complete:
            self._wait_for(index, t, lambda: self.go_kind(vk_kind, back, t))
        else:
            self.voice.say(_("There are no {things} {where}").format(
                things=others(), where=_("above") if back else _("below")), since=t)

    def _wait_for(self, index: Index, t: float, redo: Callable[[], object]) -> None:
        """We reached the end of the partial index: backwards there is everything (the partial index
        is the start of the page), forwards the rest has yet to arrive. The key is then redone
        when it arrives (see ready_flag), instead of saying "there are no more"."""
        self._suspended = (index, t, redo)
        self.voice.say(_("Reading the rest of the page"), since=t)
        self._request(index.hwnd)  # usually the reading is already under way, and then it does nothing

    def change(self) -> None:
        """Grillo + Space key: from navigation to typing and back, by hand."""
        if not self.inside:
            self.voice.say(_("There is no web page here"))
            return
        self._suspended = self._resume = None
        self.typing, self._a_mano = not self.typing, True
        if self.app:
            if self.typing:
                self._typing_apps.add(self.app)
            else:
                self._typing_apps.discard(self.app)
        self._keys()
        self.voice.say(_("focus mode") if self.typing else _("browse mode"))

    def _spoken(self, v: Entry) -> str:
        """Like _announcement, but without questions to the browser: to read or send away the whole page."""
        if v.level or v.ref:
            return self._announcement(v)
        return ", ".join(p for p in (v.name, self.roles.get(v.kind, "")) if p)

    def text(self, hwnd: int) -> str:
        """The text of that window's page, one element per line. Empty if it was not read
        whole: with only the start, whoever asks (understand.py) does better to take the text by other ways."""
        index = self.index
        if index is None or index.hwnd != hwnd or not index.complete:
            return ""
        return "\n".join(self._spoken(index.voices[i]) for i in range(len(index.voices)) if _readable(index.voices, i))

    def read_from_here(self) -> bool:
        """Reads the page from the cursor on. False if not in navigation: the reader decides."""
        if not self.inside or self.typing or self.index is None:
            return False
        self._suspended = self._resume = None
        index, amount = self.index, 500
        voices = index.voices
        to_say = [i for i in range(max(self.cursor, 0), len(voices)) if _readable(voices, i)][:amount]
        if not to_say:
            if index.complete:
                self.voice.say(_("End of page"))
            else:  # with only the start of the page, we start again when the rest arrives
                self._wait_for(index, time.perf_counter(), self.read_from_here)
            return True
        for n, i in enumerate(to_say):
            self.voice.say(self._spoken(voices[i]), interrupt=n == 0, **_in_language(voices[i], voices[i].name))
        if not index.complete and len(to_say) < amount:
            # With only the start of the page, the rest is queued when it arrives, if the
            # reading was not interrupted meanwhile (see ready_flag).
            self._resume = (voices[to_say[-1]].rid, amount - len(to_say))
        return True

    # --- tables: Ctrl+Alt+arrows ---------------------------------------------------------------

    def _said_of_cell(self) -> range:
        """With the cursor on the cell just said by Ctrl+Alt+arrows, its first texts: Down does not repeat them. It
        stops at a link or a button, which has more to say than its name."""
        voices, start = self.index.voices, self.cursor + 1
        if self._cell is None or not start or voices[start - 1].rid != self._cell.rid:
            return range(0)
        end, left = start, self._cell.text
        while left and end < len(voices):
            v = voices[end]
            if v.name:
                if v.kind != _TEXT or not f"{left} ".startswith(f"{v.name} "):
                    break
                left = left[len(v.name):].lstrip()
            end += 1
        return range(start, end)

    def _table(self, vk: int, t: float) -> None:
        voices = self.index.voices
        if not 0 <= self.cursor < len(voices):
            self.voice.say(_("You are not in a table"), since=t)
            return
        v = voices[self.cursor]
        try:
            motion = {_UP: (-1, 0), _DOWN: (1, 0), _LEFT: (0, -1), _RIGHT: (0, 1)}[vk]
            cell = self.engine.table_cell(v.el, motion)
            if cell == "outside":
                self.voice.say(_("You are not in a table"), since=t)
                return
            if cell == "edge":
                self.voice.say(_("Table edge"), since=t)
                return
            parts = [cell.header, cell.text or _("empty cell")]
            # From the table itself we arrive at its first cell, whatever the arrow: both are said.
            parts.append(_("row {row}, column {column}").format(row=cell.row + 1, column=cell.column + 1)
                         if v.kind == _TABLE
                         else _("column {number}").format(number=cell.column + 1) if motion[1]
                         else _("row {number}").format(number=cell.row + 1))
            pos = self.index.by_rid.get(cell.rid)
            if pos is not None:
                self.cursor, self._at, self._unlisted, self._cell = pos, 0, (), cell
            self.voice.say(", ".join(p for p in parts if p), since=t)
        except Exception as e:
            log.info("Table not read: %s", e)
            self.voice.say(_("I can't read the table"), since=t)
