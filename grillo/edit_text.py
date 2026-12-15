# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The text of a classic Edit control, read with the control's own messages.

Some fields have an Edit inside but no text in UI Automation: the TextBox of WinForms gives only its value, without
the cursor. The messages of the Edit (EM_GETSEL and the others) say where the cursor and the selection are. Windows
itself carries these messages, texts included, from one process to the other.

Positions are in UTF-16 units, as the control counts them; what goes out is ordinary Python text.
"""

from __future__ import annotations

import ctypes
import re

EM_GETSEL, EM_GETLINECOUNT, EM_LINEINDEX, EM_LINELENGTH, EM_GETLINE = 0xB0, 0xBA, 0xBB, 0xC1, 0xC4
EM_LINEFROMCHAR, EM_GETPASSWORDCHAR, WM_GETTEXT = 0xC9, 0xD2, 0x0D
GWL_STYLE, ES_PASSWORD = -16, 0x20
WAIT = 300       # milliseconds for one answer: the control is on the thread of an app that may be busy
LINE_MAX = 0xFFFF  # units of a line at most: EM_GETLINE takes the size of the buffer in 16 bits
LINE_SAID = 4000  # characters of a line said at most
CHARACTER, WORD = 0, 2  # the units of events.text_at_cursor; anything else is the line
_WORDS = re.compile(r"\w+\s*|[^\w\s]+\s*|\s+")  # a word with the spaces after it, as in UI Automation
_EDIT = re.compile(r"(^|\.)edit(\.|$)", re.IGNORECASE)


def is_edit(name: str, real: str) -> bool:
    """Whether a window is an Edit control, from its class and from the class it is built on. RichEdit is not: it
    counts a line break as one character, but gives it as two."""
    return real.lower() == "edit" or bool(_EDIT.search(name))


def _text(raw: bytes) -> str:
    return raw.decode("utf-16-le", "replace")


class Window:
    """The messages to the window of an Edit. An answer that does not come in time is an OSError."""

    def __init__(self, hwnd: int):
        self.hwnd = hwnd

    def send(self, message: int, w=0, l=None) -> int:
        """w is a number, or the reference to one that the control fills; l is the text to fill, or a reference."""
        from ctypes import wintypes

        answer = ctypes.c_size_t()
        ask = ctypes.windll.user32.SendMessageTimeoutW
        if not ask(wintypes.HWND(self.hwnd), message, ctypes.c_size_t(w) if isinstance(w, int) else w, l or None,
                   2, WAIT, ctypes.byref(answer)):  # 2: SMTO_ABORTIFHUNG
            raise OSError(f"no answer to message {message:#x}")
        return answer.value

    def selected(self) -> tuple[int, int]:
        start, end = ctypes.c_uint32(), ctypes.c_uint32()
        self.send(EM_GETSEL, ctypes.byref(start), ctypes.byref(end))
        return start.value, end.value

    def line(self, number: int, units: int) -> bytes:
        if units <= 0:
            return b""
        buffer = ctypes.create_string_buffer(2 * units + 2)
        buffer[0:2] = units.to_bytes(2, "little")  # the control reads here how much fits; it adds no final zero
        long = self.send(EM_GETLINE, number, buffer)  # before buffer.raw, which is a copy
        return buffer.raw[:2 * min(units, long)]

    def text(self, units: int) -> bytes:
        buffer = ctypes.create_string_buffer(2 * units + 2)
        long = self.send(WM_GETTEXT, units + 1, buffer)
        return buffer.raw[:2 * min(units, long)]


class Field:
    """The text of an Edit around its cursor. With a selection the cursor is its start, as in UI Automation."""

    def __init__(self, window):
        self._w = window

    def _line(self) -> tuple[bytes, int, int, int]:
        """The line of the cursor, where it starts, its number and the cursor."""
        at = self._w.selected()[0]
        number = self._w.send(EM_LINEFROMCHAR, at)
        start = self._w.send(EM_LINEINDEX, number)
        long = self._w.send(EM_LINELENGTH, start)
        if at - start >= LINE_MAX < long:
            raise OSError("cursor too far in the line")  # rather than say the end of a line that goes on
        long = min(long, LINE_MAX)
        return self._w.line(number, long), start, number, at

    def line_and_position(self) -> tuple[str, int]:
        raw, start, _number, at = self._line()
        return _text(raw), len(_text(raw[:2 * (at - start)]))

    def line_with_selection(self) -> tuple[str, int, tuple[int, int] | None]:
        raw, start, _number, at = self._line()
        text, begin = _text(raw), len(_text(raw[:2 * (at - start)]))
        end = self._w.selected()[1]
        return text, begin, (begin, len(_text(raw[:2 * (end - start)]))) if end > at else None

    def at_cursor(self, unit: int) -> str:
        """The character, the word or the line at the cursor. "" at the end of the text."""
        raw, start, number, at = self._line()
        text, position = _text(raw), len(_text(raw[:2 * (at - start)]))
        if unit not in (CHARACTER, WORD):
            return text[:LINE_SAID]
        if position >= len(text):
            return "\r\n" if number + 1 < self._w.send(EM_GETLINECOUNT) else ""
        if unit == CHARACTER:
            return text[position]
        return next((m.group() for m in _WORDS.finditer(text) if m.end() > position), "")

    def selection(self, limit: int) -> str:
        start, end = self._w.selected()
        end = min(end, start + limit)
        return _text(self._w.text(end)[2 * start:]) if end > start else ""

    def from_cursor(self, limit: int) -> str:
        start = self._w.selected()[0]
        return _text(self._w.text(start + limit)[2 * start:])

    def document(self, limit: int) -> str:
        return _text(self._w.text(limit))


def of(hwnd: int) -> Field | None:
    """The field of a window, or None if it is not an Edit control or if it is one for passwords."""
    if not hwnd:
        return None
    from ctypes import wintypes

    u, h = ctypes.windll.user32, wintypes.HWND(hwnd)
    name, real = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
    u.GetClassNameW(h, name, 256)
    u.RealGetWindowClassW(h, real, 256)
    if not is_edit(name.value, real.value) or u.GetWindowLongW(h, GWL_STYLE) & ES_PASSWORD:
        return None
    window = Window(hwnd)
    return None if window.send(EM_GETPASSWORDCHAR) else Field(window)
