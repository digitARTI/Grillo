# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Windows and controls on macOS, with the accessibility API of Apple (AXUIElement), as UI Automation on Windows.

It needs the Accessibility permission (Privacy and security) for the program that starts Grillo: Terminal, or the
Grillo app. Without it every call finds nothing (see permissions.py).

macOS has no handle for the windows of the other programs: each window met gets a number here (the key is the
process and the identity of its accessibility element, the same while the window lives). The numbers stay in the
assistant's process: they are not saved anywhere.
"""

import collections
import itertools
import functools
import logging
import os
import pathlib
import threading
import time
from collections.abc import Iterable

import ApplicationServices as AS
import objc
import AppKit
from CoreFoundation import CFEqual

from .. import page_wait, unexpected, xterm
from ..app_modules import programs
from ..page_wait import Incomplete, Seen
from . import load_now

log = logging.getLogger("grillo.mac")
load_now(AS, "AXUIElementCopyActionNames AXUIElementCopyAttributeNames AXUIElementCopyAttributeValue "
             "AXUIElementCopyMultipleAttributeValues "
             "AXUIElementCopyParameterizedAttributeValue AXUIElementCreateApplication "
             "AXUIElementCopyElementAtPosition AXUIElementCreateSystemWide AXUIElementGetAttributeValueCount "
             "AXUIElementGetPid "
             "AXUIElementIsAttributeSettable "
             "AXUIElementPerformAction AXUIElementSetAttributeValue AXUIElementSetMessagingTimeout "
             "AXValueCreate AXValueGetType AXValueGetValue")

TIMEOUT = 1.5  # seconds an app has to answer: one that hangs does not block the assistant

# On the system-wide element it is the default of all the elements of this process, also those that come from an app
# (windows, children, the focus), not only app()'s. Here, and not in events.py: the assistant loads only this module.
try:
    AS.AXUIElementSetMessagingTimeout(AS.AXUIElementCreateSystemWide(), TIMEOUT)
except Exception:
    log.info("Accessibility time limit not set", exc_info=True)


def _pooled(fn):
    """fn in an autorelease pool of its own: a thread that never ends has none, and would never free what macOS
    gives it."""
    @functools.wraps(fn)
    def run(*args, **options):
        with objc.autorelease_pool():
            return fn(*args, **options)

    return run

_lock = threading.Lock()
_numbers: dict[tuple[int, int], int] = {}
_windows: dict[int, tuple[int, object]] = {}  # number -> (pid, AX window), the most recently met last
WINDOWS_MAX = 300  # windows remembered at most: the oldest met are forgotten (they get a new number if met again)
_next = itertools.count(1)


# --- attributes ---------------------------------------------------------------------

def attr(el, name: str):
    """An attribute of an element, or None (missing, app not answering, no permission)."""
    if el is None:
        return None
    try:
        err, value = AS.AXUIElementCopyAttributeValue(el, name, None)
    except Exception:
        unexpected.note()
        return None
    return _without_keys(el, name, value) if err == 0 else None


class Hung(Exception):
    """The app did not answer within TIMEOUT (kAXErrorCannotComplete)."""


CANNOT_COMPLETE = -25204
INVALID_ELEMENT = -25202


def answer(el, name: str):
    """Like attr, but an app that does not answer in time raises Hung: the caller stops asking it (every next
    question would wait as long)."""
    if el is None:
        return None
    try:
        err, value = AS.AXUIElementCopyAttributeValue(el, name, None)
    except Exception:
        unexpected.note()
        return None
    if err == CANNOT_COMPLETE:
        raise Hung(name)
    return _without_keys(el, name, value) if err == 0 else None


# The field of a terminal drawn with xterm.js (VS Code, see grillo/xterm.py) holds the keys typed, a password too. What it
# holds is never given, to anybody: every question for a text passes from here.
_TEXT_FIELDS = {"AXTextField", "AXTextArea"}
_CONTENTS = {"AXValue", "AXSelectedText", "AXStringForRange", "AXAttributedStringForRange"}
_KEY_FIELDS_MOST = 200
# The errors that say for sure that the element has no such thing. Any other one tells nothing: in doubt.
_WITHOUT = {-25205, -25208, -25212}     # attribute not supported, accessibility not implemented, no value
_key_fields: "collections.OrderedDict[int, bool]" = collections.OrderedDict()   # already met, by identity


def holds_keys(el, role: str | None = None) -> bool | None:
    """True if el is the field of an xterm.js terminal; None if the program has not said it. role: if it is known."""
    if role is not None and role not in _TEXT_FIELDS:
        return False
    key = identity(el)
    if key in _key_fields:
        return True
    try:
        err, values = AS.AXUIElementCopyMultipleAttributeValues(el, ["AXRole", "AXDOMClassList"], 0, None)
    except Exception:
        unexpected.note()
        return None
    if err and err not in _WITHOUT or values and any(map(_error, values)):
        return None
    if err or not values or values[0] not in _TEXT_FIELDS or _is_error(values[1]):
        return False
    if xterm.CLASS not in [str(c) for c in values[1] or []]:
        return False
    with _lock:
        _key_fields[key] = True
        while len(_key_fields) > _KEY_FIELDS_MOST:
            _key_fields.popitem(last=False)
    return True


def _without_keys(el, name: str, value, role: str | None = None):
    """value, or "" if it is what has been typed in a terminal, or may be."""
    if name not in _CONTENTS or value is None or isinstance(value, (bool, int, float)) or value == "":
        return value
    if not isinstance(value, str) and not hasattr(value, "attributesAtIndex_effectiveRange_"):
        return value
    return value if holds_keys(el, role) is False else ""


def _all_without_keys(el, names: list[str], values: list) -> list:
    role = values[names.index("AXRole")] if "AXRole" in names else None
    return [_without_keys(el, n, v, role) for n, v in zip(names, values)]


def attrs(el, names: list[str], strict: bool = False) -> list:
    """Several attributes in one call to the app (much faster on big windows); None for those missing. strict: Hung,
    as answer, if the app does not answer."""
    if "AXRole" not in names and not _CONTENTS.isdisjoint(names):
        return attrs(el, ["AXRole", *names], strict)[1:]   # asked together: it tells whose content it is
    try:
        err, values = AS.AXUIElementCopyMultipleAttributeValues(el, names, 0, None)
    except Exception:
        unexpected.note()
        return [None] * len(names)
    if strict and err == CANNOT_COMPLETE:
        raise Hung(names[0])
    if err != 0 or values is None:
        return [None] * len(names)
    # A missing attribute comes back as an AXValue of type error.
    return _all_without_keys(el, names, [None if _is_error(v) else v for v in values])


def _is_error(v) -> bool:
    try:
        return AS.AXValueGetType(v) == AS.kAXValueAXErrorType
    except Exception:
        unexpected.note()
        return False


def point(v) -> tuple[float, float] | None:
    try:
        ok, p = AS.AXValueGetValue(v, AS.kAXValueCGPointType, None)
        return (p.x, p.y) if ok else None
    except Exception:
        unexpected.note()
        return None


def size(v) -> tuple[float, float] | None:
    try:
        ok, s = AS.AXValueGetValue(v, AS.kAXValueCGSizeType, None)
        return (s.width, s.height) if ok else None
    except Exception:
        unexpected.note()
        return None


def rect_size(v) -> tuple[float, float] | None:
    """The width and height of an AXValue rectangle (AXBoundsForRange)."""
    try:
        ok, r = AS.AXValueGetValue(v, AS.kAXValueCGRectType, None)
        return (r.size.width, r.size.height) if ok else None
    except Exception:
        unexpected.note()
        return None


def frame(position, extent) -> tuple[int, int, int, int] | None:
    """(left, top, right, bottom) in points, the screen's top left corner at 0, 0, as the mouse wants it."""
    p, s = point(position) if position is not None else None, size(extent) if extent is not None else None
    if not p or not s:
        return None
    return round(p[0]), round(p[1]), round(p[0] + s[0]), round(p[1] + s[1])


