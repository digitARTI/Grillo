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
import threading
import time
from collections.abc import Iterable

import ApplicationServices as AS
import objc
import AppKit
from CoreFoundation import CFEqual

from .. import unexpected
from ..app_modules import programs
from . import load_now

log = logging.getLogger("grillo.mac")
load_now(AS, "AXUIElementCopyActionNames AXUIElementCopyAttributeNames AXUIElementCopyAttributeValue "
             "AXUIElementCopyMultipleAttributeValues "
             "AXUIElementCopyParameterizedAttributeValue AXUIElementCreateApplication "
             "AXUIElementCopyElementAtPosition AXUIElementCreateSystemWide AXUIElementGetPid "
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
    return value if err == 0 else None


class Hung(Exception):
    """The app did not answer within TIMEOUT (kAXErrorCannotComplete)."""


CANNOT_COMPLETE = -25204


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
    return value if err == 0 else None


def attrs(el, names: list[str], strict: bool = False) -> list:
    """Several attributes in one call to the app (much faster on big windows); None for those missing. strict: Hung,
    as answer, if the app does not answer."""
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
    return [None if _is_error(v) else v for v in values]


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
    if not isinstance(value, (str, int, float)):
        return text_range(value) or value
    return value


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
_awaken_at: dict[int, float] = {}  # when each app was last asked


def awaken(p: int, again: bool = False) -> bool:
    """Electron and Chromium apps (Slack, Teams, VS Code, Claude, Chrome) build their accessibility tree only for
    a screen reader: AXManualAccessibility asks for it, as VoiceOver does. Firefox wants AXEnhancedUserInterface
    instead, and does it (in about a second) although it answers with an error. Once per process, but an app that does
    not answer in time (it is starting) is asked again. Firefox answers the same also when it was too early: with
    `again`, given as long as its window shows no page, it is asked each time. Never more than once every
    AWAKEN_EVERY seconds. True if just asked."""
    if p in _awakened and not (again and programs.name(p) == "firefox"):
        return False
    now = time.monotonic()
    if now - _awaken_at.get(p, float("-inf")) < AWAKEN_EVERY:
        return False
    _awaken_at[p] = now
    firefox = programs.name(p) == "firefox"
    error = AS.AXUIElementSetAttributeValue(app(p), "AXEnhancedUserInterface" if firefox else "AXManualAccessibility",
                                            True)
    if error == CANNOT_COMPLETE:
        return False
    _awakened.add(p)
    return firefox or error == 0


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
def focused() -> tuple[str, str, str] | None:
    """The element with the keyboard focus: (kind or role, name, value)."""
    el = attr(AS.AXUIElementCreateSystemWide(), "AXFocusedUIElement")
    if el is None:
        return None
    role, subrole, title_, description, value, placeholder = attrs(
        el, ["AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXPlaceholderValue"])
    return (kind(role, subrole) or "elemento", name_of(role, title_, description, value, placeholder),
            text(value) if role in ("AXTextField", "AXTextArea", "AXComboBox") and subrole != SECURE else "")


SECURE = "AXSecureTextField"  # the subrole of a password field
SEARCH_SECONDS = 4.0  # for one search of the password fields: past it there is no picture
SEARCHES = 3  # tries, when the window changes under the search
TREE_SECONDS = 2.0  # for the page of a browser just awakened to appear
TREE_PAUSE = 0.5  # between two looks at a page, or a window, not seen before
INVALID_ELEMENT = -25202
_settled: dict[int, object] = {}  # window -> its pages, or its title without any, once the search gave the same twice


class Incomplete(Exception):
    """The search of the password fields did not see the whole window: what it found may not be all of them."""


class _Changed(Exception):
    """An element went away during the search: what was under it may be somewhere else now."""


class _Dead(Exception):
    """An error at once instead of a wait: an element whose process is gone, in a window that is alive."""


def _error(v) -> int:
    """The error an attribute came back with, 0 if it is a value (or if the element just does not have it)."""
    if not _is_error(v):
        return 0
    ok, code = AS.AXValueGetValue(v, AS.kAXValueAXErrorType, None)
    return code if ok and code in (CANNOT_COMPLETE, INVALID_ELEMENT) else 0


def _look(el, names: list[str]) -> list:
    """Like attrs, for a search that must not miss anything: an element that does not answer is not one without
    children."""
    asked = time.monotonic()
    err, values = AS.AXUIElementCopyMultipleAttributeValues(el, names, 0, None)
    codes = {err} if err else {_error(v) for v in values or []}
    if INVALID_ELEMENT in codes:
        raise _Changed
    if CANNOT_COMPLETE in codes:
        raise _Dead if time.monotonic() - asked < TIMEOUT / 2 else Hung(names[0])
    if err or values is None:
        raise Incomplete(f"error {err}")
    return [None if _is_error(v) else v for v in values]


def _text_fields(page) -> list | None:
    """The text fields of a page and of its frames, found by the browser itself: one question instead of one per
    element. None if it does not know how. WebKit, Chromium and Firefox do, and give all the password fields that a
    walk of the page finds, also in frames of other sites and in shadow trees (tried)."""
    asked = time.monotonic()
    err, found = AS.AXUIElementCopyParameterizedAttributeValue(page, "AXUIElementsForSearchPredicate", {
        "AXSearchKey": "AXTextFieldSearchKey", "AXDirection": "AXDirectionNext", "AXResultsLimit": -1,
        "AXImmediateDescendantsOnly": False, "AXVisibleOnly": False}, None)
    if err == INVALID_ELEMENT:
        raise _Changed
    if err == CANNOT_COMPLETE:
        raise _Dead if time.monotonic() - asked < TIMEOUT / 2 else Hung("AXUIElementsForSearchPredicate")
    return list(found) if err == 0 and found is not None else None


def _search(window, last: bool) -> tuple[list[tuple[int, int, int, int]], frozenset[int]]:
    """The places of the password fields under window, and its pages. last: no other try follows, and a
    part that is dead is left out (a page that crashed would forbid every picture)."""
    fields, pages, stack, end = [], set(), [window], time.monotonic() + SEARCH_SECONDS
    while stack:
        if time.monotonic() > end:
            raise Incomplete("too many elements")
        el = stack.pop()
        try:
            # Not the places of all: on a big window they take as long as the rest.
            role, subrole, children = _look(el, ["AXRole", "AXSubrole", "AXChildren"])
            if subrole == SECURE:
                r = frame(*_look(el, ["AXPosition", "AXSize"]))
                if r is None:
                    raise Incomplete("a password field without a place")
                fields.append(r)
                continue
            if role == "AXWebArea":
                pages.add(identity(el))
                inside = _text_fields(el)
                if inside is not None:
                    children = [f for f in inside if _look(f, ["AXSubrole"])[0] == SECURE]
        except _Dead:
            if not last or el is window:
                raise
            continue
        stack.extend(children or [])
    return fields, frozenset(pages)


def _search_again(window) -> tuple[list[tuple[int, int, int, int]], frozenset[int]]:
    """_search, tried again if the window changes meanwhile."""
    for n in range(1, SEARCHES + 1):
        try:
            return _search(window, last=n == SEARCHES)
        except (_Changed, _Dead) as e:
            if n == SEARCHES:
                raise Incomplete("the window keeps changing") from e
            time.sleep(0.05)


@_pooled
def secure_fields(w: int) -> list[tuple[int, int, int, int]]:
    """The places of the password fields of a window (passwords.py covers them in the pictures). An exception if they
    may not be all: the window is not known, the app does not answer (Hung), or the search did not end (Incomplete).
    Nothing found is kept for the next time."""
    window = element(w)
    if window is None:
        raise LookupError("window not known")
    asked = awaken(pid(w))
    end = time.monotonic() + (TREE_SECONDS if asked else TREE_PAUSE)
    fields, pages = _search_again(window)
    # A browser asked for the first time answers with its frame alone, and builds the page afterwards, a piece at a
    # time (Firefox, tried: a frame of the page came later). So what is met for the first time is searched until the
    # answer is the same twice.
    name = title(w)
    while _settled.get(w) != (pages or name):
        time.sleep(TREE_PAUSE)
        before = len(fields), pages
        fields, pages = _search_again(window)
        late = time.monotonic() >= end
        if (pages or late) and (len(fields), pages) == before:
            _settled.pop(w, None)
            _settled[w] = pages or name
            while len(_settled) > WINDOWS_MAX:
                del _settled[next(iter(_settled))]
        elif late and time.monotonic() >= end + TREE_SECONDS:
            break  # fields that come and go: the picture is searched before and after
    return fields


@_pooled
def windows_over(w: int) -> list[int]:
    """The windows of any app that cover a part of window w: they are in its picture too. Hung if one of those apps
    does not answer; one that has no accessibility at all has nothing to ask about. Not those of this process, nor the
    menu bar and the Dock (see _top_window)."""
    import Quartz

    mine, area, over = pid(w), rect(w), collections.defaultdict(list)
    for info in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0) or []:
        b, p = info.get("kCGWindowBounds") or {}, int(info.get("kCGWindowOwnerPID", 0))
        left, top = b.get("X", 0), b.get("Y", 0)
        r = (left, top, left + b.get("Width", 0), top + b.get("Height", 0))
        if p == mine and _same_place(r, area):
            break  # from here on they are behind it
        if info.get("kCGWindowLayer", 0) < 20 and info.get("kCGWindowAlpha", 1) and _overlap(r, area):
            over[p].append(r)
    found = []
    for p, places in over.items():
        if p in (0, os.getpid()):
            continue
        try:
            windows_ = _look(app(p), ["AXWindows"])[0] or []
        except (_Dead, _Changed, Incomplete):
            continue
        near = [(n, rect(n)) for n in (number(p, window) for window in windows_) if n != w]
        near = [(n, r) for n, r in near if _overlap(r, area) and not minimized(n)]
        # Those of its windows that are in front; all of them, if one in front is not told apart (a popover).
        if all(any(_same_place(r, place) for n, r in near) for place in places):
            near = [(n, r) for n, r in near if any(_same_place(r, place) for place in places)]
        found.extend(n for n, r in near)
    return found


def _same_place(a, b) -> bool:
    return all(abs(i - j) <= 2 for i, j in zip(a, b))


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
