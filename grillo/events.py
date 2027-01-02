# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Windows events for the screen reader: who has the focus, what it is made of, what the apps say.

- Signals: the classic Windows events (WinEvent). They only say "the focus changed" or "something
  changed here", but they arrive 2-5 ms after the key. They are what starts the reading.
- The element is then described with UI Automation (focus_now: about 10 ms).
- Announcements: application notifications, live regions and Windows notifications, from UI Automation.

This module belongs to the reader's process, not the assistant's: it sets COM to multithreaded
for the whole process (see below).
"""

import ctypes
import functools
import logging
import queue
import re
import sys
import threading
import time
from collections import Counter
from ctypes import wintypes
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from os.path import commonprefix
from typing import Callable, NamedTuple

from . import command_gate, date_picker, edit_text, focus, menu, lines, month_calendar, secure_mode, unexpected
from . import xterm, xterm_windows
from .i18n import _, ngettext
from .private_log import said
from .progress import Bar

# comtypes and pythoncom, when they are loaded, initialize COM on the thread that loads them, and
# usually in "apartment" mode: there the UI Automation events arrive only if the thread pumps
# messages. The reader's threads wait on queues, so the events never arrived (and with no
# errors: the subscription succeeds). With this value, read by both libraries, every thread starts
# multithreaded and the events arrive on COM's threads. It must be set before loading them.
sys.coinit_flags = 0  # COINIT_MULTITHREADED

log = logging.getLogger("grillo.events")
WINDOWS = sys.platform == "win32"

# Milliseconds beyond which UI Automation stops waiting for an app: to connect and for every question.
# Enough not to cut the long readings of a healthy app (the whole File Explorer window), few enough not to
# leave the reader mute for 20 seconds with a blocked app.
CONNECTION_WAIT = 1500
QUESTION_WAIT = 5000
UIA_E_TIMEOUT = -2146233083  # 0x80131505 as comtypes gives it: a question to UI Automation that ran out of time
FIELD_RETRY = 1.0  # seconds: a watched field that is not in the window is not looked for again before this

# Coordinates in real pixels even with a scaled screen, as screen.py does for the assistant: without it,
# the UI Automation rectangles do not match the screen capture and the OCR reads the wrong
# area (measured at 125%). Windows must be told early, before asking for any rectangle.
try:
    if not ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

# Properties read together with the element. The "has the pattern" ones are needed because an unsupported
# property comes back with the default value: without checking, every element would be "not enabled".
PROPERTIES = {
    "nome": 30005, "tipo": 30003, "tipo_locale": 30004, "rect": 30001, "abilitato": 30010,
    "password": 30019, "aiuto": 30013, "classe": 30012, "hwnd": 30020, "pid": 30002,
    "ha_valore": 30043, "valore": 30045, "sola_lettura": 30046,
    "ha_spunta": 30041, "spunta": 30086,
    "ha_espansione": 30028, "espansione": 30070,
    "ha_selezione": 30036, "selezionato": 30079,
    "ha_intervallo": 30033, "intervallo": 30047,
    "posizione": 30152, "quanti": 30153,
    "rid": 30000,  # identifier of the element: used to find it again in a web page's index
    "id_auto": 30011,  # AutomationId: stable from one start to the next, used by the learned labels
}
STATUS_BAR = 50017
TEXT_PATTERN, SELECTION_PATTERN, TABLE_ITEM_PATTERN = 10014, 10001, 10013
COMBO_BOX = 50003
TOOLBAR, BUTTON = 50021, 50000
_LISTS = {50008: (50007,), 50028: (50029, 50007), 50023: (50024,)}  # list, data grid, tree: and their items
CLASSIC_VALUE = 30093  # the "value" of classic accessibility (MSAA), seen from UI Automation
_local = threading.local()


_single = None            # the UI Automation object, one for the whole process
_open_request = None        # the request with the PROPERTIES cache
_lock = threading.Lock()


def uia():
    """The UI Automation object, a single one for the whole process (the one Microsoft recommends).
    All the threads that use it are multithreaded for COM, so they can share it."""
    global _single, _open_request
    if not getattr(_local, "com", False):
        import comtypes

        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass  # thread already initialized another way: that is fine too
        _local.com = True
    if _single is None:
        with _lock:
            if _single is None:
                import comtypes.client

                comtypes.client.GetModule("UIAutomationCore.dll")
                from comtypes.gen import UIAutomationClient as U

                try:  # the version with notifications (Windows 10 1709 and later)
                    new = comtypes.client.CreateObject(U.CUIAutomation8, interface=U.IUIAutomation5)
                except Exception:
                    unexpected.note()
                    new = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
                try:
                    # An app that does not answer must not leave the reader mute: by itself Windows waits
                    # up to 20 seconds for every question, then the question fails like any other error.
                    new.ConnectionTimeout = CONNECTION_WAIT
                    new.TransactionTimeout = QUESTION_WAIT
                except Exception:
                    log.info("UI Automation time limits not set", exc_info=True)
                request = new.CreateCacheRequest()
                for pid in PROPERTIES.values():
                    request.AddProperty(pid)
                _open_request, _single = request, new
    return _single


def cache():
    uia()
    return _open_request


def describe(el) -> dict:
    """The properties of an element read with the cache, in a plain dictionary (see reader.phrase)."""
    d = {}
    for name, pid in PROPERTIES.items():
        try:
            d[name] = el.GetCachedPropertyValue(pid)
        except Exception:
            unexpected.note()
            d[name] = None
    d["nome"] = focus.plain(d["nome"])  # also without the direction marks of dates
    r = d["rect"]
    try:  # arrives as four numbers: left, top, width, height
        d["rect"] = tuple(int(v) for v in r) if r is not None else ()
    except (TypeError, ValueError):
        d["rect"] = ()
    keys = _holds_keys(d)
    if keys is not False:
        xterm.hide(d)   # the terminal of VS Code: its value is what is typed, a password too
        if keys is None:
            d["in_arrivo"] = True   # the reader looks again until it is known
    return d


def _holds_keys(d: dict) -> bool | None:
    """Whether d is the field of an xterm.js terminal; None if the program does not say it. Only the one with the focus
    holds something: xterm.js empties it when the focus leaves."""
    if xterm_windows.known(d):
        return True
    if not xterm_windows.may_be(d):
        return False

    def ask() -> tuple:
        if tuple(uia().GetFocusedElement().GetRuntimeId() or ()) != tuple(d.get("rid") or ()):
            return (False,)
        return (xterm_windows.is_field(_in_front(), d),)

    return _ask(ask, (None,))[0]   # with its limit: the reader's thread describes elements too, and every key waits for it


def holds_keys(el) -> bool:
    """The same for an element, also one asked without the cache: True in doubt. What it holds is given to nobody."""
    try:
        if el.CurrentControlType != 50004:
            return False
        d = {"tipo": 50004, "pid": el.CurrentProcessId, "rid": tuple(el.GetRuntimeId() or ())}
        r = el.CurrentBoundingRectangle
        d["rect"] = r.left, r.top, r.right - r.left, r.bottom - r.top
    except Exception:
        unexpected.note()
        return True    # no answer: the next question may have one, and it would be the keys
    return _holds_keys(d) is not False


_from_list = None     # the element of an event used in place of Windows's answer because it is an item of an open list
_last_focus = None  # (element, window in front at that moment) of the last UIA focus event


def _in_front() -> int:
    return int(ctypes.windll.user32.GetForegroundWindow() or 0)


def mark_focus(element, window: int | None = None) -> None:
    """Remembers the element of a UI Automation focus event (see focus.py and Announcements)."""
    global _last_focus
    _last_focus = (element, _in_front() if window is None else window)


def _col_focus():
    """The element that has the focus, read with the cache. Inside a hosted page (WhatsApp) Windows
    answers with the panel that hosts it: then the element of the last event is used (see focus.py)."""
    global _from_list
    _from_list = None
    el = uia().GetFocusedElementBuildCache(cache())
    last = _last_focus
    if last is None:
        return el
    try:
        asked, event = _few(el), _few(last[0])
        if focus.event_is_better(asked, event, last[1], _in_front()):
            return last[0]
        # An open list (a Qt 5 dropdown, a header's menu): the item is only in the event. Valid
        # as long as it still has the focus: once the list is closed it no longer has it, or no longer exists.
        if (last[1] == _in_front() and focus.item_of_open_list(asked, event)
                and last[0].CurrentHasKeyboardFocus):
            _from_list = last[0]
            return last[0]
        # LibreOffice: Windows answers with the whole window, the event carries the paragraph or the cell.
        if (last[1] == _in_front() and focus.inside_window(asked, event)
                and last[0].CurrentHasKeyboardFocus):
            return last[0]
    except Exception:
        unexpected.note()  # the event's element is gone: Windows's answer stays
    return el


def _few(el) -> dict | None:
    """Type and name of an element, enough for focus.py."""
    if not el:
        return None
    return {"tipo": el.GetCachedPropertyValue(PROPERTIES["tipo"]), "nome": el.GetCachedPropertyValue(PROPERTIES["nome"])}


# Seconds the reader waits for the focus question. Healthy apps answer in 5-30 ms; a console of Computer
# Management once never answered at all, beyond the UI Automation limits above, and the reader stayed mute
# until the supervisor restarted it (30 s). See _Asker.
FOCUS_WAIT = 3.0
_ABANDONED_MAX = 4  # threads left stuck in an app beyond which the focus is no longer asked, until one returns


class _Asker:
    """Asks UI Automation on a thread of its own and waits at most `wait` seconds: an app that never answers
    leaves that thread stuck, not the caller's (the reader's, which must go on hearing keys and speaking).
    The stuck thread is abandoned, with its queue: the next question goes to a new one. When it comes back
    it finds its queue abandoned and ends."""

    def __init__(self, name: str):
        self._name = name
        self._lock = threading.Lock()
        self._jobs: queue.SimpleQueue | None = None
        self._thread: threading.Thread | None = None
        self._abandoned: list[threading.Thread] = []
        self.late = False  # the last question had no answer, after a long wait

    def _worker(self, jobs: queue.SimpleQueue) -> None:
        while True:
            fn, box, done = jobs.get()
            try:
                box.append((True, fn()))
            except BaseException as e:
                unexpected.note()
                box.append((False, e))
            done.set()
            if self._jobs is not jobs:
                return  # abandoned while it was waiting for the app: a new thread took its place

    def _start(self) -> queue.SimpleQueue:
        """A new thread with its queue. With the lock held."""
        self._jobs = queue.SimpleQueue()
        self._thread = threading.Thread(target=self._worker, args=(self._jobs,), name=self._name, daemon=True)
        self._thread.start()
        return self._jobs

    def _hand_over(self, jobs: queue.SimpleQueue, given_up: threading.Event) -> None:
        """The questions of other threads that were waiting behind the stuck one go to a new thread. With the lock."""
        while True:
            try:
                job = jobs.get_nowait()
            except queue.Empty:
                return
            if job[2] is not given_up and len(self._abandoned) < _ABANDONED_MAX:
                (self._jobs or self._start()).put(job)

    def ask(self, fn, wait: float):
        """The result of fn(), or None if it does not come within `wait` seconds (late says so). An exception of fn
        is raised here."""
        if threading.current_thread() is self._thread:
            return fn()  # a question inside a question: waiting for this same thread would never end
        with self._lock:
            self._abandoned = [t for t in self._abandoned if t.is_alive()]
            if self._jobs is None:
                if len(self._abandoned) >= _ABANDONED_MAX:
                    self.late = True
                    return None  # the app holds them all: asking again would only add one more
                self._start()
            jobs = self._jobs
        box: list = []
        done, started = threading.Event(), time.perf_counter()
        jobs.put((fn, box, done))
        if not done.wait(wait):
            with self._lock:
                if self._jobs is jobs:
                    self._jobs = None
                    self._abandoned.append(self._thread)
                    self._hand_over(jobs, done)
                self.late = True
            log.warning("UI Automation did not answer within %.1f s: question abandoned", wait)
            return None
        ok, value = box[0]
        # UI Automation gives up by itself after CONNECTION_WAIT, and the question then fails or finds nothing.
        self.late = (not ok or value is None) and time.perf_counter() - started >= CONNECTION_WAIT / 1000
        if not ok:
            raise value
        return value


_asker = _Asker("grillo-focus")
# For the threads that work behind the reader (summarize): a slow program must not hold the reader's questions.
_background = _Asker("grillo-background")
# For the progress bars (progress_probe.py): looked at by themselves, they must hold nobody else.
_progress = _Asker("grillo-progress")
PROGRESS_WAIT = 4.0  # seconds for each of their questions: the first one to a copy of Windows takes almost two
LONG_WAIT = QUESTION_WAIT / 1000  # seconds for a question that gives a whole text


def hung() -> bool:
    """Windows has declared the program in front hung: its window has not looked at its messages for five seconds.
    A local call, which does not ask the program."""
    try:
        return bool(ctypes.windll.user32.IsHungAppWindow(wintypes.HWND(_in_front())))
    except Exception:
        unexpected.note()
        return False


def behind_ghost(hwnd: int) -> int:
    """The window itself, or the hung one it stands for: after some seconds Windows hides a hung window behind a copy
    of its own, with «(Not Responding)» in the title. The call is not documented: without it, the copy."""
    try:
        ask = ctypes.windll.user32.HungWindowFromGhostWindow
        ask.restype, ask.argtypes = wintypes.HWND, (wintypes.HWND,)
        return int(ask(hwnd) or 0) or hwnd
    except Exception:
        unexpected.note()
        return hwnd


def stalled() -> bool:
    """The program in front does not answer: Windows says it is hung, or the last question had no answer in time."""
    return _asker.late or hung()


def _ask(fn, default=None, wait: float | None = None, asker: _Asker | None = None):
    """fn() on the asker's thread: default if it fails, if the program does not answer within wait (FOCUS_WAIT if not
    given) or if it is hung (then it is not asked at all: every question would cost the whole wait)."""
    if hung():
        return default
    try:
        answer = (asker or _asker).ask(fn, FOCUS_WAIT if wait is None else wait)
    except Exception:
        unexpected.note()
        return default
    return default if answer is None else answer


def _timed(default=None):
    """For a question the reader asks: asked with _ask. default: the answer when there is none (a list: a new one)."""
    def wrap(fn):
        @functools.wraps(fn)
        def asked(*args, **kw):
            return _ask(lambda: fn(*args, **kw), list(default) if isinstance(default, list) else default)
        return asked
    return wrap


def focus_now() -> dict | None:
    """The element that has the focus right now (one call to the application: 5-30 ms). None if the app
    does not answer within FOCUS_WAIT: the caller is never held longer."""
    return _ask(_focus_now_here)


def xterm_screen(rid):
    """The screen of the xterm.js terminal whose field has the focus (see grillo/xterm.py), for a thread of its own.
    LookupError if the focus is elsewhere or the program does not show the rows."""
    if tuple(uia().GetFocusedElement().GetRuntimeId() or ()) != tuple(rid or ()):
        raise LookupError("the focus has moved")
    return xterm_windows.screen(_in_front())


def _focus_now_here() -> dict | None:
    try:
        el = _col_focus()
        d = describe(el)
        if (d.get("classe") != xterm.CLASS and xterm_windows.may_be(d) and not any(d["rect"])
                and xterm_windows.draws_pages(_in_front())):
            # No place yet: a terminal that is opening is not known as such (reader).
            d.update(in_arrivo=True, ha_valore=False, valore="")
    except Exception:
        unexpected.note()
        return None
    if d.get("tipo") == TOOLBAR:
        button = _only_button(el)
        if button is not None:
            # A classic toolbar with a single button (Volume Mixer): Windows gives the focus to the bar, but what
            # is pressed is the button, and its name carries the state ("Mute" becomes "Unmute").
            el, d = button, describe(button)
    if d.get("tipo") == COMBO_BOX and not d.get("ha_valore"):
        # The combo boxes of modern windows (Windows Settings) have no "value":
        # the chosen item is in the selection. One more call, only for them.
        choice = _chosen_item(el)
        if choice:
            d["ha_valore"], d["valore"] = True, choice
    if el is _from_list:
        d["elenco_aperto"] = True  # see focus.is_returning
    if d.get("tipo") in _LISTS and _without_items(el, _LISTS[d["tipo"]]):
        d["vuoto"] = True  # the focus on a list with nothing inside (a key of the Registry Editor without values)
    if d.get("tipo") == 50007:
        found = _columns(el, d.get("nome") or "")
        if found:
            d["colonne"] = found  # said after the name (reader.parts)
        elif focus.glued(d.get("nome") or ""):
            d["nome"] = focus.split_heading(d["nome"], _inner_texts(el))
    if not d.get("nome"):
        if d.get("tipo") in focus.CHOICES and d.get("hwnd"):
            label = _label_beside(int(d["hwnd"]))
            if label:
                d["nome"] = label  # the classic label next to it (TeraCopy's options)
        elif d.get("tipo") == 50007:
            text = _item_from_pixels(d)
            if text:
                d["nome"] = text  # an item the program draws itself (TeraCopy's Copy & Paste)
    _dates(el, d)
    if not d.get("nome"):
        name = focus.container_name(d, _parent(el))
        if name:
            d["nome"] = name  # the group it fills gives the name (the Search button of Task View)
    if focus.wants_classic_text(d):
        # The LibreOffice Writer paragraph: the text is only in the "value" of classic accessibility.
        try:
            text = " ".join(str(el.GetCurrentPropertyValue(CLASSIC_VALUE) or "").split())
        except Exception:
            unexpected.note()
            text = ""
        if text:
            d["nome"], d["paragrafo"] = text[:2000], True
    return d


CALENDAR, CALENDAR_DAY = 50001, "CalendarViewDayItem"


def _dates(el, d: dict) -> None:
    """What the controls for choosing a date do not say by themselves, asked to them (only for those controls):
    - a classic month calendar (the MonthCalendar of Windows Forms) is a pane with no name, no value and nothing
      inside: the chosen day is asked to the control, and becomes its value;
    - a classic date picker gives the whole date, not the part the arrows are on: that is found (date_picker);
    - a day of the modern calendar (the taskbar clock, CalendarView) is only its number: the weekday is the header
      of its column and the month that of its row."""
    kind, name, hwnd = d.get("classe"), d.get("nome"), d.get("hwnd")
    if hwnd and not name and not d.get("ha_valore") and month_calendar.is_month_calendar(kind):
        chosen = month_calendar.said(month_calendar.chosen(int(hwnd)))
        if chosen:
            d["tipo"], d["ha_valore"], d["valore"] = CALENDAR, True, chosen
    elif hwnd and name and date_picker.is_date_picker(kind):
        d["parte"] = date_picker.part(int(hwnd), str(name))
    elif kind == CALENDAR_DAY and name:
        d["nome"] = focus.calendar_day(name, *_headers(el))


def _headers(el) -> tuple[str, str]:
    """The header of the column and that of the row of a table cell (TableItem), plain; empty where there is none."""
    try:
        pattern = el.GetCurrentPattern(TABLE_ITEM_PATTERN)
        if not pattern:
            return "", ""
        from comtypes.gen.UIAutomationClient import IUIAutomationTableItemPattern

        item = pattern.QueryInterface(IUIAutomationTableItemPattern)

        def first(found) -> str:
            return focus.plain(found.GetElement(0).CurrentName) if found is not None and found.Length else ""

        return first(item.GetCurrentColumnHeaderItems()), first(item.GetCurrentRowHeaderItems())
    except Exception:
        unexpected.note()
        return "", ""


LABELS_MAX = 400  # child windows looked at, at most, for the label of a control


def _label_beside(hwnd: int) -> str:
    """The text of the classic label to the right of a check box or radio button with no name (focus.label_beside).
    Only the windows of the control's parent are looked at: Win32 calls, no UI Automation."""
    u = ctypes.windll.user32
    try:
        parent = u.GetParent(wintypes.HWND(hwnd))
        r = wintypes.RECT()
        if not parent or not u.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r)):
            return ""
        labels: list[tuple[str, tuple[int, int, int, int]]] = []
        seen = [0]
        cls, text = ctypes.create_unicode_buffer(32), ctypes.create_unicode_buffer(256)

        def one(h, _):
            seen[0] += 1
            if seen[0] > LABELS_MAX:
                return False
            if h != hwnd and u.IsWindowVisible(h) and u.GetClassNameW(h, cls, 32) and cls.value == "Static":
                q = wintypes.RECT()
                if u.GetWindowTextW(h, text, 256) and u.GetWindowRect(h, ctypes.byref(q)):
                    labels.append((text.value, (q.left, q.top, q.right, q.bottom)))
            return True

        # The type is made here, not when the module loads: macOS loads this module too, without WINFUNCTYPE.
        visit = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(one)
        u.EnumChildWindows(parent, visit, 0)
        return focus.label_beside((r.left, r.top, r.right, r.bottom), labels)
    except Exception:
        log.debug("Label beside not read", exc_info=True)
        return ""