def text(v) -> str:
    """An attribute as text: strings as they are, numbers and the rest not (a slider's value is not a name)."""
    return v.strip() if isinstance(v, str) else ""


def pid_of(el) -> int:
    """The process of the app an element belongs to, or 0."""
    try:
        err, p = AS.AXUIElementGetPid(el, None)
    except Exception:
        unexpected.note()
        return 0
    return int(p) if err == 0 and p else 0


IDENTITIES_MAX = 200_000
_identities: "collections.OrderedDict" = collections.OrderedDict()  # element -> number, the most recent last
_identity_next = itertools.count(1)


def identity(el) -> int:
    """A number for the element: the same for every Python object that wraps it, different for any other element
    (CFHash alone collides: the AX objects are dictionary keys through CFHash and CFEqual). The oldest are forgotten."""
    try:
        with _lock:
            n = _identities.get(el)
            if n is None:
                n = _identities[el] = next(_identity_next)
            else:
                _identities.move_to_end(el)
            while len(_identities) > IDENTITIES_MAX:
                _identities.popitem(last=False)
            return n
    except TypeError:  # not usable as a key
        return id(el)


def same(a, b) -> bool:
    """True if a and b are the same element of the app (two Python objects can wrap the same one)."""
    if a is b:
        return True
    try:
        return bool(CFEqual(a, b))
    except Exception:
        unexpected.note()
        return a == b


def text_range(v) -> tuple[int, int] | None:
    """An AXValue range (AXSelectedTextRange) as (location, length), in UTF-16 units as macOS counts them."""
    if v is None:
        return None
    try:
        ok, r = AS.AXValueGetValue(v, AS.kAXValueCFRangeType, None)
    except Exception:
        unexpected.note()
        return None
    if not ok or r is None:
        return None
    try:
        return int(r.location), int(r.length)
    except AttributeError:
        return int(r[0]), int(r[1])


def param(el, name: str, arg):
    """A parameterized attribute (AXLineForIndex, AXRangeForLine, AXStringForRange...), or None. A range is given as
    (location, length) and comes back the same way."""
    if el is None:
        return None
    try:
        if isinstance(arg, tuple):
            arg = AS.AXValueCreate(AS.kAXValueCFRangeType, arg)
        err, value = AS.AXUIElementCopyParameterizedAttributeValue(el, name, arg, None)
    except Exception:
        unexpected.note()
        return None
    if err != 0 or value is None:
        return None
    value = _without_keys(el, name, value)
    if not isinstance(value, (str, int, float)):
        # An attributed string is not a value with a range in it: asking would be an error.
        return value if hasattr(value, "attributesAtIndex_effectiveRange_") else text_range(value) or value
    return value


def runs(el, start: int, length: int) -> list[tuple[int, dict]]:
    """The text from start for length (UTF-16 units) in runs with the same look: (length, attributes). [] if the app
    does not say it."""
    text = param(el, "AXAttributedStringForRange", (start, length))
    if not hasattr(text, "attributesAtIndex_effectiveRange_"):
        return []
    out, at, end = [], 0, text.length()
    while at < end:
        look, (first, n) = text.attributesAtIndex_effectiveRange_(at, None)
        n = first + n - at
        if n <= 0:
            break
        out.append((n, look))
        at += n
    return out


def count(el, name: str) -> int:
    """How many elements an attribute has, without taking them; 0 if it is missing."""
    if el is None:
        return 0
    try:
        err, n = AS.AXUIElementGetAttributeValueCount(el, name, None)
    except Exception:
        unexpected.note()
        return 0
    return int(n) if err == 0 and n else 0


def settable(el, name: str) -> bool:
    try:
        err, ok = AS.AXUIElementIsAttributeSettable(el, name, None)
    except Exception:
        unexpected.note()
        return False
    return err == 0 and bool(ok)


