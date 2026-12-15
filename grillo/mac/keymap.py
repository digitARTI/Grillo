# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Mac key codes -> Windows virtual keys, so the reader's command table (keys.VK) stays the same on both systems.

The letters and the symbols follow the character the key types in the active layout, without modifiers: the
command Grillo+T is the key with T written on it, on a French keyboard as on a US one. The other keys (arrows,
function keys, Tab, the digits row, the keypad) follow their place, as on Windows. The key codes are Carbon's
kVK_* (Events.h).
"""

import ctypes
import logging

import Quartz as Q

from . import load_now

log = logging.getLogger("grillo.mac")
load_now(Q, "CGEventKeyboardGetUnicodeString")

# The keys that type no letter, by their place.
_PLACE = {
    36: 0x0D, 76: 0x0D, 48: 0x09, 49: 0x20, 51: 0x08, 53: 0x1B, 117: 0x2E, 115: 0x24, 119: 0x23, 116: 0x21,
    121: 0x22, 123: 0x25, 124: 0x27, 125: 0x28, 126: 0x26,
    # F1-F12, then F13, F15-F17, F19, F20. F14 is where Scroll Lock is on a PC keyboard.
    **{code: 0x70 + i for i, code in enumerate((122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111))},
    105: 0x7C, 113: 0x7E, 106: 0x7F, 64: 0x80, 80: 0x82, 90: 0x83,
    107: 0x91,  # F14: Scroll Lock
    114: 0x2D,  # Help: Insert, in its place on the Apple extended keyboards and on PC keyboards
    110: 0x5D,  # the Applications (context menu) key of PC keyboards
    # F18: always Caps Lock. Grillo remaps Caps Lock to F18 (safety.remap_caps_lock) only when the Grillo key
    # includes Caps Lock (the remap is owned by the reader's start, Task 6).
    79: 0x14,
    57: 0x14,   # Caps Lock itself, when it is not remapped
    # The modifiers, left and right: Command is the Windows key, Option is Alt.
    55: 0x5B, 54: 0x5C, 56: 0xA0, 60: 0xA1, 58: 0xA4, 61: 0xA5, 59: 0xA2, 62: 0xA3,
    # The digits row keeps its digits whatever it types (on a French keyboard "&" is the 1), as on Windows.
    18: 0x31, 19: 0x32, 20: 0x33, 21: 0x34, 23: 0x35, 22: 0x36, 26: 0x37, 28: 0x38, 25: 0x39, 29: 0x30,
    # The keypad: digits, operators, and Clear where Num Lock is.
    **{code: 0x60 + i for i, code in enumerate((82, 83, 84, 85, 86, 87, 88, 89, 91, 92))},
    65: 0x6E, 67: 0x6A, 69: 0x6B, 78: 0x6D, 75: 0x6F, 81: 0xBB, 71: 0x90,
}
# The symbols of the US layout -> their VK_OEM_* (what Windows gives for that character).
_SYMBOLS = {";": 0xBA, "=": 0xBB, ",": 0xBC, "-": 0xBD, ".": 0xBE, "/": 0xBF, "`": 0xC0, "[": 0xDB, "\\": 0xDC,
            "]": 0xDD, "'": 0xDE, "<": 0xE2}
# The places of the ANSI keyboard: for the letters and symbols of layouts with other alphabets (Cyrillic, Greek)
# or other symbols (the Italian è), the key that is in that place on a US keyboard.
_ANSI = {0: "a", 1: "s", 2: "d", 3: "f", 4: "h", 5: "g", 6: "z", 7: "x", 8: "c", 9: "v", 11: "b", 12: "q", 13: "w",
         14: "e", 15: "r", 16: "y", 17: "t", 31: "o", 32: "u", 34: "i", 35: "p", 37: "l", 38: "j", 40: "k", 45: "n",
         46: "m", 27: "-", 24: "=", 33: "[", 30: "]", 42: "\\", 41: ";", 39: "'", 43: ",", 47: ".", 44: "/",
         50: "`", 10: "<"}


def _from_character(character: str) -> int | None:
    c = character.lower()
    if len(c) == 1 and ("a" <= c <= "z" or "0" <= c <= "9"):
        return ord(c.upper())
    return _SYMBOLS.get(c)


def vk(keycode: int, character: str) -> int | None:
    """The Windows virtual key of a Mac key: by its place for the keys that type no letter, else by character
    (the plain one of the active layout, see plain()), else by its place on the US keyboard. None if unknown."""
    if keycode in _PLACE:
        return _PLACE[keycode]
    found = _from_character(character)
    if found is None and keycode in _ANSI:
        found = _from_character(_ANSI[keycode])
    return found


def of_key(keycode: int) -> int | None:
    """The Windows virtual key of a Mac key in the active layout."""
    return _PLACE.get(keycode) or vk(keycode, plain(keycode))


def character(event) -> str:
    """The character a key event types, with its modifiers (Shift, Option); "" if it types none (arrows,
    function keys, Return)."""
    n, text = Q.CGEventKeyboardGetUnicodeString(event, 4, None, None)
    text = (text or "")[:n]
    return text if text.isprintable() else ""


class _Layout:
    """UCKeyTranslate on the current keyboard layout (Carbon, through ctypes: PyObjC does not wrap it)."""

    def __init__(self):
        carbon = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/Carbon.framework/Carbon")
        cf = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        carbon.TISCopyCurrentKeyboardLayoutInputSource.restype = ctypes.c_void_p
        carbon.TISGetInputSourceProperty.restype = ctypes.c_void_p
        carbon.TISGetInputSourceProperty.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        carbon.LMGetKbdType.restype = ctypes.c_uint8
        carbon.UCKeyTranslate.restype = ctypes.c_int32
        carbon.UCKeyTranslate.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_uint16, ctypes.c_uint32,
                                          ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
                                          ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong),
                                          ctypes.POINTER(ctypes.c_uint16)]
        cf.CFDataGetBytePtr.restype = ctypes.c_void_p
        cf.CFDataGetBytePtr.argtypes = [ctypes.c_void_p]
        cf.CFRelease.argtypes = [ctypes.c_void_p]
        self.carbon, self.cf = carbon, cf
        self.data_key = ctypes.c_void_p.in_dll(carbon, "kTISPropertyUnicodeKeyLayoutData")

    def table(self) -> dict[int, str]:
        """keycode -> the character the key types without modifiers, for every key of the current layout."""
        source = self.carbon.TISCopyCurrentKeyboardLayoutInputSource()
        if not source:
            return {}
        try:
            data = self.carbon.TISGetInputSourceProperty(source, self.data_key)
            if not data:
                return {}  # an input method without a key layout (some Asian ones)
            layout, kind = self.cf.CFDataGetBytePtr(data), self.carbon.LMGetKbdType()
            found = {}
            for keycode in range(128):
                if keycode in _PLACE:
                    continue
                dead, length = ctypes.c_uint32(0), ctypes.c_ulong(0)
                buf = (ctypes.c_uint16 * 8)()
                # 3: kUCKeyActionDisplay, no modifiers; 1: kUCKeyTranslateNoDeadKeysBit (a dead accent gives itself)
                if not self.carbon.UCKeyTranslate(layout, keycode, 3, 0, kind, 1, ctypes.byref(dead), len(buf),
                                                  ctypes.byref(length), buf) and length.value:
                    found[keycode] = bytes(buf)[:2 * length.value].decode("utf-16-le", "replace")
            return found
        finally:
            self.cf.CFRelease(source)


# The plain characters of the active layout. Read with TIS only in refresh(), never in the event tap: Apple's text
# input functions are main-thread APIs (macOS has asserted it on some versions), the tap runs on its own thread.
_table: dict[int, str] = {}
_observer = None
_LAYOUT_CHANGED = "com.apple.Carbon.TISNotifySelectedKeyboardInputSourceChanged"


def refresh() -> None:
    """Reads the active layout again. Never raises: on failure the old table stays."""
    global _table
    try:
        _table = _Layout().table()  # replaced whole: the tap thread reads it without a lock
    except Exception:
        log.exception("Keyboard layout not readable")


def follow_layout() -> None:
    """Reads the layout now and again whenever the user changes it. Called on the main thread (from Keys): the
    change notification (kTISNotifySelectedKeyboardInputSourceChanged) runs refresh() on the main queue, which the
    main run loop serves (Qt's on the Mac), so TIS is never called from another thread."""
    global _observer
    refresh()
    if _observer is None:
        import AppKit

        _observer = AppKit.NSDistributedNotificationCenter.defaultCenter().addObserverForName_object_queue_usingBlock_(
            _LAYOUT_CHANGED, None, AppKit.NSOperationQueue.mainQueue(), lambda note: refresh())


def plain(keycode: int) -> str:
    """The character the key types in the active layout without modifiers ("" if none or unknown): a lookup in
    the table of follow_layout(), safe from any thread."""
    return _table.get(keycode, "")
