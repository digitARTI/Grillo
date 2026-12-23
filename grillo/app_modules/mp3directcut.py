# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The mp3DirectCut module: after the moves it says the new position (and if it is an edge of the selection), after B
and N the edge that was set, after the other selection keys the selection, after a cut from where to where, when
playback stops where it got; Grillo+P says where the cursor is, «read selection» and «status bar» read the
selection and the line about the file.

mp3DirectCut draws its graph by itself and the focus stays on the main window: arrows, Page Up/Down, Home, End
move the play position without a word to Windows. What it shows sits in classic read-only Edit fields, found by
their control id (UI Automation gives it as AutomationId, the same in every language):
- 161, the position: «Total: 0'23.01   Current: 0'02.24   (9%)» («Totale: … Attuale: …» in Italian);
- 160, the selection: «Selection: 0'00.00 - 0'23.01 (0'23.01)», or, when nothing is selected, the part the
  cursor is in: «Part (1 / 1): 0'00.00 - 0'23.01 (0'23.01)» («Sezione (1 / 1): …»);
- a field without id, the file: «MPEG 1.0 Layer 3 - 128 kbps - 44 kHz - Joint Stereo | ID3v1: No ...».
Whether it is playing is known from the buttons of its toolbars that play, Play and those of the prelistening of a cut
(PLAY_BUTTONS), pressed only while they play: then the position moves by itself, so after a key it is not waited for,
and the start of playback is not said over the audio. A prelistening ends by itself, and nobody tells the reader: the
values from before the key can still say «playing» (see settled).
Times are minutes'seconds.hundredths, with the hours in front past the hour. One-letter keys are commands (B, N,
E, C...), so they are not echoed. In an open menu, and in the two fields (Control+P and Control+L), they are not
commands: the item chosen is, known by its command id, the same in every language. Seen on mp3DirectCut 2.40, English
and Italian.
"""

import re
from typing import Callable

from ..consequences import (Field, Snapshot, Source, Value, digits_for, generic_phrase, say_duration, say_time,
                            snapshot, text_value)
from .. import menu
from ..i18n import _
from . import Module

WINDOW_CLASS = "mp3DCWndClass"
POSITION_ID, SELECTION_ID = "161", "160"   # control ids of the two fields (= AutomationId)
# command ids of the toolbar buttons that stay pressed while they play: Play, loop (F4), prelistening (F5-F8, F9)
PLAY_BUTTONS = (134, 1045, 126, 127, 128, 129, 131)
PLAYING, STOPPED = "playing", "stopped"   # what PlayButton reads: never said
_SAME_PLACE = 0.005   # seconds: the fields write hundredths

TIME = re.compile(r"(?:(\d+)\s*[:h]\s*)?(\d+)'(\d+(?:[.,]\d+)?)")
PART = re.compile(r"\(\s*\d+\s*/\s*(\d+)\s*\)\s*:")   # «Part (1 / 3):»: no selection, the part of the cursor

VK_BACK, VK_DELETE, VK_PRIOR, VK_NEXT, VK_END, VK_HOME = 0x08, 0x2E, 0x21, 0x22, 0x23, 0x24
VK_LEFT, VK_UP, VK_RIGHT, VK_DOWN = 0x25, 0x26, 0x27, 0x28
_MOVES = {VK_LEFT, VK_RIGHT, VK_PRIOR, VK_NEXT, VK_HOME, VK_END}
_TO_EDGE = {VK_UP: "to_begin", VK_DOWN: "to_end"}   # to the beginning and the end of the selection
VK_SPACE, VK_RETURN, VK_ESCAPE = 0x20, 0x0D, 0x1B
_EDIT, _MENU_ITEM = 50004, 50011   # UI Automation's control types: the two fields, an item of the menu bar
# B and N set the beginning and the end; 1-6 move by a frame the beginning (1, 2), the end (3, 4) or both (5, 6)
_EDGES = {ord("B"): "begin", ord("1"): "begin", ord("2"): "begin", ord("N"): "end", ord("3"): "end", ord("4"): "end",
          ord("5"): "select", ord("6"): "select"}
_PLAY = {VK_SPACE, ord("P"), ord("S")}
_CTRL_KINDS = {ord("A"): "select", ord("K"): "select", ord("R"): "select", VK_HOME: "select", VK_END: "select",
               VK_LEFT: "move", VK_RIGHT: "move", ord("X"): "cut", ord("V"): "paste", ord("Z"): "undo"}
# command ids of the Edit menu: cut, paste, undo, select all, select the current part, remove the selection
_MENU_KINDS = {1031: "cut", 1033: "paste", 1022: "undo", 1024: "select", 1034: "select", 1023: "select"}
# seconds after the key: before, playback that is seen stopped may have ended by itself, with the key still to be seen
_STOPPING = 0.1
# A cut shortens the file by the selection, give or take a frame (26 ms at 44 kHz) and the hundredths of the fields. By
# another length, what was read before the key was old (a selection made with the mouse, another file opened slowly):
# the real change is waited for up to _OLD seconds after the key, and only where the cursor is gets said.
_FRAME, _OLD = 0.05, 0.3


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


def _said_range(r: tuple[float, float, float]) -> dict[str, str]:
    """Start, end and length as they are said: with the decimals that make the two ends differ."""
    start, end, length = r
    first, last = digits_for(start), digits_for(end, start)
    if last > digits_for(end):
        first = max(first, last)
    return {"start": say_time(start, first), "end": say_time(end, last),
            "duration": say_duration(length, digits_for(length))}


def _say_range(r: tuple[float, float, float]) -> str:
    return _("Start {start}, end {end}, length {duration}").format(**_said_range(r))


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


def _parts(snap: Snapshot) -> int | None:
    """How many parts the file has; None when the field shows a selection (or cannot be read)."""
    value = snap.get("selection")
    match = PART.search(value.raw) if value else None
    return int(match[1]) if match else None


def _shortened(before: Snapshot, after: Snapshot) -> float | None:
    """The seconds the file lost (negative: it got longer), None if they are not known."""
    long, now = total(before), total(after)
    return None if long is None or now is None else long - now


def _was_cut(before: Snapshot, after: Snapshot) -> bool:
    """True if what is missing from the file is the selection of before."""
    selected, lost = _range(before), _shortened(before, after)
    return bool(selected and selected[2]) and lost is not None and lost > _SAME_PLACE and \
        abs(lost - selected[2]) <= _FRAME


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
        self._window = 0   # the main window, for its menus
        self._left: dict | None = None   # the menu item on which Enter, Esc or its letter closed the menu

    def echoes_shortcuts(self) -> bool:
        return False

    def fields(self, window: int) -> list[Field]:
        from .. import events
        from .programs import window_class_of

        if window_class_of(window) != WINDOW_CLASS:
            self._watched = []
            return []   # a dialog of the program (Configuration, Open): nothing to watch
        self._window = window
        return self._fields_from(lambda control_id: events.UiaField(window, (control_id,), (), None),
                                 PlayButton(window))

    def _fields_from(self, source: Callable[[str], Source], play: Source) -> list[Field]:
        self._watched = [Field("position", _("Position"), source(POSITION_ID), position_value),
                         Field("selection", _("Selection"), source(SELECTION_ID), selection_value),
                         Field(PLAYING, "", play)]
        return self._watched

    def command_kind(self, vk: int, ctrl: bool, shift: bool, alt: bool) -> str | None:
        here = getattr(self.l, "_last_element", None) or {}
        gui = _gui()   # the last element said is late: after a menu it is still its item for some tenths of a second
        if here.get("menu") or here.get("tipo") == _MENU_ITEM:
            still_open = gui is None or gui[0]
            if still_open or here is not self._left:   # else the menu was closed by an earlier key
                chosen, closes = self._chosen(vk, here) if not (ctrl or alt or shift) else (None, False)
                if closes:
                    self._left = here
                if still_open or closes:
                    return chosen   # the arrows and the other keys only move in the menu
        elif gui is not None and gui[0]:
            return None   # a menu just opened, and its item not said yet
        if alt or (here.get("tipo") == _EDIT if gui is None else gui[1] == "Edit"):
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

    def _chosen(self, vk: int, here: dict) -> tuple[str | None, bool]:
        """What a key does on an item of an open menu: the kind of the command it chooses (None if it is not one that
        is said), and whether it closes the menu."""
        if vk == VK_ESCAPE:
            return None, True
        letter = chr(vk) if ord("A") <= vk <= ord("Z") else ""
        if not letter and vk != VK_RETURN:
            return None, False
        for items in _menus(self._window) if here.get("menu") else ():
            names = [_item_name(text) for text, *__ in items]
            if here.get("nome") not in names:
                continue
            if letter:   # the letter of one item chooses it; of more than one, it only moves
                chosen = [item for item in items if _item_letter(item[0]) == letter]
            else:
                chosen = [items[names.index(here["nome"])]]
            if len(chosen) != 1:
                return None, False
            __, command, unavailable = chosen[0]
            return None if unavailable else _MENU_KINDS.get(command), True
        return None, not letter

    def confirms(self, kind: str) -> bool:
        return kind in ("undo", "begin", "end", "to_begin", "to_end")   # B or Up where it already is: said

    def moving(self, snap: Snapshot) -> frozenset[str]:
        return frozenset({"position"}) if _is(snap, PLAYING) else frozenset()

    def settled(self, kind: str, before: Snapshot, after: Snapshot, elapsed: float) -> bool:
        if kind == "cut" and total(after) is not None and "selection" in after:
            if _was_cut(before, after):
                return True
            if abs(_shortened(before, after) or 0) > _SAME_PLACE:
                return elapsed >= _OLD
            if (_range(before) or (0, 0, 0))[2]:
                return False
            return _parts(after) is not None and _parts(after) != _parts(before)   # a cue: one part more
        if _is(before, PLAYING) and _is(after, STOPPED) and \
                not [k for k in after if k not in ("position", PLAYING) and after[k] != before.get(k)]:
            return elapsed >= _STOPPING
        return True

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
        if kind == "select":
            r = _range(after)
            if r is None:
                return _("No selection") if "selection" in after else ""
            return _say_range(r)
        time = _time(after)
        if kind == "cut":
            if time and _was_cut(before, after):
                return _("Cut from {start} to {end}, length {duration}. Cursor at {time}").format(
                    time=time, **_said_range(_range(before)))
            if time and abs(_shortened(before, after) or 0) > _SAME_PLACE:
                return _("Cursor at {time}").format(time=time)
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


def _item_name(text: str) -> str:
    """The name of a menu item as menu.voice gives it: without its letter's mark and its shortcut."""
    return ((menu.voice(text, 0) or {}).get("nome")) or ""


def _item_letter(text: str) -> str:
    """The letter that chooses a menu item: the one after a single «&»."""
    match = re.search(r"&([^&])", text.partition("\t")[0].replace("&&", ""))
    return match[1].upper() if match else ""


def _gui() -> tuple[bool, str] | None:
    """What Windows says of the program in front: whether one of its menus is open, and the class of the control with
    the focus. None if it does not say. The program is not asked, so there is nothing to wait for."""
    import ctypes
    from ctypes import wintypes

    if not hasattr(ctypes, "windll"):
        return None

    class Info(ctypes.Structure):   # GUITHREADINFO
        _fields_ = [("size", wintypes.DWORD), ("flags", wintypes.DWORD), ("active", wintypes.HWND),
                    ("focus", wintypes.HWND), ("capture", wintypes.HWND), ("menu_owner", wintypes.HWND),
                    ("move_size", wintypes.HWND), ("caret", wintypes.HWND), ("rect", wintypes.RECT)]

    u = ctypes.windll.user32
    info = Info(size=ctypes.sizeof(Info))
    if not u.GetGUIThreadInfo(0, ctypes.byref(info)):
        return None
    cls = ctypes.create_unicode_buffer(32)
    if info.focus:
        u.GetClassNameW(wintypes.HWND(info.focus), cls, 32)
    return bool(info.flags & 0x1C), cls.value   # GUI_INMENUMODE, GUI_SYSTEMMENUMODE, GUI_POPUPMENUMODE


def _menus(window: int) -> list[list[tuple[str, int, bool]]]:
    """The menus of the window, each with its items: text, command id, unavailable. Windows keeps them, the program is
    not asked (0.4 ms for all of them)."""
    import ctypes
    from ctypes import wintypes

    u = ctypes.WinDLL("user32")   # its own copy: the types below are not for the rest of Grillo
    u.GetMenu.restype = u.GetSubMenu.restype = wintypes.HMENU
    u.GetMenu.argtypes = [wintypes.HWND]
    u.GetSubMenu.argtypes = [wintypes.HMENU, ctypes.c_int]
    u.GetMenuItemCount.argtypes = [wintypes.HMENU]
    u.GetMenuItemID.argtypes = [wintypes.HMENU, ctypes.c_int]
    u.GetMenuItemID.restype = wintypes.UINT
    u.GetMenuState.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
    u.GetMenuState.restype = wintypes.UINT
    u.GetMenuStringW.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.LPWSTR, ctypes.c_int, wintypes.UINT]
    text = ctypes.create_unicode_buffer(256)
    found, todo = [], [u.GetMenu(window)]
    while todo and len(found) < 32:
        handle, items = todo.pop(0), []
        for i in range(max(u.GetMenuItemCount(handle), 0) if handle else 0):
            u.GetMenuStringW(handle, i, text, 256, 0x400)   # MF_BYPOSITION
            below = u.GetSubMenu(handle, i)
            if below:
                todo.append(below)
            unavailable = not below and bool(u.GetMenuState(handle, i, 0x400) & 0x3)   # MF_GRAYED, MF_DISABLED
            items.append((text.value, u.GetMenuItemID(handle, i), unavailable))
        found.append(items)
    return found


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
