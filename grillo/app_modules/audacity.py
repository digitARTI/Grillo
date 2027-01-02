# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Audacity module: after cut, split, paste, undo and the moves it says what changed in the selection
toolbar (start and end of the selection); Grillo+P says where the cursor is. One-letter keys are commands
(J, K, comma, period), so they are not echoed.

The fields are found by AutomationId, the same in every language (2705 start, 2708 end). Audacity writes
the value only in the UI Automation name, after a label ("Start 00 h 01 m 23.456 s", "Inizia ..."): the
label is dropped. Audio Position (2801) is not watched: it moves by itself during playback.

On the Mac the fields have no identifier (see mac/audacity.py), and the commands are with Command instead of Control:
the reader gives it as ctrl.
"""

from typing import Callable

from ..consequences import (Field, Snapshot, Source, Value, digits_for, hms_value, say_duration, say_time, snapshot,
                            text_value)
from ..i18n import _
from .. import platform
from . import Module

START_ID, END_ID = "2705", "2708"   # AutomationId of the selection toolbar's Start and End (Audacity 3.7.9)

VK_BACK, VK_DELETE, VK_LEFT, VK_RIGHT, VK_HOME, VK_END = 0x08, 0x2E, 0x25, 0x27, 0x24, 0x23
VK_COMMA, VK_PERIOD = 0xBC, 0xBE
_CTRL_KINDS = {ord("X"): "cut", ord("K"): "cut", ord("I"): "split", ord("V"): "paste", ord("D"): "duplicate",
               ord("Z"): "undo", ord("Y"): "redo"}
_CONFIRMED = {"split", "undo", "redo"}   # said even when the selection does not move (a split never moves it)
_MOVES = {VK_LEFT, VK_RIGHT, VK_HOME, VK_END, VK_COMMA, VK_PERIOD, ord("J"), ord("K")}


def audacity_value(raw: str) -> Value:
    """The value of a time field without the label in front ("Start 00 h 00 m 10.000 s" is 10 seconds); a
    format that is not a time (samples, frames, beats) keeps its text, label dropped."""
    text = raw.strip()
    first_digit = next((i for i, c in enumerate(text) if c.isdigit()), None)
    if first_digit is None:
        return text_value(text)
    return hms_value(text[first_digit:])


def _seconds(snap: Snapshot, key: str) -> float | None:
    value = snap.get(key)
    return value.seconds if value else None


def _said(snap: Snapshot, key: str, previous: Snapshot | None = None) -> str | None:
    """The field as it is said: a time, or its text if it is not one; None if it is not there. With previous,
    the time gets the decimals that make it differ from the previous value of the field (an arrow moves ~10 ms)."""
    value = snap.get(key)
    if value is None:
        return None
    if value.seconds is None:
        return value.raw
    old = _seconds(previous, key) if previous is not None else None
    return say_time(value.seconds, digits_for(value.seconds, old))


def _length(new: float, old: float | None = None) -> str:
    """A selection length as it is said: never "0,0" when it is not empty, nor equal to old when it changed."""
    return say_duration(new, digits_for(new, old))


def _selection(snap: Snapshot) -> float | None:
    """The length of the selection (end - start), if both fields are times."""
    start, end = _seconds(snap, "start"), _seconds(snap, "end")
    if start is None or end is None:
        return None
    return max(end - start, 0.0)


class AudacityModule(Module):
    name = "audacity"
    programs = frozenset({"audacity"})
    command_as_ctrl = True

    def __init__(self, reader):
        super().__init__(reader)
        self._watched: list[Field] = []   # the fields of the last window asked for: Grillo+P reads them too

    def echoes_shortcuts(self) -> bool:
        return False

    def fields(self, window: int) -> list[Field]:
        if platform.MAC:
            from ..mac.audacity import Toolbar

            keys = {START_ID: "start", END_ID: "end"}
            toolbar = Toolbar(window)
            return self._fields_from(lambda automation_id: toolbar.field(keys[automation_id]))
        from .. import events

        return self._fields_from(lambda automation_id: events.UiaField(window, (automation_id,), (), None,
                                                                             name_first=True))

    def _fields_from(self, source: Callable[[str], Source]) -> list[Field]:
        self._watched = [Field("start", _("Start"), source(START_ID), audacity_value),
                         Field("end", _("End"), source(END_ID), audacity_value)]
        return self._watched

    def command_kind(self, vk: int, ctrl: bool, shift: bool, alt: bool) -> str | None:
        if alt:
            return None
        if ctrl:
            if platform.MAC and vk in (ord("Z"), ord("Y")):   # redo is Command+Shift+Z there, and Command+Y is not
                return ("redo" if shift else "undo") if vk == ord("Z") else None
            return None if shift else _CTRL_KINDS.get(vk)
        if (vk == VK_DELETE or vk == VK_BACK and platform.MAC) and not shift:   # Backspace: the Delete key of the Mac
            return "cut"
        if vk in _MOVES:
            return "select" if shift else "move"
        return None

    def confirms(self, kind: str) -> bool:
        return kind in _CONFIRMED

    def only_what_is_read(self) -> bool:
        return platform.MAC

    def consequence(self, kind: str, before: Snapshot, after: Snapshot) -> str | None:
        # A field the reader has just said is missing from after: what is left is used, else the generic phrase.
        time = _said(after, "start")   # the cursor is the start of the selection
        if kind == "move":
            return _said(after, "start", before) or ""
        if kind == "select":
            length = _selection(after)
            if length is None:
                return None
            return _("Selection {duration}").format(duration=_length(length, _selection(before)))
        if time is None:
            return None
        if kind == "cut":
            cut = _selection(before)
            if not cut:
                return None
            return _("Cut {duration}. Cursor at {time}").format(duration=_length(cut), time=time)
        if kind == "split":
            return _("Split at {time}").format(time=time)
        if kind == "paste":
            new = _selection(after)   # Audacity selects what it pasted
            if new:
                return _("Pasted {duration} at {time}").format(duration=_length(new), time=time)
            return _("Pasted at {time}").format(time=time)
        if kind == "undo":
            return _("Undone. Cursor at {time}").format(time=time)
        if kind == "redo":
            return _("Redone. Cursor at {time}").format(time=time)
        return None   # duplicate: the generic phrase

    def report(self, level: int) -> str | None:
        # Called in the reader's thread (Reader.read_position), like the readings after a key.
        now = snapshot(self._watched)
        start, end = _said(now, "start"), _said(now, "end")
        if start is None:
            return None
        length = _selection(now)
        if level >= 2 and end is not None:
            if length is None:
                return _("Start {start}, end {end}").format(start=start, end=end)
            return _("Start {start}, end {end}, length {duration}").format(
                start=start, end=end, duration=_length(length))
        if length:
            return _("Cursor at {time}, selection {duration}").format(time=start, duration=_length(length))
        return _("Cursor at {time}").format(time=start)
