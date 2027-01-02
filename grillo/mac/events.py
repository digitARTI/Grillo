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

What macOS does not have here gives the empty answer of Windows: no formatting runs.

- Signals and Announcements: an AXObserver on the app in front, on a thread with its own run loop (the callback only
  queues); the notifications are read on another thread, as events.Signals does. When another app comes in front
  the observer moves to it: NSWorkspace says so (on the main run loop), and the app in front is also looked at
  every POLL seconds, for when the main run loop does not run.
"""

import datetime
import functools
import logging
import queue
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable

import AppKit
import ApplicationServices as AS
import objc
import Quartz
from CoreFoundation import (CFRunLoopAddSource, CFRunLoopGetCurrent, CFRunLoopRemoveSource, CFRunLoopRunInMode,
                            CFRunLoopStop, kCFRunLoopDefaultMode, kCFRunLoopRunFinished)

from .. import command_gate, unexpected
from ..app_modules import programs
from ..text_units import WORDS
from ..xterm import hide
from ..events import CHARACTER, FOCUS_WAIT, LINE, WORD, _Asker, _background  # noqa: F401  the same units and wait as Windows
from ..events import (BARS_MAX, PROGRESS_TEXTS, PROGRESS_WAIT, SEARCH_AGAIN, VALUE_CHANGED, percent)
from ..events import (REGION_EVERY, REGION_REPEATED, REGION_SETTLE, RegionReading, RegionText, _REGION_CHARACTERS,
                      _REGION_ELEMENTS, texts_are_relevant)
from ..i18n import _, pgettext
from ..progress import Bar
from . import ax, java, libreoffice, load_now, thunderbird, xterm

log = logging.getLogger("grillo.mac")
load_now(AS, "AXObserverAddNotification AXObserverCreateWithInfoCallback AXObserverGetRunLoopSource")
load_now(Quartz, "CGWindowListCopyWindowInfo kCGWindowListOptionOnScreenOnly")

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
_VALUE_ROLES = ({"AXTextField", "AXComboBox", "AXPopUpButton", "AXDisclosureTriangle", "AXRow", "AXCell",
                 "AXDateTimeArea"}
                | _TICK_ROLES | _CHOICE_ROLES | _RANGE_ROLES | ax.TEXT_ROLES)
# Lists where the arrows move the selection and the focus stays on the list (Finder): the selected row counts.
_SELECTING = {"AXOutline", "AXTable", "AXList", "AXGrid"}
_DOCUMENT = 50030
_COMBO_BOX = 50003
_MENU_LEVEL = 101  # of the window of an open menu (NSPopUpMenuWindowLevel)
_ROW_DEPTH, _ROW_TEXTS = 3, 6  # how deep and how many texts a row's cells are looked for, for its name
# (role, subrole) of the parts of a page whose keys are their own, as NVDA leaves them in focus mode: ARIA
# application, listbox, tree, tablist, menu, menubar, toolbar. Seen live (2026-12-19, macOS 26) with a test page in
# Safari 26 and Chrome: the same pairs in both. A list of contents (<ul>, role=list) is AXList with subrole
# AXContentList, not here. ARIA grid is AXTable without a subrole, as a data table: the two cannot be told apart,
# and a data table is read in browse mode, so a grid is too.
_FOCUS_MODE_ROLES = frozenset({("AXGroup", "AXWebApplication"), ("AXList", None), ("AXOutline", None),
                               ("AXTabGroup", None), ("AXMenu", None), ("AXMenuBar", None), ("AXToolbar", None)})
_PLACE_LEVELS = 80  # how far up from the focus its web area is looked for


# --- cards ----------------------------------------------------------------------------

def describe(el) -> dict:
    """The properties of an element in the plain dictionary of events.describe (see reader.phrase)."""
    return _card(el, ax.attrs(el, FIELDS))


def describe_in_time(el) -> dict:
    """describe, for the reader's thread: the card of an element that says nothing if the app does not answer."""
    return _ask(lambda: describe(el), None) or _card(el, [None] * len(FIELDS))


def _card(el, values: list) -> dict:
    (role, subrole, role_name, title, description, placeholder, position, extent, enabled, help_,
     identifier, expanded, selected, window, top, title_el, mark) = values
    unnamed_item = role in _MENU_ROLES and not (ax.text(title) or ax.text(description))
    value = (ax.attrs(el, ["AXRole", "AXValue"])[1]
             if role in _VALUE_ROLES or subrole == "AXToggle" or unnamed_item else None)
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
    if role == "AXMenuButton" and title_el is not None and ax.text(title):
        # A Qt combo box: titled with the chosen item, its label is AXTitleUIElement. The label is its name.
        label = ax.text(ax.attr(title_el, "AXValue")) or ax.text(ax.attr(title_el, "AXTitle"))
        if label:
            d["nome"] = " ".join(label.replace("&", "").rstrip(":").split())
            d["ha_valore"], d["valore"], d["tipo"] = True, ax.text(title), _COMBO_BOX
    if role in _FIELD_ROLES or role == "AXPopUpButton":
        if kind != _DOCUMENT:  # a document's value is all its text: read with the arrows, not said on arrival
            d["ha_valore"] = True
            d["valore"] = "" if password else (value if isinstance(value, str) else "")
        if role in _FIELD_ROLES:
            d["sola_lettura"] = not ax.settable(el, "AXValue")
    elif role == "AXDateTimeArea":
        # An AppKit date picker: its value is a date (an NSDate), not a text. Written as numbers, the reader says it
        # in words (dates.py), and Up and Down say the new value as in any field (reader._spun_value).
        d["ha_valore"], d["valore"] = True, date_text(value, ax.attr(el, "AXDateTimeComponents"))
    elif role in _TICK_ROLES or subrole == "AXToggle":
        d["ha_spunta"], d["spunta"] = True, int(number or 0)
    elif role in _CHOICE_ROLES:
        d["ha_selezione"], d["selezionato"] = True, number == 1
    elif role in _RANGE_ROLES and number is not None:
        d["ha_intervallo"], d["intervallo"] = True, number
    # A menu item answers False even without a submenu, and in Safari and Chrome any element of a page does: there it
    # counts only if the element lists the attribute.
    if role not in _MENU_ROLES and (expanded or (expanded is not None and "AXExpanded" in ax.attr_names(el))):
        d["ha_espansione"], d["espansione"] = True, 1 if expanded else 0
    elif role == "AXDisclosureTriangle" and number is not None:
        d["ha_espansione"], d["espansione"] = True, 1 if number else 0
    if selected is not None:
        d["ha_selezione"], d["selezionato"] = True, bool(selected)
    if role == "AXMenuItem" and ax.text(mark):
        # The tick of a menu item, said after its state (reader.states), as for Java's and classic menus: the one
        # key beyond those of events.describe.
        d["di_menu"] = [pgettext("menu item", "checked")]
    if not value:
        # Empty, or taken away: of the terminal of VS Code nothing is said, not even "empty". Also in doubt.
        keys = ax.holds_keys(el, d["classe"])
        if keys is not False:
            hide(d)
            if keys is None:
                d["in_arrivo"] = True   # the reader looks again until it is known
    return java.put_right(el, role, d)


# The parts an AppKit date picker shows (AXDateTimeComponents, the bits of NSDatePickerElementFlags).
_DAY, _YEAR_MONTH, _HOUR_MINUTE, _SECOND = 0x20, 0xC0, 0x0C, 0x02


