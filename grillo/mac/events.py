# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader's elements and text on macOS, with Apple's accessibility API (AXUIElement): the same functions, arguments
and answers as grillo/events.py on Windows, so reader.py works the same on both systems.

- The cards (describe) have the keys of events.describe, with the control types of UI Automation as numbers
  (ax.uia_type): `hwnd` is the window's number of ax.py, `pid` the app's process.
- The focus is asked to the app in front, not to the system-wide element: with Qt apps that one does not answer
  (a lesson of the assistant). The question runs on a thread of its own with a time limit (events._Asker): an
  app that hangs does not leave the reader deaf and mute.
- The text comes from the text attributes (AXSelectedTextRange, AXLineForIndex, AXRangeForLine,
  AXStringForRange), with AXValue when an app does not have them. macOS counts the characters in UTF-16 units,
  Python in code points: the positions given back are Python's.

What macOS does not have here gives the empty answer of Windows: no formatting runs, no column header, no
suggestion lists, no status bar.
"""

import logging
import re

import ApplicationServices as AS

from .. import command_gate
from ..events import CHARACTER, FOCUS_WAIT, LINE, WORD, _Asker  # noqa: F401  the same units and wait as Windows
from ..i18n import pgettext
from . import ax

log = logging.getLogger("grillo.mac")

# Read together, in one call to the app, for each card. Not AXValue: a document's value is all its text (a big
# TextEdit file at every focus), so it is asked apart, only for the roles whose value matters (_VALUE_ROLES).
FIELDS = ["AXRole", "AXSubrole", "AXRoleDescription", "AXTitle", "AXDescription", "AXPlaceholderValue",
          "AXPosition", "AXSize", "AXEnabled", "AXHelp", "AXIdentifier", "AXExpanded", "AXSelected", "AXWindow",
          "AXTopLevelUIElement", "AXTitleUIElement", "AXMenuItemMarkChar"]
_WALK_FIELDS = FIELDS + ["AXChildren"]
_FIELD_ROLES = {"AXTextField", "AXTextArea", "AXComboBox"}   # where the user writes: read only if not settable
_CHOICE_ROLES = {"AXRadioButton"}                             # the value 1 is "selected", also for the tabs
_TICK_ROLES = {"AXCheckBox"}                                  # the value 0/1/2 is the tick
_RANGE_ROLES = {"AXSlider", "AXIncrementor", "AXProgressIndicator", "AXLevelIndicator", "AXScrollBar",
                "AXValueIndicator"}
_WINDOW_ROLES = {"AXWindow", "AXSheet"}
_VALUE_ROLES = ({"AXTextField", "AXComboBox", "AXPopUpButton", "AXDisclosureTriangle", "AXRow", "AXCell"}
                | _TICK_ROLES | _CHOICE_ROLES | _RANGE_ROLES | ax.TEXT_ROLES)
# Lists where the arrows move the selection and the focus stays on the list (Finder): the selected row counts.
_SELECTING = {"AXOutline", "AXTable", "AXList", "AXGrid"}
_DOCUMENT = 50030
_ROW_DEPTH, _ROW_TEXTS = 3, 6  # how deep and how many texts a row's cells are looked for, for its name


# --- cards ----------------------------------------------------------------------------

def describe(el) -> dict:
    """The properties of an element in the plain dictionary of events.describe (see reader.phrase)."""
    return _card(el, ax.attrs(el, FIELDS))


def _card(el, values: list) -> dict:
    (role, subrole, role_name, title, description, placeholder, position, extent, enabled, help_,
     identifier, expanded, selected, window, top, title_el, mark) = values
    value = ax.attr(el, "AXValue") if role in _VALUE_ROLES or subrole == "AXToggle" else None
    kind = ax.uia_type(role, subrole)
    password = subrole == "AXSecureTextField"
    d = {"nome": " ".join(_name(el, role, title, description, value, placeholder, title_el).split()),
         "tipo": kind, "tipo_locale": ax.text(role_name), "rect": _rect(position, extent),
         "abilitato": enabled is not False, "password": password, "aiuto": ax.text(help_),
         "classe": f"{role}:{subrole}" if subrole else (role or ""), "hwnd": 0, "pid": ax.pid_of(el),
         "ha_valore": False, "valore": "", "sola_lettura": False, "ha_spunta": False, "spunta": None,
         "ha_espansione": False, "espansione": None, "ha_selezione": False, "selezionato": None,
         "ha_intervallo": False, "intervallo": None, "posizione": None, "quanti": None,
         "rid": ax.identity(el), "id_auto": ax.text(identifier)}
    window = el if role in _WINDOW_ROLES else (window or top)
    if window is not None and d["pid"]:
        d["hwnd"] = ax.number(d["pid"], window)
    number = _number(value)
    if role in _FIELD_ROLES or role == "AXPopUpButton":
        if kind != _DOCUMENT:  # a document's value is all its text: read with the arrows, not said on arrival
            d["ha_valore"] = True
            d["valore"] = "" if password else (value if isinstance(value, str) else "")
        if role in _FIELD_ROLES:
            d["sola_lettura"] = not ax.settable(el, "AXValue")
    elif role in _TICK_ROLES or subrole == "AXToggle":
        d["ha_spunta"], d["spunta"] = True, int(number or 0)
    elif role in _CHOICE_ROLES:
        d["ha_selezione"], d["selezionato"] = True, number == 1
    elif role in _RANGE_ROLES and number is not None:
        d["ha_intervallo"], d["intervallo"] = True, number
    if expanded is not None:
        d["ha_espansione"], d["espansione"] = True, 1 if expanded else 0
    elif role == "AXDisclosureTriangle" and number is not None:
        d["ha_espansione"], d["espansione"] = True, 1 if number else 0
    if selected is not None:
        d["ha_selezione"], d["selezionato"] = True, bool(selected)
    if role == "AXMenuItem" and ax.text(mark):
        # The tick of a menu item, said after its state (reader.states), as for Java's and classic menus: the one
        # key beyond those of events.describe.
        d["di_menu"] = [pgettext("menu item", "checked")]
    return d


def _number(v) -> int | float | None:
    """A numeric AXValue (a tick, a slider); None for text and the rest."""
    if isinstance(v, bool):
        return int(v)
    return v if isinstance(v, (int, float)) else None


def _rect(position, extent) -> tuple:
    """(x, y, width, height), as UI Automation gives it; () if unknown."""
    p = ax.point(position) if position is not None else None
    s = ax.size(extent) if extent is not None else None
    if not p or not s:
        return ()
    return round(p[0]), round(p[1]), round(s[0]), round(s[1])


def _name(el, role, title, description, value, placeholder, title_el) -> str:
    """The title, the description, the label of a field (AXTitleUIElement), then ax.name_of; a text's own text; for
    a row without a name, the first text of its cells (Finder's list: the file's name)."""
    name = ax.text(title) or ax.text(description)
    if not name and title_el is not None:
        name = ax.text(ax.attr(title_el, "AXValue")) or ax.text(ax.attr(title_el, "AXTitle"))
    if not name:
        name = ax.name_of(role, title, description, value, placeholder)
    if not name and role in ax.TEXT_ROLES:
        name = ax.text(value)
    if not name and role == "AXRow":
        texts = _texts_inside(el, _ROW_DEPTH)
        name = texts[0] if texts else ""
    return name


def _texts_inside(el, depth: int) -> list[str]:
    """The texts of an element's children (and theirs, up to depth), in order."""
    out: list[str] = []
    for child in ax.attr(el, "AXChildren") or []:
        role, title, value = ax.attrs(child, ["AXRole", "AXTitle", "AXValue"])
        t = ax.text(value) if role in ("AXStaticText", "AXTextField") else ax.text(title)
        if t:
            out.append(t)
        elif depth > 1:
            out += _texts_inside(child, depth - 1)
        if len(out) >= _ROW_TEXTS:
            break
    return out