_pixel_items: dict[tuple, tuple[float, str]] = {}  # (pid, rid, rectangle) -> (when, text): OCR once per item
PIXEL_ITEM_KEEP = 30.0   # seconds a text read from the pixels is reused
PIXEL_EMPTY_KEEP = 1.0   # seconds an empty reading is: perhaps the window was not painted yet
PIXEL_ITEM_MAX = 64      # items remembered at most


def _item_from_pixels(d: dict) -> str:
    """The text of a list item without a name, read with OCR from its rectangle (0.1-0.3 s, then remembered).
    Never in the copy on the secure desktop, which runs as SYSTEM: it must not load the OCR libraries."""
    if secure_mode.ACTIVE:
        return ""
    rect = d.get("rect") or ()
    if len(rect) != 4:
        return ""
    left, top, width, height = rect
    if not (4 <= height <= 200 and 8 <= width <= 2000):
        return ""
    try:
        rid = tuple(d.get("rid") or ())
    except TypeError:
        rid = ()
    key, now = (d.get("pid"), rid, tuple(rect)), time.monotonic()
    found = _pixel_items.get(key)
    if found and now - found[0] < (PIXEL_ITEM_KEEP if found[1] else PIXEL_EMPTY_KEEP):
        return found[1]
    try:
        from . import ocr

        # Always the Windows engine: the other takes 1-3 s, and the focus is given up after FOCUS_WAIT.
        read = ocr.read((left, top, left + width, top + height), engine="windows")
        text = focus.item_text([s for s, __ in read])
    except Exception:
        log.debug("List item not read from the pixels", exc_info=True)
        return ""
    if len(_pixel_items) >= PIXEL_ITEM_MAX:
        _pixel_items.clear()
    _pixel_items[key] = (now, text)
    return text