def date_text(value, components) -> str:
    """The value of a date picker (an NSDate) written as numbers, in local time and with only the parts it shows:
    2026-03-05, 03/2026, 09:05, 09:05:07 or both. "" if it is not a date. Zero seconds are left out."""
    try:
        when = datetime.datetime.fromtimestamp(float(value.timeIntervalSince1970()))
    except (AttributeError, TypeError, ValueError, OverflowError, OSError):
        return ""
    parts = int(components) if isinstance(components, int) and components else _DAY | _YEAR_MONTH
    day = "%Y-%m-%d" if parts & _DAY else "%m/%Y" if parts & _YEAR_MONTH else ""
    # Safari's time fields declare the seconds also when they show only hours and minutes: zero seconds are not said.
    hour = "%H:%M:%S" if parts & _SECOND and when.second else "%H:%M" if parts & _HOUR_MINUTE else ""
    return when.strftime(" ".join(p for p in (day, hour) if p))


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
    """The title, the description, the label of a field (AXTitleUIElement), then ax.name_of; a text's own text, as the
    items of Chrome's drop-down menus; for a row without a name, the first text of its cells (Finder's list: the
    file's name)."""
    name = ax.text(title) or ax.text(description)
    if not name and title_el is not None:
        name = ax.text(ax.attr(title_el, "AXValue")) or ax.text(ax.attr(title_el, "AXTitle"))
    if not name:
        name = ax.name_of(role, title, description, value, placeholder)
    if not name and role in ax.TEXT_ROLES | _MENU_ROLES:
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
        el = ax.answer(window, "AXFocusedUIElement") if window is not None else None
        if el is None and window is not None and programs.name(p) == libreoffice.PROGRAM:
            el = libreoffice.in_window(window)
            if el is not None:
                return el
        el = el or window
    last = _last_focus
    if el is None and last is not None and last[1] == ax.foreground():
        el = last[0]
    role = ax.attr(el, "AXRole")
    if role is None:
        return None  # an element that is gone (its window just closed) has no role: it is not the focus
    if role == "AXTextArea" and programs.name(p) == libreoffice.PROGRAM:
        return libreoffice.paragraph(el)
    if role in _SELECTING:
        rows = ax.attr(el, "AXSelectedRows") or ax.attr(el, "AXSelectedChildren")
        if rows:
            el = rows[0]
    return el


class _PooledAsker(_Asker):
    """An _Asker whose questions have each an autorelease pool: its thread never ends, and would free nothing."""

    def ask(self, fn, wait: float):
        def pooled():
            with objc.autorelease_pool():
                return fn()

        return super().ask(pooled, wait)


_asker = _PooledAsker("grillo-focus")

# The windows whose texts are said when they open: the question of a sheet ("Do you want to keep this document?").
_DIALOG_SUBROLES = {"AXDialog", "AXSystemDialog"}
_DIALOG_TEXTS, _DIALOG_ELEMENTS, _DIALOG_DEPTH = 4, 200, 5  # texts said and elements looked at, at most


def dialog_texts(w: int, above: float | None = None) -> list[str]:
    """The question and the explanation of window w, if it is a sheet or a dialog: its texts in the order they are
    seen, those that start above `above` (the top of the element with the focus), without the labels of the fields
    (they end with a colon, and the field says its own). [] for any other window, or if the app does not answer."""
    return _ask(lambda: _dialog_texts_here(w, above), [])


def _dialog_texts_here(w: int, above: float | None) -> list[str]:
    window = ax.element(w)
    role, subrole = ax.attrs(window, ["AXRole", "AXSubrole"]) if window is not None else (None, None)
    if role == "AXWindow" and java.is_dialog(window):
        return java.dialog_texts(window, above)
    if role != "AXSheet" and subrole not in _DIALOG_SUBROLES:
        return []
    found, stack, seen = [], [(window, 0)], 0
    while stack and seen < _DIALOG_ELEMENTS:
        el, depth = stack.pop()
        seen += 1
        role, value, title, position, children = ax.attrs(el, ["AXRole", "AXValue", "AXTitle", "AXPosition",
                                                               "AXChildren"])
        if role in ax.TEXT_ROLES:
            t = " ".join((ax.text(value) or ax.text(title)).split())
            p = ax.point(position) if position is not None else None
            if t and not t.endswith(":") and (above is None or p is None or p[1] < above):
                found.append(((p[1], p[0]) if p else (0.0, 0.0), t))
        elif depth < _DIALOG_DEPTH:
            stack += [(c, depth + 1) for c in children or []]
    texts = []
    for _place, t in sorted(found):
        if t not in texts:  # a Qt page title is both a label's value and the title label
            texts.append(t)
    return texts[:_DIALOG_TEXTS]


def focus_now() -> dict | None:
    """The card of the element that has the focus right now. None if the app does not answer within FOCUS_WAIT:
    the caller is never held longer."""
    try:
        return _asker.ask(_focus_now_here, FOCUS_WAIT)
    except Exception:
        unexpected.note()
        return None


def _focus_now_here() -> dict | None:
    el = _focused()
    if el is None:
        return None
    d = java.focused(el, describe(el))
    if d is None:
        return None
    from .web import AxEngine  # (mac/web.py imports this module)

    if programs.name(d["pid"]) not in AxEngine.browsers:
        # An app that draws a web page (Mail, Slack, Teams, VS Code): the web module reads it as in a browser. Asked
        # here, in the same question with its time limit, not again on the reader's thread.
        d["pagina_app"] = web_place(el)
        if d["pagina_app"] == "pagina" and programs.name(d["pid"]) == thunderbird.PROGRAM:
            page = thunderbird.message(el)
            if page is None:
                d["pagina_app"] = "applicazione"  # a page too, but of Thunderbird itself: its keys are its own
            else:
                d["documento"] = ax.identity(page)
    return d


def xterm_screen(rid: int):
    """The screen of the xterm.js terminal whose field has the focus (see grillo/xterm.py), for a thread of its own.
    LookupError if the focus is elsewhere or the program does not show the rows."""
    el = focus_element()
    if el is None or ax.identity(el) != rid:
        raise LookupError("the focus has moved")
    return xterm.Screen(el)


def web_place(el) -> str:
    """Where el is: "pagina" in a web page, "applicazione" in a part of a page whose keys are its own (a list box,
    a tree, tabs, menus, a toolbar, role=application: _FOCUS_MODE_ROLES), "" outside any page. Up from el (itself
    included) to its window, at most _PLACE_LEVELS steps: the nearest web area counts."""
    own_keys = False
    for _level in range(_PLACE_LEVELS):
        if el is None:
            return ""
        role, subrole, parent = ax.attrs(el, ["AXRole", "AXSubrole", "AXParent"])
        if role == "AXWebArea":
            return "applicazione" if own_keys else "pagina"
        if role is None or role in _WINDOW_ROLES or role == "AXApplication":
            return ""
        own_keys = own_keys or (role, subrole or None) in _FOCUS_MODE_ROLES
        el = parent
    return ""


def focus_element():
    try:
        return _asker.ask(_focused, FOCUS_WAIT)
    except Exception:
        unexpected.note()
        return None


# --- text -----------------------------------------------------------------------------

def _units(s: str) -> int:
    """How long s is for macOS (UTF-16 units)."""
    return len(s.encode("utf-16-le")) // 2


def _chars(s: str, units: int) -> int:
    """How many Python characters the first `units` UTF-16 units of s are."""
    return len(s.encode("utf-16-le")[:max(0, units) * 2].decode("utf-16-le", "ignore"))


def hung() -> bool:
    """macOS does not say it: only a question without an answer tells (stalled)."""
    return False


def behind_ghost(window: int) -> int:
    """The window itself: macOS puts no copy over a hung one."""
    return window


