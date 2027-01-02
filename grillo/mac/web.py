# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Web pages for the screen reader on macOS: the engine of web.Page (the model is web.UiaEngine) for Safari, Chrome,
Edge and Firefox, with Apple's accessibility API.

The page is an AXWebArea. It is read with one question per element (all its attributes together: measured, about 0.1 ms
each), in the order of the page, by one walk for the two steps: the first stops early. What the browsers put in the
tree more than once becomes one entry:
- the cells of a table are under its rows, again under its columns, and the headers once more in a group;
- a link, a button, a heading and a text have their words in the name and in the texts inside them;
- Safari gives a list item the text of its children as its value;
- the caption of a table is its name and a text inside it (in Firefox only the text: it becomes the name).
"""

import logging
import time

from .. import voice_language, web
from ..events import RegionPiece, RegionReading
from ..app_modules import programs
from . import ax, events, thunderbird

log = logging.getLogger("grillo.web")

_FIELDS = ["AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXPlaceholderValue", "AXTitleUIElement",
           "AXLanguage", "AXChildren"]
_NEVER = {"AXColumn", "AXListMarker"}  # the cells are read in the rows; the bullet of a list is not said
_SAY_THEIR_TEXT = {"AXLink", "AXButton", "AXHeading", "AXStaticText"}  # their name has the texts inside them
_IN_REGION = _SAY_THEIR_TEXT | {"AXImage"}  # what is said of a live region
_NAMED_BY_CHILDREN = {"AXRow", "AXCell"}  # their own name (a tooltip) counts only if nothing inside them has one
# subrole -> (landmark type of UI Automation, ARIA role when the type does not say it): see web._reference
_LANDMARKS = {"AXLandmarkForm": (80001, ""), "AXLandmarkMain": (80002, ""), "AXLandmarkNavigation": (80003, ""),
              "AXLandmarkSearch": (80004, ""), "AXLandmarkBanner": (80000, "banner"),
              "AXLandmarkContentInfo": (80000, "contentinfo"),
              "AXLandmarkComplementary": (80000, "complementary"), "AXLandmarkRegion": (80000, "region")}
_CELL_PIECES = 20  # texts said of a cell at most
_CELL_LEVELS = 30  # how far up, from where we are, its cell and the table are looked for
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
    role, subrole, title, description, value, placeholder, title_el, language, _children = values
    v = web.Entry()
    v.el, v.rid = el, web._rid(ax.identity(el))
    v.lang = voice_language.code(ax.text(language))
    if role in _NAMED_BY_CHILDREN:
        name = ax.text(title) or ax.text(description)
    else:  # as the card of the focus: the same element has the same name
        name = events._name(el, role, title, description, value, placeholder, title_el)
    v.name = " ".join(name.split())
    v.kind = web._FIELD if role == "AXTextArea" else ax.uia_type(role, subrole)  # in a page it is a field
    v.level = int(value) if role == "AXHeading" and isinstance(value, (int, float)) else 0
    v.ref, v.aria = _LANDMARKS.get(subrole, (0, ""))
    # Not a password: with the focus there macOS turns on secure input, and the next letters would be typed into it.
    v.tab = v.kind in _WITH_TAB and subrole != "AXSecureTextField"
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


def _in_page(index: web.Index, d: dict) -> bool | None:
    """See AxEngine.in_page. The element itself is asked again: d is only its card."""
    window, el = ax.element(index.hwnd), events._focused()
    if window is None or el is None or ax.identity(el) != d.get("rid"):
        return None  # it has moved meanwhile: its own notification is coming
    if ax.attr(el, "AXRole") in events._MENUS | events._MENU_ROLES and not events.in_page(el):
        return False  # an open drop-down menu is inside its button, but the keys are the menu's
    if ax.same(el, window):
        # The browser may really give the focus to its window (a link that opened another page); but events._focused
        # gives the window also when nobody says where the focus is, and then the keys are the app's.
        said = ax.attr(ax.app(ax.pid(index.hwnd)), "AXFocusedUIElement")
        if said is None or not ax.same(said, window):
            log.debug("Focus not known in window %s: the keys go to the app", index.hwnd)
            return None
        return True
    return _page_around(el, window) is not None


def _names(el, repeated=frozenset({"AXStaticText"})):
    """See _named: only (role, name)."""
    return ((role, name) for role, name, _path in _named(el, repeated))


def _named(el, repeated, most: int | None = None, backwards: bool = False, seen: tuple[set, set, set] | None = None):
    """(role, name, path) of the element and of those inside it, in order, with the rules of _read: a text that the name of
    a link, a button or a heading already says is left out, as anything else with a role in `repeated`. At most
    `most` elements are read, if given; backwards, from the end. An app that does not answer in time raises ax.Hung.

    With `seen`, the path is the identities of the elements from el, left out, down to this one; the first set gets all
    those met, the second those looked into, the third the texts alone in their element. Without, it is ()."""
    stack, count = [(el, False, ())], 0
    while stack and (most is None or count < most):
        el, said, path = stack.pop()
        count += 1
        values = ax.attrs(el, _FIELDS)
        role, subrole, children = values[0], values[1], values[-1]
        if role is None:
            ax.answer(el, "AXRole")  # gone, or the app hangs: every other question would wait as long
            continue
        if seen:
            seen[1].update(path[-1:])
            if role != "AXStaticText":
                seen[2].difference_update(path[-1:])
        if role in _NEVER or (said and role in repeated):
            continue
        name = _entry(el, values).name
        yield role, name, path
        said = said or (role in _SAY_THEIR_TEXT and bool(name))
        if role != "AXPopUpButton" and subrole != "AXSecureTextField":
            inside = [(child, said, (*path, ax.identity(child)) if seen else ()) for child in children or []]
            if seen:
                seen[0].update(its_path[-1] for _child, _said, its_path in inside)
                if len(inside) == 1 and path:  # if it is a text: known when it is looked into
                    seen[2].add(inside[0][2][-1])
            stack.extend(inside if backwards else reversed(inside))


def _caption(first) -> str:
    """The text of a table's first child, if it is the caption: not if it has rows (a thead)."""
    words = []
    try:
        for role, name in _names(first):
            if role in _NAMED_BY_CHILDREN:
                return ""
            words.append(name)
    except ax.Hung:
        return ""  # the page is read all the same
    return " ".join(w for w in words if w)