def _columns(el, name: str) -> list[str]:
    """The other columns of a list item, if its list is a classic one in details view (see focus.columns).
    Two more calls, only for list items: the parent, and the children if the parent is such a list."""
    try:
        u = uia()
        parent = u.ControlViewWalker.GetParentElementBuildCache(el, cache())
        if parent is None or parent.GetCachedPropertyValue(PROPERTIES["classe"]) != focus.LIST_VIEW:
            return []
        children = el.FindAllBuildCache(2, u.CreateTrueCondition(), cache())  # 2 = the children
        cells = [describe(children.GetElement(i)) for i in range(min(children.Length, focus.COLUMNS_MAX + 1))]
    except Exception:
        unexpected.note()
        return []
    return focus.columns(name, cells)


def _inner_texts(el) -> list[str]:
    """The names of the elements inside (at most 12), for a name glued by the app (see focus.split_heading).
    One more call, only for a list item whose name has a lowercase letter followed by an uppercase one."""
    try:
        found = el.FindAllBuildCache(4, uia().CreateTrueCondition(), cache())  # 4 = the descendants
        names = (found.GetElement(i).GetCachedPropertyValue(PROPERTIES["nome"]) for i in range(min(found.Length, 12)))
        return [str(n) for n in names if n]
    except Exception:
        unexpected.note()
        return []


def _parent(el) -> dict | None:
    """The element that contains it, described; None if it cannot be had. One more call, only for an
    element without a name. The raw view: the group that gives the name may not be in the control view."""
    try:
        parent = uia().RawViewWalker.GetParentElementBuildCache(el, cache())
        return describe(parent) if parent is not None else None
    except Exception:
        unexpected.note()
        return None


def _only_button(el):
    """The button of a toolbar that holds only that one, or None."""
    try:
        children = el.FindAllBuildCache(2, uia().CreateTrueCondition(), cache())  # 2 = the children
        if children.Length == 1:
            child = children.GetElement(0)
            if child.GetCachedPropertyValue(30003) == BUTTON:
                return child
    except Exception:
        unexpected.note()
    return None


def _without_items(el, kinds: tuple[int, ...]) -> bool:
    """True if the list (or tree) has no item inside. Only for the focus on the list itself,
    which happens when it has no item to give it to: one more call. When in doubt false."""
    try:
        u = uia()
        condition = None
        for kind in kinds:
            c = u.CreatePropertyCondition(30003, kind)
            condition = c if condition is None else u.CreateOrCondition(condition, c)
        # 4 = all the descendants: in a grouped view (File Explorer by type) the items are inside the groups.
        # It stops at the first item found, so it costs little even in a full folder.
        return not el.FindFirst(4, condition)
    except Exception:
        unexpected.note()
        return False


def _chosen_item(el) -> str:
    """The name of the chosen item in an element that exposes the selection, or an empty string."""
    try:
        pattern = el.GetCurrentPattern(SELECTION_PATTERN)
        if not pattern:
            return ""
        from comtypes.gen.UIAutomationClient import IUIAutomationSelectionPattern

        choices = pattern.QueryInterface(IUIAutomationSelectionPattern).GetCurrentSelection()
        return " ".join(str(choices.GetElement(0).CurrentName or "").split()) if choices.Length else ""
    except Exception:
        unexpected.note()
        return ""


SELECTION_MAX = 100_000  # characters of a selection, at most: the reader compares it with the one before


def _text_pattern(el):
    """The text of an element in UI Automation, or None if it does not have it."""
    from comtypes.gen.UIAutomationClient import IUIAutomationTextPattern

    pattern = el.GetCurrentPattern(TEXT_PATTERN)
    return pattern.QueryInterface(IUIAutomationTextPattern) if pattern else None


def _classic_field(el):
    """The classic Edit control of an element without text in UI Automation (a WinForms TextBox), or None."""
    return edit_text.of(int(el.CurrentNativeWindowHandle or 0))


@_timed()
def selection() -> str | None:
    """The selected text in the element that has the focus, None if it does not expose the text. As it is, with its
    spaces and line breaks: the reader says what changed from one key to the next, and that may be only a space."""
    try:
        el = _col_focus()
        if holds_keys(el):
            return None
        text = _text_pattern(el)
        if text is None:
            classic = _classic_field(el)
            return classic.selection(SELECTION_MAX) if classic else None
        zone = text.GetSelection()
        pieces = (zone.GetElement(i).GetText(SELECTION_MAX) for i in range(zone.Length))
        return " ".join(p for p in pieces if p)[:SELECTION_MAX]
    except Exception:
        unexpected.note()
        return None


CHARACTER, WORD, LINE = 0, 2, 3  # UI Automation text units


def _focus_text():
    """The text of the element that has the focus (TextPattern), the point where the cursor is and, only if there is
    no such text, the classic Edit control to ask instead (edit_text.py)."""
    el = _col_focus()
    if holds_keys(el):
        return None, None, None
    text = _text_pattern(el)
    if text is None:
        return None, None, _classic_field(el)
    zone = text.GetSelection()
    return text, (zone.GetElement(0) if zone.Length else None), None


@_timed()
def text_at_cursor(unit: int) -> str | None:
    """The character, word or line where the cursor is. None if the element does not expose the text."""
    try:
        _, here, classic = _focus_text()
        if classic:
            return classic.at_cursor(unit)
        if here is None:
            return None
        zone = here.Clone()
        zone.ExpandToEnclosingUnit(unit)
        text = zone.GetText(2000) or ""
        if unit == LINE and ("\n" in text.rstrip("\r\n") or "\r" in text.rstrip("\r\n")):
            # A text area in a web page: the whole field arrives as the "line" (see lines.py).
            before = zone.Clone()
            before.MoveEndpointByRange(1, here, 0)  # the end of "before" at the start of the cursor
            text = lines.line_at(text, len(before.GetText(2000) or ""))
        return text
    except Exception:
        unexpected.note()
        return None


@_timed()
def line_and_position() -> tuple[str, int] | None:
    """The line where the cursor is and how many characters come before it (for the Backspace echo)."""
    try:
        _, here, classic = _focus_text()
        if classic:
            return classic.line_and_position()
        if here is None:
            return None
        line = here.Clone()
        line.ExpandToEnclosingUnit(LINE)
        before = line.Clone()
        before.MoveEndpointByRange(1, here, 0)  # the end of "before" at the start of the cursor
        return line.GetText(4000) or "", len(before.GetText(4000) or "")
    except Exception:
        unexpected.note()
        return None


@_timed()
def line_with_selection() -> tuple[str, int, tuple[int, int] | None] | None:
    """Like line_and_position, plus the selected part inside the line (from, to), for dots 7 and 8 of the bar."""
    try:
        _, here, classic = _focus_text()
        if classic:
            return classic.line_with_selection()
        if here is None:
            return None
        line = here.Clone()
        line.ExpandToEnclosingUnit(LINE)
        text = line.GetText(4000) or ""
        before = line.Clone()
        before.MoveEndpointByRange(1, here, 0)  # the end of "before" at the start of the selection
        begin = len(before.GetText(4000) or "")
        long = len(here.GetText(4000) or "")
        return text, begin, ((begin, min(len(text), begin + long)) if long else None)
    except Exception:
        unexpected.note()
        return None


_FORMAT = 1                                    # TextUnit_Format: a run with the same formatting
_BOLD, _ITALIC, _UNDERLINED = 40007, 40014, 40030   # FontWeight, IsItalic, UnderlineStyle


def _formatted(zone) -> bool:
    """Bold (weight 600 or more), italic or underlined. A mixed value is not a number: it does not count."""
    try:
        weight = zone.GetAttributeValue(_BOLD)
        if isinstance(weight, int) and not isinstance(weight, bool) and weight >= 600:
            return True
        if zone.GetAttributeValue(_ITALIC) is True:
            return True
        below = zone.GetAttributeValue(_UNDERLINED)
        return isinstance(below, int) and not isinstance(below, bool) and below != 0
    except Exception:
        unexpected.note()
        return False


@_timed([])
def line_formatting(maximum: int = 200) -> list[tuple[int, int]]:
    """The runs of the cursor's line in bold, italic or underlined, as (from, to) in the line. It goes
    run by run of formatting (usually few per line); [] if the application does not say."""
    try:
        _, here, _classic = _focus_text()
        if here is None:
            return []
        line = here.Clone()
        line.ExpandToEnclosingUnit(LINE)
        long = len(line.GetText(4000) or "")
        chunk = line.Clone()
        chunk.MoveEndpointByRange(1, chunk, 0)   # empty, at the start of the line
        out, pos = [], 0
        for _ in range(maximum):
            chunk.ExpandToEnclosingUnit(_FORMAT)
            if chunk.CompareEndpoints(0, line, 0) < 0:
                chunk.MoveEndpointByRange(0, line, 0)   # a run that starts in the line before
            if chunk.CompareEndpoints(1, line, 1) > 0:
                chunk.MoveEndpointByRange(1, line, 1)   # or that ends in the one after
            n = len(chunk.GetText(4000) or "")
            if n <= 0:
                break
            if _formatted(chunk):
                out.append((pos, pos + n))
            pos += n
            if pos >= long:
                break
            chunk.MoveEndpointByRange(0, chunk, 1)      # empty, at the end of this run
        return out
    except Exception:
        unexpected.note()
        return []


TABLE_CELL_PATTERN = 10013   # TableItemPattern: the cell's headers