# --- the focus ------------------------------------------------------------------------

_last_focus = None  # (element, window in front at that moment) of the last focus notification
LINES_WAIT = 0.5  # seconds for more_lines, asked at every key: a shorter wait than the other questions

# The time limit of every question to every app, for the whole reader's process: on the system-wide element it is
# the default of all the elements, also those that come from an app (children, the focus), not only ax.app's.
try:
    AS.AXUIElementSetMessagingTimeout(AS.AXUIElementCreateSystemWide(), ax.TIMEOUT)
except Exception:
    log.info("Accessibility time limit not set", exc_info=True)


def mark_focus(element, window: int | None = None) -> None:
    """Remembers the element of a focus notification: used when the app, asked, does not say its focus."""
    global _last_focus
    _last_focus = (element, ax.foreground() if window is None else window)


def _focused():
    """The element with the keyboard focus, asked to the app in front. When the app does not say it (Finder with
    the focus on the desktop, a window just opened) the focus of its focused or main window; then the last focus
    notification, if it came from the window still in front. In a list where the arrows move the selection, the
    selected row. ax.Hung if the app does not answer in time: the next questions would wait as long."""
    p = ax.focused_pid()
    if not p:
        return None
    ax.awaken(p)  # Electron and Chromium apps build their tree only for a screen reader
    a = ax.app(p)
    el = ax.answer(a, "AXFocusedUIElement")
    if el is None:
        window = ax.answer(a, "AXFocusedWindow") or ax.answer(a, "AXMainWindow")
        el = (ax.answer(window, "AXFocusedUIElement") if window is not None else None) or window
    last = _last_focus
    if el is None and last is not None and last[1] == ax.foreground():
        el = last[0]
    if ax.attr(el, "AXRole") in _SELECTING:
        rows = ax.attr(el, "AXSelectedRows") or ax.attr(el, "AXSelectedChildren")
        if rows:
            el = rows[0]
    return el