def _cell_text(cell) -> str:
    """The texts inside the cell, without repeating them; if there are none, its own name."""
    own, pieces, role = "", [], None
    for role, name in _names(cell):
        if role in _NAMED_BY_CHILDREN:
            own = own or name
        elif name:
            pieces.append(name)
            if len(pieces) == _CELL_PIECES:
                break
    if role is None:
        raise LookupError("the cell is gone")
    return " ".join(dict.fromkeys(pieces)) or own


def region_reading(el, characters: int, elements: int) -> RegionReading:
    """What is in a live region: its texts and the names of its links, buttons, headings and images. Of a long one only
    the two ends: at most that many elements from each, and that many characters at the start."""
    listed, visited, alone = seen = set(), set(), set()
    pieces, role = [], None
    for role, name, path in _named(el, _IN_REGION, elements, backwards=True, seen=seen):
        if name and role in _IN_REGION:
            pieces.append(RegionPiece(name, path or (ax.identity(el),)))  # the region can be a text itself
    if role is None:
        raise LookupError("the region is gone")
    pieces.reverse()  # a piece is never inside another: backwards is only the other way round
    gap = None
    if len(visited) + 1 >= elements and listed - visited:  # there is more
        opening, length = [], 0
        known = {piece.path: i for i, piece in enumerate(pieces)}
        for role, name, path in _named(el, _IN_REGION, elements, seen=seen):
            if path in known:  # the two ends meet
                pieces[:known[path]] = opening
                break
            if name and role in _IN_REGION:
                opening.append(RegionPiece(name, path))
                length += len(name) + 1
                if length > characters:
                    gap = len(opening)
                    break
        else:
            gap = len(opening)
        if gap is not None:
            pieces[:0] = opening
    start = " ".join(piece.text for piece in pieces[:gap])[:characters].rstrip()
    return RegionReading(pieces, start, listed, visited, alone, gap)