@_timed("")
def column_header() -> str:
    """The name of the column header of the cell that has the focus (Excel, Word, web tables); "" if it is not
    a cell or has no headers."""
    try:
        from comtypes.gen.UIAutomationClient import IUIAutomationTableItemPattern

        p = _col_focus().GetCurrentPattern(TABLE_CELL_PATTERN)
        if not p:
            return ""
        headers = p.QueryInterface(IUIAutomationTableItemPattern).GetCurrentColumnHeaderItems()
        names = [" ".join(str(headers.GetElement(i).CurrentName or "").split()) for i in range(min(headers.Length, 3))]
        return " ".join(n for n in names if n)
    except Exception:
        unexpected.note()
        return ""


def text_from_here(limit: int = 30000) -> str | None:
    """From the cursor to the end of the text, for continuous reading."""
    return _ask(lambda: _text_from_here(limit), None, LONG_WAIT)


def _text_from_here(limit: int) -> str | None:
    try:
        text, here, classic = _focus_text()
        if classic:
            return classic.from_cursor(limit)
        if text is None:
            return None
        everything = text.DocumentRange
        if here is not None:
            zone = here.Clone()
            zone.MoveEndpointByRange(1, everything, 1)  # the end of the zone to the end of the document
            everything = zone
        return everything.GetText(limit) or ""
    except Exception:
        unexpected.note()
        return None


@_timed(False)
def more_lines(limit: int = 4000) -> bool:
    """The text of the element that has the focus wraps at least once (in the first limit characters).
    A search box, the only one with a list of suggestions below it, always has a single line."""
    text = (_document_text_here(limit) or "").rstrip("\r\n")
    return "\n" in text or "\r" in text


def document_text(limit: int = 12000) -> str | None:
    """All the text of the element that has the focus, from the start (to summarize it, on a thread behind the
    reader). None if it does not expose it."""
    return _ask(lambda: _document_text_here(limit), None, LONG_WAIT, _background)


def _document_text_here(limit: int) -> str | None:
    try:
        text, _, classic = _focus_text()
        if classic:
            return classic.document(limit)
        return None if text is None else text.DocumentRange.GetText(limit) or ""
    except Exception:
        unexpected.note()
        return None


# --- object navigation: moving in the tree of elements without moving the focus ---

def suggestion() -> dict | None:
    """The selected result in the list that the field with the focus controls (ControllerFor): Windows Search
    keeps the focus in its box while the arrows move among the results. None if there is none."""
    def ask():
        u = uia()
        controlled = u.GetFocusedElement().CurrentControllerFor
        if not controlled or not controlled.Length:
            return None
        selected = u.CreateAndCondition(u.CreatePropertyCondition(30079, True),  # SelectionItem.IsSelected
                                        u.CreatePropertyCondition(30003, 50007))  # a list item
        for i in range(min(controlled.Length, 4)):
            item = controlled.GetElement(i).FindFirstBuildCache(4, selected, cache())
            if item:
                return describe(item)
        return None

    return _ask(ask)


def focus_element():
    return _ask(_col_focus)


@_timed()
def walk(el, toward: str):
    """toward: su (container, up), giu (first content, down), dx (next), sx (previous). None if there is none."""
    try:
        w = uia().ControlViewWalker
        step = {"su": w.GetParentElementBuildCache, "giu": w.GetFirstChildElementBuildCache,
                 "dx": w.GetNextSiblingElementBuildCache, "sx": w.GetPreviousSiblingElementBuildCache}[toward]
        return step(el, cache()) or None
    except Exception:
        unexpected.note()
        return None


def activate(el) -> bool:
    """Does what Enter or a click would do: press, check, choose, open; otherwise gives the focus."""
    if not command_gate.input_allowed():  # here: the asker's thread does not know who gave the command
        return False
    if hung():
        return False
    press = _Press()
    try:
        done = _asker.ask(lambda: _activate_here(el, press), FOCUS_WAIT)
    except Exception:
        unexpected.note()
        return False
    # Not back in time: done if the press has been sent (it may have opened a dialog), otherwise it is not sent later.
    return press.give_up() if done is None else done


class _Press:
    """Whether the press of activate() has been sent, and whether it still may be."""

    def __init__(self):
        self._lock = threading.Lock()
        self._sent = self._late = False

    def send(self) -> bool:
        """Just before pressing. False: nobody is waiting for it any more."""
        with self._lock:
            self._sent = self._sent or not self._late
            return not self._late

    def give_up(self) -> bool:
        """Not to be sent any more. True if it already was."""
        with self._lock:
            self._late = True
            return self._sent


def _activate_here(el, press: _Press) -> bool:
    from comtypes.gen import UIAutomationClient as U  # after the gate: a refused command needs no UIA wrapper

    for pid, ui, method in ((10000, U.IUIAutomationInvokePattern, "Invoke"),
                                     (10015, U.IUIAutomationTogglePattern, "Toggle"),
                                     (10010, U.IUIAutomationSelectionItemPattern, "Select"),
                                     (10005, U.IUIAutomationExpandCollapsePattern, "Expand")):
        sent = False
        try:
            pattern = el.GetCurrentPattern(pid)
            if pattern:
                pattern = pattern.QueryInterface(ui)
                if pid == 10005 and pattern.CurrentExpandCollapseState == 1:
                    # Already open: activating it closes it. A button that opens and closes a section of a
                    # web page exposes only this, and otherwise one could only open it.
                    method = "Collapse"
                if not (sent := press.send()):
                    return False
                getattr(pattern, method)()
                return True
        except Exception as e:
            unexpected.note()
            if _timed_out(e):
                # Sent, and the program is busy with it (a dialog it opened): nothing else on top of it. Not sent:
                # the program does not answer, and asking for the other ways would wait as long again.
                return sent
            continue
    try:
        if not press.send():
            return False
        el.SetFocus()
        return True
    except Exception:
        unexpected.note()
        return False


def aggiorna(el):
    """The same element, read again now (after activating it the state has changed)."""
    return _ask(lambda: el.BuildUpdatedCache(cache()), el)


def find(hwnd: int, text: str, limit: int = 2000) -> list:
    """The visible elements of the window whose name contains the text, in the window's order."""
    if hung():
        return []
    try:
        u = uia()
        visible = u.CreateAndCondition(u.CreatePropertyCondition(30022, False), u.ControlViewCondition)
        found_ones = u.ElementFromHandle(hwnd).FindAllBuildCache(4, visible, cache())
        wanted_one = text.casefold()
        out = []
        for i in range(min(found_ones.Length, limit)):
            el = found_ones.GetElement(i)
            if wanted_one in (el.CachedName or "").casefold():
                out.append(el)
        return out
    except Exception as e:
        log.info("Search failed in window %s: %s", hwnd, e)
        return []


def descendants(hwnd: int, limit: int = 400) -> list[dict]:
    """The visible elements of a window, in the order it exposes them (to read it all)."""
    if hung():
        return []
    try:
        u = uia()
        root = u.ElementFromHandle(hwnd)
        visible = u.CreateAndCondition(u.CreatePropertyCondition(30022, False), u.ContentViewCondition)
        found_ones = root.FindAllBuildCache(4, visible, cache())  # 4 = all the descendants
        return [describe(found_ones.GetElement(i)) for i in range(min(found_ones.Length, limit))]
    except Exception as e:
        log.info("Cannot read window %s: %s", hwnd, e)
        return []


PROGRESS_BAR, _TEXT = 50012, 50020
_MINIMUM, _MAXIMUM, _OFFSCREEN = 30049, 30050, 30022
_PBS_MARQUEE, _GWL_STYLE = 0x08, -16
BARS_MAX, PROGRESS_TEXTS = 5, 60
_bar_request = None      # the request with the properties of a bar (see _bars_here)
SEARCH_AGAIN = 10.0      # seconds in which the bars found are only read again
_bars_known: dict[int, tuple[list, float]] = {}   # window -> the elements of its bars, and until when they do


def percent(value, low, high) -> float | None:
    """Where a bar is, from 0 to 100; None if its numbers do not say it."""
    try:
        part = (float(value) - float(low)) / (float(high) - float(low)) * 100
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return round(min(100.0, max(0.0, part)), 6) if part == part else None


def progress_bars(hwnd: int, hidden: bool = False) -> list[Bar] | None:
    """The visible progress bars of a window; None if the program does not answer within PROGRESS_WAIT. hidden: the
    window is minimised, and only the bars already known can be read (None if there are none)."""
    return _ask(lambda: _bars_here(hwnd, hidden), None, PROGRESS_WAIT, _progress)


def _bars_here(hwnd: int, hidden: bool = False) -> list[Bar] | None:
    """The bars already found are only read again: a search takes 300 ms in an installer (Inno Setup)."""
    global _bar_request
    u = uia()
    if _bar_request is None:
        request = u.CreateCacheRequest()
        for pid in (*PROPERTIES.values(), _MINIMUM, _MAXIMUM, _OFFSCREEN):
            request.AddProperty(pid)
        _bar_request = request
    began = time.perf_counter()
    known, again = _bars_known.pop(hwnd, (None, 0.0))
    if known and (hidden or began < again):
        try:
            elements = [el.BuildUpdatedCache(_bar_request) for el in known]
            bars = [_bar(el) for el in elements]
            # Some elements that have gone answer all the same, with nothing (the Windows settings).
            if hidden:
                there = all(bar.key != (0,) for bar in bars)
            else:
                there = all(bar.area for bar in bars) and not any(
                    el.GetCachedPropertyValue(_OFFSCREEN) for el in elements)
            if there:
                _bars_known[hwnd] = elements, again
                return bars
        except Exception as e:  # one of them has gone: the window is searched again
            log.debug("A progress bar has gone: %s", e)
    if hidden:
        return None
    wanted = u.CreateAndCondition(u.CreatePropertyCondition(30003, PROGRESS_BAR),
                                  u.CreatePropertyCondition(_OFFSCREEN, False))
    found = u.ElementFromHandle(hwnd).FindAllBuildCache(4, wanted, _bar_request)
    elements = [found.GetElement(i) for i in range(min(found.Length, BARS_MAX))]
    took = time.perf_counter() - began
    if elements:
        while len(_bars_known) >= BARS_MAX:
            _bars_known.pop(next(iter(_bars_known)))
        # Now and then a whole search all the same: another bar may have appeared beside this one.
        _bars_known[hwnd] = elements, began + took + max(SEARCH_AGAIN, 50 * took)
    elif took >= CONNECTION_WAIT / 1000:
        return None   # UI Automation has given up on the program: it does not mean that there are no bars
    return [bar for bar in map(_bar, elements) if bar.area]


def _bar(el) -> Bar:
    d = describe(el)
    own = int(d.get("hwnd") or 0)
    value = None
    # A classic bar that only runs back and forth says all the same that it is at zero: its style tells.
    running = own and "progress" in str(d.get("classe") or "").lower() and (
        ctypes.windll.user32.GetWindowLongW(wintypes.HWND(own), _GWL_STYLE) & _PBS_MARQUEE)
    if d.get("ha_intervallo") and not running:
        value = percent(d.get("intervallo"), el.GetCachedPropertyValue(_MINIMUM), el.GetCachedPropertyValue(_MAXIMUM))
    rect = d.get("rect") or (0, 0, 0, 0)
    return Bar(tuple(d.get("rid") or ()) or (own,), d.get("nome") or "", value, rect[2] * rect[3])


