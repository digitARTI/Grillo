# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Java programs (Swing, AWT) on macOS: what java.py is on Windows, without a bridge. Java answers the accessibility
questions by itself, but not as AppKit does, and mac/events.py would say some things that are not true. Here the cards of
its elements are put right, and nothing else: an element that Java does not draw never gets here (drawn).

Seen live with Zulu 25 on macOS 15 (2027-01-02):

- a text field never lets its AXValue be set, and a locked one answers exactly as one that can be written in: "read
  only" is not known, so it is not said (nor is it on Windows);
- AXSelected is false for the chosen radio button (its AXValue counts) and for the chosen row, where it comes late
  (the rows its list says are chosen count);
- the rows of a table say they are not enabled, always: their table counts;
- a table says also the cell it is on (AXSelectedCells); a dialog is a standard window that cannot be minimized; an open
  menu gives the focus to an element with the role JavaAxIgnore, and says the items walked to as if they were carried out.

Not given: the tick of a menu item, the place of a tree node among its siblings, a toggle button (it is a check box).

Everything here asks the program, so it runs where mac/events.py asks: on the thread with a time limit."""

import time

import psutil

from ..i18n import _, pgettext
from . import ax

NO_ELEMENT = "JavaAxIgnore"  # the role of the element with the focus while a menu is open
_LIBRARIES = ("/lib/modules", "/rt.jar")  # the classes of a Java, open as long as it runs (rt.jar up to Java 8)
_CELLS = 30            # cells of a row read one by one, at most
_CHOSEN = 30           # chosen rows compared with one, at most
_COUNT_LASTS = 50      # a count is used again for this many times the time it took: 0.6 s for 5000 rows
_CHARACTERS = 600      # of a dialog: Swing makes a text of every line, so the lines say nothing about how long it is
_ELEMENTS, _DEPTH = 200, 5  # of a dialog, as in events.py
_LIST_ENTRY, _TAB = 50007, 50019
_KEYS = "⌃⌥⇧⌘"

_java: dict[int, bool] = {}  # process -> does it run Java
_count: tuple | None = None  # the list in use, how many rows it has, until when that is used
_place: tuple | None = None  # the table, row and column of the last focus, and if its cell was said


def runs(pid: int) -> bool:
    """True if the process runs Java, in any program (java, an app with its own Java inside). Asked to the system, not
    to the program, once for each process."""
    if pid not in _java:
        if len(_java) >= 200:
            _java.clear()
        try:
            _java[pid] = any(f.path.endswith(_LIBRARIES) for f in psutil.Process(pid).open_files()) if pid else False
        except (psutil.Error, OSError):  # a process of the system, or one that has just ended
            _java[pid] = False
    return _java[pid]


def drawn(el, pid: int | None = None) -> bool:
    """True if Java draws the element: the program may also show some of AppKit's (the menu bar at the top of the screen,
    the buttons of a window, a whole window of SWT or LibreOffice). Only Java gives both of these to every element."""
    if el is None or not runs(ax.pid_of(el) if pid is None else pid):
        return False
    index, least = ax.attrs(el, ["AXIndex", "AXMinValue"])
    return index is not None and least is not None


def put_right(el, role: str | None, d: dict) -> dict:
    """The card d of an element, as Java means it. Any other element's comes back as it is, and so does the card if Java
    does not answer in time: the navigation among the objects asks from the reader's thread."""
    from . import events

    if not runs(d["pid"]):
        return d
    return events._ask(lambda: _put_right(el, role, dict(d)), d)


def _put_right(el, role: str | None, d: dict) -> dict:
    if not drawn(el, d["pid"]):
        return d
    d["sola_lettura"] = False
    if role == "AXRadioButton":
        d["ha_selezione"], d["selezionato"] = True, ax.attr(el, "AXValue") == 1
    elif role == "AXComboBox":
        # The list of the choices is among its visible children only while it is open.
        shown = ax.attr(el, "AXVisibleChildren") or []
        d["ha_espansione"] = True
        d["espansione"] = int(any(ax.attr(c, "AXRole") == "AXPopUpButton" for c in shown))
    elif role == "AXRow":
        _row(el, d)
    return d