def stalled() -> bool:
    """The program in front does not answer: the last question had no answer in time."""
    return _asker.late


def _ask(fn, default, wait: float | None = None, asker: _Asker | None = None):
    """fn() on the asker's thread: its answer, or default if it fails or the app does not answer within wait
    (FOCUS_WAIT if not given)."""
    try:
        answer = (asker or _asker).ask(fn, FOCUS_WAIT if wait is None else wait)
    except Exception:
        unexpected.note()
        return default
    return default if answer is None else answer


def _focus_text():
    """The element with the focus, if it exposes text, and its selection as (start, length) in UTF-16 units."""
    el = _focused()
    selection = ax.text_range(ax.attr(el, "AXSelectedTextRange")) if el is not None else None
    # A cursor at kCFNotFound is no cursor: a cell of LibreOffice Calc, which says it is a text field.
    return (el, selection) if selection is not None and selection[0] < libreoffice.NOT_FOUND else (None, (0, 0))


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


def _selection_here() -> str | None:
    """The selected text in the element that has the focus, None if it does not expose the text."""
    try:
        el, (start, length) = _focus_text()
        if el is None:
            return None
        s = ax.attr(el, "AXSelectedText")
        return s if isinstance(s, str) else _slice(el, start, length)  # raw: a selected space is said too
    except Exception:
        unexpected.note()
        return None


_WORDS = WORDS  # a word with the spaces after it, as UI Automation
_BARE_WORD = re.compile(r"\w+$")  # a word with no space after it: the cursor can be right at its end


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
        return _word_at(line, _chars(line, start - begin))
    except Exception:
        unexpected.note()
        return None


def _word_at(line: str, at: int) -> str:
    """The word of the line at the character at. Option+Right stops at the end of a word, not at the start of the next
    one as on Windows: a cursor right after a word (on a space, a mark or the end of the line) is on that word."""
    previous = None
    for m in _WORDS.finditer(line):
        if m.start() <= at < m.end():
            return previous.group() if previous is not None and m.start() == at else m.group()
        previous = m if _BARE_WORD.match(m.group()) else None
    return previous.group() if previous is not None and at == len(line) else ""


def _line_and_position_here() -> tuple[str, int] | None:
    """The line where the cursor is and how many characters come before it (for the Backspace echo)."""
    try:
        el, (start, _length_) = _focus_text()
        if el is None:
            return None
        line, begin = _line(el, start)
        return line, _chars(line, start - begin)
    except Exception:
        unexpected.note()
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
        unexpected.note()
        return None


_STYLED = re.compile(r"bold|black|heavy|italic|oblique")


@functools.lru_cache(maxsize=256)
def _styled_font(name: str) -> bool:
    """Whether a font is bold (semibold and more, as on Windows) or italic. AppKit tells it; for a
    font this Mac does not have, its name."""
    font = AppKit.NSFont.fontWithName_size_(name, 12.0)
    if font is None:
        return bool(_STYLED.search(name.lower()))
    manager = AppKit.NSFontManager.sharedFontManager()
    return (manager.weightOfFont_(font) >= _SEMIBOLD
            or bool(manager.traitsOfFont_(font) & (AppKit.NSItalicFontMask | AppKit.NSBoldFontMask)))


_SEMIBOLD = 8   # of the 15 weights of NSFontManager: 5 is regular, 9 bold


def _formatted(look) -> bool:
    """Bold, italic or underlined: what the app says (Safari), otherwise from the font (TextEdit)."""
    font = look.get("AXFont") or {}
    if look.get("AXUnderline") or any(x.get(k) for x in (font, look) for k in ("AXFontBold", "AXFontItalic")):
        return True
    name = font.get("AXFontName")
    return isinstance(name, str) and _styled_font(str(name))


def _line_formatting_here(maximum: int) -> list[tuple[int, int]]:
    try:
        el, (start, _length_) = _focus_text()
        if el is None:
            return []
        line, begin = _line(el, start)
        out, at = [], 0
        for n, look in ax.runs(el, begin, _units(line))[:maximum]:
            if _formatted(look):
                out.append((_chars(line, at), _chars(line, at + n)))
            at += n
        return out
    except Exception:
        unexpected.note()
        return []


def line_formatting(maximum: int = 200) -> list[tuple[int, int]]:
    """The runs of the cursor's line in bold, italic or underlined, as (from, to) in the line; [] if the app does not
    say."""
    return _ask(lambda: _line_formatting_here(maximum), [])


_TABLE_ROLES = {"AXTable", "AXOutline", "AXGrid"}
_CELL_LEVELS = 15  # how far up from the focus its cell and its table are looked for


def _column_header_here() -> str:
    el, cell, table = _focused(), None, None
    for _level in range(_CELL_LEVELS):
        role, parent = ax.attrs(el, ["AXRole", "AXParent"]) if el is not None else (None, None)
        if role is None or role in _WINDOW_ROLES:
            return ""
        if cell is not None and role in _TABLE_ROLES:
            table = el
            break
        if cell is None and role == "AXCell":
            cell = el
        el = parent
    if table is None:
        return ""
    heads = ax.answer(table, "AXColumnHeaderUIElements") or ax.attr(ax.attr(table, "AXHeader"), "AXChildren") or []
    column, place = _column(cell)
    above = None
    for head in heads:
        if ax.same(head, cell):
            return ""
        columns, frame = _column(head)
        if column and columns:
            if columns[0] <= column[0] < sum(columns):
                return _header_text(head)
        elif above is None and place and frame and frame[0] <= (place[0] + place[2]) / 2 < frame[2]:
            above = head  # AppKit's headers do not say their column: the one above the cell
    return _header_text(above) if above is not None else ""


def _column(el) -> tuple[tuple[int, int] | None, tuple[int, int, int, int] | None]:
    """The columns an element covers (the first, how many), if it says them, and its frame."""
    columns, position, extent = ax.attrs(el, ["AXColumnIndexRange", "AXPosition", "AXSize"])
    return ax.text_range(columns), ax.frame(position, extent)


def _header_text(head) -> str:
    title, description, value = ax.attrs(head, ["AXTitle", "AXDescription", "AXValue"])
    name = ax.text(title) or ax.text(description) or ax.text(value) or " ".join(_texts_inside(head, _ROW_DEPTH))
    return " ".join(name.split())


def column_header() -> str:
    """The column header of the cell with the focus; "" if it is not a cell of a table or has none."""
    return _ask(_column_header_here, "")


def _from_cursor_here(limit: int = 30000) -> str | None:
    """From the cursor to the end of the text, for continuous reading."""
    try:
        el, (start, _length_) = _focus_text()
        if el is None:
            return None
        text = _slice(el, start, min(limit, max(0, _length(el) - start)))
        if len(text) + 1 < limit and programs.name(ax.pid_of(el)) == libreoffice.PROGRAM:
            try:
                rest = libreoffice.after(el, limit - len(text) - 1)   # each paragraph is an element of its own
            except ax.Hung:
                rest = ""   # the paragraph with the cursor is read all the same
            text = f"{text}\n{rest}" if rest else text
        return text
    except Exception:
        unexpected.note()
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
        unexpected.note()
        return None


# What the reader calls: each question on the asker's thread, so that an app that hangs never holds the reader longer
# than FOCUS_WAIT (LINES_WAIT for more_lines, asked at every key). The answer of "no text" when it does not answer.

def selection() -> str | None:
    """The selected text in the element that has the focus, if it exposes the text."""
    return _ask(_selection_here, None)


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
    return _ask(lambda: _document_text_here(limit), None, asker=_background)  # asked behind the reader