def window_texts(hwnd: int) -> tuple[str, ...]:
    """The texts and labels a window shows, in order."""
    def read_them() -> tuple[str, ...]:
        u = uia()
        wanted = u.CreateAndCondition(u.CreatePropertyCondition(30003, _TEXT),
                                      u.CreatePropertyCondition(_OFFSCREEN, False))
        found = u.ElementFromHandle(hwnd).FindAllBuildCache(4, wanted, cache())
        names = (focus.plain(found.GetElement(i).CachedName) for i in range(min(found.Length, PROGRESS_TEXTS)))
        return tuple(n for n in names if n)

    return _ask(read_them, (), PROGRESS_WAIT, _progress)


_DIALOG_CLASS, _IS_DIALOG = "#32770", 30174  # the class of the classic dialogs; UI Automation's IsDialog (Win10 1809)
_GECKO_DIALOG = "MozillaDialogClass"  # Thunderbird's and Firefox's dialogs: the question is in a group
_DIALOG_ELEMENTS, _DIALOG_DEPTH = 200, 6       # elements of a dialog looked at, and levels, at most


def dialog_texts(hwnd: int, above: int | None = None) -> list[str]:
    """The question of window hwnd if it is a dialog (a message box, a task dialog, a WPF or WinForms dialog): its texts
    above `above` (see focus.dialog_question). [] for any other window, or if the program does not answer in time."""
    def read_them() -> list[str]:
        u = uia()
        window, class_name = u.ElementFromHandle(hwnd), _class_name(hwnd)
        gecko = class_name == _GECKO_DIALOG
        if class_name != _DIALOG_CLASS and not gecko and not window.GetCurrentPropertyValue(_IS_DIALOG):
            return []
        visible, request = u.CreatePropertyCondition(_OFFSCREEN, False), cache()
        elements, level = [], [window]
        for _depth in range(_DIALOG_DEPTH):  # level by level, not inside lists and the like (focus.DIALOG_SKIPPED)
            below = []
            for el in level:
                found = el.FindAllBuildCache(2, visible, request)  # 2 = the children
                for i in range(found.Length):
                    child = found.GetElement(i)
                    d = describe(child)
                    elements.append(d)
                    if d.get("tipo") not in focus.DIALOG_SKIPPED:
                        below.append(child)
                if len(elements) >= _DIALOG_ELEMENTS:
                    return focus.dialog_question(elements, above, gecko)
            level = below
        return focus.dialog_question(elements, above, gecko)

    return _ask(read_them, [])


def _class_name(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetClassNameW(hwnd, buffer, 256)
    return buffer.value


def focus_probed() -> dict | None:
    """Like focus_now, for the thread of the progress bars: it does not hold the reader's own questions."""
    return _ask(_focus_now_here, None, PROGRESS_WAIT, _progress)


@_timed("")
def status_bar(hwnd: int) -> str:
    try:
        u = uia()
        bar = u.ElementFromHandle(hwnd).FindFirst(4, u.CreatePropertyCondition(30003, STATUS_BAR))
        if not bar:
            return ""
        children = bar.FindAllBuildCache(4, u.CreateTrueCondition(), cache())
        names = [describe(children.GetElement(i))["nome"] for i in range(children.Length)]
        return ", ".join(dict.fromkeys(n for n in names if n)) or (bar.CurrentName or "")
    except Exception:
        unexpected.note()
        return ""


def _timed_out(error: Exception) -> bool:
    """The error is UI Automation's time-out."""
    code = getattr(error, "hresult", None)
    if code is None and error.args and isinstance(error.args[0], int):
        code = error.args[0]
    return code is not None and code & 0xFFFFFFFF == UIA_E_TIMEOUT & 0xFFFFFFFF


_AUTOMATION_ID, _NAME, _CONTROL_TYPE, _VALUE = 30011, 30005, 30003, 30045


class UiaField:
    """A field of a window read with UI Automation: a Source for consequences.Field. It is looked for in the
    window hwnd by AutomationId, then by the start of its name (and its control type, if given); the element
    found is kept and looked for again only when reading it fails. Read in the reader's thread, never in the
    key hook. read() never raises: None when the field cannot be found or read. name_first: the value is in
    the name (Audacity), so the name is asked first, one question instead of two. stalled: the last reading
    failed because the program did not answer (a time-out): the other fields of the window are not asked."""

    def __init__(self, hwnd: int, automation_ids: tuple[str, ...], names: tuple[str, ...],
                 control_type: int | None, name_first: bool = False):
        self.hwnd, self.automation_ids, self.names, self.control_type = hwnd, automation_ids, names, control_type
        self.name_first = name_first
        self.stalled = False
        self._element = None
        self._missed_at: float | None = None  # when it was last looked for and not found

    def read(self) -> str | None:
        started = time.perf_counter()
        self.stalled = False
        if self._element is not None:
            try:
                return self._text(self._element)
            except Exception as e:
                unexpected.note()
                if self._hung(e, started):
                    return None   # the program does not answer: looking for the field again would wait as long
                self._element = None   # the element went away (the window was rebuilt): look for it again
        elif self._missed_at is not None and time.perf_counter() - self._missed_at < FIELD_RETRY:
            return None   # just looked for in vain: searching the whole window at every reading slows the reader
        try:
            self._element = self._find()
        except Exception as e:
            log.debug("Field %s not found in window %s: %s", self.automation_ids or self.names, self.hwnd, e)
            self._element = None
            if self._hung(e, started):
                return None
        if self._element is None:
            self._missed_at = time.perf_counter()
            return None
        self._missed_at = None
        try:
            return self._text(self._element)
        except Exception as e:
            log.debug("Field %s not readable in window %s: %s", self.automation_ids or self.names, self.hwnd, e)
            self._element = None
            self._hung(e, started)
            return None

    def _text(self, el) -> str:
        if self.name_first:
            return str(el.CurrentName or "") or _value_now(el)
        return _value_or_name(el)

    def _hung(self, error: Exception, started: float) -> bool:
        """True (and stalled) if the error is UI Automation's time-out, or came after the whole QUESTION_WAIT."""
        self.stalled = _timed_out(error) or time.perf_counter() - started >= QUESTION_WAIT / 1000
        if self.stalled:
            log.debug("Field %s: the program does not answer (%s)", self.automation_ids or self.names, error)
        return self.stalled

    def _find(self):
        u = uia()
        root = u.ElementFromHandle(self.hwnd)
        for automation_id in self.automation_ids:
            el = root.FindFirst(4, u.CreatePropertyCondition(_AUTOMATION_ID, automation_id))
            if el:
                return el
        if not self.names:
            return None
        condition = (u.CreateTrueCondition() if self.control_type is None
                     else u.CreatePropertyCondition(_CONTROL_TYPE, self.control_type))
        found_ones = root.FindAllBuildCache(4, condition, cache())
        elements = [found_ones.GetElement(i) for i in range(found_ones.Length)]
        for name in self.names:
            for el in elements:
                if str(el.CachedName or "").startswith(name):
                    return el
        return None


def _value_or_name(el) -> str:
    """The Value pattern's text of the element, read now; if empty, its name."""
    return _value_now(el) or str(el.CurrentName or "")


def _value_now(el) -> str:
    return "" if holds_keys(el) else str(el.GetCurrentPropertyValue(_VALUE) or "")


_WINEVENTPROC = (ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG,
                                    wintypes.LONG, wintypes.DWORD, wintypes.DWORD) if WINDOWS else None)
_FOREGROUND, _FOCUS, _SELECTION = 0x0003, 0x8005, 0x8006
# selection (three variants), state, name, value: an item chosen with the arrows, a check mark, a slider
_CHANGES = {0x8006, 0x8007, 0x8008, 0x800A, 0x800C, 0x800E}
STATE_CHANGED, NAME_CHANGED, VALUE_CHANGED = 0x800A, 0x800C, 0x800E
_PROGRESS_CHANGES = {STATE_CHANGED, NAME_CHANGED, VALUE_CHANGED}
# the text cursor that moves: the "position" of the cursor object, or the text selection
_POSITION, _TEXT_CURSOR, _TEXT_SELECTION = 0x800B, -8, 0x8014
# The event ranges hooked: only the ones needed. "Position" also arrives at every mouse movement
# and of every window: the callback discards it at once if it is not the text cursor.
# IAccessible2: the cursor moved and the text selection changed. LibreOffice sends only these (no
# classic cursor events): they count as the classic cursor.
IA2_CARET, IA2_TEXT_SELECTION = 0x11B, 0x121
HOOKS = ((_FOREGROUND, _FOREGROUND), (_FOCUS, 0x8008), (0x800A, 0x800C), (0x800E, 0x800E),
         (_TEXT_SELECTION, _TEXT_SELECTION), (IA2_CARET, IA2_CARET), (IA2_TEXT_SELECTION, IA2_TEXT_SELECTION))
# The last classic focus event (window, object, child, time): from here the modules take the IAccessible2
# object of the focus (see ia2.py). A tuple assigned in one go by the callback: no lock.
last_classic_focus: tuple[int, int, int, float] | None = None
_EVENT_QUEUE = 500  # events waiting beyond which, with the event reader stopped, the new ones are dropped


def _in_foreground_window(hwnd) -> bool:
    """True if the window is inside the foreground one (two local calls: fine in the callback)."""
    u = ctypes.windll.user32
    root = u.GetAncestor(hwnd, 2)  # GA_ROOT
    return bool(root) and root == u.GetAncestor(u.GetForegroundWindow(), 2)