_asker = _Asker("grillo-focus")


def focus_now() -> dict | None:
    """The card of the element that has the focus right now. None if the app does not answer within FOCUS_WAIT:
    the caller is never held longer."""
    try:
        return _asker.ask(_focus_now_here, FOCUS_WAIT)
    except Exception:
        return None


def _focus_now_here() -> dict | None:
    el = _focused()
    return describe(el) if el is not None else None


def focus_element():
    try:
        return _asker.ask(_focused, FOCUS_WAIT)
    except Exception:
        return None


# --- text -----------------------------------------------------------------------------

def _units(s: str) -> int:
    """How long s is for macOS (UTF-16 units)."""
    return len(s.encode("utf-16-le")) // 2


def _chars(s: str, units: int) -> int:
    """How many Python characters the first `units` UTF-16 units of s are."""
    return len(s.encode("utf-16-le")[:max(0, units) * 2].decode("utf-16-le", "ignore"))


def _ask(fn, default, wait: float | None = None):
    """fn() on the asker's thread: its answer, or default if it fails or the app does not answer within wait
    (FOCUS_WAIT if not given)."""
    try:
        answer = _asker.ask(fn, FOCUS_WAIT if wait is None else wait)
    except Exception:
        return default
    return default if answer is None else answer


def _focus_text():
    """The element with the focus, if it exposes text, and its selection as (start, length) in UTF-16 units."""
    el = _focused()
    selection = ax.text_range(ax.attr(el, "AXSelectedTextRange")) if el is not None else None
    return (el, selection) if selection is not None else (None, (0, 0))


def _value(el) -> str:
    v = ax.attr(el, "AXValue")
    return v if isinstance(v, str) else ""


def _slice(el, start: int, length: int) -> str:
    """The text from start for length (UTF-16 units): AXStringForRange, or the value when the app lacks it."""
    if length <= 0:
        return ""
    s = ax.param(el, "AXStringForRange", (start, length))
    if isinstance(s, str):
        return s
    raw = _value(el).encode("utf-16-le")
    return raw[start * 2:(start + length) * 2].decode("utf-16-le", "ignore")


def _length(el) -> int:
    n = ax.attr(el, "AXNumberOfCharacters")
    return int(n) if isinstance(n, int) and not isinstance(n, bool) else _units(_value(el))


def _line(el, index: int) -> tuple[str, int]:
    """The line where the index falls, without its line break, and where it starts (UTF-16 units). The line is the
    one seen on the screen when the app says it (AXLineForIndex); otherwise the one between two line breaks."""
    number = ax.param(el, "AXLineForIndex", index)
    found = ax.param(el, "AXRangeForLine", number) if isinstance(number, int) else None
    if isinstance(found, tuple):
        text = _slice(el, found[0], found[1])
        if text or found[1] == 0:
            return text.rstrip("\r\n"), found[0]
    value = _value(el)
    at = _chars(value, index)
    begin = max(value.rfind("\n", 0, at), value.rfind("\r", 0, at)) + 1
    end = min((i for i in (value.find("\n", at), value.find("\r", at)) if i >= 0), default=len(value))
    return value[begin:end], _units(value[:begin])


