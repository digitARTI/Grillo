# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The LibreOffice module (Writer and Calc), read with IAccessible2 (grillo/ia2.py).

- Writer: the text at the cursor (character, word, line), the selection and the line for the bar come from
  the paragraph that has the cursor; an empty paragraph is said as "empty". With up or down arrow the cursor
  moves to another paragraph and the focus would announce it whole: here only the line is said, as for the
  other arrows.
- Calc: the cell also says its content ("A1, 42"; "A3, empty").

The IA2 object is the one of the last classic focus event (events.last_classic_focus), and counts only if it
is in the foreground window: so a dialog or the sidebar is not mixed up with the document.
Without the LibreOffice library the module does what the default does.
Design: docs/superpowers/specs/2026-12-05-libreoffice-design.md.
"""

import ctypes
import time

from .. import unexpected
from ..i18n import _
from . import Module

PARAGRAPH, CELL = 1054, 29  # IA2 roles (IA2_ROLE_PARAGRAPH; ROLE_SYSTEM_CELL)
AFTER_THE_ARROW = 0.5  # seconds in which the new paragraph is the one the arrow moved the cursor to


class LibreOfficeModule(Module):
    name = "libreoffice"
    programs = frozenset({"soffice.bin"})

    def __init__(self, reader):
        super().__init__(reader)
        self._key: tuple[int, int | None, float] = (0, None, 0.0)  # the last key, what it reads, when
        self._rearmed = 0.0        # the key for which the reading was already requested (on_focus is called twice)
        self._read_from: tuple | None = None  # (focus event, key) from which the text at the cursor was read last time
        self._event_at_key = None  # the focus event when the last key was pressed
        self._cache: tuple | None = None  # (focus event, IA2 object)

    # --- the IA2 object of the focus -------------------------------------------------------------------

    def _object(self, window: int | None = None):
        """The IA2 object of the last classic focus, if it is in the foreground window; otherwise None."""
        from .. import events, ia2
        from . import programs

        event = events.last_classic_focus
        if not event:
            return None
        user32 = ctypes.windll.user32
        in_front = window or user32.GetForegroundWindow()
        root = user32.GetAncestor(event[0], 2)  # GA_ROOT; 0 for a window that is gone
        if not root or root != user32.GetAncestor(in_front, 2):
            return None
        if self._cache and self._cache[0] == event[:3]:
            return self._cache[1]
        if ia2.types(programs.folder_of_window(in_front)) is None:
            return None
        object = ia2.from_event(*event[:3])
        if object is not None:  # a failure may be temporary: it is not remembered
            self._cache = (event[:3], object)
        return object

    def _role(self, object) -> int | None:
        try:
            return object.role()
        except Exception:
            unexpected.note()
            return None

    def _with_caret(self):
        """The focus object if it has the cursor (a paragraph, a field), otherwise None."""
        from .. import ia2

        o = self._object()
        return o if o is not None and ia2.has_caret(o) else None

    def _paragraph(self, d: dict) -> bool:
        """A Writer paragraph that can be read with IA2 (without IA2 the earlier behaviour holds)."""
        return bool(d.get("paragrafo")) and self._object() is not None

    # --- the focus --------------------------------------------------------------------------------------

    def focus_now(self, d: dict, window: int) -> dict | None:
        o = self._object(window)
        if o is None:
            return d
        role = self._role(o)
        try:
            if role == CELL and str(o.accName(0) or "") == str(d.get("nome") or ""):
                value = " ".join(str(o.accValue(0) or "").split())
                d["cella"], d["ha_valore"], d["valore"] = True, True, value
            elif role == PARAGRAPH and not d.get("nome"):
                d["nome"], d["paragrafo"] = _("empty"), True
        except Exception:
            unexpected.note()  # the object is gone: what UI Automation says stays
        return d

    def on_focus(self, d: dict, window: int) -> bool:
        """A key that moves the cursor took it to another paragraph: instead of the whole paragraph, say what
        the reader would read for that key (the line, the character, the word, the selection).
        Once per key, and not if it was already read from the new paragraph."""
        _vk, unit, when = self._key
        now = time.perf_counter()
        event = self._event()
        if (unit is None or now - when > AFTER_THE_ARROW or self._rearmed == when
                or event == self._event_at_key or not self._paragraph(d)):
            return False  # no reading key, or the focus is still on the previous paragraph
        self._rearmed = when
        if self._read_from != (event, when):
            self.l.read_again(unit, now)
        return True

    def key(self, vk: int, unit: int | None = None) -> None:
        self._key = (vk, unit, time.perf_counter())
        self._event_at_key = self._event()

    def _event(self):
        from .. import events

        e = events.last_classic_focus
        return e[:3] if e else None

    # --- the text ---------------------------------------------------------------------------------------

    def reads_at_cursor(self, d: dict) -> bool:
        return self._paragraph(d) or super().reads_at_cursor(d)

    def follows_bar_cursor(self, d: dict) -> bool:
        return self._paragraph(d) or super().follows_bar_cursor(d)

    def text_at_cursor(self, d: dict, unit: int) -> str | None:
        from .. import ia2

        o = self._with_caret()
        if o is None:
            return super().text_at_cursor(d, unit)
        self._read_from = (self._event(), self._key[2])
        return ia2.text_at_cursor(o, unit)

    def line_and_position(self, d: dict) -> tuple[str, int] | None:
        from .. import ia2

        o = self._with_caret()
        return ia2.line_and_position(o) if o is not None else super().line_and_position(d)

    def line_with_selection(self, d: dict):
        from .. import ia2

        o = self._with_caret()
        r = ia2.line_and_position(o) if o is not None else None
        return (r[0], r[1], None) if r else super().line_with_selection(d)

    def selection(self, d: dict) -> str | None:
        from .. import ia2

        o = self._with_caret()
        return ia2.selection(o) if o is not None else super().selection(d)
