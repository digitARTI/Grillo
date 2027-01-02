# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The xterm.js terminal of VS Code and the like on the Mac (see grillo/xterm.py): found by the classes of its page."""

from .. import xterm
from . import ax

_TEXT_ROLES = {"AXTextField", "AXTextArea"}
_ROWS = "xterm-accessibility-tree"
_DEPTH = 3   # levels between the terminal and the list of its rows, at most


def _has(el, name: str) -> bool:
    return name in [str(c) for c in ax.attr(el, "AXDOMClassList") or []]


def is_field(el, role: str) -> bool:
    """True if el, which has the focus, is the field of a terminal: asked only to text fields."""
    return role in _TEXT_ROLES and _has(el, xterm.CLASS)


def _frame(el, *more: str) -> tuple:
    """(left, top, width, height) of el, and the other attributes asked with it. LookupError if it is gone."""
    place, extent, *rest = ax.attrs(el, ["AXPosition", "AXSize", *more], strict=True)
    p, s = ax.point(place) if place is not None else None, ax.size(extent) if extent is not None else None
    if not p or not s:
        raise LookupError("no place")
    return (*p, *s), *rest


class Screen:
    """The rows of the terminal the field is in. LookupError if it does not show them: VS Code has its support for
    screen readers turned off."""

    def __init__(self, field):
        self._field = field
        self._cells = ax.answer(ax.answer(field, "AXParent"), "AXParent")     # where the cells are drawn
        level, self._rows = [ax.answer(self._cells, "AXParent")], None
        for _depth in range(_DEPTH):
            level = [c for el in level for c in ax.answer(el, "AXChildren") or []]
            self._rows = next((el for el in level if _has(el, _ROWS)), None)
            if self._rows is not None:
                return
        raise LookupError("no rows")

    def look(self) -> xterm.Look | None:
        field, screen = _frame(self._field)[0], _frame(self._cells)[0]
        place, rows = _frame(self._rows, "AXChildren")
        rows = list(rows or [])
        return xterm.look(field, (screen[0], place[1], screen[2], place[3]), len(rows), lambda i: self._text(rows[i]))

    @staticmethod
    def _text(row) -> str:
        return "".join(str(ax.answer(part, "AXValue") or "") for part in ax.answer(row, "AXChildren") or [])