def _cell_around(el) -> tuple:
    """(cell, table) around the element, the innermost; (None, the table) if the element is the table itself,
    (None, None) if it is not in a table."""
    cell = None
    for level in range(_CELL_LEVELS):
        if el is None:
            break
        role, subrole, parent = ax.attrs(el, ["AXRole", "AXSubrole", "AXParent"])
        if role is None:
            raise LookupError("no answer about the table")
        if role == "AXWebArea":
            break
        if (cell is not None or level == 0) and ax.uia_type(role, subrole) == web._TABLE:
            return cell, el
        if cell is None and role == "AXCell":
            cell = el
        el = parent
    return None, None


def _table_size(table) -> tuple[int, int]:
    """Rows and columns, 0 if not known. Chrome does not give the counts."""
    rows, columns = ax.attrs(table, ["AXRowCount", "AXColumnCount"])
    return rows or len(ax.answer(table, "AXRows") or []), columns or len(ax.answer(table, "AXColumns") or [])


def _place(cell) -> tuple[tuple[int, int], tuple[int, int]]:
    """The rows and the columns that the cell covers, as (the first, how many)."""
    rows, columns = (ax.text_range(v) for v in ax.attrs(cell, ["AXRowIndexRange", "AXColumnIndexRange"]))
    if rows is None or columns is None:
        raise LookupError("the cell does not say its place")
    return rows, columns


def _header(table, cell, column: int) -> str:
    """The text of the header over the column; "" if there is none, or it is gone, or it is the cell itself."""
    for head in ax.answer(table, "AXColumnHeaderUIElements") or []:
        try:
            first, count = _place(head)[1]
            if first <= column < first + count:
                return "" if ax.same(head, cell) else _cell_text(head)
        except LookupError:
            ax.answer(head, "AXRole")  # raises if the app hangs: every other question would wait as long
    return ""


def _table_cell(el, motion: tuple[int, int]) -> web.Cell | str:
    """See AxEngine.table_cell."""
    cell, table = _cell_around(el)
    if table is None:
        return "outside"
    if cell is None:
        row, column, motion = 0, 0, (0, 0)
    else:  # beyond all the rows and the columns that the cell covers
        (row, rows), (column, columns) = _place(cell)
        row += rows if motion[0] > 0 else motion[0]
        column += columns if motion[1] > 0 else motion[1]
    rows, columns = _table_size(table)
    if row < 0 or column < 0 or (rows and row >= rows) or (columns and column >= columns):
        return "edge"  # with a size not known, the table is asked for the cell
    arrived = ax.param(table, "AXCellForColumnAndRow", [column, row])
    if arrived is None:
        if ax.answer(table, "AXRole") is None:
            raise LookupError("the table is gone")
        return "edge"  # a row with fewer cells than the others
    (row, _rows), (column, _columns) = _place(arrived)  # a wide cell starts before the place asked for
    header = _header(table, arrived, column) if motion[1] and row > 0 else ""
    return web.Cell(web._rid(ax.identity(arrived)), _cell_text(arrived), header, row, column)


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
    if programs.name(pid) == thunderbird.PROGRAM:
        # Only the message with the focus: the web areas around it are Thunderbird's own window.
        page = thunderbird.message(ax.attr(ax.app(pid), "AXFocusedUIElement"))
        index.of_focus = True
    else:
        page = _page_of_focus(window, pid) or _first_page(window)
    if page is None:
        ax.awaken(pid, again=True)
        return None
    index.doc_rid = web._rid(ax.identity(page))
    t1 = time.perf_counter()
    # (element, True if the name of an entry around it already says its text, the entry of the row or cell around it
    # that loses its own name if something inside has one, or None). An explicit stack: real pages are deeper than
    # Python's recursion. Reversed, so that the elements come out in the order of the page.
    children = ax.attr(page, "AXChildren")
    if children is None and ax.attr(page, "AXRole") is None:
        return None  # gone since it was found
    stack = [(child, False, None) for child in reversed(list(children or []))]
    seen, left_out = {page}, 0
    while stack:
        el, said, around = stack.pop()
        if el in seen:
            continue
        n = len(index.voices)
        # At least one entry: an empty index means "the page is not there yet" (see web._with_patience).
        if amount is not None and n and (n >= amount or time.perf_counter() - t1 > seconds):
            index.complete = False
            if around is not None:
                around.name = ""  # its text may be in the rest
            break
        seen.add(el)
        values = ax.attrs(el, _FIELDS)
        if values[0] is None:  # gone, or the app did not answer in time
            if ax.attr(page, "AXRole") is None:
                return None  # the page itself is gone, or the app hangs
            values = ax.attrs(el, _FIELDS)
        role, subrole, children = values[0], values[1], list(values[-1] or [])
        if role is None:
            left_out += 1
            continue
        if role in _NEVER:
            continue
        caption = None  # the first child of a table, if the name of the table says its text
        if not (said and role == "AXStaticText"):
            v = _entry(el, values)
            if v.kind == web._TABLE and children:
                words = _caption(children[0])
                v.name = v.name or words
                if words and "".join(words.split()) == "".join(v.name.split()):
                    caption = children[0]
            index.by_rid[v.rid] = len(index.voices)
            index.voices.append(v)
            said = said or (role in _SAY_THEIR_TEXT and bool(v.name))
            if v.name:
                if around is not None:
                    around.name = ""
                around = v if role in _NAMED_BY_CHILDREN else None
        # Not into a drop-down menu (its choices are not in the page) nor a password (it could show what is typed).
        if role != "AXPopUpButton" and subrole != "AXSecureTextField":
            stack.extend((child, said or child is caption, around) for child in reversed(children))
    if left_out:
        log.info("Page in window %s: %d elements did not answer", hwnd, left_out)
        if amount is not None:
            index.complete = False  # the second step reads them; that one is the last: Page would wait for ever
    index.ms = (time.perf_counter() - t0) * 1000
    if index.complete:
        index.ms_total = index.ms
    index.when = time.perf_counter()
    return index