def _row(el, d: dict) -> None:
    subrole, table, index = ax.attrs(el, ["AXSubrole", "AXParent", "AXIndex"])
    chosen, enabled, amount = (ax.attrs(table, ["AXSelectedRows", "AXEnabled", "AXRowCount"]) if table is not None else
                               (None, None, None))
    in_tree = subrole == "AXOutlineRow"
    # The rows of a list are never the same element twice: their place counts. In a tree many nodes have place 0.
    d["ha_selezione"], d["selezionato"] = True, any(
        ax.same(r, el) if in_tree else ax.answer(r, "AXIndex") == index for r in list(chosen or [])[:_CHOSEN])
    if not d["selezionato"] and len(chosen or []) > _CHOSEN:
        d["ha_selezione"] = False  # too many to look at: nothing is said
    if in_tree:
        # Every node says if it is open; only one with something inside can be pressed.
        if "AXPress" in ax.attr_actions(el):
            d["ha_espansione"], d["espansione"] = True, int(ax.attr(el, "AXDisclosing") is True)
        return
    if subrole == "AXTableRow":
        d["abilitato"] = enabled is not False
        if {"0", "1"} & set(d["nome"].split(", ")):
            # Java writes so the cells without a text: an empty one, a check box.
            cells = ax.attr(el, "AXChildren") or []
            if len(cells) <= _CELLS:
                d["nome"] = ", ".join(t for t in map(_cell_text, cells) if t)
    if isinstance(index, int) and index >= 0:
        d["posizione"], d["quanti"] = index + 1, amount or _rows(table, index)


def _rows(table, index: int) -> int:
    """How many rows a list has, with one at index. Java makes them all to count them (12 ms for 5000, and a long list is
    slow by itself): with an arrow held down they are not counted at every row."""
    global _count
    key, now, known = ax.identity(table), time.monotonic(), _count
    if known is None or known[0] != key or index >= known[1] or now > known[2]:
        amount = ax.count(table, "AXRows")
        end = time.monotonic()
        known = _count = key, amount, end + _COUNT_LASTS * (end - now)
    return known[1]


def _cell_text(cell) -> str:
    """What a cell of a table shows: its text, or the tick of its check box."""
    text = ax.text(ax.answer(cell, "AXDescription"))
    if text:
        return " ".join(text.split())
    for inside in ax.attr(cell, "AXChildren") or []:
        role, value = ax.attrs(inside, ["AXRole", "AXValue"])
        if role == "AXCheckBox":
            return (pgettext("item with a check box", "checked") if value == 1 else
                    pgettext("item with a check box", "not checked"))
    return ""


def focused(el, d: dict) -> dict | None:
    """The card to say for the focus on el, whose card is d. Of a group of tabs, the chosen one. Of a table the row, and
    once the arrows move along it the cell, with the title of its column. None while a menu is open: its items are said
    by their own notifications."""
    global _place, _count
    place, _place = _place, None
    if not runs(d["pid"]):
        return d
    role = ax.attr(el, "AXRole")
    if role != "AXRow":
        _count = None  # out of the list: what is typed in a filter may have changed it
    if role == NO_ELEMENT:
        _place = place  # the menu of a cell leaves it where it was
        return None
    if not drawn(el, d["pid"]):
        return d
    if role == "AXTabGroup":
        return _tab(el) or d
    if role != "AXRow":
        return d
    d["ha_selezione"] = d["selezionato"] = True  # it is the one chosen, even if with a fast arrow another is by now
    return _on_row(el, d, place) if ax.attr(el, "AXSubrole") == "AXTableRow" else d


def _tab(group) -> dict | None:
    from .events import describe

    chosen = (ax.attr(group, "AXSelectedChildren") or [None])[0]
    if chosen is None:
        return None
    d = describe(chosen)
    index = ax.attr(chosen, "AXIndex")
    d["tipo"], d["ha_selezione"], d["selezionato"] = _TAB, True, True
    if isinstance(index, int) and index >= 0:
        d["posizione"], d["quanti"] = index + 1, ax.count(group, "AXTabs")
    return d


def _on_row(row, d: dict, before: tuple | None) -> dict:
    """The row, or its cell if the column has changed since the last time and the row has not."""
    global _place
    table = ax.attr(row, "AXParent")
    cells = ax.attr(table, "AXSelectedCells") or []
    if len(cells) != 1:
        return d
    cell = cells[0]
    line, column = (ax.text_range(ax.attr(cell, n)) for n in ("AXRowIndexRange", "AXColumnIndexRange"))
    if line is None or column is None or line[0] != ax.attr(row, "AXIndex"):
        return d
    here = ax.identity(table), line[0]
    on_cell = bool(before) and before[:2] == here and (before[3] or before[2] != column[0])
    _place = (*here, column[0], on_cell)
    if not on_cell:
        return d
    from .events import describe

    c = describe(cell)
    text = _cell_text(cell) or pgettext("spreadsheet cell", "empty")
    c.update(nome=f"{_title(table, column[0])}, {text}", tipo=_LIST_ENTRY, ha_selezione=True, selezionato=True,
             abilitato=d["abilitato"])
    return c