class Signals:
    """Calls on_signal("focus" | "cambio" | "cursore", instant) from the classic Windows events.

    They arrive in bursts (a progress bar sends "value" all the time): nothing is filtered here,
    whoever listens decides whether they matter at that moment.

    Two threads: the one that receives the events from Windows only queues them, and never stops;
    the other reads them at once, even when something must be asked of the application (menu items),
    and if the application does not answer it is that one that stays stuck, not the receiving of events."""

    def __init__(self, on_signal: Callable[[str, float], None],
                 on_menu: Callable[[dict, float], None] | None = None,
                 on_choice: Callable[[str, int, float], None] | None = None,
                 wants_choice: Callable[[], bool] | None = None,
                 on_change: Callable[[int, int], None] | None = None):
        self.on_signal = on_signal
        # on_change(kind, window): a value, a state or a name changed in that window, with or without a key before
        # (progress bars, see reader_progress.py). From the thread that reads the events: it must return at once.
        self.on_change = on_change
        self.on_menu = on_menu  # on_menu(item, instant): the focus is on an item of a classic menu
        # on_choice(name, role, instant): something was chosen without taking the focus (a suggestion
        # under a field, a window's tab). It is read only when wants_choice() says yes: every
        # reading is a call to the application, and lists send "choice" at every arrow.
        self.on_choice = on_choice
        self.wants_choice = wants_choice
        self.ready_flag = threading.Event()
        self._queue: queue.Queue = queue.Queue(_EVENT_QUEUE)
        self._lost = 0
        threading.Thread(target=self._read, name="eventi-windows-lettura", daemon=True).start()
        threading.Thread(target=self._run, name="eventi-windows", daemon=True).start()

    def event(self, kind: int, hwnd, object: int, child: int) -> None:
        """From the Windows callback: it must return at once. No calls to the applications."""
        global last_classic_focus
        if kind == _POSITION and object != _TEXT_CURSOR:
            return  # the mouse or a window that moves
        if kind == _FOCUS:
            last_classic_focus = (int(hwnd or 0), object, child, time.perf_counter())
        elif kind in (IA2_CARET, IA2_TEXT_SELECTION) and not _in_foreground_window(hwnd):
            return  # IA2 events come from every process: only the app in use counts
        try:
            self._queue.put_nowait((kind, hwnd, object, child, time.perf_counter()))
        except queue.Full:
            self._lost += 1
            if self._lost == 1:
                log.warning("Windows events lost: their reader is stuck on an application")

    def _read(self) -> None:
        while True:
            kind, hwnd, object, child, t = self._queue.get()
            if self._lost:
                log.info("Windows events read again (%d lost)", self._lost)
                self._lost = 0
            try:
                self._one(kind, hwnd, object, child, t)
            except Exception:
                log.exception("Windows event not read")

    def _one(self, kind: int, hwnd, object: int, child: int, t: float) -> None:
        # Classic menus and dropdowns: the focus (and, in dropdowns, the selection) carry the real item.
        if kind in (_FOCUS, _SELECTION) and self.on_menu and (
                menu.known_class(hwnd) == menu.DROPDOWN or (kind == _FOCUS and menu.is_popup(hwnd))):
            # The item is read here and now: later UI Automation would say the bar's item.
            voice = menu.read(hwnd, object, child)
            if voice:
                self.on_menu(voice, t)
                return
        if kind in _PROGRESS_CHANGES and self.on_change:
            self.on_change(kind, int(hwnd or 0))
        if kind == _SELECTION and self.on_choice and self.wants_choice and self.wants_choice():
            choice = menu.choice(hwnd, object, child)
            if choice:
                self.on_choice(choice[0], choice[1], t)
        if kind in (_FOCUS, _FOREGROUND):
            self.on_signal("focus", t)
        elif kind in (_TEXT_SELECTION, IA2_CARET, IA2_TEXT_SELECTION) or (kind == _POSITION and object == _TEXT_CURSOR):
            self.on_signal("cursore", t)
        elif kind in _CHANGES:
            self.on_signal("cambio", t)

    def _run(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetWinEventHook.restype = ctypes.c_void_p

        def event(hook, kind, hwnd, object, child, thread, ms):
            self.event(kind, hwnd, object, child)

        self._proc = _WINEVENTPROC(event)  # kept alive: Windows calls it back
        # 0: outside the applications' process, the events arrive here as messages
        hooks = [user32.SetWinEventHook(a, b, None, self._proc, 0, 0, 0) for a, b in HOOKS]
        if not all(hooks):
            log.error("Windows events not hooked (error %d)", ctypes.get_last_error())
        else:
            log.info("Listening to Windows events")
        self.ready_flag.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))


REGION_SETTLE = 0.15  # seconds without other changes after which a live region is read
REGION_EVERY = 1.0  # seconds between two texts of the same region; one that never settles is read after as many
REGION_REPEATED = 2.0  # seconds within which a region does not say the same text again: as reader.REPEATED
_REGION_CHARACTERS, _REGION_ELEMENTS = 600, 200  # said of a region, and read from each end of it, at most
_REGIONS_MAX = 200  # regions remembered at most: the ones that have not changed for longest are forgotten


class RegionPiece(NamedTuple):
    """A text, or the name of a link, a button, a heading or an image, in a live region."""
    text: str
    path: tuple  # the identifiers of the elements from the region, left out, down to its own


@dataclass
class RegionReading:
    """What is in a live region at one moment."""
    pieces: list[RegionPiece]   # in the order of the page
    start: str                  # what is said when all of it is new
    listed: set                 # the identifiers of all the elements seen in it
    visited: set                # and of those looked into: of a long region the Mac reads only the two ends
    alone: set = field(default_factory=set)  # and of the texts that have an element (a paragraph) all for themselves
    gap: int | None = None      # how many pieces come before the part not read; None: all was read

    def text(self) -> str:
        return " ".join(piece.text for piece in self.pieces)


# How a piece is, compared with the reading before.
_THERE, _NEW, _REPLACES, _DRAWN_AGAIN = "there", "new", "replaces", "drawn again"
_TEXT_CHANGED, _GROWN, _UNSURE = "changed", "grown", "unsure"  # another text in the same element; unsure: perhaps moved
_REGION_BRIEF = 60  # characters: a region as short as "2 a 3" is said whole when a part of it changes
_CURSOR = re.compile(r"\s*([|_▏▎▍▌▋▊▉█▮]|\.+|…)$")
_REGION_COMPARED = 250_000  # pairs of texts compared in their order at most


class RegionText:
    """What the last reading of a live region found in it: the same on Windows and on the Mac."""
    reading: RegionReading | None = None  # the last one, also if silent; None: never read
    text: str = ""             # the last one said
    said: float = float("-inf")
    added: bool = False        # what is said now is new in the region: not a double, also if it is the text said before
    # Whether the same texts in new elements are said also if they are too long to be said whole (see LiveRegions).
    recheck = False

    def news(self, now: RegionReading, atomic: bool, texts: bool = True) -> str:
        """What to say of the region as it is now: what was added since the last reading, wherever it is, and, with
        `texts`, the texts that changed; never what was removed. All of it if it is atomic, or all new."""
        before, self.reading, self.added = self.reading, now, False
        text = self._news(before, now, atomic, texts)
        if now.pieces and not text:
            self.text = ""  # it is no longer what it said
        return text

    def _news(self, before: RegionReading | None, now: RegionReading, atomic: bool, texts: bool) -> str:
        if not now.pieces or before is None or not before.pieces:
            return now.start if now.pieces else ""
        whole = now.text()
        same = before.gap == now.gap and before.text() == whole
        if atomic:
            return self.text if same else now.start
        states, pairs = _compared(before, now)
        again = states.count(_DRAWN_AGAIN)
        silent = {_THERE, _DRAWN_AGAIN} if texts else {_THERE, _DRAWN_AGAIN, _TEXT_CHANGED}
        news = [i for i, state in enumerate(states) if state not in silent]
        fits = now.gap is None and len(whole) <= _REGION_CHARACTERS
        if not news:
            if again * 2 > len(states):
                return (self.text if same and fits else "") or (now.start if fits or self.recheck else "")
            if again and fits:  # a message drawn again, or another with the same text: nothing tells
                return _shortened([p.text for p, state in zip(now.pieces, states) if state == _DRAWN_AGAIN])
            return self.text if same and fits else ""
        found = set(states)
        if found <= {_NEW, _REPLACES}:
            return now.start
        # "2 a 2" that becomes "2 a 3": the 3 alone says little.
        if fits and len(whole) <= _REGION_BRIEF and (not found & {_NEW, _REPLACES} or {_REPLACES, _DRAWN_AGAIN} <= found):
            return now.start
        self.added = bool(found & {_NEW, _REPLACES})
        said = []
        for i in news:
            text = now.pieces[i].text
            if states[i] == _GROWN:
                text = text[_grown_from(before.pieces[pairs[i]].text, text):]
            elif not self.added and i and i - 1 not in news and not any(c.isalpha() for c in text):
                said.append(now.pieces[i - 1].text)  # "13" says little without its label
            said.append(text)
        return _shortened(said)


def _compared(before: RegionReading, now: RegionReading) -> tuple[list[str], dict[int, int]]:
    """How each piece of `now` is, by its element, and which of `before` it was. A page can draw again what was already
    there: the new elements are compared, by their texts, with those gone from the same place, between two that stayed."""
    pairs = _same_elements(before, now)
    stayed, gone, place = set(pairs.values()), {}, None
    for i, piece in enumerate(before.pieces):
        if i in stayed:
            place = i
        elif _first_new(piece.path, now) is not None:
            gone.setdefault(place, []).append(i)
    states, new, place = [], {}, None
    for i, piece in enumerate(now.pieces):
        if i in pairs:
            place = pairs[i]
            was = before.pieces[place]
            if was.text != piece.text:
                states.append(_written(was.text, piece.text))
            else:
                states.append(_THERE if was.path[-1] == piece.path[-1] else _DRAWN_AGAIN)
        elif _first_new(piece.path, before) is None:
            states.append(_THERE)
        else:
            states.append(_NEW)
            new.setdefault(place, []).append(i)
    for place, those in new.items():
        others = gone.get(place)
        if others:
            found = _drawn_again([before.pieces[i].text for i in others], [now.pieces[i].text for i in those],
                                 _gap_among(others, before.gap), _gap_among(those, now.gap))
            for i, state in zip(those, found):
                states[i] = state
    if _TEXT_CHANGED in states or _GROWN in states:
        _look_at_rows(before, now, pairs, states)
    return states, pairs


def _same_elements(before: RegionReading, now: RegionReading) -> dict[int, int]:
    """Which piece of `before` was in the element of each of `now`. A page that writes in a paragraph puts another text
    in it, a new element: it is the same if it is alone there, before and now."""
    own = {p.path[-1]: i for i, p in enumerate(before.pieces)}
    boxes = {p.path[-2]: i for i, p in enumerate(before.pieces) if p.path[-1] in before.alone}
    pairs = {}
    for i, piece in enumerate(now.pieces):
        was = own.get(piece.path[-1])
        if was is None and piece.path[-1] in now.alone:
            was = boxes.get(piece.path[-2])
        if was is not None:
            pairs[i] = was
    return pairs


def _written(before: str, now: str) -> str:
    """How a text is that took the place of another in the same element. An answer that is being written can end with a
    cursor ("text|") or with dots: they do not count."""
    old, new = (_CURSOR.sub("", text) for text in (before, now))
    if new == old:
        return _THERE
    return _GROWN if new.startswith(old) else _TEXT_CHANGED