def _suggestion_here() -> dict | None:
    el = _focused()
    if el is None or ax.attr(el, "AXRole") not in _FIELD_ROLES:
        return None
    active = ax.answer(el, "AXActiveElement")  # the option of a page (aria-activedescendant)
    if active is not None and not ax.same(active, el):
        return describe(active)
    # Linked to a field there can also be the table that it filters, with a selected row of its own: only a list counts.
    lists = [*(ax.answer(el, "AXSharedFocusElements") or []),
             *(x for x in ax.answer(el, "AXLinkedUIElements") or [] if ax.attr(x, "AXRole") == "AXList")]
    chosen = next((c for c in map(_chosen, lists[:4]) if c is not None), None)
    if chosen is None:  # the address bar of Safari: the list is in a small window of its own, not linked to the field
        for window in ax.answer(ax.app(ax.pid_of(el)), "AXWindows") or []:
            if ax.attr(window, "AXRole") not in _WINDOW_ROLES:
                inside = [window, *(ax.attr(window, "AXChildren") or [])[:5]]
                chosen = next((c for c in map(_chosen, inside) if c is not None), None)
            if chosen is not None:
                break
    return describe(chosen) if chosen is not None else None


def _chosen(el):
    """The selected item of a list, or None."""
    if ax.attr(el, "AXRole") not in _SELECTING:
        return None
    return next(iter(ax.attr(el, "AXSelectedRows") or ax.attr(el, "AXSelectedChildren") or []), None)


def suggestion() -> dict | None:
    """The item chosen with the arrows in the list of suggestions of the field with the focus, which keeps the focus
    (the address bar of Safari, the search boxes of the pages). None if there is none."""
    return _ask(_suggestion_here, None)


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
        unexpected.note()
        return None


def activate(el) -> bool:
    """Does what Enter or a click would do: press, choose, open; rows are selected; otherwise gives the focus. An
    action the app has not answered in time counts as done (see ax.perform)."""
    if not command_gate.input_allowed():  # here: the asker's thread does not know who gave the command
        return False
    sent: list[str] = []
    done = _ask(lambda: _activate_here(el, sent), None)
    return bool(sent) if done is None else done


def _activate_here(el, sent: list[str]) -> bool:
    """sent: the actions the app has been asked to do, for who does not wait for the answer."""
    actions = set(ax.attr_actions(el))
    for action in ("AXPress", "AXPick", "AXConfirm", "AXOpen"):
        if action in actions:
            sent.append(action)
            if ax.perform(el, action, late=True):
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


STATUS_STRIP = 40  # points at the bottom of a window where its status bar texts are looked for
_STATUS_VISITS = 400  # elements visited at most
_STATUS_SKIP = {"AXTable", "AXOutline", "AXList", "AXScrollArea", "AXToolbar", "AXBrowser"}  # content, if they reach above the strip


def status_bar(window: int) -> str:
    """The status bar of a window: macOS apps have no such role, so it is the static texts in the strip at the bottom
    of the window (Finder: "12 items, 100 GB available"), left to right, joined as on Windows. Empty if there are none
    or the app does not answer."""
    return _ask(lambda: _status_bar_here(window), "")


def window_origin(window: int | None = None) -> tuple[int, int] | None:
    """The top left corner of a window (the one in front if not given), or None if it has no frame or the app does
    not answer in time."""
    return _ask(lambda: _window_origin_here(window), None)


def _window_origin_here(window: int | None) -> tuple[int, int] | None:
    el = ax.element(window or ax.foreground())
    frame = ax.frame(ax.attr(el, "AXPosition"), ax.attr(el, "AXSize")) if el is not None else None
    return frame[:2] if frame else None


def _status_bar_here(window: int) -> str:
    root = ax.element(window)
    if root is None:
        return ""
    try:
        bounds = ax.frame(ax.attr(root, "AXPosition"), ax.attr(root, "AXSize"))
        if bounds is None:
            return ""
        found: list[tuple[int, str]] = []
        stack, seen = [root], 0
        while stack and seen < _STATUS_VISITS:
            el = stack.pop()
            seen += 1
            values = ax.attrs(el, ["AXRole", "AXPosition", "AXSize", "AXTitle", "AXValue", "AXChildren"])
            role = values[0]
            r = ax.frame(values[1], values[2])
            # A list, a table or a scroll area that reaches up into the window is content; one that is all in the strip
            # is the status bar itself (System Information's path bar is a list).
            if el is not root and role in _STATUS_SKIP and (r is None or r[1] < bounds[3] - STATUS_STRIP):
                continue
            if role == "AXStaticText":
                text = ax.text(values[4]) or ax.text(values[3])
                if text and r is not None and r[1] >= bounds[3] - STATUS_STRIP and r[3] <= bounds[3] + 1:
                    found.append((r[0], text))
            stack.extend(reversed(list(values[5] or [])))
        found.sort(key=lambda t: t[0])  # stable: texts at the same x stay in the window's order
        return ", ".join(dict.fromkeys(text for _x, text in found))
    except ax.Hung:
        log.info("App does not answer: no status bar read")
        return ""



# --- the progress bars (progress_probe.py) ------------------------------------------------

_progress = _PooledAsker("grillo-progress")  # its own questions: they never hold the reader's
_BAR_ROLE = "AXProgressIndicator"
_BUSY_ROLE = "AXBusyIndicator"  # a bar without a percentage, if it is long; otherwise the small wheel, no operation
_BUSY_LONG = 4                  # times its height
# Not looked into for a bar or the texts of an operation: a page, a menu, a document.
_NO_BARS = {"AXWebArea", "AXMenuBar", "AXMenu", "AXTextArea", "AXScrollBar"}
_BAR_FIELDS = ["AXRole", "AXValue", "AXMinValue", "AXMaxValue", "AXTitle", "AXDescription", "AXPosition", "AXSize"]
_BAR_ELEMENTS, _BAR_TIME = 3000, 1.5  # elements looked at, and seconds, at most: the app answers nobody else meanwhile
_CHANGE_WAIT, _SLOW_FOR = 0.1, 10.0   # seconds to say what has changed its value; without an answer, before asking again
_CHANGED_MAX = 500                    # elements of which it is remembered
_bars_known: dict[int, tuple[list, float]] = {}  # window -> the elements of its bars, and until when only they are read
# window -> its last searches cut short: how many, until when it is not searched, and whether the last was a hang
_bars_cut: dict[int, tuple[int, float, bool]] = {}
_CUT_AGAIN, _CUT_LONGEST = 2.0, 30.0   # seconds after a search cut short: each time three times as many


class _CutShort(Exception):
    """A search has stopped before the end: what it has not found may be there all the same."""


def _shown(window: int):
    """(element, role) of what a window shows, in its order: of the lists only the visible rows. Raises _CutShort, or
    ax.Hung if the app, or only a part of the window, does not answer."""
    root = ax.element(window)
    if ax.answer(root, "AXRole") is None:
        raise ax.Hung  # it has just closed: progress_probe.py will see it
    bounds = ax.frame(*ax.attrs(root, ["AXPosition", "AXSize"]))
    end = time.monotonic() + _BAR_TIME
    stack, seen = [root], 0
    while stack and seen < _BAR_ELEMENTS and time.monotonic() < end:
        el = stack.pop()
        seen += 1
        role, position, extent, rows, children = ax.attrs(el, ["AXRole", "AXPosition", "AXSize", "AXVisibleRows",
                                                               "AXChildren"], strict=True)
        if role in _NO_BARS:
            continue
        place = ax.frame(position, extent)
        if el is not root and place is not None:
            if bounds and (place[2] <= bounds[0] or place[0] >= bounds[2] or place[3] <= bounds[1] or place[1] >= bounds[3]):
                continue
            if place[2] > place[0] and place[3] > place[1]:
                yield el, role
        stack += reversed(list(rows or children or []))
    if stack:
        raise _CutShort


