# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Keys, text and mouse clicks on macOS, as SendInput on Windows: Quartz events posted to the system.

It needs the Accessibility permission, like ax.py. The keys are the positions of the ANSI keyboard (kVK_*): the
letters and the digits are in the same place in the Italian and the US layouts. The text is sent as text
(CGEventKeyboardSetUnicodeString), so accents and symbols arrive whatever the layout.
"""

import time

import Quartz as Q

from . import load_now

load_now(Q, "CGEventCreateKeyboardEvent CGEventCreateMouseEvent CGEventGetFlags CGEventKeyboardSetUnicodeString "
            "CGEventPost CGEventSetFlags CGEventSetIntegerValueField")

# Virtual key codes of the ANSI keyboard (Carbon's Events.h).
LETTERS = {"a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12,
           "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23,
           "9": 25, "7": 26, "8": 28, "0": 29, "o": 31, "u": 32, "i": 34, "p": 35, "l": 37, "j": 38, "k": 40,
           "n": 45, "m": 46}
KEYS = {"invio": 36, "tab": 48, "spazio": 49, "backspace": 51, "esc": 53, "canc": 117, "home": 115, "end": 119,
        "pagsu": 116, "paggiu": 121, "sinistra": 123, "destra": 124, "giu": 125, "su": 126,
        **{f"f{i}": code for i, code in enumerate((122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111), 1)}}
MODIFIERS = {"cmd": (55, Q.kCGEventFlagMaskCommand), "shift": (56, Q.kCGEventFlagMaskShift),
             "alt": (58, Q.kCGEventFlagMaskAlternate), "ctrl": (59, Q.kCGEventFlagMaskControl)}


def code(key: str) -> int | None:
    """The key code of a key name of the tools (already normalized: "invio", "su", "a", "f5"...)."""
    if key in MODIFIERS:
        return MODIFIERS[key][0]
    return KEYS.get(key, LETTERS.get(key))


def _post(event) -> None:
    Q.CGEventPost(Q.kCGHIDEventTap, event)


def combo(keys: list[str]) -> None:
    """A combination: the modifiers held, the other keys pressed and released in order."""
    flags = 0
    for k in keys:
        if k in MODIFIERS:
            flags |= MODIFIERS[k][1]
    held = [k for k in keys if k in MODIFIERS]
    for k in held:
        down = Q.CGEventCreateKeyboardEvent(None, MODIFIERS[k][0], True)
        Q.CGEventSetFlags(down, flags)
        _post(down)
    for k in keys:
        if k in MODIFIERS:
            continue
        for pressed in (True, False):
            e = Q.CGEventCreateKeyboardEvent(None, code(k), pressed)
            Q.CGEventSetFlags(e, flags)  # without it the app would see the letter alone
            _post(e)
    for k in reversed(held):
        up = Q.CGEventCreateKeyboardEvent(None, MODIFIERS[k][0], False)
        Q.CGEventSetFlags(up, 0)
        _post(up)


def tap(key: str, *modifiers: str) -> None:
    """One key with those modifiers and no others, written in its events. Unlike combo, the modifiers are not pressed
    and released: for when the user is holding keys of his own (the rotor), which a fake release would let go."""
    flags = 0
    for m in modifiers:
        flags |= MODIFIERS[m][1]
    every = 0
    for __, flag in MODIFIERS.values():
        every |= flag
    for pressed in (True, False):
        e = Q.CGEventCreateKeyboardEvent(None, code(key), pressed)
        Q.CGEventSetFlags(e, Q.CGEventGetFlags(e) & ~every | flags)  # the arrows keep the flags of their kind
        _post(e)


def write(text: str) -> None:
    """Types a text as text. A line break is Shift+Return, so it does not send (as on Windows)."""
    for i, line in enumerate(text.split("\n")):
        if i:
            combo(["shift", "invio"])
        # At most 20 UTF-16 units per event: macOS cuts the longer ones.
        units = line.encode("utf-16-le")
        start = 0
        while start < len(units):
            chunk = units[start:start + 40]
            if len(chunk) == 40 and 0xD800 <= int.from_bytes(chunk[-2:], "little") <= 0xDBFF:
                chunk = chunk[:-2]  # do not split a pair (emoji)
            start += len(chunk)
            piece = chunk.decode("utf-16-le")
            for pressed in (True, False):
                e = Q.CGEventCreateKeyboardEvent(None, 0, pressed)
                Q.CGEventKeyboardSetUnicodeString(e, len(chunk) // 2, piece)
                Q.CGEventSetFlags(e, 0)
                _post(e)
            time.sleep(0.005)


def click(x: int, y: int, count: int = 1, right: bool = False) -> None:
    """A click with the mouse at (x, y) in points: the left button, or the right one. count 2 is a double click: each
    pair of down and up carries its number, as the system wants it."""
    button, down, up = ((Q.kCGMouseButtonRight, Q.kCGEventRightMouseDown, Q.kCGEventRightMouseUp) if right
                        else (Q.kCGMouseButtonLeft, Q.kCGEventLeftMouseDown, Q.kCGEventLeftMouseUp))
    _post(Q.CGEventCreateMouseEvent(None, Q.kCGEventMouseMoved, (x, y), button))
    time.sleep(0.02)
    for state in range(1, count + 1):
        for kind in (down, up):
            event = Q.CGEventCreateMouseEvent(None, kind, (x, y), button)
            Q.CGEventSetIntegerValueField(event, Q.kCGMouseEventClickState, state)
            _post(event)
            time.sleep(0.02)


# The media keys are system events of the NX kind, as the keyboard's own keys send them.
_NX = {"play_pausa": 16, "avanti": 17, "indietro": 18, "volume_su": 0, "volume_giu": 1, "muto": 7}


def media_key(name: str) -> None:
    import AppKit

    key = _NX[name]
    for down in (True, False):
        state = 0xA if down else 0xB
        event = AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
            AppKit.NSEventTypeSystemDefined, (0, 0), state << 8, 0, 0, None, 8, (key << 16) | (state << 8), -1)
        _post(event.CGEvent())