def perform(el, action: str, late: bool = False) -> bool:
    """True if the app did the action. With late also if it has not answered in time: a press that opens a menu or an
    alert can be answered only when that closes."""
    try:
        return AS.AXUIElementPerformAction(el, action) in ((0, CANNOT_COMPLETE) if late else (0,))
    except Exception:
        unexpected.note()
        return False


def set_value(el, name: str, value) -> bool:
    try:
        return AS.AXUIElementSetAttributeValue(el, name, value) == 0
    except Exception:
        unexpected.note()
        return False


def app(pid: int):
    el = AS.AXUIElementCreateApplication(pid)
    try:
        AS.AXUIElementSetMessagingTimeout(el, TIMEOUT)
    except Exception:
        unexpected.note()
    return el


def hurry(el, seconds: float) -> None:
    """From now on the app has only `seconds` to answer the questions about this element (Python object)."""
    try:
        AS.AXUIElementSetMessagingTimeout(el, seconds)
    except Exception:
        unexpected.note()


# --- windows ------------------------------------------------------------------------

def number(pid: int, window) -> int:
    """The number of a window of app pid: the same while the window lives (see the module's docstring)."""
    key = (pid, identity(window))
    with _lock:
        n = _numbers.get(key)
        if n is None:
            n = _numbers[key] = next(_next)
        _windows.pop(n, None)
        _windows[n] = (pid, window)  # at the end: the most recently met
        if len(_windows) > WINDOWS_MAX:
            old = list(_windows)[:len(_windows) - WINDOWS_MAX]
            for m in old:
                del _windows[m]
            gone = set(old)
            for k in [k for k, m in _numbers.items() if m in gone]:
                del _numbers[k]
        return n


def element(w: int):
    """The AX element of window number w, or None."""
    hit = _windows.get(w)
    return hit[1] if hit else None


def is_dialog(w: int) -> bool:
    """The window is a sheet, a dialog or an alert: its buttons answer the question it asks."""
    el = element(w)
    return attr(el, "AXRole") == "AXSheet" or attr(el, "AXSubrole") in ("AXDialog", "AXSystemDialog")


def _over(w: int, any_dialog: bool) -> bool:
    """The app of the window w has the keyboard in a sheet of w or in a modal window; with any_dialog also in a dialog
    that does not say it is modal: macOS does not tell which window a dialog belongs to."""
    el = element(w)
    if el is None:
        return False
    front = attr(app(pid(w)), "AXFocusedWindow")
    if front is not None and not same(front, el):
        if attr(front, "AXRole") == "AXSheet":
            parent = attr(front, "AXParent")
            return parent is None or same(parent, el)
        if attr(front, "AXModal") or any_dialog and attr(front, "AXSubrole") in ("AXDialog", "AXSystemDialog"):
            return True
    return any(attr(c, "AXRole") == "AXSheet" for c in attr(el, "AXChildren") or [])


@_pooled
def blocked(w: int) -> bool:
    """See desktop.blocked."""
    return _over(w, False)


@_pooled
def dialog_over(w: int) -> bool:
    """See desktop.dialog_over."""
    return _over(w, True)


def pid(w: int) -> int:
    hit = _windows.get(w)
    return hit[0] if hit else 0


def front_pid() -> int:
    a = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
    return int(a.processIdentifier()) if a else 0


@_pooled
def focused_pid() -> int:
    """The app that has the keyboard, asked to the accessibility server each time. Not NSWorkspace's
    frontmostApplication alone: without the main thread's run loop (the console) it can stay as it was."""
    focused = attr(AS.AXUIElementCreateSystemWide(), "AXFocusedApplication")
    if focused is not None:
        try:
            err, p = AS.AXUIElementGetPid(focused, None)
            if err == 0 and p:
                return int(p)
        except Exception:
            unexpected.note()
    return front_pid()


@_pooled
def foreground() -> int:
    """The window that has the keyboard: the focused window of the app in front (or its main window)."""
    p = focused_pid()
    if not p:
        return 0
    a = app(p)
    window = attr(a, "AXFocusedWindow") or attr(a, "AXMainWindow")
    return number(p, window) if window is not None else 0


def title(w: int) -> str:
    """The window's title. A sheet (the Save dialog) has none: it takes the title of the window it belongs to."""
    el = element(w)
    name = text(attr(el, "AXTitle"))
    if not name and attr(el, "AXRole") == "AXSheet":
        name = text(attr(attr(el, "AXParent"), "AXTitle"))
    return name


def rect(w: int) -> tuple[int, int, int, int]:
    el = element(w)
    return frame(attr(el, "AXPosition"), attr(el, "AXSize")) or (0, 0, 1, 1)


def _hit(x: int, y: int):
    """The accessibility element under the point (x, y) of the screen, or None."""
    try:
        err, el = AS.AXUIElementCopyElementAtPosition(AS.AXUIElementCreateSystemWide(), x, y, None)
    except Exception:
        unexpected.note()
        return None
    return el if err == 0 else None


def _window_of(el):
    """The window an element belongs to (the element itself if it is one), or None if it does not say."""
    return el if attr(el, "AXRole") == "AXWindow" else attr(el, "AXWindow")


def _top_window(x: int, y: int) -> tuple[int, tuple[int, int, int, int]]:
    """The app and the frame (left, top, right, bottom) of the first on-screen window (front to back) that
    contains the point, or (0, (0, 0, 0, 0)). The Dock and the menu bar (layer 20 and above) are left out; a
    floating panel (a lower layer) is not."""
    import Quartz

    for w in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0) or []:
        try:
            if w.get("kCGWindowLayer", 0) >= 20:
                continue
            b = w.get("kCGWindowBounds") or {}
            left, top = b.get("X", 0), b.get("Y", 0)
            right, bottom = left + b.get("Width", 0), top + b.get("Height", 0)
            if left <= x < right and top <= y < bottom:
                return int(w.get("kCGWindowOwnerPID", 0)), (int(left), int(top), int(right), int(bottom))
        except Exception:
            unexpected.note()
    return 0, (0, 0, 0, 0)


