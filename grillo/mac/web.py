# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Web pages for the screen reader on macOS: the engine of web.Page (the model is web.UiaEngine) for Safari, Chrome,
Edge and Firefox, with Apple's accessibility API.

The page is an AXWebArea. It is read with one question per element (all its attributes together: measured, about 0.1 ms
each), in the order of the page, by one walk for the two steps: the first stops early. What the browsers put in the
tree more than once becomes one entry:
- the cells of a table are under its rows, again under its columns, and the headers once more in a group;
- a link, a button, a heading and a text have their words in the name and in the texts inside them;
- Safari gives a list item the text of its children as its value.
"""

import logging
import time

from .. import web
from . import ax, events

log = logging.getLogger("grillo.web")

_FIELDS = ["AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXPlaceholderValue", "AXTitleUIElement",
           "AXChildren"]
_NEVER = {"AXColumn", "AXListMarker"}  # the cells are read in the rows; the bullet of a list is not said
_SAY_THEIR_TEXT = {"AXLink", "AXButton", "AXHeading", "AXStaticText"}  # their name has the texts inside them
_NAMED_BY_CHILDREN = {"AXRow", "AXCell"}  # nameless in the index: the texts inside them have their own entries
# subrole -> (landmark type of UI Automation, ARIA role when the type does not say it): see web._reference
_LANDMARKS = {"AXLandmarkForm": (80001, ""), "AXLandmarkMain": (80002, ""), "AXLandmarkNavigation": (80003, ""),
              "AXLandmarkSearch": (80004, ""), "AXLandmarkBanner": (80000, "banner"),
              "AXLandmarkContentInfo": (80000, "contentinfo"),
              "AXLandmarkComplementary": (80000, "complementary"), "AXLandmarkRegion": (80000, "region")}
_WITH_TAB = {web._LINK, web._BUTTON, web._FIELD, web._CHECKBOX, web._RADIO, web._COMBO_BOX}


def _page_of_focus(window, pid: int):
    """The outermost web area around the focus, if the focus is in this window; otherwise None."""
    return _page_around(ax.attr(ax.app(pid), "AXFocusedUIElement"), window)


def _page_around(el, window):
    """The outermost web area around the element, if it is in this window; otherwise None."""
    page, seen = None, set()
    while el is not None and el not in seen:
        if ax.same(el, window):
            return page
        seen.add(el)
        role, parent = ax.attrs(el, ["AXRole", "AXParent"])
        if role == "AXWebArea":
            page = el
        el = parent
    return None


def _first_page(window):
    """The first web area going down from the window; None if there is none (yet)."""
    stack, seen = [window], set()
    while stack:
        el = stack.pop()
        if el in seen:
            continue
        seen.add(el)
        role, children = ax.attrs(el, ["AXRole", "AXChildren"])
        if role == "AXWebArea":
            return el
        if role is None and ax.attr(window, "AXRole") is None:
            return None  # closed, or the app hangs: every other question would wait as long
        stack.extend(reversed(list(children or [])))
    return None


def _entry(el, values: list) -> web.Entry:
    role, subrole, title, description, value, placeholder, title_el, _children = values
    v = web.Entry()
    v.el, v.rid = el, web._rid(ax.identity(el))
    if role in _NAMED_BY_CHILDREN:
        name = ax.text(title) or ax.text(description)
    else:  # as the card of the focus: the same element has the same name
        name = events._name(el, role, title, description, value, placeholder, title_el)
    v.name = " ".join(name.split())
    v.kind = web._FIELD if role == "AXTextArea" else ax.uia_type(role, subrole)  # in a page it is a field
    v.level = int(value) if role == "AXHeading" and isinstance(value, (int, float)) else 0
    v.ref, v.aria = _LANDMARKS.get(subrole, (0, ""))
    v.tab = v.kind in _WITH_TAB
    return v


def _card(el) -> dict | None:
    """The card of events.describe; None if the element is gone (it has no role). A text area is a document for
    events.describe, in a page it is a field: with its value."""
    d = events.describe(el)
    if not d["classe"]:
        return None
    if d["classe"].split(":")[0] == "AXTextArea" and not d["password"]:
        d["tipo"], d["ha_valore"], d["valore"] = web._FIELD, True, events._value(el)
    return d


def _in_page(index: web.Index, d: dict) -> bool:
    """See AxEngine.in_page. The element itself is asked again: d is only its card."""
    window, el = ax.element(index.hwnd), events._focused()
    if window is None or el is None or ax.identity(el) != d.get("rid"):
        return False  # it has moved meanwhile: its own notification is coming
    if ax.attr(el, "AXRole") in events._MENUS | events._MENU_ROLES:
        return False  # an open drop-down menu is inside its button, but the keys are the menu's
    if ax.same(el, window):
        # The browser may really give the focus to its window (a link that opened another page); but events._focused
        # gives the window also when nobody says where the focus is, and then the keys are the app's.
        said = ax.attr(ax.app(ax.pid(index.hwnd)), "AXFocusedUIElement")
        if said is None or not ax.same(said, window):
            log.debug("Focus not known in window %s: the keys go to the app", index.hwnd)
            return False
        return True
    return _page_around(el, window) is not None


def _read(hwnd: int, amount: int | None = None, seconds: float = 0.0) -> web.Index | None:
    """The page of the window, whole or (with `amount`) only its start: at most that many entries, or those read in
    `seconds`, and then complete is False. None without a page, or if the window closes meanwhile."""
    window = ax.element(hwnd)
    if window is None:
        return None
    index = web.Index(hwnd, ax.title(hwnd))
    t0 = time.perf_counter()
    pid = ax.pid(hwnd)
    ax.awaken(pid)  # the tree comes a little later: web._with_patience asks again
    page = _page_of_focus(window, pid) or _first_page(window)
    if page is None:
        return None
    index.doc_rid = web._rid(ax.identity(page))
    t1 = time.perf_counter()
    # (element, True if the name of an entry around it already says its text). An explicit stack: real pages are
    # deeper than Python's recursion. Reversed, so that the elements come out in the order of the page.
    children = ax.attr(page, "AXChildren")
    if children is None and ax.attr(page, "AXRole") is None:
        return None  # gone since it was found
    stack = [(child, False) for child in reversed(list(children or []))]
    seen, left_out = {page}, 0
    while stack:
        el, said = stack.pop()
        if el in seen:
            continue
        n = len(index.voices)
        # At least one entry: an empty index means "the page is not there yet" (see web._with_patience).
        if amount is not None and n and (n >= amount or time.perf_counter() - t1 > seconds):
            index.complete = False
            break
        seen.add(el)
        values = ax.attrs(el, _FIELDS)
        if values[0] is None:  # gone, or the app did not answer in time
            if ax.attr(page, "AXRole") is None:
                return None  # the page itself is gone, or the app hangs
            values = ax.attrs(el, _FIELDS)
        role, subrole, children = values[0], values[1], values[-1]
        if role is None:
            left_out += 1
            continue
        if role in _NEVER:
            continue
        if not (said and role == "AXStaticText"):
            v = _entry(el, values)
            index.by_rid[v.rid] = len(index.voices)
            index.voices.append(v)
            said = said or (role in _SAY_THEIR_TEXT and bool(v.name))
        # Not into a drop-down menu (its choices are not in the page) nor a password (it could show what is typed).
        if role != "AXPopUpButton" and subrole != "AXSecureTextField":
            stack.extend((child, said) for child in reversed(list(children or [])))
    if left_out:
        log.info("Page in window %s: %d elements did not answer", hwnd, left_out)
        if amount is not None:
            index.complete = False  # the second step reads them; that one is the last: Page would wait for ever
    index.ms = (time.perf_counter() - t0) * 1000
    if index.complete:
        index.ms_total = index.ms
    index.when = time.perf_counter()
    return index


class AxEngine:
    """What web.Page asks of the browser and of the system (see web.UiaEngine). build and build_start run on the
    page's thread and ask the app directly; the others are called by the reader's thread, so they go through
    events._ask: an app that hangs gives the empty answer."""

    browsers = frozenset({"safari", "google chrome", "microsoft edge", "firefox"})  # as programs.for_window says them

    def foreground(self) -> int:
        return events._ask(ax.foreground, 0)

    def window_title(self, hwnd: int) -> str:
        return events._ask(lambda: ax.title(hwnd), "")

    def build(self, hwnd: int) -> web.Index | None:
        """The whole page of the window; None if it cannot be read."""
        try:
            return _read(hwnd)
        except Exception as e:
            log.info("Page not read in window %s: %s", hwnd, e)
            return None

    def build_start(self, hwnd: int, amount: int, seconds: float) -> web.Index | None:
        """The start of the page: see _read."""
        try:
            return _read(hwnd, amount, seconds)
        except Exception as e:
            log.info("Start of the page not read in window %s: %s", hwnd, e)
            return None

    def card(self, el) -> dict | None:
        """The element as it is now (value, tick), as events.describe gives it; None if it is gone or not known."""
        return events._ask(lambda: _card(el), None)

    def focus(self, el) -> None:
        if not events._ask(lambda: ax.set_value(el, "AXFocused", True), False):
            log.debug("The browser did not move the focus")

    def scroll_to(self, el) -> None:
        if not events._ask(lambda: ax.perform(el, "AXScrollToVisible"), False):
            log.debug("The browser did not scroll to the element")

    def focused_element(self):
        return events.focus_element()

    def in_page(self, index: web.Index, d: dict) -> bool:
        """True if the element with the focus (d: its card), that the index does not have, is in the page: one that has
        just appeared, or beyond the part read. False: elsewhere (the address bar), or not known."""
        return events._ask(lambda: _in_page(index, d), False)

    def focus_kind(self, d: dict) -> int | None:
        """The kind of the card; a text area, a document for events.describe, is a field in a page."""
        area = (d.get("classe") or "").split(":")[0] == "AXTextArea" and not d.get("password")
        return web._FIELD if area else d.get("tipo")

    def opens(self, entry: web.Entry) -> bool:
        """A drop-down menu opens when pressed; the other fields, an editable combo box too, are typed in."""
        return entry.kind == web._COMBO_BOX and events._ask(lambda: ax.attr(entry.el, "AXRole"), "") == "AXPopUpButton"

    def table_size(self, el) -> tuple[int, int] | None:
        """Rows and columns of a table: not read on macOS yet."""
        return None

    def table_cell(self, el, motion: tuple[int, int]) -> web.Cell | str:
        """The cell one step from el: not read on macOS yet."""
        return "outside"
