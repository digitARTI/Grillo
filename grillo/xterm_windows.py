# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The xterm.js terminal of VS Code and the like on Windows (see xterm.py). UI Automation does not give the classes of
the page there, so the terminal is known by how it is made, through the classic accessibility (IAccessible): a field as
small as a cell, in a group of its own, over the drawing of the cells, which is beside the list of the rows."""

import ctypes
from ctypes import wintypes

from . import unexpected, xterm

_FIELD, _GROUP, _LIST, _GRAPHIC = 42, 20, 33, 40   # MSAA roles
_WIDE, _HIGH = 60, 120       # pixels: a cell is never larger, at any scale
_WIDGET, _PAGE = "Chrome_WidgetWin_", "Chrome_RenderWidgetHostHWND"
_CLIENT = 0xFFFFFFFC
_CHILDREN = 8      # looked at, at most, in each group


def may_be(d: dict) -> bool:
    """False for almost every element, without asking anything: the field is as large as a cell, and has no place yet
    in a terminal that is opening."""
    r = d.get("rect") or ()
    return d.get("tipo") == 50004 and len(r) == 4 and (1 < r[2] <= _WIDE and 4 < r[3] <= _HIGH or not any(r))


def _ia():
    from . import menu

    return menu._msaa()


class _Unsure(Exception):
    """The page has answered nothing, or half: it may be a terminal that is drawn again."""


def draws_pages(window: int) -> bool:
    """True for a window of Chromium: VS Code, the browsers, the other programs made with it."""
    name = ctypes.create_unicode_buffer(64)
    ctypes.windll.user32.GetClassNameW(wintypes.HWND(window), name, 64)
    return name.value.startswith(_WIDGET)


def _focus(window: int):
    """The element with the focus in the page that fills the window, or None without a page. _Unsure without an answer."""
    if not draws_pages(window):
        return None
    user32 = ctypes.windll.user32
    user32.FindWindowExW.restype = ctypes.c_void_p
    user32.FindWindowExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p]
    page = user32.FindWindowExW(window, None, _PAGE, None)
    if not page:
        return None
    kind = _ia()
    root = ctypes.POINTER(kind)()
    if ctypes.windll.oleacc.AccessibleObjectFromWindow(ctypes.c_void_p(page), ctypes.c_ulong(_CLIENT),
                                                       ctypes.byref(kind._iid_), ctypes.byref(root)) or not root:
        raise _Unsure
    found = _object(root.accFocus)
    if found is None:
        raise _Unsure
    return found


def _object(found):
    """What accFocus, accParent and accChild give, as an IAccessible; None for a simple child or nothing."""
    return found.QueryInterface(_ia()) if hasattr(found, "QueryInterface") and found else None


def _children(el, limit: int | None = None) -> list:
    n = el.accChildCount
    found = [_object(el.accChild(i)) for i in range(1, (n if limit is None else min(n, limit)) + 1)]
    return [c for c in found if c is not None]


def _up(el):
    found = _object(el.accParent)
    if found is None:
        raise _Unsure
    return found


class _Parts:
    """The field and what is around it. LookupError if it is not a terminal."""

    def __init__(self, field):
        if field is None or field.accRole(0) != _FIELD:
            raise LookupError("not a field")
        self.field, around = field, _up(field)
        self.cells = _up(around)           # where the cells are drawn
        self.terminal = _up(self.cells)
        here, screen = field.accLocation(0), self.cells.accLocation(0)
        outside = here[2] > 1 and not _inside(here, screen)     # as small as a point while the terminal opens
        # Of its group only the size counts: the cursor may move between two questions.
        if (around.accRole(0), self.cells.accRole(0)) != (_GROUP, _GROUP) or around.accChildCount != 1 \
                or around.accLocation(0)[2] > _WIDE or outside:
            raise LookupError("not a terminal")
        self.rows, scrolls = None, False
        for part in _children(self.terminal, _CHILDREN):
            role, place = part.accRole(0), part.accLocation(0)
            if role == _GROUP and place[1] == screen[1] and place[3] == screen[3]:
                scrolls = scrolls or not part.accChildCount       # the empty one that scrolls, as high as the cells
                self.rows = self.rows or next((c for c in _children(part, _CHILDREN) if c.accRole(0) == _LIST), None)
        if not scrolls:
            raise LookupError("not a terminal")


def _inside(a, b) -> bool:
    return b[0] <= a[0] and b[1] <= a[1] and a[0] + a[2] <= b[0] + b[2] + 2 and a[1] + a[3] <= b[1] + b[3] + 2


_known: dict[tuple, bool] = {}   # the fields of a terminal already met: they are not asked again, the oldest forgotten
_KNOWN_MOST = 50
_TRIES = 3


def _key(d: dict) -> tuple:
    return (d.get("pid"), *(d.get("rid") or ()))


def known(d: dict) -> bool:
    """True for a field already met, whatever its size now: it grows while a character is composed (Chinese, Japanese)."""
    return bool(d.get("rid")) and _key(d) in _known


def is_field(window: int, d: dict) -> bool | None:
    """True if d, the card of the element with the focus in the window in front, is the field of a terminal. What is
    drawn again while it is asked may answer nothing: in that case it is asked again. None if still nothing: it is to be
    taken as one, or a password would be read."""
    if known(d):
        return True
    if not may_be(d):
        return False
    for _try in range(_TRIES):
        try:
            _Parts(_focus(window))
        except LookupError:
            return False
        except Exception:   # the element has gone meanwhile
            unexpected.note()
            continue
        if d.get("rid"):
            _known[_key(d)] = True
            while len(_known) > _KNOWN_MOST:
                del _known[next(iter(_known))]
        return True
    return None


def screen(window: int) -> "Screen":
    return Screen(_Parts(_focus(window)))


class Screen:
    """The rows of a terminal. xterm.NoRows if it does not show them: VS Code does not know there is a screen reader."""

    def __init__(self, parts: _Parts):
        if parts.rows is None:
            raise xterm.NoRows
        self._parts = parts

    def look(self) -> xterm.Look | None:
        p = self._parts
        field, cells, rows = p.field.accLocation(0), p.cells.accLocation(0), p.rows.accLocation(0)
        return xterm.look(field, (cells[0], rows[1], cells[2], rows[3]), p.rows.accChildCount, self._text)

    def _text(self, i: int) -> str:
        row = _object(self._parts.rows.accChild(i + 1))
        return "".join(str(part.accName(0) or "") for part in _children(row, _CHILDREN)) if row is not None else ""