def _holds(el) -> bool:
    f = events._focused()
    for _ in range(web._PARTS_DEPTH):
        f = ax.answer(f, "AXParent") if f is not None else None
        if f is None:
            return False
        if ax.same(f, el):
            return True
    return False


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
        """The whole page of the window; None if it cannot be read. web.Unanswered if the browser hangs."""
        return self._built(hwnd)

    def build_start(self, hwnd: int, amount: int, seconds: float) -> web.Index | None:
        """The start of the page: see _read. web.Unanswered if the browser hangs."""
        return self._built(hwnd, amount, seconds)

    @staticmethod
    def _built(hwnd: int, *limits) -> web.Index | None:
        try:
            index = _read(hwnd, *limits)
            if index is None:
                ax.answer(ax.element(hwnd), "AXRole")  # no page (yet), or no answer?
            return index
        except ax.Hung:
            raise web.Unanswered from None
        except Exception as e:
            log.info("Page not read in window %s: %s", hwnd, e)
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

    def holds(self, el) -> bool:
        """True if the element with the focus is inside el, a few levels down (the day of Safari's date field)."""
        return events._ask(lambda: _holds(el), False)

    def in_page(self, index: web.Index, d: dict) -> bool | None:
        """True if the element with the focus (d: its card), that the index does not have, is in the page: one that has
        just appeared, or beyond the part read. False: elsewhere (the address bar). None: not known."""
        return events._ask(lambda: _in_page(index, d), None)

    def focus_kind(self, d: dict) -> int | None:
        """The kind of the card; a text area, a document for events.describe, is a field in a page."""
        area = (d.get("classe") or "").split(":")[0] == "AXTextArea" and not d.get("password")
        return web._FIELD if area else d.get("tipo")

    def opens(self, entry: web.Entry) -> bool:
        """A drop-down menu opens when pressed; the other fields, an editable combo box too, are typed in."""
        return entry.kind == web._COMBO_BOX and events._ask(lambda: ax.attr(entry.el, "AXRole"), "") == "AXPopUpButton"

    def table_size(self, el) -> tuple[int, int] | None:
        """Rows and columns of a table; None if it does not say them."""
        size = events._ask(lambda: _table_size(el), None)
        return size if size and all(size) else None

    def table_cell(self, el, motion: tuple[int, int]) -> web.Cell | str:
        """The cell one step (rows, columns) from the one el is in; from the table itself the first cell, whatever the
        motion. "outside": el is not in a table; "edge": there is no cell on that side. Raises if the app does not
        answer: Page says so."""
        cell = events._ask(lambda: _table_cell(el, motion), None)
        if cell is None:
            raise LookupError("no answer about the table")
        return cell