def _selection_here() -> str:
    """The selected text in the element that has the focus, if it exposes the text."""
    try:
        el, (start, length) = _focus_text()
        if el is None:
            return ""
        s = ax.attr(el, "AXSelectedText")
        return (s if isinstance(s, str) else _slice(el, start, length)).strip()
    except Exception:
        return ""


_WORDS = re.compile(r"\w+[^\S\n]*|[^\w\s]+[^\S\n]*|\s+")  # a word with the spaces after it, as UI Automation


def _text_at_cursor_here(unit: int) -> str | None:
    """The character, word or line where the cursor is. None if the element does not expose the text."""
    try:
        el, (start, _length_) = _focus_text()
        if el is None:
            return None
        if unit == CHARACTER:
            two = _slice(el, start, 2)  # a character out of the BMP (an emoji) is two units
            return two[:1] if two else _slice(el, start, 1)
        line, begin = _line(el, start)
        if unit == LINE:
            return line
        at = _chars(line, start - begin)
        for m in _WORDS.finditer(line):
            if m.start() <= at < m.end():
                return m.group()
        return ""
    except Exception:
        return None


def _line_and_position_here() -> tuple[str, int] | None:
    """The line where the cursor is and how many characters come before it (for the Backspace echo)."""
    try:
        el, (start, _length_) = _focus_text()
        if el is None:
            return None
        line, begin = _line(el, start)
        return line, _chars(line, start - begin)
    except Exception:
        return None


def _line_with_selection_here() -> tuple[str, int, tuple[int, int] | None] | None:
    """Like line_and_position, plus the selected part inside the line (from, to), for dots 7 and 8 of the bar."""
    try:
        el, (start, length) = _focus_text()
        if el is None:
            return None
        line, begin = _line(el, start)
        at = _chars(line, start - begin)
        long = len(_slice(el, start, length))
        return line, at, ((at, min(len(line), at + long)) if long else None)
    except Exception:
        return None


def line_formatting(maximum: int = 200) -> list[tuple[int, int]]:
    """Bold, italic and underlined runs of the line: not read on macOS yet."""
    return []


def column_header() -> str:
    """The column header of the cell with the focus: not read on macOS yet."""
    return ""


def _from_cursor_here(limit: int = 30000) -> str | None:
    """From the cursor to the end of the text, for continuous reading."""
    try:
        el, (start, _length_) = _focus_text()
        if el is None:
            return None
        return _slice(el, start, min(limit, max(0, _length(el) - start)))
    except Exception:
        return None


def _more_lines_here(limit: int = 4000) -> bool:
    """The text of the element that has the focus wraps at least once (in the first limit characters)."""
    text = (_document_text_here(limit) or "").rstrip("\r\n")
    return "\n" in text or "\r" in text


def _document_text_here(limit: int = 12000) -> str | None:
    """All the text of the element that has the focus, from the start. None if it does not expose it."""
    try:
        el, _selection = _focus_text()
        if el is None:
            return None
        return _slice(el, 0, min(limit, _length(el)))
    except Exception:
        return None


# What the reader calls: each question on the asker's thread, so that an app that hangs never holds the reader longer
# than FOCUS_WAIT (LINES_WAIT for more_lines, asked at every key). The answer of "no text" when it does not answer.

def selection() -> str:
    """The selected text in the element that has the focus, if it exposes the text."""
    return _ask(_selection_here, "")


def text_at_cursor(unit: int) -> str | None:
    """The character, word or line where the cursor is. None if the element does not expose the text."""
    return _ask(lambda: _text_at_cursor_here(unit), None)


def line_and_position() -> tuple[str, int] | None:
    """The line where the cursor is and how many characters come before it (for the Backspace echo)."""
    return _ask(_line_and_position_here, None)


def line_with_selection() -> tuple[str, int, tuple[int, int] | None] | None:
    """Like line_and_position, plus the selected part inside the line (from, to), for dots 7 and 8 of the bar."""
    return _ask(_line_with_selection_here, None)