@_pooled
def is_window_at(w: int, x: int, y: int) -> bool:
    """True if the window number w is the one under the point (x, y). When the element there does not say its
    window (remote desktops, Java, virtual machines, apps drawn by hand), it decides by the app: the element
    is the reviewed app's, the point is in the window's frame and no other window is above it (the first one there has the app and the frame of the window)."""
    el = element(w)
    if el is None:
        return False
    hit = _hit(x, y)
    owner = None
    if hit is not None:
        window = _window_of(hit)
        if window is not None:
            return identity(window) == identity(el)
        owner = pid_of(hit)
    p = pid(w)
    if not p or (owner is not None and owner != p):
        return False
    left, top, right, bottom = rect(w)
    if not (left <= x < right and top <= y < bottom):
        return False
    top_pid, top_frame = _top_window(x, y)
    # the same app is not enough: a second window of it (another VM, a dialog) can be on top
    return top_pid == p and all(abs(a - b) <= 2 for a, b in zip(top_frame, (left, top, right, bottom)))


def exists(w: int) -> bool:
    return attr(element(w), "AXRole") is not None


def minimized(w: int) -> bool:
    return bool(attr(element(w), "AXMinimized"))


def regular_apps(also: Iterable[int] = ()) -> list:
    """The apps with a Dock icon (those the user works in), not the agents and the background services.
    also: the numbers of processes kept even if they have no Dock icon (Grillo's own interface is an accessory app).

    Not NSWorkspace.runningApplications: that list is brought up to date by the main thread's run loop, which the
    console does not run, so it stays as it was when Grillo started (an app opened later was missing). The
    processes are asked to the system each time, and NSRunningApplication is made fresh for each one."""
    import psutil

    me = os.getpid()
    extra = set(also)
    found = []
    for p in psutil.process_iter(["pid"]):
        if p.info["pid"] in (me, 0):
            continue
        a = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(p.info["pid"])
        if a is not None and (a.activationPolicy() == AppKit.NSApplicationActivationPolicyRegular
                              or p.info["pid"] in extra):
            found.append(a)
    return found


@_pooled
def windows(also: Iterable[int] = ()) -> list[tuple[int, str]]:
    """The open windows with a title, not minimized, of all the apps: (number, title). also: see regular_apps()."""
    found = []
    for a in regular_apps(also):
        p = int(a.processIdentifier())
        for window in attr(app(p), "AXWindows") or []:
            role, subrole, name, mini = attrs(window, ["AXRole", "AXSubrole", "AXTitle", "AXMinimized"])
            if role != "AXWindow" or mini or not text(name):
                continue
            found.append((number(p, window), text(name)))
    return found


def bring_to_front(w: int) -> bool:
    """Shows a window: out of the Dock if minimized, its app in front, the window raised. True if it is in front."""
    hit = _windows.get(w)
    if not hit:
        return False
    p, window = hit
    if attr(window, "AXMinimized"):
        AS.AXUIElementSetAttributeValue(window, "AXMinimized", False)
    running = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(p)
    if running is not None:
        running.activateWithOptions_(AppKit.NSApplicationActivateIgnoringOtherApps)
    AS.AXUIElementPerformAction(window, "AXRaise")
    AS.AXUIElementSetAttributeValue(window, "AXMain", True)
    for __ in range(10):  # the app comes to the front a little after the request
        if foreground() == w:
            return True
        time.sleep(0.05)
    return foreground() == w


def ancestors() -> set[int]:
    """This process and those that started it: the Terminal that runs Grillo's console is one of them."""
    import psutil

    found, p = set(), psutil.Process(os.getpid())
    while p is not None:
        found.add(p.pid)
        try:
            p = p.parent()
        except Exception:
            unexpected.note()
            break
    return found


# --- controls -----------------------------------------------------------------------

# AX roles (and subroles, which win) -> the kinds of screen.py: the same names as the UI Automation types, so the
# model, the app maps and the effect read them the same way on both systems.
ROLES = {"AXButton": "pulsante", "AXMenuButton": "pulsante", "AXDisclosureTriangle": "pulsante",
         "AXCheckBox": "casella", "AXPopUpButton": "menu a tendina", "AXComboBox": "menu a tendina",
         "AXTextField": "campo di testo", "AXTextArea": "campo di testo", "AXLink": "link",
         "AXMenuItem": "voce di menu", "AXMenuBarItem": "voce di menu", "AXRadioButton": "opzione",
         "AXRow": "riga", "AXCell": "voce", "AXIncrementor": "pulsante", "AXDateTimeArea": "campo di testo"}
SUBROLES = {"AXTabButton": "scheda", "AXSearchField": "campo di testo", "AXSecureTextField": "campo di testo",
            "AXOutlineRow": "riga", "AXTableRow": "riga"}
TEXT_ROLES = {"AXStaticText", "AXHeading"}
DOCUMENT_ROLES = {"AXTextArea"}  # their value is the text of a document (TextEdit, Notes): read_text reads it
DOCUMENT_CHARS = 6000
_FIELDS = ["AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXPlaceholderValue", "AXPosition",
           "AXSize", "AXEnabled", "AXChildren"]
MAX_DEPTH = 40
MAX_ELEMENTS = 6000  # elements visited at most per window: a huge web page does not block the reading


def kind(role: str | None, subrole: str | None) -> str | None:
    return SUBROLES.get(subrole or "") or ROLES.get(role or "")