def _bar(el) -> Bar | None:
    """None if it has gone. Raises ax.Hung."""
    role, value, low, high, title, description, position, extent = ax.attrs(el, _BAR_FIELDS, strict=True)
    place = _rect(position, extent)
    if role == _BUSY_ROLE:
        if not place or place[2] < _BUSY_LONG * place[3]:
            return None
        value = None
    elif role != _BAR_ROLE:
        return None
    return Bar((ax.identity(el),), " ".join((ax.text(title) or ax.text(description)).split()),
               percent(_number(value), _number(low), _number(high)), place[2] * place[3] if place else 0)


def _bars_here(window: int, hidden: bool) -> list[Bar] | None:
    """The bars already found are only read again, as on Windows; now and then the window is searched all the same. A
    search cut short says nothing about what it has not found: the known bars are asked whether they are still there."""
    began = time.perf_counter()
    known, again = _bars_known.get(window, ([], 0.0))
    there = [(el, bar) for el, bar in [(el, _bar(el)) for el in known] if bar]
    if known and len(there) == len(known) and (hidden or began < again):
        return [bar for _el, bar in there]
    if hidden:
        _bars_known.pop(window, None)
        return None
    gone = bool(known) and not there
    cuts, until, hung = _bars_cut.pop(window, (0, 0.0, False))
    if began < until and not (gone and not hung):
        _bars_cut[window] = cuts, until, hung
        return [bar for _el, bar in there] or None
    found, cut = [], False
    try:
        for el, role in _shown(window):
            if role in (_BAR_ROLE, _BUSY_ROLE):
                found.append((el, _bar(el)))
        hung = False
    except (_CutShort, ax.Hung) as e:
        cut, hung = True, isinstance(e, ax.Hung)
    found = [(el, bar) for el, bar in found if bar]
    now = time.perf_counter()
    if cut:
        found = there + [(el, bar) for el, bar in found if bar.key not in {b.key for _el, b in there}]
        while len(_bars_cut) >= BARS_MAX:
            _bars_cut.pop(next(iter(_bars_cut)))
        _bars_cut[window] = cuts + 1, now + min(_CUT_AGAIN * 3 ** min(cuts, 9), _CUT_LONGEST), hung
    if cut and not found and (hung or not gone):
        return None  # those known stay known: when the window answers, they will be found gone
    _bars_known.pop(window, None)
    found = found[:BARS_MAX]
    if found:
        while len(_bars_known) >= BARS_MAX:
            _bars_known.pop(next(iter(_bars_known)))
        _bars_known[window] = [el for el, _bar_ in found], now + max(SEARCH_AGAIN, 50 * (now - began))
    return [bar for _el, bar in found]


def progress_bars(window: int, hidden: bool = False) -> list[Bar] | None:
    """The visible progress bars of a window; None if the app does not answer, or if a search that did not get to the
    end found none and none was known. hidden: the window is minimised, and only the bars already known are read (None
    if there are none)."""
    return _ask(lambda: _bars_here(window, hidden), None, PROGRESS_WAIT, _progress)


def window_texts(window: int) -> tuple[str, ...]:
    """The texts a window shows, in order."""
    def read_them() -> tuple[str, ...]:
        texts: list[str] = []
        try:
            for el, role in _shown(window):
                if role in ax.TEXT_ROLES:
                    value, title = ax.attrs(el, ["AXValue", "AXTitle"])
                    texts += [" ".join((ax.text(value) or ax.text(title)).split())]
                    if len(texts) >= PROGRESS_TEXTS:
                        break
        except (_CutShort, ax.Hung):
            pass  # those read until here
        return tuple(t for t in texts if t)

    return _ask(read_them, (), PROGRESS_WAIT, _progress)


def focus_probed() -> dict | None:
    """Like focus_now, for the thread of the progress bars: it does not hold the reader's own questions."""
    return _ask(_focus_now_here, None, PROGRESS_WAIT, _progress)


# --- signals and announcements: the notifications of the app in front -------------------

POLL = 0.25  # seconds between two looks at the app in front, for when NSWorkspace does not say it
_TRUST_WORKSPACE = 0.5  # seconds after an NSWorkspace switch without looking (the look could still see the old app)
_EVENT_QUEUE = 500  # notifications waiting beyond which, with their reader stopped, the new ones are dropped
_FORGET_MENUS = "GrilloForgetMenus"  # queued by Signals.forget_menus
_SWITCHED = "AXApplicationActivated"  # queued when the observer moves to another app: its focus is asked again
_MENU_ROLES = {"AXMenuItem", "AXMenuBarItem"}
_MENUS = {"AXMenuBar", "AXMenu"}
_PAGE_LEVELS = 100  # how far up from a menu item its web page is looked for
_MENU_COUNT = 100  # items beyond which a menu's items are not counted (one call to the app for each)
_HIGH_PRIORITY = 90  # NSAccessibilityPriorityHigh: the app asks to cut what is being said
# Seconds before trying again to observe an app in front that could not be observed (hung, or still starting): one
# that hangs is not asked at every look.
_RETRY = (0.25, 0.5, 1.0, 2.0)


def _observe(pid: int, callback, names: list[str]):
    """An AXObserver of app pid for the notifications names, on the current thread's run loop. None if the app
    cannot be observed."""
    ax.awaken(pid)  # Electron and Chromium apps send nothing until a screen reader is there
    err, observer = AS.AXObserverCreateWithInfoCallback(pid, callback, None)
    if err != 0 or observer is None:
        log.info("App %s cannot be observed (error %s)", pid, err)
        return None
    application = ax.app(pid)
    for i, name in enumerate(names):
        err = AS.AXObserverAddNotification(observer, application, name, None)
        if err == ax.CANNOT_COMPLETE:
            log.info("App %s does not answer: its notifications are not heard", pid)
            if i == 0:
                return None  # nothing observed: tried again later
            break  # each next one would wait as long
        if err != 0:
            log.debug("Notification %s of app %s not observed (error %s)", name, pid, err)
    CFRunLoopAddSource(CFRunLoopGetCurrent(), AS.AXObserverGetRunLoopSource(observer), kCFRunLoopDefaultMode)
    return observer


def _unobserve(observer) -> None:
    CFRunLoopRemoveSource(CFRunLoopGetCurrent(), AS.AXObserverGetRunLoopSource(observer), kCFRunLoopDefaultMode)