def _title(table, column: int) -> str:
    """The title of a column: the texts beside the table, in the area that scrolls it; its number without them."""
    titles = [c for c in ax.attr(ax.attr(table, "AXParent"), "AXChildren") or []
              if ax.attr(c, "AXRole") == "AXStaticText"]
    if len(titles) == ax.attr(table, "AXColumnCount"):
        title = ax.text(ax.attr(titles[column], "AXDescription"))
        if title:
            return " ".join(title.split())
    return _("column {number}").format(number=column + 1)


# --- dialogs --------------------------------------------------------------------------

def is_dialog(window) -> bool:
    """True for a dialog that Java draws. It says it is a standard window, but only a dialog cannot be minimized
    (nor can a window in full screen)."""
    if not runs(ax.pid_of(window)):
        return False
    minimize = ax.attr(window, "AXMinimizeButton")
    return (minimize is not None and ax.attr(minimize, "AXEnabled") is False
            and ax.attr(window, "AXFullScreen") is not True
            and any(drawn(c) for c in ax.attr(window, "AXChildren") or []))


def dialog_texts(window, above: float | None) -> list[str]:
    """The texts of a dialog above the focus, as events.dialog_texts. A text that is the name of a control is its label,
    which the control says; one that ends with a colon and names nothing is said ("Name of the group:", over a field
    that has no name), without it. Not the title of the window, which the reader says. Of a very long message, the
    beginning and the last text: the question."""
    texts, names, stack, seen = [], {"", _plain(ax.text(ax.attr(window, "AXTitle")))}, [(window, 0)], 0
    while stack and seen < _ELEMENTS:
        el, depth = stack.pop()
        seen += 1
        role, name, value, position, least, children = ax.attrs(
            el, ["AXRole", "AXDescription", "AXValue", "AXPosition", "AXMinValue", "AXChildren"])
        text = " ".join((ax.text(name) or ax.text(value if role in ax.TEXT_ROLES else None)).split())
        if role in ax.TEXT_ROLES and least is not None:  # Java's: the title of the window is a text of AppKit
            p = ax.point(position) if position is not None else None
            if text and (above is None or p is None or p[1] < above):
                texts.append(((p[1], p[0]) if p else (0.0, 0.0), text))
            continue
        names.add(_plain(text))
        if depth < _DEPTH:
            stack += [(c, depth + 1) for c in children or []]
    found = list(dict.fromkeys(t for t in (_plain(t) for _at, t in sorted(texts)) if t not in names))
    length = 0
    for i, t in enumerate(found[:-1]):
        length += len(t)
        if length > _CHARACTERS:
            return [*found[:max(i, 1)], "…", found[-1]] if max(i, 1) < len(found) - 1 else found
    return found


def _plain(text: str) -> str:
    """A text without the colon at its end: a label and its field, or a title, differ by that alone."""
    return text.rstrip(": ")


# --- menus ----------------------------------------------------------------------------

def walked_to(item) -> bool:
    """True if a menu item whose value has changed is the one the arrows are on: for an item with a tick Java may say only
    that, and it says it also for the item that has just been left."""
    chosen = ax.attr(ax.attr(item, "AXParent"), "AXSelectedChildren") or []
    return any(ax.same(c, item) for c in chosen)


def menu_extras(el, d: dict) -> None:
    """The card d of a menu item, as Java means it: its shortcut, which Java writes at the end of the name, goes after it
    in words; an item with others inside is a submenu."""
    if not drawn(el, d["pid"]):
        return
    name, _space, last = d["nome"].rpartition(" ")
    keys = [c for c in last if c in _KEYS]
    extras = list(d.get("di_menu", []))
    if name and keys and len(keys) < len(last):
        d["nome"] = name
        words = {"⌃": _("Control"), "⌥": _("Option"), "⇧": _("Shift"), "⌘": _("Command")}
        extras.append(" ".join([words[c] for c in keys] + [last[len(keys):]]))
    if d["classe"].startswith("AXMenuItem") and ax.attr(el, "AXChildren"):
        extras.append(_("submenu"))
    if extras:
        d["di_menu"] = extras