def _look_at_rows(before: RegionReading, now: RegionReading, pairs: dict[int, int], states: list[str]) -> None:
    """Texts that roll through the same elements (two lines of subtitles, the last calls): only what comes in is new.
    Looked for between two pieces that stayed as they were, with a text found nowhere else."""
    texts, old = [p.text for p in now.pieces], [p.text for p in before.pieces]
    times, old_times = Counter(texts), Counter(old)
    fixed = {i: was for i, was in pairs.items() if texts[i] == old[was] and times[texts[i]] == old_times[texts[i]] == 1}
    long = len(now.text()) > _REGION_CHARACTERS
    rows, old_rows = _between(len(texts), fixed, now.gap), _between(len(old), {i: i for i in fixed.values()}, before.gap)
    for key, those in rows.items():
        changed = [i for i in those if states[i] in (_TEXT_CHANGED, _GROWN)]
        if not changed:
            continue
        was, is_now = [old[i] for i in old_rows.get(key, ())], [texts[i] for i in those]
        found, known = _rolled(was, is_now), set(was)
        # Next to the part not read, what comes in can be an old one that was not read last time.
        both_in_part = now.gap is not None and before.gap is not None
        at_the_end, at_the_start = (both_in_part and those[-1] == now.gap - 1), (both_in_part and those[0] == now.gap)
        if found is None:
            if not any(texts[i] in known for i in changed):
                continue
            # Moved in some other way: said also if only the additions are. In a long region only what is new by the
            # order of the texts, wherever it came: also in a row that had the same text.
            if long:
                in_order = _drawn_again(was, is_now, None, len(is_now) if at_the_end else 0 if at_the_start else None)
                for i, state in zip(those, in_order):
                    states[i] = _THERE if state == _DRAWN_AGAIN else state
            else:
                for i in changed:
                    states[i] = _UNSURE
            continue
        start, end = found
        unread = (at_the_end and end == len(those)) or (at_the_start and start == 0)
        for n, i in enumerate(those):
            states[i] = _NEW if start <= n < end and not unread else _THERE


def _between(count: int, fixed: dict[int, int], gap: int | None) -> dict[tuple, list[int]]:
    """The pieces between two fixed ones, by the one before them and by the side of the part not read."""
    groups, place = {}, None
    for i in range(count):
        if i in fixed:
            place = fixed[i]
        else:
            groups.setdefault((place, gap is not None and i >= gap), []).append(i)
    return groups


def _rolled(before: list[str], now: list[str]) -> tuple[int, int] | None:
    """Where in `now` the texts that came in are (start, end), if the others are those of before moved up or down; None
    if it changed otherwise."""
    shortest = min(len(before), len(now))
    first = next((i for i in range(shortest) if before[i] != now[i]), shortest)
    last = next((i for i in range(shortest - first) if before[-1 - i] != now[-1 - i]), shortest - first)
    old, new = before[first:len(before) - last], now[first:len(now) - last]
    if not new:
        return None
    if not old:
        return first, first + len(new)  # put among the others
    up, down = _overlap(new, old), _overlap(old, new)  # how many texts of old are at the start, or at the end, of new
    if down * 2 < len(old):
        down = 0  # an "ok" that was the first and is now the last: another one, more than rows that rolled down
    # "2 a 2" that becomes "2 a 3" has not lost "2 a": what is kept must be found in one place only. A shorter run than
    # the longest is never in one place only: it is also at the other end of the longest.
    for kept, run in sorted(((up, new[:up]), (down, old[:down])), key=lambda one: -one[0]):
        if kept and _times(run, old) == _times(run, new) == 1:
            return (first + kept, first + len(new)) if run == new[:kept] else (first, first + len(new) - kept)
    return None


def _overlap(run: list[str], pieces: list[str]) -> int:
    """How many texts, at most, are both at the start of `run` and at the end of `pieces`."""
    return _found(run, pieces)[0]


def _times(run: list[str], pieces: list[str]) -> int:
    return _found(run, pieces)[1]


def _found(run: list[str], pieces: list[str]) -> tuple[int, int]:
    """How many texts of the start of `run` are at the end of `pieces`, and how many times the whole of it is there.
    Each text is looked at once or twice, also when they are all equal (Knuth, Morris and Pratt)."""
    back, k = [0] * len(run), 0  # for each start of run, the longest shorter one that is also at its end
    for i in range(1, len(run)):
        while k and run[i] != run[k]:
            k = back[k - 1]
        k += run[i] == run[k]
        back[i] = k
    k = times = 0
    for piece in pieces:
        if k == len(run):
            k = back[k - 1]
        while k and piece != run[k]:
            k = back[k - 1]
        k += piece == run[k]
        times += k == len(run)
    return k, times


def _grown_from(before: str, now: str) -> int:
    """Where what was added to a long text starts, with the word that was not finished."""
    if len(before) <= _REGION_BRIEF:
        return 0
    same = len(commonprefix((before, now)))
    return same + 1 if now[same:same + 1] == " " else now.rfind(" ", 0, same) + 1


def _first_new(path: tuple, reading: RegionReading) -> int | None:
    """Where in the path the first element is that was not in that reading; None if all were, or if they were inside
    one not looked into."""
    for i, one in enumerate(path):
        if one not in reading.listed:
            return i if i == 0 or path[i - 1] in reading.visited else None
    return len(path) - 1 if path[-1] in reading.visited else None  # there, but without a text


def _gap_among(places: list[int], gap: int | None) -> int | None:
    """How many of these pieces come before the part not read; None if they are all on one side of it."""
    count = sum(i < gap for i in places) if gap is not None else 0
    return count if 0 < count < len(places) else None


def _drawn_again(before: list[str], now: list[str], before_gap: int | None, now_gap: int | None) -> list[str]:
    """How the texts of `now` are, compared with those that were in their place, in their order. Those next to the
    part not read are taken as there: they can be old ones that were not read last time."""
    states = [_DRAWN_AGAIN] * len(now)
    shortest = min(len(before), len(now))
    first = next((i for i in range(shortest) if before[i] != now[i]), shortest)
    last = next((i for i in range(shortest - first) if before[-1 - i] != now[-1 - i]), shortest - first)
    old, new = before[first:len(before) - last], now[first:len(now) - last]
    if len(old) * len(new) > _REGION_COMPARED:  # too many to look at their order
        left = Counter(old)
        for i, text in enumerate(new, first):
            if left[text] > 0:
                left[text] -= 1
            else:
                states[i] = _NEW
        return states
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag in ("insert", "replace"):
            unread = (before_gap is not None and i1 <= before_gap - first <= i2) or \
                (now_gap is not None and j1 <= now_gap - first <= j2)
            state = _THERE if unread else _NEW if tag == "insert" else _REPLACES
            states[first + j1:first + j2] = [state] * (j2 - j1)
    for part in (slice(0, now_gap), slice(now_gap or 0, None)):
        if _DRAWN_AGAIN not in states[part]:  # nothing known in it: better said again than lost
            states[part] = [_REPLACES] * len(states[part])
    return states


def texts_are_relevant(relevant: str | None) -> bool:
    """Whether a text that changes is said, by the aria-relevant of the region: not if the page asks for the additions
    without the texts. What is removed is never said, not even with "removals" or "all"."""
    asked = (relevant or "").split()
    return "additions" not in asked or "text" in asked