class _Notifications:
    """The AX notifications NAMES of the app in front, given to _one(name, element, info, instant) on a thread of
    their own: the one that receives them only queues, and never asks the apps. Like events.Signals: if an app does
    not answer it is the reading thread that stays stuck, not the receiving one."""

    NAMES: list[str] = []
    _THREAD = "eventi-mac"

    def __init__(self):
        self.ready_flag = threading.Event()
        self._queue: queue.Queue = queue.Queue(_EVENT_QUEUE)
        self._lost = 0
        self._pid = 0
        self._observer = None
        self._loop = None
        self._wanted: queue.SimpleQueue = queue.SimpleQueue()  # the apps NSWorkspace said came in front
        self._failures = 0        # times in a row the app in front could not be observed
        self._retry_at = 0.0
        self._trust_until = 0.0
        self._wake = threading.Event()
        self._stopped = False
        self._token = None

        @objc.callbackFor(AS.AXObserverCreateWithInfoCallback)
        def callback(observer, element, name, info, refcon):
            self.notification(element, name, info)

        self._callback = callback  # kept alive: macOS calls it back
        threading.Thread(target=self._read, name=self._THREAD + "-lettura", daemon=True).start()
        self._thread = threading.Thread(target=self._run, name=self._THREAD, daemon=True)
        self._thread.start()

    @property
    def front(self) -> int:
        """The process of the app in front, as last heard, or 0: nothing is asked."""
        return self._pid

    def notification(self, element, name: str, info) -> None:
        """From the AXObserver callback: it must return at once. No calls to the applications."""
        try:
            self._queue.put_nowait((str(name), element, info, time.perf_counter()))
        except queue.Full:
            self._lost += 1
            if self._lost == 1:
                log.warning("macOS notifications lost: their reader is stuck on an application")

    def activated(self, notification) -> None:
        """From NSWorkspace (main run loop): an app came in front. The observer moves on its own thread."""
        try:
            pid = int(notification.userInfo()[AppKit.NSWorkspaceApplicationKey].processIdentifier())
        except Exception:
            unexpected.note()
            return
        self._wanted.put(pid)
        self._wake.set()
        if self._loop is not None:
            CFRunLoopStop(self._loop)

    def stop(self) -> None:
        """Stops observing (the tests: the reader observes as long as it lives)."""
        self._stopped = True
        self._wake.set()
        if self._loop is not None:
            CFRunLoopStop(self._loop)
        self._thread.join(2)
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass  # its reader is stuck on an app: it is a daemon thread, it ends with the process

    def _read(self) -> None:
        while True:
            when = self._next_late()
            try:
                item = self._queue.get(timeout=None if when is None else max(0.0, when - time.perf_counter()))
            except queue.Empty:
                item = ()
            if item is None:
                return
            if self._lost:
                log.info("macOS notifications read again (%d lost)", self._lost)
                self._lost = 0
            try:
                with objc.autorelease_pool():  # this thread never ends: nothing else would free its objects
                    if item:
                        self._one(*item)
                    self._late()
            except Exception:
                log.exception("macOS notification not read")

    def _next_late(self) -> float | None:
        """When (time.perf_counter) _late has something to do, if no notification comes first; None: nothing."""
        return None

    def _late(self) -> None:
        """What was put off, if its time has come. On the reading thread, between two notifications."""

    def _one(self, name: str, element, info, t: float) -> None:
        raise NotImplementedError

    def _run(self) -> None:
        self._loop = CFRunLoopGetCurrent()
        try:
            center = AppKit.NSWorkspace.sharedWorkspace().notificationCenter()
            self._token = center.addObserverForName_object_queue_usingBlock_(
                AppKit.NSWorkspaceDidActivateApplicationNotification, None, None, self.activated)
        except Exception:
            log.exception("App switches not heard from NSWorkspace: only looked for")
        self._follow(self._front())
        log.info("Listening to macOS notifications (%s)", self._THREAD)
        self.ready_flag.set()
        while not self._stopped:
            with objc.autorelease_pool():
                self._turn()
        if self._observer is not None:
            _unobserve(self._observer)
            self._observer = None
        if self._token is not None:
            AppKit.NSWorkspace.sharedWorkspace().notificationCenter().removeObserver_(self._token)

    def _turn(self) -> None:
        """Waits for the notifications up to POLL seconds, then looks at which app is in front."""
        if CFRunLoopRunInMode(kCFRunLoopDefaultMode, POLL, False) == kCFRunLoopRunFinished:
            self._wake.wait(POLL)  # nothing observed: the run loop returns at once
        self._wake.clear()
        wanted = 0
        while not self._wanted.empty():
            wanted = self._wanted.get_nowait()  # the last one is the app in front
        if wanted:
            self._trust_until = time.monotonic() + _TRUST_WORKSPACE
            self._follow(wanted)
        elif time.monotonic() >= self._trust_until:
            self._follow(self._front())
        if self._observer is None:
            self._follow(self._pid)  # tried again, when its time comes

    def _front(self) -> int:
        try:
            return ax.focused_pid()
        except Exception:
            unexpected.note()
            return 0

    def _follow(self, pid: int) -> None:
        """Observes app pid in place of the one before. The same app, if it could not be observed: tried again when
        its time comes (_RETRY), and once observed its focus is asked again (what it did meanwhile was not heard)."""
        if not pid:
            return
        if pid != self._pid:
            first = not self._pid
            if not first:
                self._switched()
            if self._observer is not None:
                _unobserve(self._observer)
                self._observer = None
            self._pid, self._failures = pid, 0
            self._attach()
            if not first:
                self.notification(None, _SWITCHED, None)
        elif self._observer is None and time.monotonic() >= self._retry_at:
            if self._attach():
                self.notification(None, _SWITCHED, None)

    def _switched(self) -> None:
        """Another app has come in front: not yet observed."""

    def _attach(self) -> bool:
        """Observes self._pid; if it cannot, when to try again."""
        try:
            self._observer = _observe(self._pid, self._callback, self.NAMES)
        except Exception:
            log.exception("App %s not observed", self._pid)
        if self._observer is not None:
            self._failures = 0
            return True
        self._retry_at = time.monotonic() + _RETRY[min(self._failures, len(_RETRY) - 1)]
        self._failures += 1
        return False


