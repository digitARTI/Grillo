# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The mp3DirectCut module: after the moves it says the new position, after B, N and the other selection keys the
selection, after a cut what was cut; Grillo+P says where the cursor is, «read selection» and «status bar» read the
selection and the line about the file.

mp3DirectCut draws its graph by itself and the focus stays on the main window: arrows, Page Up/Down, Home, End
move the play position without a word to Windows. What it shows sits in classic read-only Edit fields, found by
their control id (UI Automation gives it as AutomationId, the same in every language):
- 161, the position: «Total: 0'23.01   Current: 0'02.24   (9%)» («Totale: … Attuale: …» in Italian);
- 160, the selection: «Selection: 0'00.00 - 0'23.01 (0'23.01)», or, when nothing is selected, the part the
  cursor is in: «Part (1 / 1): 0'00.00 - 0'23.01 (0'23.01)» («Sezione (1 / 1): …»);
- a field without id, the file: «MPEG 1.0 Layer 3 - 128 kbps - 44 kHz - Joint Stereo | ID3v1: No ...».
Times are minutes'seconds.hundredths, with the hours in front past the hour. One-letter keys are commands (B, N,
E, C...), so they are not echoed. Seen on mp3DirectCut 2.40, English and Italian.
"""

import re
from typing import Callable

from ..consequences import (Field, Snapshot, Source, Value, digits_for, say_duration, say_time, snapshot,
                            text_value)
from ..i18n import _
from . import Module

WINDOW_CLASS = "mp3DCWndClass"
POSITION_ID, SELECTION_ID = "161", "160"   # control ids of the two fields (= AutomationId)

TIME = re.compile(r"(?:(\d+)\s*[:h]\s*)?(\d+)'(\d+(?:[.,]\d+)?)")
PART = re.compile(r"\(\s*\d+\s*/\s*\d+\s*\)\s*:")   # «Part (1 / 3):»: no selection, the part of the cursor

VK_BACK, VK_DELETE, VK_PRIOR, VK_NEXT, VK_END, VK_HOME = 0x08, 0x2E, 0x21, 0x22, 0x23, 0x24
VK_LEFT, VK_UP, VK_RIGHT, VK_DOWN = 0x25, 0x26, 0x27, 0x28
_MOVES = {VK_LEFT, VK_RIGHT, VK_UP, VK_DOWN, VK_PRIOR, VK_NEXT, VK_HOME, VK_END}
_SELECT = {ord("B"), ord("N")} | {ord(str(n)) for n in range(1, 7)}   # set begin/end, fine adjust 1-6
_CTRL_KINDS = {ord("A"): "select", ord("K"): "select", ord("R"): "select", VK_HOME: "select", VK_END: "select",
               VK_LEFT: "move", VK_RIGHT: "move", ord("X"): "cut", ord("V"): "paste", ord("Z"): "undo"}


def _seconds(match: re.Match) -> float:
    hours, minutes, seconds = match.groups()
    return int(hours or 0) * 3600 + int(minutes) * 60 + float(seconds.replace(",", "."))


def times(text: str) -> list[float]:
    """The times in a field's text, in order: «Total: 0'23.01 Current: 0'02.24» is [23.01, 2.24]."""
    return [_seconds(m) for m in TIME.finditer(text or "")]


def position_value(raw: str) -> Value:
    """The position field: its value is the current time (the second time; the first is the total)."""
    value = text_value(raw)
    found = times(value.raw)
    return Value(value.raw, found[1] if len(found) >= 2 else None)


def selection_value(raw: str) -> Value:
    """The selection field: its value is the length of the selection; None when it shows the cursor's part."""
    value = text_value(raw)
    found = times(value.raw)
    if PART.search(value.raw) or len(found) < 2:
        return Value(value.raw, None)
    return Value(value.raw, max(found[1] - found[0], 0.0))


def total(snap: Snapshot) -> float | None:
    value = snap.get("position")
    found = times(value.raw) if value else []
    return found[0] if found else None


def _range(snap: Snapshot) -> tuple[float, float, float] | None:
    """Start, end and length of the selection, None if there is none (or the field cannot be read)."""
    value = snap.get("selection")
    if value is None or value.seconds is None:
        return None
    start, end = times(value.raw)[:2]
    return start, end, value.seconds


def _time(snap: Snapshot, previous: Snapshot | None = None) -> str | None:
    """The cursor as it is said; with previous, with the decimals that make it differ from before."""
    value = snap.get("position")
    if value is None or value.seconds is None:
        return None
    old = previous.get("position") if previous is not None else None
    return say_time(value.seconds, digits_for(value.seconds, old.seconds if old else None))


def _say_range(r: tuple[float, float, float]) -> str:
    start, end, length = r
    return _("Start {start}, end {end}, length {duration}").format(
        start=say_time(start, digits_for(start)), end=say_time(end, digits_for(end)),
        duration=say_duration(length, digits_for(length)))


class Mp3DirectCutModule(Module):
    name = "mp3directcut"
    programs = frozenset({"mp3directcut"})

    def __init__(self, reader):
        super().__init__(reader)
        self._watched: list[Field] = []

    def echoes_shortcuts(self) -> bool:
        return False

    def fields(self, window: int) -> list[Field]:
        from .. import events
        from .programs import window_class_of

        if window_class_of(window) != WINDOW_CLASS:
            self._watched = []
            return []   # a dialog of the program (Configuration, Open): nothing to watch
        return self._fields_from(lambda control_id: events.UiaField(window, (control_id,), (), None))

    def _fields_from(self, source: Callable[[str], Source]) -> list[Field]:
        self._watched = [Field("position", _("Position"), source(POSITION_ID), position_value),
                         Field("selection", _("Selection"), source(SELECTION_ID), selection_value)]
        return self._watched

    def command_kind(self, vk: int, ctrl: bool, shift: bool, alt: bool) -> str | None:
        if alt:
            return None
        if ctrl:
            return None if shift else _CTRL_KINDS.get(vk)
        if vk in _MOVES:
            return "move"   # Shift+Left/Right move by one frame
        if shift:
            return None
        if vk in _SELECT:
            return "select"
        if vk in (VK_DELETE, ord("C")):
            return "cut"     # a cut, or a cue (a new part) when nothing is selected
        if vk == ord("E"):
            return "restore"
        return None

    def confirms(self, kind: str) -> bool:
        return kind == "undo"

    def consequence(self, kind: str, before: Snapshot, after: Snapshot) -> str | None:
        if kind == "move":
            return _time(after, before) or ""
        if kind == "select":
            r = _range(after)
            if r is None:
                return _("No selection") if "selection" in after else ""
            return _say_range(r)
        time = _time(after)
        if kind == "cut":
            cut = _range(before)
            if cut and time:
                return _("Cut {duration}. Cursor at {time}").format(duration=say_duration(cut[2]), time=time)
            value = after.get("selection")
            return value.raw if value else None   # a cue: the field shows the new part
        if time is None:
            return None
        if kind == "paste":
            return _("Pasted at {time}").format(time=time)
        if kind == "undo":
            return _("Undone. Cursor at {time}").format(time=time)
        return None   # restore: the generic phrase

    def report(self, level: int) -> str | None:
        now = snapshot(self._watched)
        time = _time(now)
        if time is None:
            return None
        r = _range(now)
        if level >= 2:
            length = total(now)
            parts = [_say_range(r) if r else _("Cursor at {time}").format(time=time)]
            if length is not None:
                parts.append(_("Total {duration}").format(duration=say_duration(length)))
            return ". ".join(parts)
        if r:
            return _("Cursor at {time}, selection {duration}").format(time=time, duration=say_duration(r[2]))
        return _("Cursor at {time}").format(time=time)

    def selection(self, d: dict) -> str | None:
        if d.get("classe") != WINDOW_CLASS:
            return super().selection(d)   # a field of the program: its own text selection
        now = snapshot(self._watched)
        if "selection" not in now:
            return None
        r = _range(now)
        return _say_range(r) if r else ""

    def status_bar(self, window: int) -> str | None:
        from .programs import window_class_of

        if window_class_of(window) != WINDOW_CLASS:
            return None
        return ". ".join(t for t in _edit_texts(window) if t) or None


def _edit_texts(window: int) -> list[str]:
    """The texts of the file line, the position and the selection, in this order. Asked with a short time-out: a
    program that does not answer leaves the field out, it does not stop the reader."""
    import ctypes
    from ctypes import wintypes

    u = ctypes.windll.user32
    order = {0: 0, int(POSITION_ID): 1, int(SELECTION_ID): 2}   # the file line has no id; 138, the level, is left out
    found: dict[int, int] = {}
    cls = ctypes.create_unicode_buffer(16)

    def one(h, _lparam):
        if u.IsWindowVisible(h) and u.GetClassNameW(h, cls, 16) and cls.value == "Edit":
            place = order.get(u.GetDlgCtrlID(h))
            if place is not None and place not in found:
                found[place] = h
        return True

    u.EnumChildWindows(window, ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(one), 0)
    texts = []
    buf, result = ctypes.create_unicode_buffer(512), ctypes.c_size_t()
    for place in sorted(found):
        # WM_GETTEXT with SMTO_ABORTIFHUNG and 200 ms
        if u.SendMessageTimeoutW(found[place], 0x0D, 512, buf, 0x2, 200, ctypes.byref(result)):
            texts.append(" ".join(buf.value.split()))
    return texts