def _shortened(pieces) -> str:
    """The pieces as one text. If they are too many, the first ones, how many are skipped and the last one: in a chat it
    is the new message, so it has the room first; what comes before has at least a quarter of the limit (a title). The
    first that does not fit, if it is long, is said as far as it fits: it can be the message, before a button."""
    text = " ".join(pieces)
    if len(text) <= _REGION_CHARACTERS:
        return text
    *before, last = pieces
    last = last[:_REGION_CHARACTERS].rstrip()
    room, start, notes = max(_REGION_CHARACTERS - len(last), _REGION_CHARACTERS // 4), [], []
    for piece in before:
        if len(piece) + 1 > room:
            part = piece[:max(room - 1, 0)].rsplit(" ", 1)[0].rstrip(" ,;:")
            if part and len(piece) > _REGION_CHARACTERS // 4:
                start.append(part)
                notes.append(_("Text cut short") + ".")
            break
        start.append(piece)
        room -= len(piece) + 1
    n = len(before) - len(start)
    if n:
        notes.append(ngettext("{n} item skipped", "{n} items skipped", n).format(n=n) + ".")
    # The notes are sentences of their own, or they would be heard as a part of the text.
    if notes and start and start[-1][-1] not in ".!?…":
        start[-1] += "."
    return " ".join([*start, *notes, last])


# UI Automation: what a live region is read with. Its texts and the names of its links, buttons and images (and of its
# headings) are its pieces, as on the Mac.
# name, type, ARIA role, ARIA properties, LiveSetting, whether a screen reader is meant to see it
_REGION_PROPERTIES = (30005, 30003, 30101, 30102, 30135, 30016)
_SAY_THEIR_NAME = {50020, 50005, 50000, 50006}  # text, link, button, image
_STATIC_TEXT = 50020
_ASSERTIVE = 2  # LiveSetting


def _words(node, pid: int = 30005) -> str:
    return " ".join(str(node.GetCachedPropertyValue(pid) or "").split())


def _aria(node) -> dict[str, str]:
    """The ARIA properties of the element, "live=polite;atomic=true" as browsers give them."""
    return dict(part.split("=", 1) for part in _words(node, 30102).split(";") if "=" in part)


def _assertive(node) -> bool:
    live = _aria(node).get("live")
    return node.GetCachedPropertyValue(30135) == _ASSERTIVE or live == "assertive" or \
        (not live and _words(node, 30101) == "alert")


def _identifier(node):
    return tuple(node.GetRuntimeId() or ()) or id(node)


def _region_reading(node, of_a_page: bool) -> RegionReading:
    """What is inside the element, in the order of the page. What says its name is not opened. A region of a page says
    what is in it (its name is only a label: "Chat"); one of a program, its name."""
    pieces, listed, alone, own = [], set(), set(), _words(node)
    todo = [(node, ())]
    while todo:
        el, path = todo.pop()
        # Of thousands of elements: these questions take a fraction of GetCachedPropertyValue.
        name = " ".join((el.CachedName or "").split()) if path else ""
        if name and (el.CachedControlType in _SAY_THEIR_NAME or _words(el, 30101) == "heading"):
            pieces.append(RegionPiece(name, path))
            continue
        inside = _seen_inside(el, path, listed, alone)
        if inside:
            todo.extend(reversed(inside))
        elif name:
            pieces.append(RegionPiece(name, path))
    if own and not (pieces and of_a_page):
        pieces, listed = [RegionPiece(own, ("name",))], {"name"}
    return RegionReading(pieces, _shortened([piece.text for piece in pieces]) if pieces else "", listed, listed, alone)


def _seen_inside(node, path: tuple, listed: set, alone: set) -> list[tuple]:
    """The elements inside it that a screen reader is meant to see, each with its path. The others (the paragraph
    around a text) are only in the paths: they tell a new message from a text that changed."""
    seen, todo = [], [(node, path)]
    while todo:
        el, its_path = todo.pop()
        if el is not node and el.CachedIsControlElement:
            seen.append((el, its_path))
            continue
        inside = el.GetCachedChildren()
        count = inside.Length if inside else 0
        for i in reversed(range(count)):
            child = inside.GetElement(i)
            key = _identifier(child)
            listed.add(key)
            if count == 1 and its_path and child.CachedControlType == _STATIC_TEXT:
                alone.add(key)
            todo.append((child, (*its_path, key)))
    return seen


@dataclass
class _LiveRegion(RegionText):
    """A live region that has changed, on Windows."""
    element: object = None
    key: tuple = ()
    pid: int = 0
    waiting: bool = False      # changed, and not read since
    first: float = 0.0         # the first and the last change that wait
    last: float = 0.0
    # Edge says nothing when a region is emptied: a form that checks again and finds the same errors, or fewer, is
    # known by its elements, which are new for the most part. In a chat they stay.
    recheck = True

    def due(self) -> float:
        return max(min(self.last + REGION_SETTLE, self.first + REGION_EVERY), self.said + REGION_EVERY)


class LiveRegions:
    """The live regions that changed: read once they settle (REGION_SETTLE), they speak at most every REGION_EVERY
    and say only what is new in them. Used by one thread only."""

    def __init__(self, request, say: Callable[[str, int, float, dict], None], source: Callable[[object], dict]):
        self._request = request  # reads a whole region in one question (see _region_request)
        self._say, self._source = say, source
        self._regions: dict[tuple, _LiveRegion] = {}

    def changed(self, element, pid: int, t: float) -> None:
        key = tuple(element.GetRuntimeId() or ()) or (id(element),)
        region = self._regions[key] = self._regions.pop(key, None) or _LiveRegion()  # the last changed is the last
        if not region.waiting:
            region.waiting, region.first = True, t
        region.element, region.key, region.pid, region.last = element, key, pid, t
        if len(self._regions) > _REGIONS_MAX:
            for old in [k for k, r in self._regions.items() if not r.waiting][:len(self._regions) - _REGIONS_MAX]:
                del self._regions[old]

    def next_due(self) -> float | None:
        return min((r.due() for r in self._regions.values() if r.waiting), default=None)

    def late(self, now: float) -> None:
        """Reads the regions whose time has come."""
        for region in sorted((r for r in self._regions.values() if r.waiting and r.due() <= now), key=_LiveRegion.due):
            region.waiting = False
            try:
                self._read(region, now)
            except Exception as e:  # the element can disappear while it is being read
                log.debug("Live region not read: %s", e)

    def _read(self, region: _LiveRegion, now: float) -> None:
        el = region.element.BuildUpdatedCache(self._request)
        aria = _aria(el)
        if aria.get("live") == "off" or aria.get("busy") == "true":
            return
        role, first = _words(el, 30101), region.reading is None
        now_in_it = _region_reading(el, of_a_page=bool(aria or role))
        # Edge says that an alert is atomic; one that says nothing is all the same.
        atomic = aria.get("atomic") == "true" or (role == "alert" and not aria)
        text = region.news(now_in_it, atomic, texts_are_relevant(aria.get("relevant")))
        # The first change of a region seen for the first time: nothing says what was there before. In a log what is
        # new is at its end; of another too long to be said whole _shortened says both ends.
        if first and now_in_it.pieces and not atomic and role == "log":
            text = now_in_it.pieces[-1].text[:_REGION_CHARACTERS]
        if not text or (text == region.text and not region.added and now - region.said < REGION_REPEATED):
            return
        region.text, region.said = text, now
        source = self._source(el)
        if _assertive(el):
            source["assertive"] = True
        source["region"] = region.key
        if region.added:
            source["added"] = True
        self._say(text, region.pid, region.last, source)


def _region_request(u):
    """The cache request that reads a live region with all that is inside it."""
    request = u.CreateCacheRequest()
    for pid in _REGION_PROPERTIES:
        request.AddProperty(pid)
    request.TreeScope = 7  # the element and all its descendants
    request.TreeFilter = u.RawViewCondition  # see _seen_inside
    return request


class Announcements:
    """Calls on_announcement(text, pid, instant) for what the applications say on their own.

    Three sources, all UI Automation events (measured: here they arrive, unlike the focus):
    - the notifications an app sends on purpose for screen readers (Calculator says the
      result, Teams and Outlook the alerts);
    - the live regions, that is, the zones of a window or a page that update by themselves;
    - the Windows notifications, which appear as a window with all the text in the name.
    pid is the process that speaks (0 for Windows notifications, which always count): whoever listens
    decides whether it matters at that moment."""

    _LIVE, _ALERT, _WINDOW = 20024, 20023, 20016

    def __init__(self, on_announcement: Callable[[str, int, float], None],
                 on_focus: Callable[[float], None] | None = None,
                 on_notification: Callable[[str, int, str, float, bool], None] | None = None):
        self.on_announcement = on_announcement
        # on_notification(text, pid, activity, instant, interrupt): the UI Automation notifications with the text intact (line
        # breaks included), the activity (TerminalTextOutput: Windows Terminal's output) and whether the app asked to
        # cut what is being said (MostRecent). Without it, they go to on_announcement.
        self.on_notification = on_notification
        # on_focus(instant): UI Automation says the focus changed. Needed where the question "who
        # has the focus?" gets a bad answer from Windows and the right element is only in the event (see focus.py).
        self.on_focus = on_focus
        self.ready_flag = threading.Event()
        # The elements to read (element, pid, instant): reading what a live region contains is a
        # call to the application, and in the event handler it would stop everyone's events.
        self._to_read: queue.Queue = queue.Queue(_EVENT_QUEUE)
        threading.Thread(target=self._run, name="annunci-uia", daemon=True).start()

    def _run(self) -> None:
        import comtypes

        try:
            u, request = uia(), cache()
            from comtypes.gen import UIAutomationClient as U

            announcements = self
            threading.Thread(target=self._read, name="annunci-lettura", daemon=True).start()

            class Events(comtypes.COMObject):
                _com_interfaces_ = [U.IUIAutomationEventHandler]

                def HandleAutomationEvent(self, sender, eventId):
                    t = time.perf_counter()
                    try:
                        log.debug('Event %s from %s (%s)', eventId, said(sender.CachedName or ""),
                                  sender.CachedClassName)
                        if eventId == announcements._WINDOW:
                            if "Toast" not in (sender.CachedClassName or ""):
                                return 0  # windows open all the time: only the notifications matter
                            announcements.read_later(sender, 0, t)
                        else:
                            # A live region or an alert. A browser says both of one alert: one way, one reading.
                            announcements.read_later(sender, int(sender.CachedProcessId or 0), t,
                                                     region=True)
                    except Exception as e:  # the element can disappear while it is being read
                        log.debug("Announcement not read: %s", e)
                    return 0

            class Notifications(comtypes.COMObject):
                _com_interfaces_ = [U.IUIAutomationNotificationEventHandler]

                def HandleNotificationEvent(self, sender, kind, processing, text, activity):
                    t = time.perf_counter()
                    try:
                        log.debug('Notification %s (%s)', said(text or ""), activity)
                        pid = int(sender.CachedProcessId or 0)
                        # NotificationProcessing (UIAutomationCore, checked in comtypes): ImportantAll 0,
                        # ImportantMostRecent 1, All 2, MostRecent 3, CurrentThenMostRecent 4. The "most recent"
                        # ones mean "drop what you were saying": REAPER's OSARA uses them for every cursor move.
                        interrupt = processing in (1, 3)
                        if announcements.on_notification:
                            announcements.on_notification(str(text or ""), pid, str(activity or ""), t, interrupt)
                        else:
                            announcements.on_announcement(" ".join((text or "").split()), pid, t)
                    except Exception as e:
                        log.debug("Notification not read: %s", e)
                    return 0

            class Focus(comtypes.COMObject):
                _com_interfaces_ = [U.IUIAutomationFocusChangedEventHandler]

                def HandleFocusChangedEvent(self, sender):
                    t = time.perf_counter()
                    try:
                        mark_focus(sender)
                        if announcements.on_focus:
                            announcements.on_focus(t)
                    except Exception as e:
                        log.debug("Focus event not read: %s", e)
                    return 0

            self._handlers = (Events(), Notifications(), Focus())  # they must stay alive as long as the subscriptions
            root = u.GetRootElement()
            for event in (self._LIVE, self._ALERT, self._WINDOW):
                u.AddAutomationEventHandler(event, root, 7, request, self._handlers[0])  # 7: the whole desktop
            try:
                u.AddNotificationEventHandler(root, 7, request, self._handlers[1])
            except AttributeError:  # Windows too old: live regions and Windows notifications remain
                log.warning("This Windows has no UI Automation notifications")
            try:
                u.AddFocusChangedEventHandler(request, self._handlers[2])
            except Exception as e:  # without it, the focus asked of Windows remains: as before
                log.warning("UI Automation focus events not hooked: %s", e)
            log.info("Listening to notifications and live regions")
        except Exception:
            log.exception("Cannot subscribe to notifications and live regions")
        self.ready_flag.set()
        while True:
            time.sleep(3600)

    def read_later(self, element, pid: int, t: float, region: bool = False) -> None:
        """From the event handler: the element is read on another thread."""
        try:
            self._to_read.put_nowait((element, pid, t, region))
        except queue.Full:
            log.debug("Announcement lost: its reader is stuck on an application")

    def _read(self) -> None:
        u, request = uia(), cache()
        everything = u.CreateTrueCondition()
        regions = LiveRegions(_region_request(u), self.on_announcement, lambda el: _source(el, u))
        while True:
            due = regions.next_due()
            try:
                el, pid, t, region = self._to_read.get(
                    timeout=None if due is None else max(0.0, due - time.perf_counter()))
            except queue.Empty:
                pass
            else:
                try:
                    if region:
                        regions.changed(el, pid, t)
                    else:
                        self.on_announcement(_text_of(el, everything, request), pid, t, _source(el, u))
                except Exception as e:  # the element can disappear while it is being read
                    log.debug("Announcement not read: %s", e)
            regions.late(time.perf_counter())


def _source(el, u) -> dict:
    """What the module of the app needs to tell a live region from another: its type, its name, its parent's type."""
    source = {"tipo": el.CachedControlType, "nome": el.CachedName or "", "padre": 0}
    try:  # a question to the application, on the announcements' own thread: if it fails, the notice is said anyway
        parent = u.ControlViewWalker.GetParentElement(el)
        source["padre"] = parent.CurrentControlType if parent else 0
    except Exception as e:
        log.debug("Parent of a live region not read: %s", e)
    return source


def _text_of(el, everything, request) -> str:
    """The name of the element; if it is empty (live regions of pages), what it contains."""
    name = " ".join((el.CachedName or "").split())
    if name:
        return name
    inside = el.FindAllBuildCache(4, everything, request)
    chunks = [" ".join((inside.GetElement(i).CachedName or "").split())
             for i in range(min(inside.Length, 40))]
    return " ".join(dict.fromkeys(p for p in chunks if p))[:600]