# AX roles (and subroles, which win) -> the control types of UI Automation, the numbers the reader's cards carry on
# Windows (events.describe): so reader.py says an element of the Mac with the same words and rules.
UIA_TYPES = {"AXButton": 50000, "AXDisclosureTriangle": 50000, "AXColorWell": 50000, "AXDockItem": 50000,
             "AXCheckBox": 50002, "AXPopUpButton": 50003, "AXComboBox": 50003, "AXTextField": 50004,
             "AXDateField": 50004, "AXDateTimeArea": 50004, "AXLink": 50005, "AXImage": 50006, "AXRow": 50007, "AXList": 50008,
             "AXMenu": 50009, "AXMenuBar": 50010, "AXMenuItem": 50011, "AXMenuBarItem": 50011,
             "AXProgressIndicator": 50012, "AXBusyIndicator": 50012, "AXLevelIndicator": 50012,
             "AXRadioButton": 50013, "AXScrollBar": 50014, "AXSlider": 50015, "AXIncrementor": 50016,
             "AXStaticText": 50020, "AXHeading": 50020, "AXTabGroup": 50018, "AXToolbar": 50021,
             "AXHelpTag": 50022, "AXOutline": 50023, "AXGroup": 50026, "AXRadioGroup": 50026,
             "AXSplitGroup": 50026, "AXValueIndicator": 50027, "AXGrid": 50028, "AXCell": 50029,
             "AXTextArea": 50030, "AXWebArea": 50030, "AXMenuButton": 50031, "AXWindow": 50032, "AXSheet": 50032,
             "AXScrollArea": 50033, "AXDrawer": 50033, "AXLayoutArea": 50033, "AXBrowser": 50033,
             "AXPopover": 50033, "AXApplication": 50033, "AXTable": 50036, "AXSplitter": 50038}
UIA_SUBTYPES = {"AXTabButton": 50019, "AXSecureTextField": 50004, "AXSearchField": 50004, "AXToggle": 50000,
                "AXSwitch": 50002, "AXOutlineRow": 50007, "AXTableRow": 50007, "AXDialog": 50032,
                "AXSystemDialog": 50032, "AXFloatingWindow": 50032}
UIA_CUSTOM = 50025  # what UI Automation says of an element it cannot classify (focus.NO_KIND)


def uia_type(role: str | None, subrole: str | None) -> int:
    return UIA_SUBTYPES.get(subrole or "") or UIA_TYPES.get(role or "") or UIA_CUSTOM


def name_of(role, title, description, value, placeholder) -> str:
    """The name a user hears: the title, or the description (buttons with an icon), or for a field its hint."""
    name = text(title) or text(description)
    if not name and role in ("AXTextField", "AXTextArea", "AXComboBox"):
        name = text(placeholder)
    if not name and role in ("AXRow", "AXCell"):
        name = text(value)
    return name


AWAKEN_EVERY = 1.0  # seconds between two requests to the same app, at least
_awakened: set[int] = set()  # the apps that have answered the request
_with_pages: set[int] = set()  # the browsers and the Electron apps, whose windows show pages
_awaken_at: dict[int, float] = {}  # when each app was last asked


def _frameworks(p: int) -> pathlib.Path | None:
    a = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(p)
    url = a.bundleURL() if a is not None else None
    return pathlib.Path(str(url.path())) / "Contents" / "Frameworks" if url is not None else None


@functools.lru_cache(maxsize=256)
def _chromium(p: int) -> bool:
    """The app is made with Chromium (Chrome, Edge, Brave, Electron...): it has a helper that draws the pages."""
    inside = _frameworks(p)
    return inside is not None and any(next(inside.glob(where + "* (Renderer).app"), None) for where in (
        "", "*.framework/Helpers/", "*.framework/Versions/Current/Helpers/"))


@functools.lru_cache(maxsize=256)
def _embeds(p: int) -> bool:
    """The app is not a browser: it has one inside for some of its windows (OBS, the old Spotify)."""
    inside = _frameworks(p)
    return inside is not None and (inside / "Chromium Embedded Framework.framework").exists()


def awaken(p: int, again: bool = False) -> bool:
    """Electron and Chromium apps (Slack, Teams, VS Code, Claude, Chrome) build their accessibility tree only for
    a screen reader: AXManualAccessibility asks for it, but only the Electron ones know it. Chrome and Firefox want
    AXEnhancedUserInterface instead, as VoiceOver does, and do it (in about a second) although they answer with an
    error. Once per process, but an app that does not answer in time (it is starting) is asked again. Firefox answers
    the same also when it was too early: with `again`, given as long as its window shows no page, it is asked each
    time. Never more than once every AWAKEN_EVERY seconds. True if just asked."""
    if p in _awakened and not (again and programs.name(p) == "firefox"):
        return False
    now = time.monotonic()
    if now - _awaken_at.get(p, float("-inf")) < AWAKEN_EVERY:
        return False
    _awaken_at[p] = now
    firefox = programs.name(p) == "firefox"
    error = AS.AXUIElementSetAttributeValue(app(p), "AXEnhancedUserInterface" if firefox else "AXManualAccessibility",
                                            True)
    asked = firefox or error == 0
    if not asked and error != CANNOT_COMPLETE and _chromium(p):
        error = AS.AXUIElementSetAttributeValue(app(p), "AXEnhancedUserInterface", True)
        asked = True
    if asked:
        _with_pages.add(p)  # also if it did not answer in time: it is a browser all the same
    if error == CANNOT_COMPLETE:
        return False
    _awakened.add(p)
    return asked


@_pooled
def read(w: int, max_controls: int, max_texts: int) -> tuple[list, list[str]]:
    """The visible and enabled controls of a window and its texts, in the order of the tree.
    controls: (kind, name, rect, element). A window almost empty of an Electron app is read again once its
    tree is asked for (awaken)."""
    controls, texts = _read(w, max_controls, max_texts)
    if len(controls) + len(texts) <= 2 and awaken(pid(w)):
        time.sleep(0.5)  # the app builds the tree after the request
        controls, texts = _read(w, max_controls, max_texts)
    return controls, texts