class Signals(_Notifications):
    """Calls on_signal("focus" | "cursore" | "cambio", instant) from the notifications of the app in front, and
    on_menu(card, instant) for the menu items, as events.Signals does on Windows.

    Nothing is filtered by time here, whoever listens decides whether they matter. Only the notifications that are
    never about the user's place are dropped: a selected text that changes in an element without the focus (Finder's
    hidden text area) or in a whole web page (Safari's bursts on its AXWebArea).

    on_choice and wants_choice are taken for the same interface as Windows: macOS has no "choice" signal yet.

    on_window(window), if set: that window (0: one of another app) has come in front. It is called at once, before
    the new app is asked anything, and the "focus" signal follows.

    on_change(VALUE_CHANGED, window), if set: a progress bar of that window has moved (reader_progress.py).

    on_field(identity), if set: the focus has gone to that text field; the "focus" signal follows.

    on_menu_open(open), if set: a menu has opened (the focus can stay where it was), or the last one has closed. One
    that goes without saying it is forgotten when the window or the app changes, or at a focus once it is destroyed."""

    on_window: Callable[[int], None] | None = None
    on_field: Callable[[int], None] | None = None
    on_change: Callable[[int, int], None] | None = None
    on_menu_open: Callable[[bool], None] | None = None
    _java_item = None  # the last item said of a menu that Java draws
    _items_said: frozenset[int] = frozenset()  # identities of the items said since a menu opened (see _stale_item)

    NAMES = ["AXFocusedUIElementChanged", "AXFocusedWindowChanged", "AXMainWindowChanged", "AXSelectedRowsChanged",
             "AXSelectedChildrenChanged", "AXSelectedTextChanged", "AXValueChanged", "AXMenuItemSelected",
             "AXMenuOpened", "AXMenuClosed"]
    _THREAD = "eventi-mac"
    _WINDOW = {"AXFocusedWindowChanged", "AXMainWindowChanged", _SWITCHED}
    _FOCUS = {"AXFocusedUIElementChanged", "AXFocusedWindowChanged", "AXMainWindowChanged", "AXSelectedRowsChanged",
              "AXSelectedChildrenChanged", "AXMenuItemSelected", _SWITCHED}

    def __init__(self, on_signal: Callable[[str, float], None],
                 on_menu: Callable[[dict, float], None] | None = None,
                 on_choice: Callable[[str, int, float], None] | None = None,
                 wants_choice: Callable[[], bool] | None = None):
        self.on_signal = on_signal
        self.on_menu = on_menu
        self.on_choice = on_choice
        self.wants_choice = wants_choice
        self._open_menus: dict[int, object] = {}  # identity -> AXMenu: only on the reading thread
        self._bar_windows: dict[int, int] = {}    # identity of what changed -> window of the bar, 0 if it is not one
        self._slow_apps: dict[int, float] = {}    # pid -> until when its values are not asked about
        super().__init__()

    def _menu_opened(self, menu) -> None:
        self._open_menus[ax.identity(menu)] = menu
        self._items_said = frozenset()
        if self.on_menu_open:
            self.on_menu_open(True)

    def _menus_closed(self) -> None:
        """No menu is open any more: said once."""
        self._items_said = frozenset()
        self._java_item = None
        if self._open_menus:
            self._open_menus.clear()
            if self.on_menu_open:
                self.on_menu_open(False)

    def forget_menus(self) -> None:
        """No menu is open, whatever the notifications have said (one may be lost). From any thread."""
        self.notification(None, _FORGET_MENUS, None)

    def _item_said(self, item) -> None:
        if self._open_menus:
            self._items_said |= {ax.identity(item)}

    def _stale_item(self, item) -> bool:
        """True for an item already said, of a menu that is not the open one. Chrome gives a drop-down two menus: the
        one that opens, and the one of the page under the button, which sends the focus of its old item at every key.
        Its first time counts: it may be the only one to say where the arrows start from."""
        return (bool(self._open_menus) and ax.identity(item) in self._items_said
                and ax.identity(ax.attr(item, "AXParent")) not in self._open_menus)

    def _java_walked(self, item, t: float) -> None:
        """An item of a menu that Java draws: it says AXMenuItemSelected for each one the arrows reach, and once more
        when it is carried out."""
        if self._java_item is not None and ax.same(item, self._java_item):
            return
        d = menu_card(item) if ax.attr(item, "AXRole") in _MENU_ROLES else None
        if d:
            self._java_item = item
            self.on_menu(d, t)

    def _switched(self) -> None:
        if self.on_window:
            self.on_window(0)

    def _one(self, name: str, element, info, t: float) -> None:
        if name == "AXFocusedWindowChanged" and self.on_window:
            self.on_window(ax.number(ax.pid_of(element), element))
        if name == "AXMenuOpened":
            self._menu_opened(element)
            return
        if name == _FORGET_MENUS:
            self._menus_closed()
            return
        if name == "AXMenuClosed":
            menu = ax.identity(element)
            if len(self._open_menus) > 1 and menu in self._open_menus:
                del self._open_menus[menu]  # a submenu: the one it was opened from is still there
                if self._java_item is not None:
                    self._java_walked(ax.attr(self._java_item, "AXParent"), t)  # Java does not say that it is back there
            else:  # the last one, or one not recognized any more
                self._menus_closed()
            return
        role = ax.attr(element, "AXRole") if name == "AXFocusedUIElementChanged" else None
        if name in self._WINDOW:
            self._menus_closed()
        elif self._open_menus and role is not None and role not in _MENUS | _MENU_ROLES:
            # The browsers say a focus on the page also with the menu open: it only tells that the app answers. A menu
            # that can no longer be read has gone without saying it.
            if all(ax.attr(menu, "AXRole") is None for menu in self._open_menus.values()):
                self._menus_closed()
        if role in _FIELD_ROLES and self.on_field:
            self.on_field(ax.identity(element))
        if name == "AXSelectedChildrenChanged" and self.on_menu and ax.attr(element, "AXRole") in _MENUS:
            # The bar walked with the keys (Ctrl+F2, arrows) and the menus opened from it: the focus stays where
            # it was (the document), only the bar or the menu says that its selected child changed.
            chosen = next((c for c in ax.attr(element, "AXSelectedChildren") or []
                           if ax.attr(c, "AXRole") in _MENU_ROLES), None)
            d = menu_card(chosen) if chosen is not None else None
            if d:
                self._item_said(chosen)
                self.on_menu(d, t)
            return
        # AXMenuItemSelected is not an item walked to but one carried out, also by its shortcut (Cmd+W): it is not read.
        # Java alone says it for the items walked to; with no menu open, there too it is a shortcut.
        if (name == "AXMenuItemSelected" and self.on_menu and java.drawn(element)
                and (self._open_menus or ax.attr(element, "AXRole") == "AXMenuBarItem")):
            self._java_walked(element, t)
            return
        if (name == "AXValueChanged" and self.on_menu and self._open_menus and java.drawn(element)
                and ax.attr(element, "AXRole") == "AXMenuItem"):
            if java.walked_to(element):
                self._java_walked(element, t)
            return
        if self.on_menu and role in _MENU_ROLES:
            if self._stale_item(element):
                return
            d = menu_card(element)
            if d:
                mark_focus(element)
                self._item_said(element)
                self.on_menu(d, t)
                return
        if name in self._FOCUS:
            if name == "AXFocusedUIElementChanged":
                mark_focus(element)
            self.on_signal("focus", t)
        elif name == "AXSelectedTextChanged":
            if ax.attr(element, "AXRole") != "AXWebArea" and ax.attr(element, "AXFocused") is True:
                self.on_signal("cursore", t)
        elif name == "AXValueChanged":
            self.on_signal("cambio", t)
            window = self._bar_window(element) if self.on_change else 0
            if window:
                self.on_change(VALUE_CHANGED, window)

    def _bar_window(self, element) -> int:
        """The window of a progress bar that has moved, 0 for anything else. The signals of the focus wait behind this
        question: it is asked once for each element, with little time, and not at all for a while to an app that has
        not answered (the bars are looked at all the same every few seconds)."""
        key = ax.identity(element)
        window = self._bar_windows.get(key)
        if window is not None:
            return window
        pid, now = ax.pid_of(element), time.monotonic()
        if now < self._slow_apps.get(pid, 0.0):
            return 0
        ax.hurry(element, _CHANGE_WAIT)
        try:
            bar = ax.answer(element, "AXRole") == _BAR_ROLE
            root = ax.answer(element, "AXWindow") if bar else None
        except ax.Hung:
            self._slow_apps = {p: t for p, t in self._slow_apps.items() if t > now} | {pid: now + _SLOW_FOR}
            return 0
        window = ax.number(pid, root) if root is not None else 0
        if window or not bar:
            while len(self._bar_windows) >= _CHANGED_MAX:
                self._bar_windows.pop(next(iter(self._bar_windows)))
            self._bar_windows[key] = window
        return window


def menu_open() -> bool:
    """True while a menu of the app in front is in use: a title of its bar is selected (the bar walked with the keys,
    or a menu open from it), or its focus is in a menu (a context menu). Meanwhile its focus can stay on the
    document. False if the app does not answer in time."""
    return _ask(_menu_open_here, False)


def menu_on_screen() -> bool:
    """True if the app in front shows a menu, also one that menu_open does not know: with a drop-down of a page open,
    Safari leaves the focus on its button. The menu itself cannot tell: it can be read also after it has closed."""
    pid = ax.focused_pid()
    windows = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0) or []
    return any(w.get("kCGWindowOwnerPID") == pid and w.get("kCGWindowLayer") == _MENU_LEVEL for w in windows)


def in_page(el) -> bool:
    """True if a menu item, or a menu, is one that a web page draws (role=menuitem): the focus is on it as on a link,
    and no menu is open. The items under a drop-down button are those of its menu."""
    for _level in range(_PAGE_LEVELS):
        role, parent = ax.attrs(el, ["AXRole", "AXParent"])
        if role == "AXWebArea":
            return True
        if role == "AXPopUpButton" or parent is None:
            return False
        el = parent
    return False


