# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The LibreOffice module on macOS (Writer and Calc): what libreoffice.py does on Windows with IAccessible2.

Here the text comes from the accessibility of macOS, once the paragraph with the cursor is known (mac/libreoffice.py).
Each paragraph is an element of its own: moving from one to another is moving in the text, not a new element to
announce. Calc gives a cell as a text field: it is said as a cell ("B1, Prezzo"), and has no cursor to read.
"""

import re
import time

from . import Module

_PARAGRAPH, _FIELD = "AXTextArea", "AXTextField"
_CELL_TYPE = 50029
_CELL_NAME = re.compile(r"[A-Z]{1,3}[1-9][0-9]*")
_F2 = 0x71
# The space, the digits, the keypad and the signs: they write, and make no word as the letters do.
_SIGNS = frozenset({0x20, *range(0x30, 0x3A), *range(0x60, 0x70), *range(0xBA, 0xE3)})
_ARROWS = range(0x21, 0x29)   # and the pages, Home and End
AFTER_THE_KEY = 1.0  # seconds in which the new paragraph is where a key took the cursor


class MacLibreOfficeModule(Module):
    name = "libreoffice"
    programs = frozenset({"soffice"})

    def __init__(self, reader):
        super().__init__(reader)
        self._key: tuple[int, int | None, float] = (0, None, 0.0)  # the last key, what it reads, when
        self._read_from: tuple[int, float] = (0, 0.0)  # (paragraph, key) the text at the cursor was read from

    def focus_now(self, d: dict, window: int) -> dict | None:
        if d.get("classe") == _FIELD and _CELL_NAME.fullmatch(str(d.get("nome") or "")):
            d["cella"], d["tipo"] = True, _CELL_TYPE
            d["ha_selezione"] = False   # the cell one is on says it is not selected
        return d

    def key(self, vk: int, unit: int | None = None) -> None:
        self._key = (vk, unit, time.perf_counter())

    def on_focus(self, d: dict, window: int) -> bool:
        """From a paragraph to another: the key has read what it reads, or it is read now. A key that reads nothing
        (Return, Tab in a table) says the line where it took the cursor."""
        from ..platform import events

        before = self.l._last_element or {}
        if d.get("classe") != _PARAGRAPH or d.get("hwnd") != before.get("hwnd"):
            return False
        vk, unit, when = self._key
        now = time.perf_counter()
        if before.get("cella"):
            return vk != _F2 and now - when < AFTER_THE_KEY   # typing in a cell opens its text: the letters are heard
        if str(before.get("classe")).startswith("AXWindow") and vk in _ARROWS and now - when < AFTER_THE_KEY:
            self.l.read_again(events.LINE, now)   # a document just opened, where only now the paragraph is known
            return True
        if before.get("classe") != _PARAGRAPH or before.get("rid") == d.get("rid") or now - when > AFTER_THE_KEY:
            return False
        if unit is None and (self.l._word or vk in _SIGNS):
            return True   # Return and then a letter or a sign at once: a line read now would cover what is being typed
        if self._read_from != (d.get("rid"), when):
            self.l.read_again(events.LINE if unit is None else unit, now)
        return True

    def text_at_cursor(self, d: dict, unit: int) -> str | None:
        from ..platform import events

        if d.get("cella"):
            cell = events.focus_now() if unit == events.LINE else None   # Grillo+L: the content as it is now
            return str(cell.get("valore") or "") if cell and cell.get("nome") == d.get("nome") else None
        text = super().text_at_cursor(d, unit)
        from ..mac import libreoffice

        self._read_from = (libreoffice.current(), self._key[2])
        return text