def _read(w: int, max_controls: int, max_texts: int) -> tuple[list, list[str]]:
    """See read. If the app stops answering, what was read until then: each other element would wait TIMEOUT."""
    window = element(w)
    if window is None:
        return [], []
    try:
        answer(window, "AXRole")
    except Hung:
        log.info("Window %s does not answer: not read", w)
        return [], []
    bounds = rect(w)
    controls, texts, seen = [], [], 0
    stack = [(window, 0)]
    while stack and seen < MAX_ELEMENTS:
        el, depth = stack.pop()
        seen += 1
        asked = time.monotonic()
        try:
            values = attrs(el, _FIELDS, strict=True)
        except Hung:
            if time.monotonic() - asked < TIMEOUT / 2:
                continue  # an error at once, not a wait: only this element (a dead page in a window that is alive)
            log.info("Window %s stopped answering after %d elements: read up to there", w, seen)
            break
        role, subrole, title_, description, value, placeholder, position, extent, enabled, children = values
        r = frame(position, extent)
        # Out of the window (scrolled away) or with no size: not seen on the screen, like UI Automation's offscreen.
        visible = r is not None and r[2] - r[0] >= 2 and r[3] - r[1] >= 2 and not (
            r[2] <= bounds[0] or r[0] >= bounds[2] or r[3] <= bounds[1] or r[1] >= bounds[3])
        if el is not window and visible:
            if role in TEXT_ROLES:
                t = text(value) or text(title_) or text(description)
                if t and len(texts) < max_texts:
                    texts.append(t.replace("\n", " ")[:400])
            else:
                if role in DOCUMENT_ROLES and text(value) and len(texts) < max_texts:
                    texts.append(text(value)[:DOCUMENT_CHARS])
                k = kind(role, subrole)
                name = name_of(role, title_, description, value, placeholder).replace("\n", " ")
                if k and enabled is not False and (name or k == "campo di testo") and len(controls) < max_controls:
                    controls.append((k, name, r, el))
        if children and depth < MAX_DEPTH and (visible or el is window or r is None):
            # Reversed: the stack gives them back in the order of the window, top to bottom.
            stack.extend((c, depth + 1) for c in reversed(list(children)))
    return controls, texts


@_pooled
def everything(w: int, most: int) -> tuple[list, bool]:
    """All the elements of a window, seen or not: (kind, name or text, rect, element), and whether they are all."""
    window, out = element(w), []
    if window is None:
        return out, False
    stack, end = [window], time.monotonic() + 3
    while stack:
        if len(out) >= most or time.monotonic() > end:
            return out, False
        el = stack.pop()
        try:
            role, subrole, title_, description, value, placeholder, position, extent, __, children = attrs(
                el, _FIELDS, strict=True)
        except Hung:
            return out, False
        name = text(value) if role in TEXT_ROLES else name_of(role, title_, description, value, placeholder)
        out.append((kind(role, subrole) or "elemento", name.strip().replace("\n", " "),
                    frame(position, extent) or (0, 0, 0, 0), el))
        stack.extend(reversed(list(children or [])))
    return out, True


def focused_element():
    """The element with the keyboard focus, or None if the app in front does not say it. Asked to that app: the same
    question to the whole system is never answered on some Macs (seen on macOS 15), and then nobody noticed that the
    focus had moved. If the app does not know, its focused window can."""
    p = focused_pid()
    if not p:
        return None
    try:
        a = app(p)
        el = answer(a, "AXFocusedUIElement")
        if el is None:
            window = answer(a, "AXFocusedWindow")
            el = answer(window, "AXFocusedUIElement") if window is not None else None
        return el
    except Hung:
        return None


def gone(el) -> bool:
    """The app says that the element is no longer there."""
    try:
        return AS.AXUIElementCopyAttributeValue(el, "AXRole", None)[0] == INVALID_ELEMENT
    except Exception:
        unexpected.note()
        return False


@_pooled
def focused() -> tuple[str, str, str] | None:
    """The element with the keyboard focus: (kind or role, name, value)."""
    el = focused_element()
    if el is None:
        return None
    role, subrole, title_, description, value, placeholder = attrs(
        el, ["AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXPlaceholderValue"])
    if role is None:
        return None  # it went away with its window: it is not the focus
    return (kind(role, subrole) or "elemento", name_of(role, title_, description, value, placeholder),
            text(value) if role in ("AXTextField", "AXTextArea", "AXComboBox") and subrole != SECURE else "")


SECURE = "AXSecureTextField"  # the subrole of a password field
SEARCH_SECONDS = 4.0  # for one search of the password fields: past it there is no picture
SEARCHES = 3  # tries, when the window changes under the search
LONG = 100  # children: past it, of a list only the part in view is searched

# What a window is made of before its content is there: these alone say nothing about it.
_FRAMES = {"AXWindow", "AXGroup", "AXScrollArea", "AXSplitGroup", "AXUnknown", "AXLayoutArea"}
# These say what is in the whole of their place, also where they are empty.
_FULL = {"AXTable", "AXOutline", "AXList", "AXBrowser", "AXTextArea"}
# And these do not, even without children: Safari has its page in an AXTabGroup.
_NOTHING_SAID = _FRAMES | {"AXTabGroup"}
_FRAME_BUTTONS = {"AXCloseButton", "AXMinimizeButton", "AXZoomButton", "AXFullScreenButton"}


class _TooMany(Incomplete):
    """The search took too long: another would take as long."""


class _Changed(Exception):
    """An element went away during the search: what was under it may be somewhere else now."""

    def __init__(self, el=None):
        super().__init__("an element went away")
        self.element = el


def _error(v) -> int:
    """The error an attribute came back with, 0 if it is a value (or if the element just does not have it)."""
    if not _is_error(v):
        return 0
    ok, code = AS.AXValueGetValue(v, AS.kAXValueAXErrorType, None)
    return code if ok and code in (CANNOT_COMPLETE, INVALID_ELEMENT) else 0


def _look(el, names: list[str]) -> list:
    """Like attrs, for a search that must not miss anything: an element that does not answer is not one without
    children. _Changed if it is gone, Hung if the app does not answer, Incomplete for any other error."""
    asked = time.monotonic()
    err, values = AS.AXUIElementCopyMultipleAttributeValues(el, names, 0, None)
    codes = {err} if err else {_error(v) for v in values or []}
    if INVALID_ELEMENT in codes:
        raise _Changed(el)
    if CANNOT_COMPLETE in codes and time.monotonic() - asked >= TIMEOUT / 2:
        raise Hung(names[0])
    if err or values is None or CANNOT_COMPLETE in codes:
        raise Incomplete(f"error {err or CANNOT_COMPLETE}")
    return _all_without_keys(el, names, [None if _is_error(v) else v for v in values])