def _menu_open_here() -> bool:
    application = ax.app(ax.focused_pid())
    focused = ax.attr(application, "AXFocusedUIElement")
    role = ax.attr(focused, "AXRole")
    if role == java.NO_ELEMENT or (role in _MENUS | _MENU_ROLES and not in_page(focused)):
        return True
    return any(ax.attr(title, "AXSelected") is True
               for title in ax.attr(ax.attr(application, "AXMenuBar"), "AXChildren") or [])


def menu_card(el) -> dict | None:
    """The card of a menu item, with the keys of menu.voice: "menu", its place among the items (the separators, items
    without a name, do not count) and "submenu" in di_menu; "di_pagina" if a web page draws it. None for a separator."""
    d = describe(el)
    if not d["nome"]:
        return None
    if in_page(el):
        d["di_pagina"] = True
    java.menu_extras(el, d)
    extras = list(d.get("di_menu", []))
    if any(ax.attr(c, "AXRole") == "AXMenu" for c in ax.attr(el, "AXChildren") or []):
        extras.append(_("submenu"))
    position = amount = 0
    brothers = list(ax.attr(ax.attr(el, "AXParent"), "AXChildren") or [])
    if len(brothers) <= _MENU_COUNT:
        for b in brothers:
            role, *names = ax.attrs(b, ["AXRole", "AXTitle", "AXDescription", "AXValue"])
            if role in _MENU_ROLES and any(ax.text(n) for n in names):
                amount += 1
                if ax.same(b, el):
                    position = amount
    d.update(menu=True, classe_menu=ax.attr(ax.attr(el, "AXParent"), "AXRole") or "", di_menu=extras,
             posizione=position, quanti=amount if position else 0)
    return d


_REGIONS_MAX = 200  # regions remembered at most: the ones that have not changed for longest are forgotten
# The subrole of role=alert in Chrome: a region that interrupts also when it does not say how it is live.
_ALERT = "AXApplicationAlert"


@dataclass
class _Region(RegionText):
    """A live region that has changed, with what the last reading found in it."""
    element: object
    waiting: bool = False      # changed, and not read since
    created: bool = False      # what waits began with its creation
    first: float = 0.0         # the first and the last change that wait
    last: float = 0.0
    read: float = float("-inf")
    said: float = float("-inf")
    text: str = ""             # the last one said
    def due(self) -> float:
        return max(min(self.last + REGION_SETTLE, self.first + REGION_EVERY), self.said + REGION_EVERY)


class Announcements(_Notifications):
    """Calls on_announcement(text, pid, instant) for what the app in front says on its own for screen readers
    (AXAnnouncementRequested: "Copied", a download finished), as events.Announcements does on Windows.

    on_notification(text, pid, activity, instant, interrupt), if given, gets them in place of on_announcement, with
    the text intact and interrupt when the app gave them high priority.

    The live regions of the web pages go the same way, with interrupt if they are assertive: what is new
    in the region, or its whole text if it is atomic. A region is read once it settles
    (REGION_SETTLE) and speaks at most every REGION_EVERY. The browsers say all the regions of a
    page as created when it loads: then only an assertive one with a text speaks.

    on_focus is taken for the same interface as Windows: on macOS Signals already says the focus notifications (and
    remembers their element)."""

    NAMES = ["AXAnnouncementRequested", "AXLiveRegionChanged", "AXLiveRegionCreated"]
    _THREAD = "annunci-mac"

    def __init__(self, on_announcement: Callable[[str, int, float], None],
                 on_focus: Callable[[float], None] | None = None,
                 on_notification: Callable[[str, int, str, float, bool], None] | None = None):
        self.on_announcement = on_announcement
        self.on_focus = on_focus
        self.on_notification = on_notification
        self._regions: dict[int, _Region] = {}  # identity -> region: only on the reading thread
        self._switched_at = 0.0  # when another app came in front: the changes before are not of that one
        super().__init__()

    def _switched(self) -> None:
        self._switched_at = time.perf_counter()

    def _region_changed(self, element, created: bool, t: float) -> None:
        key = ax.identity(element)
        region = self._regions[key] = self._regions.pop(key, None) or _Region(element)  # the last changed is the last
        if t < region.read:
            return  # already seen by the last reading
        if not region.waiting:
            region.waiting, region.created, region.first = True, False, t
        region.created = region.created or created
        region.last = t

    def _next_late(self) -> float | None:
        return min((r.due() for r in self._regions.values() if r.waiting), default=None)

    def _late(self) -> None:
        """Reads one region whose time has come: the notifications that arrive meanwhile come before the next one."""
        now = time.perf_counter()
        if len(self._regions) > _REGIONS_MAX:
            for key in [k for k, r in self._regions.items() if not r.waiting][:len(self._regions) - _REGIONS_MAX]:
                del self._regions[key]
        region = min((r for r in self._regions.values() if r.waiting), key=_Region.due, default=None)
        if region is None or region.due() > now:
            return
        region.waiting, region.read = False, now
        pid = self._pid  # before the check: _switched comes before the new one
        if region.last < self._switched_at:
            return
        try:
            found = _region_here(region.element)
        except ax.Hung:
            log.info("App %s does not answer: its live regions are not read", pid)
            for other in self._regions.values():
                other.waiting = False  # each other one would wait as long
            return
        if found is None:
            return
        now_in_it, assertive, atomic, texts = found
        text = region.news(now_in_it, atomic, texts)
        if region.created and not assertive:
            region.text = ""
            return
        if not text or (text == region.text and not region.added and now - region.said < REGION_REPEATED):
            return
        region.text, region.said = text, time.perf_counter()
        if self.on_notification:
            self.on_notification(text, pid, "", region.last, assertive)
        else:
            self.on_announcement(text, pid, region.last)

    def _one(self, name: str, element, info, t: float) -> None:
        if name in ("AXLiveRegionChanged", "AXLiveRegionCreated"):
            self._region_changed(element, name == "AXLiveRegionCreated", t)
            return
        if name != "AXAnnouncementRequested" or not info:
            return
        text = info.get("AXAnnouncementKey")
        if not isinstance(text, str) or not text.strip():
            return
        pid = ax.pid_of(element) or self._pid
        if self.on_notification:
            priority = info.get("AXPriorityKey")
            high = isinstance(priority, (int, float)) and priority >= _HIGH_PRIORITY
            self.on_notification(text, pid, "", t, high)
        else:
            self.on_announcement(" ".join(text.split()), pid, t)


def _region_here(el) -> tuple[RegionReading, bool, bool, bool] | None:
    """What is in a live region, whether it is assertive, whether it is atomic and whether the texts that change in it
    are said. None if it is silent: off, busy or gone."""
    from . import web  # here: web imports this module

    for _attempt in range(2):  # the app can answer, and that question fail all the same
        if ax.answer(el, "AXRole") is None:  # asked alone: an app that hangs raises ax.Hung at once
            return None
        role, subrole, live, busy, atomic, relevant = ax.attrs(el, ["AXRole", "AXSubrole", "AXARIALive",
                                                                    "AXElementBusy", "AXARIAAtomic",
                                                                    "AXARIARelevant"])
        if role is not None:
            break
    else:
        return None
    if live == "off" or busy:
        return None
    try:
        reading = web.region_reading(el, _REGION_CHARACTERS, _REGION_ELEMENTS)
    except LookupError:
        return None
    alert = subrole == _ALERT
    return (reading, live == "assertive" or (not live and alert), alert if atomic is None else bool(atomic),
            texts_are_relevant(ax.text(relevant)))
