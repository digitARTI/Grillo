# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Windows and controls on macOS, with the accessibility API of Apple (AXUIElement), as UI Automation on Windows.

It needs the Accessibility permission (Privacy and security) for the program that starts Grillo: Terminal, or the
Grillo app. Without it every call finds nothing (see permissions.py).

macOS has no handle for the windows of the other programs: each window met gets a number here (the key is the
process and the hash of its accessibility element, the same while the window lives). The numbers stay in the
assistant's process: they are not saved anywhere.
"""

import itertools
import logging
import os
import threading

import ApplicationServices as AS
import AppKit
from CoreFoundation import CFHash

log = logging.getLogger("grillo.mac")

TIMEOUT = 1.5  # seconds an app has to answer: one that hangs does not block the assistant

_lock = threading.Lock()
_numbers: dict[tuple[int, int], int] = {}
_windows: dict[int, tuple[int, object]] = {}  # number -> (pid, AX window)
_next = itertools.count(1)


# --- attributes ---------------------------------------------------------------------

def attr(el, name: str):
    """An attribute of an element, or None (missing, app not answering, no permission)."""
    if el is None:
        return None
    try:
        err, value = AS.AXUIElementCopyAttributeValue(el, name, None)
    except Exception:
        return None
    return value if err == 0 else None


def attrs(el, names: list[str]) -> list:
    """Several attributes in one call to the app (much faster on big windows); None for those missing."""
    try:
        err, values = AS.AXUIElementCopyMultipleAttributeValues(el, names, 0, None)
    except Exception:
        return [None] * len(names)
    if err != 0 or values is None:
        return [None] * len(names)
    # A missing attribute comes back as an AXValue of type error.
    return [None if _is_error(v) else v for v in values]


def _is_error(v) -> bool:
    try:
        return AS.AXValueGetType(v) == AS.kAXValueAXErrorType
    except Exception:
        return False


def point(v) -> tuple[float, float] | None:
    try:
        ok, p = AS.AXValueGetValue(v, AS.kAXValueCGPointType, None)
        return (p.x, p.y) if ok else None
    except Exception:
        return None


def size(v) -> tuple[float, float] | None:
    try:
        ok, s = AS.AXValueGetValue(v, AS.kAXValueCGSizeType, None)
        return (s.width, s.height) if ok else None
    except Exception:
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


def app(pid: int):
    el = AS.AXUIElementCreateApplication(pid)
    try:
        AS.AXUIElementSetMessagingTimeout(el, TIMEOUT)
    except Exception:
        pass
    return el


# --- windows ------------------------------------------------------------------------

def _number(pid: int, window) -> int:
    key = (pid, CFHash(window))
    with _lock:
        n = _numbers.get(key)
        if n is None:
            n = _numbers[key] = next(_next)
        _windows[n] = (pid, window)
        return n


def element(w: int):
    """The AX element of window number w, or None."""
    hit = _windows.get(w)
    return hit[1] if hit else None


def pid(w: int) -> int:
    hit = _windows.get(w)
    return hit[0] if hit else 0


def front_pid() -> int:
    a = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
    return int(a.processIdentifier()) if a else 0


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
            pass
    return front_pid()


def foreground() -> int:
    """The window that has the keyboard: the focused window of the app in front (or its main window)."""
    p = focused_pid()
    if not p:
        return 0
    a = app(p)
    window = attr(a, "AXFocusedWindow") or attr(a, "AXMainWindow")
    return _number(p, window) if window is not None else 0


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


def exists(w: int) -> bool:
    return attr(element(w), "AXRole") is not None


def minimized(w: int) -> bool:
    return bool(attr(element(w), "AXMinimized"))


def regular_apps() -> list:
    """The apps with a Dock icon (those the user works in), not the agents and the background services.

    Not NSWorkspace.runningApplications: that list is brought up to date by the main thread's run loop, which the
    console does not run, so it stays as it was when Grillo started (an app opened later was missing). The
    processes are asked to the system each time, and NSRunningApplication is made fresh for each one."""
    import psutil

    me = os.getpid()
    found = []
    for p in psutil.process_iter(["pid"]):
        if p.info["pid"] in (me, 0):
            continue
        a = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(p.info["pid"])
        if a is not None and a.activationPolicy() == AppKit.NSApplicationActivationPolicyRegular:
            found.append(a)
    return found


def windows() -> list[tuple[int, str]]:
    """The open windows with a title, not minimized, of all the apps: (number, title)."""
    found = []
    for a in regular_apps():
        p = int(a.processIdentifier())
        for window in attr(app(p), "AXWindows") or []:
            role, subrole, name, mini = attrs(window, ["AXRole", "AXSubrole", "AXTitle", "AXMinimized"])
            if role != "AXWindow" or mini or not text(name):
                continue
            found.append((_number(p, window), text(name)))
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
    import time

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
            break
    return found


# --- controls -----------------------------------------------------------------------

# AX roles (and subroles, which win) -> the kinds of screen.py: the same names as the UI Automation types, so the
# model, the app maps and the effect read them the same way on both systems.
ROLES = {"AXButton": "pulsante", "AXMenuButton": "pulsante", "AXDisclosureTriangle": "pulsante",
         "AXCheckBox": "casella", "AXPopUpButton": "menu a tendina", "AXComboBox": "menu a tendina",
         "AXTextField": "campo di testo", "AXTextArea": "campo di testo", "AXLink": "link",
         "AXMenuItem": "voce di menu", "AXMenuBarItem": "voce di menu", "AXRadioButton": "opzione",
         "AXRow": "riga", "AXCell": "voce", "AXIncrementor": "pulsante"}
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


def name_of(role, title, description, value, placeholder) -> str:
    """The name a user hears: the title, or the description (buttons with an icon), or for a field its hint."""
    name = text(title) or text(description)
    if not name and role in ("AXTextField", "AXTextArea", "AXComboBox"):
        name = text(placeholder)
    if not name and role in ("AXRow", "AXCell"):
        name = text(value)
    return name


_awakened: set[int] = set()


def awaken(p: int) -> bool:
    """Electron and Chromium apps (Slack, Teams, VS Code, Claude, Chrome) build their accessibility tree only for
    a screen reader: AXManualAccessibility asks for it, as VoiceOver does. Once per process; True if just asked."""
    if p in _awakened:
        return False
    _awakened.add(p)
    return AS.AXUIElementSetAttributeValue(app(p), "AXManualAccessibility", True) == 0


def read(w: int, max_controls: int, max_texts: int) -> tuple[list, list[str]]:
    """The visible and enabled controls of a window and its texts, in the order of the tree.
    controls: (kind, name, rect, element). A window almost empty of an Electron app is read again once its
    tree is asked for (awaken)."""
    controls, texts = _read(w, max_controls, max_texts)
    if len(controls) + len(texts) <= 2 and awaken(pid(w)):
        import time

        time.sleep(0.5)  # the app builds the tree after the request
        controls, texts = _read(w, max_controls, max_texts)
    return controls, texts


def _read(w: int, max_controls: int, max_texts: int) -> tuple[list, list[str]]:
    window = element(w)
    if window is None:
        return [], []
    bounds = rect(w)
    controls, texts, seen = [], [], 0
    stack = [(window, 0)]
    while stack and seen < MAX_ELEMENTS:
        el, depth = stack.pop()
        seen += 1
        role, subrole, title_, description, value, placeholder, position, extent, enabled, children = attrs(el, _FIELDS)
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


def focused() -> tuple[str, str, str] | None:
    """The element with the keyboard focus: (kind or role, name, value)."""
    el = attr(AS.AXUIElementCreateSystemWide(), "AXFocusedUIElement")
    if el is None:
        return None
    role, subrole, title_, description, value, placeholder = attrs(
        el, ["AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXPlaceholderValue"])
    return (kind(role, subrole) or "elemento", name_of(role, title_, description, value, placeholder),
            text(value) if role in ("AXTextField", "AXTextArea", "AXComboBox") else "")


def press(el, k: str) -> bool:
    """The accessibility command of a control, as UI Automation's patterns: rows, items and tabs are selected,
    the rest pressed. False if the control has none: then the click is a real one, with the mouse."""
    actions = set(attr_actions(el))
    if k in ("riga", "voce") and AS.AXUIElementSetAttributeValue(el, "AXSelected", True) == 0:
        return True
    for action in ("AXPress", "AXPick", "AXConfirm", "AXOpen"):
        if action in actions and AS.AXUIElementPerformAction(el, action) == 0:
            return True
    return False


def attr_actions(el) -> list[str]:
    try:
        err, names = AS.AXUIElementCopyActionNames(el, None)
    except Exception:
        return []
    return list(names or []) if err == 0 else []