def _place(el) -> tuple[int, int, int, int] | None:
    return frame(*_look(el, ["AXPosition", "AXSize"]))


def _ask_page(page, key: str) -> list | None:
    """What the browser finds in a page and in its frames, in one question instead of one per element. None if it
    does not know how. WebKit, Chromium and Firefox do, and give all the password fields that a walk of the page
    finds, also in frames of other sites and in shadow trees (tried)."""
    asked = time.monotonic()
    err, found = AS.AXUIElementCopyParameterizedAttributeValue(page, "AXUIElementsForSearchPredicate", {
        "AXSearchKey": key, "AXDirection": "AXDirectionNext", "AXResultsLimit": -1,
        "AXImmediateDescendantsOnly": False, "AXVisibleOnly": False}, None)
    if err == INVALID_ELEMENT:
        raise _Changed(page)
    if err == CANNOT_COMPLETE:
        raise Hung(key) if time.monotonic() - asked >= TIMEOUT / 2 else Incomplete(f"error {err}")
    return list(found) if err == 0 and found is not None else None


def _in_view(el, children: list, bounds, end: float) -> list:
    """Of the many children of a list, those that can be seen in the window: a mailbox has tens of thousands of rows.
    Those that are not rows (columns, headers) all stay."""
    rows, seen = _look(el, ["AXRows", "AXVisibleRows"])
    if not rows or not seen:
        rows, seen = children, _look(el, ["AXVisibleChildren"])[0]
    if rows and seen:
        order = {row: n for n, row in enumerate(rows)}
        places = [order[row] for row in seen if row in order]
        if len(places) == len(seen):
            # One more at each end: a row that shows only in part.
            part = list(rows)[max(0, min(places) - 1):max(places) + 2]
            return [c for c in children if c not in order] + part
    kept = []
    for c in children:
        if time.monotonic() > end:
            raise _TooMany("a long list does not say which rows are in view")
        place = _place(c)
        if place is None or _overlap(place, bounds):
            kept.append(c)
    return kept


def _search(window, gone: list, browser: bool = False) -> Seen:
    """One search under window. browser: it may have a page that is not there yet. gone: the elements that went away in the searches just before; one that is still there
    and still gone has nothing on the screen."""
    seen, empty, said, images, end = Seen(), [], [], [], time.monotonic() + SEARCH_SECONDS
    described = waiting = False  # something of the content is there; there is a page, but still empty
    bounds, name = _place(window), _look(window, ["AXTitle"])[0]
    stack = [(window, False)]  # (element, True if it is in a page walked whole)
    while stack:
        if time.monotonic() > end:
            raise _TooMany("too many elements")
        el, inside = stack.pop()
        try:
            # Not the places of all: on a big window they take as long as the rest.
            role, subrole, children = _look(el, ["AXRole", "AXSubrole", "AXChildren"])
        except _Changed:
            if el is not window and any(same(el, g) for g in gone):
                continue
            raise
        if subrole == SECURE:
            place = _place(el)
            if place is None:
                raise Incomplete("a password field without a place")
            seen.fields.append(place)
            described = True
            continue
        children = list(children or [])
        if role == "AXWebArea":
            if not children and _look(el, ["AXLoaded"])[0] is not True:
                waiting = True
                continue
            seen.pages.add(identity(el))
            found = _ask_page(el, "AXTextFieldSearchKey")
            if found is not None:
                seen.pages.update(map(identity, _ask_page(el, "AXFrameSearchKey") or []))
                stack.extend((f, True) for f in found)
                continue
            inside = True
        elif not inside and len(children) > LONG and bounds is not None:
            children = _in_view(el, children, bounds, end)
        if role in _FRAMES:
            if not children:
                empty.append(el)
        elif not described and subrole not in _FRAME_BUTTONS:
            # The title of the window, written in it, says nothing of the content.
            described = role != "AXStaticText" or text(_look(el, ["AXValue"])[0]) not in ("", text(name))
        if browser and (role in _FULL or not children and role not in _NOTHING_SAID):
            (images if role == "AXImage" else said).append(el)
        stack.extend((c, inside) for c in children)
    if not seen.pages:
        seen.dark = waiting or not described
        if not seen.dark and bounds is not None:
            # A big part of the window that is an empty box: the toolbar of a browser is there, its page is not.
            area = (bounds[2] - bounds[0]) * (bounds[3] - bounds[1])
            seen.dark = any(p and (p[2] - p[0]) * (p[3] - p[1]) > area / 4 for p in map(_place, empty[:200]))
        if not seen.dark and browser:  # Chrome does not even list the place of the page
            seen.dark = bounds is None or page_wait.blank(bounds, [
                *seen.fields, *filter(None, map(_place, said))], [*filter(None, map(_place, images))]) > page_wait.BLANK
    return seen


def _search_again(window, browser: bool = False) -> Seen:
    """_search, tried again if the window changes meanwhile."""
    gone = []
    for n in range(SEARCHES):
        try:
            return _search(window, gone, browser)
        except _Changed as e:
            gone.append(e.element)
        except _TooMany:
            raise
        except Incomplete:
            if n == SEARCHES - 1:
                raise
        time.sleep(0.05)
    raise Incomplete("the window keeps changing")


@_pooled
def secure_fields(w: int, wait: bool = True) -> list[tuple[int, int, int, int]]:
    """The places of the password fields of a window (passwords.py covers them in the pictures). An exception if they
    may not be all: the window is not known, the app does not answer (Hung), or the search did not see everything
    (Incomplete). Nothing found is kept for the next time. Without `wait` a page that is not there is not waited for."""
    window = element(w)
    if window is None:
        raise LookupError("window not known")
    p = pid(w)
    awaken(p)
    pages = p in _with_pages or programs.name(p) == "safari"
    return page_wait.fields(w, lambda: _search_again(window, pages), lambda: title(w), pages and not _embeds(p), wait)