def text_from_here(limit: int = 30000) -> str | None:
    """From the cursor to the end of the text, for continuous reading."""
    return _ask(lambda: _from_cursor_here(limit), None)


def more_lines(limit: int = 4000) -> bool:
    """The text of the element that has the focus wraps at least once (in the first limit characters)."""
    return _ask(lambda: _more_lines_here(limit), False, LINES_WAIT)


def document_text(limit: int = 12000) -> str | None:
    """All the text of the element that has the focus, from the start. None if it does not expose it."""
    return _ask(lambda: _document_text_here(limit), None)


def suggestion() -> dict | None:
    """The selected result of a list a field controls (Windows Search): none on macOS yet."""
    return None


# --- object navigation: moving in the tree of elements without moving the focus ---

def walk(el, toward: str):
    """toward: su (container, up), giu (first content, down), dx (next), sx (previous). None if there is none.
    Not up to the application: the window is the top."""
    try:
        if toward == "giu":
            children = ax.attr(el, "AXChildren") or []
            return children[0] if children else None
        parent = ax.attr(el, "AXParent")
        if parent is None or ax.attr(parent, "AXRole") == "AXApplication":
            return None
        if toward == "su":
            return parent
        brothers = list(ax.attr(parent, "AXChildren") or [])
        i = next((i for i, b in enumerate(brothers) if ax.same(b, el)), None)
        if i is None:
            return None
        i += 1 if toward == "dx" else -1
        return brothers[i] if 0 <= i < len(brothers) else None
    except Exception:
        return None


def activate(el) -> bool:
    """Does what Enter or a click would do: press, choose, open; rows are selected; otherwise gives the focus."""
    if not command_gate.input_allowed():
        return False
    actions = set(ax.attr_actions(el))
    for action in ("AXPress", "AXPick", "AXConfirm", "AXOpen"):
        if action in actions and ax.perform(el, action):
            return True
    if ax.attr(el, "AXRole") in ("AXRow", "AXCell") and ax.set_value(el, "AXSelected", True):
        return True
    return ax.set_value(el, "AXFocused", True)


def aggiorna(el):
    """The same element, read again now: an AX element is always read live, it stays as it is."""
    return el


def _visible(window: int, limit: int):
    """(element, values of _WALK_FIELDS) of the visible elements of a window, in its order, at most limit visited."""
    root = ax.element(window)
    if root is None:
        return
    bounds = ax.frame(ax.attr(root, "AXPosition"), ax.attr(root, "AXSize")) or (0, 0, 1, 1)
    stack, seen = [(root, 0)], 0
    while stack and seen < limit:
        el, depth = stack.pop()
        seen += 1
        values = ax.attrs(el, _WALK_FIELDS)
        r = ax.frame(values[6], values[7])
        # Out of the window (scrolled away) or with no size: not on the screen, like UI Automation's offscreen.
        visible = r is not None and r[2] > r[0] and r[3] > r[1] and not (
            r[2] <= bounds[0] or r[0] >= bounds[2] or r[3] <= bounds[1] or r[1] >= bounds[3])
        if el is not root and visible:
            yield el, values
        children = values[-1]
        if children and depth < ax.MAX_DEPTH and (visible or el is root or r is None):
            stack.extend((c, depth + 1) for c in reversed(list(children)))


def find(window: int, text: str, limit: int = 2000) -> list:
    """The visible elements of the window whose name contains the text, in the window's order."""
    wanted = text.casefold()
    try:
        return [el for el, values in _visible(window, limit) if wanted in _card(el, values[:-1])["nome"].casefold()]
    except Exception as e:
        log.info("Search failed in window %s: %s", window, e)
        return []


def descendants(window: int, limit: int = 400) -> list[dict]:
    """The visible elements of a window, in its order (to read it all)."""
    out: list[dict] = []
    try:
        for el, values in _visible(window, ax.MAX_ELEMENTS):
            out.append(_card(el, values[:-1]))
            if len(out) >= limit:
                break
    except Exception as e:
        log.info("Cannot read window %s: %s", window, e)
    return out


def status_bar(window: int) -> str:
    """The status bar of a window: macOS apps have no such role, so there is none to read."""
    return ""
