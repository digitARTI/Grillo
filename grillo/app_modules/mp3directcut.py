# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The mp3DirectCut module: after the moves it says the new position (and if it is an edge of the selection), after B
and N the edge that was set, after the other selection keys the selection, after a cut from where to where, when playback
stops where it got; Grillo+P says where the cursor is, «read selection» and «status bar» read the
selection and the line about the file.

mp3DirectCut draws its graph by itself and the focus stays on the main window: arrows, Page Up/Down, Home, End
move the play position without a word to Windows. What it shows sits in classic read-only Edit fields, found by
their control id (UI Automation gives it as AutomationId, the same in every language):
- 161, the position: «Total: 0'23.01   Current: 0'02.24   (9%)» («Totale: … Attuale: …» in Italian);
- 160, the selection: «Selection: 0'00.00 - 0'23.01 (0'23.01)», or, when nothing is selected, the part the
  cursor is in: «Part (1 / 1): 0'00.00 - 0'23.01 (0'23.01)» («Sezione (1 / 1): …»);
- a field without id, the file: «MPEG 1.0 Layer 3 - 128 kbps - 44 kHz - Joint Stereo | ID3v1: No ...».
Whether it is playing is known from the buttons of its toolbars that play, Play and those of the prelistening of a cut
(PLAY_BUTTONS), pressed only while they play: then the position moves by itself, so after a key it is not waited for, and the start of playback is not said over the audio.
Times are minutes'seconds.hundredths, with the hours in front past the hour. One-letter keys are commands (B, N,
E, C...), so they are not echoed. In an open menu, and in the two fields (Control+P and Control+L), they are not
commands; an item chosen in a menu does not say which command it was: that is told from what changed. Seen on mp3DirectCut 2.40, English and Italian.
"""

import re
from typing import Callable

from ..consequences import (Field, Snapshot, Source, Value, digits_for, generic_phrase, say_duration, say_time,
                            snapshot, text_value)
from ..i18n import _
from . import Module

WINDOW_CLASS = "mp3DCWndClass"
POSITION_ID, SELECTION_ID = "161", "160"   # control ids of the two fields (= AutomationId)
# command ids of the toolbar buttons that stay pressed while they play: Play, loop (F4), prelistening (F5-F8, F9)
PLAY_BUTTONS = (134, 1045, 126, 127, 128, 129, 131)
PLAYING, STOPPED = "playing", "stopped"   # what PlayButton reads: never said
_SAME_PLACE = 0.005   # seconds: the fields write hundredths

TIME = re.compile(r"(?:(\d+)\s*[:h]\s*)?(\d+)'(\d+(?:[.,]\d+)?)")
PART = re.compile(r"\(\s*\d+\s*/\s*\d+\s*\)\s*:")   # «Part (1 / 3):»: no selection, the part of the cursor

VK_BACK, VK_DELETE, VK_PRIOR, VK_NEXT, VK_END, VK_HOME = 0x08, 0x2E, 0x21, 0x22, 0x23, 0x24
VK_LEFT, VK_UP, VK_RIGHT, VK_DOWN = 0x25, 0x26, 0x27, 0x28
_MOVES = {VK_LEFT, VK_RIGHT, VK_PRIOR, VK_NEXT, VK_HOME, VK_END}
_TO_EDGE = {VK_UP: "to_begin", VK_DOWN: "to_end"}   # to the beginning and the end of the selection
VK_SPACE, VK_RETURN = 0x20, 0x0D
_EDIT, _MENU_ITEM = 50004, 50011   # UI Automation's control types: the two fields, an item of the menu bar
# B and N set the beginning and the end; 1-6 move by a frame the beginning (1, 2), the end (3, 4) or both (5, 6)
_EDGES = {ord("B"): "begin", ord("1"): "begin", ord("2"): "begin", ord("N"): "end", ord("3"): "end", ord("4"): "end",
          ord("5"): "select", ord("6"): "select"}
_PLAY = {VK_SPACE, ord("P"), ord("S")}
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


def _is(snap: Snapshot, state: str) -> bool:
    value = snap.get(PLAYING)
    return value is not None and value.raw == state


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


def _edge(after: Snapshot, before: Snapshot, which: int) -> str | None:
    """The beginning (which 0) or the end (1) of the selection as it is said, with the decimals that make it differ
    from before; None without a selection."""
    now, old = _range(after), _range(before)
    if now is None:
        return None
    time = say_time(now[which], digits_for(now[which], old[which] if old else None))
    return (_("Selection end {time}") if which else _("Selection start {time}")).format(time=time)


def _move(after: Snapshot, before: Snapshot) -> str:
    """The new position; at an edge of the selection (Up and Down go there) it says which one."""
    time, value, r = _time(after, before), after.get("position"), _range(after)
    if time is None:
        return ""
    if r is not None and abs(value.seconds - r[0]) < _SAME_PLACE:
        return _("Selection start {time}").format(time=time)
    if r is not None and abs(value.seconds - r[1]) < _SAME_PLACE:
        return _("Selection end {time}").format(time=time)
    return time


def _chosen(before: Snapshot, after: Snapshot) -> str | None:
    """The kind of command chosen in a menu, from what it changed; None if it is not one that is said."""
    old, new = _range(before), _range(after)
    long, now = total(before), total(after)
    shorter = long is not None and now is not None and now < long - _SAME_PLACE
    if old is not None and old[2] and new is None and shorter:
        return "cut"
    if old != new:
        return "select"
    return None


def _to_edge(after: Snapshot, before: Snapshot, which: int) -> str:
    """After Up (which 0) and Down (1): the edge, also when the cursor was already there; else as any other move."""
    if _is(after, PLAYING):
        return ""
    value, r = after.get("position"), _range(after)
    if r is not None and value is not None and value.seconds is not None and \
            abs(value.seconds - r[which]) < _SAME_PLACE:
        time = _time(after, before)
        return (_("Selection end {time}") if which else _("Selection start {time}")).format(time=time)
    return _move(after, before) if before.get("position") != value else ""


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
        return self._fields_from(lambda control_id: events.UiaField(window, (control_id,), (), None),
                                 PlayButton(window))

    def _fields_from(self, source: Callable[[str], Source], play: Source) -> list[Field]:
        self._watched = [Field("position", _("Position"), source(POSITION_ID), position_value),
                         Field("selection", _("Selection"), source(SELECTION_ID), selection_value),
                         Field(PLAYING, "", play)]
        return self._watched

    def command_kind(self, vk: int, ctrl: bool, shift: bool, alt: bool) -> str | None:
        here = getattr(self.l, "_last_element", None) or {}
        if here.get("menu") or here.get("tipo") == _MENU_ITEM:   # Enter, or the letter of an item; the arrows only move in the menu
            return "menu" if vk == VK_RETURN or ord("A") <= vk <= ord("Z") else None
        if alt or here.get("tipo") == _EDIT:
            return None
        if ctrl:
            return None if shift else _CTRL_KINDS.get(vk)
        if vk in _MOVES:
            return "move"   # Shift+Left/Right move by one frame
        if shift:
            return None
        if vk in _TO_EDGE:
            return _TO_EDGE[vk]
        if vk in _EDGES:
            return _EDGES[vk]
        if vk in _PLAY:
            return "play"
        if vk in (VK_DELETE, ord("C")):
            return "cut"     # a cut, or a cue (a new part) when nothing is selected
        if vk == ord("E"):
            return "restore"
        return None

    def confirms(self, kind: str) -> bool:
        return kind in ("undo", "begin", "end", "to_begin", "to_end")   # B or Up where it already is: said

    def moving(self, snap: Snapshot) -> frozenset[str]:
        return frozenset({"position"}) if _is(snap, PLAYING) else frozenset()

    def consequence(self, kind: str, before: Snapshot, after: Snapshot) -> str | None:
        if kind == "move":
            return _move(after, before)
        if kind in _TO_EDGE.values():
            return _to_edge(after, before, 1 if kind == "to_end" else 0)
        if kind == "play":   # the start is not said: the voice would cover the audio
            time = _time(after) if _is(after, STOPPED) else None
            return _("Stopped at {time}").format(time=time) if time else ""
        if kind in ("begin", "end"):
            said = _edge(after, before, 1 if kind == "end" else 0)
            if said is None:
                return _("No selection") if "selection" in after else ""
            length = _range(after)[2]
            if not length:
                return said   # the other edge is still to be set
            return _("{edge}, length {duration}").format(
                edge=said, duration=say_duration(length, digits_for(length)))
        if kind == "menu":
            kind = _chosen(before, after)
            if kind is None:
                return ""
        if kind == "select":
            r = _range(after)
            if r is None:
                return _("No selection") if "selection" in after else ""
            return _say_range(r)
        time = _time(after)
        if kind == "cut":
            cut = _range(before)
            if cut and cut[2] and time:
                start, end, length = cut
                return _("Cut from {start} to {end}, length {duration}. Cursor at {time}").format(
                    start=say_time(start, digits_for(start)), end=say_time(end, digits_for(end)),
                    duration=say_duration(length, digits_for(length)), time=time)
            value = after.get("selection")
            return value.raw if value else None   # a cue: the field shows the new part
        if time is None:
            return None
        if kind == "paste":
            return _("Pasted at {time}").format(time=time)
        if kind == "undo":
            return _("Undone. Cursor at {time}").format(time=time)
        return generic_phrase(self._watched, *({k: v for k, v in s.items() if k != PLAYING}
                                               for s in (before, after)))   # restore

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


class PlayButton:
    """PLAYING or STOPPED, from the state of the toolbar buttons that play; None if there is no such button (another
    version of the program) or the program does not answer in 200 ms (then stalled, as in events.UiaField)."""

    def __init__(self, window: int):
        self.window = window
        self.stalled = False
        self._bars: dict[int, int] | None = None   # each button and its toolbar; empty: looked for in vain

    def read(self) -> str | None:
        self.stalled = False
        if self._bars is None:
            self._bars = self._find()
        found = False
        for button, bar in (self._bars or {}).items():
            state = self._ask(bar, 0x412, button)   # TB_GETSTATE
            if self.stalled:
                self._bars = None   # the toolbar may have been rebuilt: looked for again at the next reading
                return None
            if state >= 0:
                found = True
                if state & 1:   # TBSTATE_CHECKED
                    return PLAYING
        return STOPPED if found else None

    def _find(self) -> dict[int, int] | None:
        """The buttons found and their toolbars; None if the program did not answer (to be asked again)."""
        import ctypes
        from ctypes import wintypes

        u = ctypes.windll.user32
        bars: list[int] = []
        cls = ctypes.create_unicode_buffer(32)

        def one(h, _lparam):
            if u.GetClassNameW(h, cls, 32) and cls.value == "ToolbarWindow32":
                bars.append(h)
            return True

        u.EnumChildWindows(self.window, ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(one), 0)
        found: dict[int, int] = {}
        for bar in bars:
            for button in PLAY_BUTTONS:
                if button not in found and self._ask(bar, 0x419, button) >= 0:   # TB_COMMANDTOINDEX
                    found[button] = bar
                if self.stalled:
                    return None
        return found

    def _ask(self, bar: int, message: int, button: int) -> int:
        """The toolbar's answer about a button; -1 if there is none."""
        import ctypes

        result = ctypes.c_size_t()
        # SMTO_ABORTIFHUNG and 200 ms
        if not ctypes.windll.user32.SendMessageTimeoutW(bar, message, button, 0, 0x2, 200, ctypes.byref(result)):
            self.stalled = True
            return -1
        return ctypes.c_int(result.value & 0xFFFFFFFF).value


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