# The system draws these itself, and they ask for no password. The Dock has a window as big as the screen.
_SYSTEM = {"Window Server", "Dock"}


def _in_front(w: int) -> list[tuple[int, tuple[int, int, int, int], int]]:
    """The windows on the screen that cover a part of window w, whatever their level (those of the menu bar are above
    the others): (app, place, number of the system)."""
    import Quartz

    mine, area = pid(w), _place(element(w))
    front, found = [], False
    for info in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0) or []:
        b, p = info.get("kCGWindowBounds") or {}, int(info.get("kCGWindowOwnerPID", 0))
        left, top = int(b.get("X", 0)), int(b.get("Y", 0))
        r = (left, top, left + int(b.get("Width", 0)), top + int(b.get("Height", 0)))
        if p == mine and (_same_place(r, area) or _mostly(r, area)):
            found = True
            break  # from here on they are behind it
        if p != os.getpid() and info.get("kCGWindowOwnerName") not in _SYSTEM and info.get(
                "kCGWindowLayer", 0) >= 0 and info.get("kCGWindowAlpha", 1) and _overlap(r, area):
            front.append((p, r, info.get("kCGWindowNumber", 0)))
    if not found:
        raise Incomplete("the window is not on the screen, or it moved")
    return front


@_pooled
def browser_shown(w: int) -> bool:
    """A browser, or an app made with one, is in the picture of window w: they are the slowest to say what moved."""
    return any(p in _with_pages for p in (pid(w), *(p for p, *__ in _in_front(w))))


@_pooled
def secure_over(w: int) -> list[tuple[int, int, int, int]]:
    """What must be covered of the windows in front of window w: they are in its picture too. Their password fields;
    the whole window if it cannot be asked."""
    boxes = []
    for p, r, shown in _in_front(w):
        try:
            there = _described(p, r)
            if there == w:
                continue  # a sheet or a popover of it: searched with it
            if there is not None:
                boxes.extend(secure_fields(there, wait=False))
                continue
        except (Hung, Incomplete, LookupError, _Changed):
            log.info("A window in front does not say whether it has password fields: covered whole")
        boxes.extend(_visible_part(shown, r))
    return boxes


def _described(p: int, r) -> int | None:
    """The number of the window of app p that is at the place r of the screen, or of the one it belongs to (a popover,
    a menu); None if the app does not describe what is there."""
    a = app(p)
    for window in _look(a, ["AXWindows"])[0] or []:
        try:
            if _same_place(_place(window), r):
                return number(p, window)
        except _Changed:
            continue
    for part in (2, 4):  # a point in the middle, and one toward the corner
        err, el = AS.AXUIElementCopyElementAtPosition(a, r[0] + (r[2] - r[0]) / part, r[1] + (r[3] - r[1]) / part, None)
        for __ in range(MAX_DEPTH):
            if err or el is None:
                break
            if _same_place(_place(el), r, 30):  # the arrow of a popover is in the picture, not in its place
                return number(p, el if attr(el, "AXWindow") is None else attr(el, "AXWindow"))
            el = attr(el, "AXParent")
    return None


def _visible_part(shown: int, r) -> list[tuple[int, int, int, int]]:
    """The part of the window number `shown` of the system, at the place r, that is not transparent: some programs keep
    an invisible window over the whole screen. All of it if that cannot be known."""
    import Quartz
    from PIL import Image

    try:
        img = Quartz.CGWindowListCreateImage(Quartz.CGRectNull, Quartz.kCGWindowListOptionIncludingWindow, shown,
                                             Quartz.kCGWindowImageBoundsIgnoreFraming)
        if Quartz.CGImageGetBitsPerPixel(img) != 32:
            return [r]
        width, height = Quartz.CGImageGetWidth(img), Quartz.CGImageGetHeight(img)
        data = Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(img))
        alpha = Image.frombuffer("RGBA", (width, height), bytes(data), "raw", "RGBA", Quartz.CGImageGetBytesPerRow(img),
                                 1).getchannel("A")
        box = alpha.getbbox()
    except Exception:
        unexpected.note()
        return [r]
    if box is None:
        return []
    kx, ky = (r[2] - r[0]) / width, (r[3] - r[1]) / height
    return [(int(r[0] + box[0] * kx), int(r[1] + box[1] * ky), round(r[0] + box[2] * kx), round(r[1] + box[3] * ky))]


def _same_place(a, b, within: int = 2) -> bool:
    return a is not None and b is not None and all(abs(i - j) <= within for i, j in zip(a, b))


def _mostly(a, b) -> bool:
    """The same window for the system and for the accessibility, that do not give quite the same edges."""
    if a is None or b is None:
        return False
    both = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    return both > 0.9 * max((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]), 1)


def _overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def press(el, k: str) -> bool:
    """The accessibility command of a control, as UI Automation's patterns: rows, items and tabs are selected,
    the rest pressed. False if the control has none: then the click is a real one, with the mouse. An action not
    answered in time counts as done: a button that opens a dialog can answer only when that closes, and a click after
    it would press it twice."""
    actions = set(attr_actions(el))
    if k in ("riga", "voce") and AS.AXUIElementSetAttributeValue(el, "AXSelected", True) == 0:
        return True
    for action in ("AXPress", "AXPick", "AXConfirm", "AXOpen"):
        if action in actions and AS.AXUIElementPerformAction(el, action) in (0, CANNOT_COMPLETE):
            return True
    return False


def attr_names(el) -> list[str]:
    """The attributes the element says it has: it can answer also about others (AXExpanded in the browsers)."""
    try:
        err, names = AS.AXUIElementCopyAttributeNames(el, None)
    except Exception:
        unexpected.note()
        return []
    return list(names or []) if err == 0 else []


def attr_actions(el) -> list[str]:
    try:
        err, names = AS.AXUIElementCopyActionNames(el, None)
    except Exception:
        unexpected.note()
        return []
    return list(names or []) if err == 0 else []
