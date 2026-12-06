# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The braille bar keys: what each combination does, and writing from the braille keyboard.

A combination (braille_hid.Gesture) is written as the key names in alphabetical order joined by "+",
for example "dot1+space", "forward", "joystick_center" (the Italian names of 0.1.x are valid too,
"punto1+spazio", "avanti": see gesture_name()). The routing keys are not in the map:
the reader handles them (cursor, notices, study mode).

The actions:
- "display:forward", "display:back": scroll the bar; "display:study" turns study mode on and off;
- "keys:<combination>": keys sent to the application, like "keys:shift+tab", "keys:alt+tab";
- "command:<name>": a Grillo command, with the method name seen in commands.py (for example
  "command:read_focus", "command:read_title").
The names of 0.1.x ("barra:avanti", "tasti:maiusc+tab", "comando:leggi_focus") are still valid.

The base map follows NVDA's for HID bars; braille_keys.json (or braille_tasti.json, the 0.1.x name,
if braille_keys.json is not there), next to the settings, changes it:
{"combination": "action"} adds or replaces, {"combination": null} removes.

Combinations of dots only that are not in the map are written (Writing): the bar's braille keyboard
writes like the PC keyboard. Space alone is the space, dot 7 alone deletes, dot 8 alone is
Enter (as in NVDA).
"""

import json
import logging
import re
from pathlib import Path
from typing import Callable

from . import migrate

log = logging.getLogger("grillo.barra")

# Gesture, key and action names are English. The Italian names of Grillo 0.1.x ("punto1+spazio",
# "tasti:maiusc+tab", "barra:avanti", "comando:leggi_focus") are accepted forever in braille_keys.json and
# braille_tasti.json, written by hand (docs/compat-contracts.md, 9.6 and decision 4). The drivers still
# name some keys in Italian: gesture_name() turns them into the English names before anything compares them.
_WORDS = {"spazio": "space", "sinistro": "left", "destro": "right", "sinistra": "left", "destra": "right",
          "su": "up", "giu": "down", "centro": "center", "avanti": "forward", "indietro": "back",
          "bilanciere": "rocker", "premuto": "pressed", "tasto": "key", "inizio": "home", "fine": "end",
          "canc": "delete"}
# Key names in "keys:..." actions.
_KEY_WORDS = {"maiusc": "shift", "invio": "enter", "spazio": "space", "canc": "delete", "ins": "insert",
              "inizio": "home", "fine": "end", "pagsu": "pageup", "paggiu": "pagedown", "su": "up", "giu": "down",
              "sinistra": "left", "destra": "right", "applicazioni": "applications"}
_KINDS = {"barra": "display", "tasti": "keys", "comando": "command"}
_DISPLAY_WORDS = {"avanti": "forward", "indietro": "back", "studio": "study"}


def gesture_name(name: str) -> str:
    """The English name of one key of a gesture, whether it is written in English or in Italian."""
    name = name.strip()
    if name.startswith("carattere:"):
        return "char:" + name[len("carattere:"):]
    if name.startswith("char:"):
        return name
    if m := re.fullmatch(r"punto(\d)", name):
        return f"dot{m.group(1)}"
    if m := re.fullmatch(r"instradamento(\d+)_(\d+)", name):
        return f"routing{m.group(1)}_{m.group(2)}"
    return "_".join(_WORDS.get(w, w) for w in name.split("_"))


def gesture_names(keys) -> frozenset[str]:
    return frozenset(gesture_name(k) for k in keys)


def action_name(action):
    """An action with the English names (kind, display action, key names, command id); anything that is
    not an action string is returned as it is, for validate() to refuse."""
    if not isinstance(action, str) or ":" not in action:
        return action
    kind, what = action.split(":", 1)
    kind = _KINDS.get(kind, kind)
    if kind == "display":
        what = _DISPLAY_WORDS.get(what, what)
    elif kind == "keys":
        what = "+".join(_KEY_WORDS.get(n.strip().lower(), n.strip().lower()) for n in what.split("+"))
    elif kind == "command":
        what = migrate.command_id(what)
    return f"{kind}:{what}"


DOTS = tuple(f"dot{i}" for i in range(1, 9))

BASE: dict[str, str] = {
    "forward": "display:forward", "back": "display:back",
    "joystick_up": "keys:up", "dpad_up": "keys:up", "rocker_up": "keys:up",
    "joystick_down": "keys:down", "dpad_down": "keys:down", "rocker_down": "keys:down",
    "joystick_left": "keys:left", "dpad_left": "keys:left",
    "joystick_right": "keys:right", "dpad_right": "keys:right",
    "joystick_center": "keys:enter", "dpad_center": "keys:enter", "rocker_pressed": "keys:enter",
    # Like NVDA's HID map (hidBrailleStandard.py).
    "dot1+space": "keys:up", "dot4+space": "keys:down",
    "dot3+space": "keys:left", "dot6+space": "keys:right",
    "dot1+dot3+space": "keys:shift+tab", "dot4+dot6+space": "keys:tab",
    "dot1+dot3+dot4+space": "keys:alt", "dot1+dot5+space": "keys:esc",
    "dot3+dot4+space": "keys:win", "dot1+dot4+dot5+space": "keys:win+d",
    "dot2+dot3+dot4+dot5+space": "keys:alt+tab",
    "dot1+dot2+dot3+dot4+dot5+dot6+space": "command:read_from_here",
    "dot1+dot3+dot4+dot5+space": "command:menu",
    "dot7": "keys:backspace", "dot8": "keys:enter",
    # The keys that come from BRLTTY (braille_brlapi.py) with their name.
    "key_tab": "keys:tab", "key_backspace": "keys:backspace", "key_esc": "keys:esc",
    "key_home": "keys:home", "key_end": "keys:end", "key_delete": "keys:delete",
    # Grillo's own: s for study.
    "dot2+dot3+dot4+space": "display:study",
}

BAR_ACTIONS = {"forward", "back", "study"}

# The keys by name, with the virtual code and whether they are "extended" (arrows, Home, End...: Windows needs this
# to tell them from the numeric keypad ones).
KEYS = {"shift": (0x10, False), "ctrl": (0x11, False), "alt": (0x12, False), "win": (0x5B, True),
        "tab": (0x09, False), "enter": (0x0D, False), "esc": (0x1B, False), "backspace": (0x08, False),
        "space": (0x20, False), "delete": (0x2E, True), "insert": (0x2D, True), "home": (0x24, True),
        "end": (0x23, True), "pageup": (0x21, True), "pagedown": (0x22, True), "up": (0x26, True),
        "down": (0x28, True), "left": (0x25, True), "right": (0x27, True), "applications": (0x5D, True),
        **{f"f{i}": (0x6F + i, False) for i in range(1, 13)},
        **{c: (ord(c.upper()), False) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}


def key(keys) -> str:
    """A gesture as a map key: the English names in alphabetical order, joined by "+"."""
    return "+".join(sorted(gesture_name(k) for k in keys))


def only_dots(keys) -> bool:
    return bool(keys) and all(gesture_name(t) in DOTS for t in keys)


def dots(keys) -> int:
    """The dots of a combination of dots only, as a cell (dot 1 = bit 0)."""
    return sum(1 << (int(n[3:]) - 1) for n in map(gesture_name, keys) if n in DOTS)


def combination(text: str) -> list[tuple[int, bool]] | None:
    """"shift+tab" (or "maiusc+tab") -> [(code, extended), ...]; None if a key is not known."""
    names = [n.strip().lower() for n in text.split("+") if n.strip()]
    names = [_KEY_WORDS.get(n, n) for n in names]
    if not names or any(n not in KEYS for n in names):
        return None
    return [KEYS[n] for n in names]


def validate(action, commands: set[str]) -> str | None:
    """Why an action is not valid (None if it is)."""
    action = action_name(action)
    if not isinstance(action, str) or ":" not in action:
        return "an action is written \"display:...\", \"keys:...\" or \"command:...\""
    kind, what = action.split(":", 1)
    if kind == "display":
        return None if what in BAR_ACTIONS else f"\"{what}\" is not a display action ({', '.join(sorted(BAR_ACTIONS))})"
    if kind == "keys":
        return None if combination(what) else f"unknown keys in \"{what}\""
    if kind == "command":
        return None if what in commands else f"\"{what}\" is not a Grillo command"
    return f"unknown action type \"{kind}\""


def key_map(f: Path | None, commands: set[str], base: dict[str, str] = BASE) -> dict[str, str]:
    """The base map with the user's choices (braille_keys.json, or braille_tasti.json of 0.1.x).
    What is wrong is discarded with a line in the bar's log; the rest is valid. Combinations and actions
    are kept with the English names."""
    out = {key(k.split("+")): action_name(v) for k, v in base.items()}
    out = {k: v for k, v in out.items() if v.split(":", 1)[0] != "command" or v.split(":", 1)[1] in commands}
    if f is None or not f.exists():
        return out
    try:
        data = json.loads(f.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        log.warning("%s unreadable (%s): using the default display keys", f.name, e)
        return out
    if not isinstance(data, dict):
        log.warning("%s: must be a dictionary {combination: action}", f.name)
        return out
    for gesture, action in data.items():
        k = key(str(gesture).split("+"))
        if action is None:
            out.pop(k, None)
            continue
        why = validate(action, commands)
        if why:
            log.warning("%s, \"%s\": %s", f.name, gesture, why)
        else:
            out[k] = action_name(action)
    log.info("Display keys from %s", f)
    return out


class Writing:
    """The word being written from the braille keyboard. The cells are all translated together at every new
    cell (a capital or number sign changes the next cell): between what was already sent and the new
    text, what changed is deleted and the rest is written. Space closes the word."""

    def __init__(self, back: Callable[[list[int]], str]):
        self.back = back
        self.cells: list[int] = []
        self.sent = ""

    def _redo(self) -> tuple[int, str]:
        new = self.back(self.cells) if self.cells else ""
        common = 0
        while common < min(len(new), len(self.sent)) and new[common] == self.sent[common]:
            common += 1
        delete, write = len(self.sent) - common, new[common:]
        self.sent = new
        return delete, write

    def cell(self, dots: int) -> tuple[int, str]:
        """(how many characters to delete, text to write)."""
        self.cells.append(dots)
        return self._redo()

    def delete(self) -> tuple[int, str]:
        """Dot 7: removes the last cell of the word; outside a word it deletes one character."""
        if not self.cells:
            return 1, ""
        self.cells.pop()
        return self._redo()

    def end(self) -> None:
        """The word is finished (space, Enter, another key, the focus moving)."""
        self.cells, self.sent = [], ""


# --- Windows: sending keys and text to the application -----------------------------------------

_UP, _EXTENDED, _UNICODE = 0x0002, 0x0001, 0x0004


def _send_input(events: list[tuple[int, int, int]]) -> bool:
    """events: (virtual code, scan code, flag), with SendInput in one go."""
    import ctypes
    from ctypes import wintypes

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("_spazio", ctypes.c_byte * 32)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    arr = (INPUT * len(events))()
    for i, (vk, scan, flag) in enumerate(events):
        arr[i].type = 1   # INPUT_KEYBOARD
        arr[i].u.ki = KEYBDINPUT(vk, scan, flag, 0, 0)
    return ctypes.windll.user32.SendInput(len(events), arr, ctypes.sizeof(INPUT)) == len(events)


def press(text: str) -> bool:
    """A combination like "maiusc+tab" to the application. False if a key is not known."""
    import ctypes

    codes = combination(text)
    if codes is None:
        return False
    map_scan = ctypes.windll.user32.MapVirtualKeyW
    down = [(vk, map_scan(vk, 0) & 0xFF, _EXTENDED if extension else 0) for vk, extension in codes]
    up = [(vk, sc, f | _UP) for vk, sc, f in reversed(down)]
    return _send_input(down + up)


def write(text: str, delete: int = 0) -> bool:
    """Deletes as many characters as needed (Backspace) and writes the text with Unicode characters, like a
    keyboard that does not depend on the Windows language. False if Windows did not accept it (a window
    opened as administrator does not accept keys from a program that is not)."""
    events = [(0x08, 0x0E, 0), (0x08, 0x0E, _UP)] * delete
    for ch in text:
        if ch == "\n":
            events += [(0x0D, 0x1C, 0), (0x0D, 0x1C, _UP)]
            continue
        code = ord(ch)
        unit = [code] if code < 0x10000 else [0xD800 + ((code - 0x10000) >> 10), 0xDC00 + ((code - 0x10000) & 0x3FF)]
        for u in unit:
            events += [(0, u, _UNICODE), (0, u, _UNICODE | _UP)]
    return _send_input(events) if events else True
