# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The screen reader's global keyboard on macOS: the Grillo key and the echo of what is typed, with an event tap.

The same rules as grillo.keys on Windows, with the same public interface: the reader does not know which one it
has. An active Quartz event tap on the session hears every key before the applications and can swallow it; it
needs the Accessibility and the Input Monitoring permissions. The Mac keys are translated to Windows virtual keys
(keymap.py), so the command table stays the same. Command is the Windows key (it passes to the app: Cmd+C stays a
shortcut), Option is Alt.

The Grillo key is Caps Lock, remapped by Grillo to F18 (safety.remap_caps_lock): the lock state of Caps Lock
changes in the hardware and a tap cannot swallow it, F18 has none. Pressed twice in a row it does change the lock,
through IOKit, as the key does on Windows.

macOS disables a tap that answers too slowly (kCGEventTapDisabledByTimeout): it is enabled again at once. In the
password fields macOS turns on secure input and no program hears the keys: on_secure() says why the reader is
silent.
"""

import ctypes
import logging
import threading
import time
from typing import Callable

import objc
import Quartz as Q
from CoreFoundation import (CFRunLoopAddSource, CFRunLoopGetCurrent, CFRunLoopRunInMode, CFRunLoopStop,
                            kCFRunLoopDefaultMode)

from . import keymap, load_now
from ..keys import ALT, CTRL, DOUBLE, GRILLO_KEYS, SHIFT, WIN, quick_match
from ..settings import read

log = logging.getLogger("grillo.mac")
load_now(Q, "CFMachPortCreateRunLoopSource CFMachPortInvalidate CGEventCreateKeyboardEvent CGEventGetFlags "
            "CGEventGetIntegerValueField CGEventMaskBit CGEventPost CGEventSetFlags CGEventSourceCreate "
            "CGEventTapCreate CGEventTapEnable CGEventTapIsEnabled")

_ESC = 0x1B
_CAPS = 0x14
_ONCE = {0x0D, 0x20}  # Enter and Space: held, in a page, they do not press again
_F18, _CAPS_LOCK = 79, 57  # Caps Lock remapped by Grillo, and Caps Lock itself (a flags-changed event)
_CHECK_EVERY = 0.5  # seconds: how often the tap's thread looks at secure input and at the tap being enabled
_MASK = (Q.CGEventMaskBit(Q.kCGEventKeyDown) | Q.CGEventMaskBit(Q.kCGEventKeyUp)
         | Q.CGEventMaskBit(Q.kCGEventFlagsChanged))
_DISABLED = (Q.kCGEventTapDisabledByTimeout, Q.kCGEventTapDisabledByUserInput)
# A modifier key -> (the flag of its kind, the flag of that very key: NX_DEVICE*KEYMASK of IOLLEvent.h).
_MODIFIERS = {55: (Q.kCGEventFlagMaskCommand, 0x08), 54: (Q.kCGEventFlagMaskCommand, 0x10),
              56: (Q.kCGEventFlagMaskShift, 0x02), 60: (Q.kCGEventFlagMaskShift, 0x04),
              58: (Q.kCGEventFlagMaskAlternate, 0x20), 61: (Q.kCGEventFlagMaskAlternate, 0x40),
              59: (Q.kCGEventFlagMaskControl, 0x01), 62: (Q.kCGEventFlagMaskControl, 0x2000)}
_DEVICE_FLAGS = 0x207F


class _IOKit:
    """The Caps Lock state, read and changed with IOKit. The connection is opened once: opening it at each
    change costs 14-27 ms inside the tap (phase 0 spike)."""

    def __init__(self):
        iokit = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/IOKit.framework/IOKit")
        iokit.IOServiceMatching.restype = ctypes.c_void_p
        iokit.IOServiceMatching.argtypes = [ctypes.c_char_p]
        iokit.IOServiceGetMatchingService.restype = ctypes.c_uint
        iokit.IOServiceGetMatchingService.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        iokit.IOServiceOpen.restype = ctypes.c_int
        iokit.IOServiceOpen.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_uint)]
        iokit.IOObjectRelease.argtypes = [ctypes.c_uint]
        iokit.IOHIDGetModifierLockState.restype = ctypes.c_int
        iokit.IOHIDGetModifierLockState.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.POINTER(ctypes.c_bool)]
        iokit.IOHIDSetModifierLockState.restype = ctypes.c_int
        iokit.IOHIDSetModifierLockState.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_bool]
        self.iokit = iokit
        service = iokit.IOServiceGetMatchingService(0, iokit.IOServiceMatching(b"IOHIDSystem"))
        if not service:
            raise OSError("IOHIDSystem not found")
        connection = ctypes.c_uint()
        task = ctypes.c_uint.in_dll(ctypes.CDLL(None), "mach_task_self_")
        error = iokit.IOServiceOpen(service, task, 1, ctypes.byref(connection))  # 1: kIOHIDParamConnectType
        iokit.IOObjectRelease(service)
        if error:
            raise OSError(f"IOServiceOpen: {error:#x}")
        self.connection = connection.value

    def get(self) -> bool:
        on = ctypes.c_bool()
        error = self.iokit.IOHIDGetModifierLockState(self.connection, 1, ctypes.byref(on))  # 1: kIOHIDCapsLockState
        if error:
            raise OSError(f"IOHIDGetModifierLockState: {error:#x}")
        return bool(on.value)

    def set(self, on: bool) -> None:
        error = self.iokit.IOHIDSetModifierLockState(self.connection, 1, on)
        if error:
            raise OSError(f"IOHIDSetModifierLockState: {error:#x}")


_iokit: _IOKit | None = None
_iokit_lock = threading.Lock()


def _hid() -> _IOKit:
    global _iokit
    with _iokit_lock:
        if _iokit is None:
            _iokit = _IOKit()
        return _iokit


def caps_lock() -> bool:
    """True if Caps Lock is on."""
    return _hid().get()


def set_caps_lock(on: bool) -> None:
    """Turns Caps Lock on or off (its light too)."""
    _hid().set(on)


_carbon = None


def secure_input() -> bool:
    """True if some program has turned on secure input (a password field): no event tap hears the keys."""
    global _carbon
    if _carbon is None:
        _carbon = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/Carbon.framework/Carbon")
        _carbon.IsSecureEventInputEnabled.restype = ctypes.c_bool
    return bool(_carbon.IsSecureEventInputEnabled())


class Keys:
    """on_key(vk, character): a key that reached the application. on_command(ctrl, shift, vk, alt): a key
    pressed together with the Grillo key. Both called from the tap's thread: they must only queue."""

    # A lock key pressed: on_toggle(vk, on), with how it is after this press. From the tap's thread.
    on_toggle: Callable[[int, bool], None] | None = None
    # Secure input turned on (a password field): the reader hears no keys until it goes off. From the tap's thread.
    on_secure: Callable[[], None] | None = None

    def __init__(self, on_key: Callable[[int, str], None], on_command: Callable[[bool, bool, int, bool], None],
                 also_injected: bool = False, on_quick: Callable[[bool, bool, int, bool], None] | None = None):
        self.on_key, self.on_command, self.on_quick = on_key, on_command, on_quick
        # In web pages: the keys (with Ctrl+Alt, key) that go to the reader instead of the browser, without the
        # Grillo key. Whoever sets it replaces it whole: the tap reads it from another thread.
        self.quick_ones: frozenset[tuple[bool | str, int]] | None = None
        self.also_injected = also_injected  # for tests: it also reacts to keys sent by a program
        self.grillo, self.grillo_name = GRILLO_KEYS[read("keyboard.grillo_key")]
        # The release of a key given as a command (Grillo+V held: speaks to the assistant as long as you hold it).
        self.on_release: Callable[[int], None] | None = None
        self.ready_flag = threading.Event()
        # If set, it receives (vk, character) of every key and the application does not see it.
        self.capture: Callable[[int, str], None] | None = None
        # If set, Esc alone goes here and not to the application; the other keys pass (touchpad mode).
        self.on_esc: Callable[[], None] | None = None
        # The tap was disabled by macOS and is enabled again: on_restored() (it must only queue).
        self.on_restored: Callable[[], None] | None = None
        self._down: set[int] = set()
        self._grillo = 0           # the key code of the Grillo key held down (0: none)
        self._used = False         # a command was given with that key down
        self._swallowed: set[int] = set()
        self._last_stroke = (0, 0.0)
        self._leave = 0            # Grillo keys we are sending ourselves and must pass
        self._secure = False       # secure input on, already said
        self.ok = False            # true when macOS has given us the event tap
        self.seen_ones = 0         # the events the tap has seen
        self._tap = None
        self._loop = None
        self._closed = False
        # The layout is read here (the reader creates Keys on the main thread) and on its change notification,
        # never in the tap: there the key maps with a dict lookup (keymap.plain).
        keymap.follow_layout()
        self._thread = threading.Thread(target=self._run, name="tasti", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        tap = Q.CGEventTapCreate(Q.kCGSessionEventTap, Q.kCGHeadInsertEventTap, Q.kCGEventTapOptionDefault, _MASK,
                                 self._callback, None)
        if tap is None:
            log.error("Event tap not created: Grillo needs the Accessibility and Input Monitoring permissions")
            self.ready_flag.set()
            return
        self._tap, self._loop = tap, CFRunLoopGetCurrent()
        CFRunLoopAddSource(self._loop, Q.CFMachPortCreateRunLoopSource(None, tap, 0), kCFRunLoopDefaultMode)
        Q.CGEventTapEnable(tap, True)
        log.info("Keyboard listening (Grillo key: %s)", self.grillo_name)
        self.ok = True
        self.ready_flag.set()
        try:
            while not self._closed:
                with objc.autorelease_pool():  # this thread never ends: nothing else would free its objects
                    CFRunLoopRunInMode(kCFRunLoopDefaultMode, _CHECK_EVERY, False)
                    if self._closed:
                        break
                    self._check_secure()
                    if not Q.CGEventTapIsEnabled(tap):
                        self._enable_again()  # disabled without telling the callback
        finally:
            Q.CGEventTapEnable(tap, False)
            Q.CFMachPortInvalidate(tap)
            self.ok = False

    def restore(self) -> None:
        """Enables the tap again (macOS disables a tap that answers too slowly)."""
        if self._tap is not None:
            Q.CGEventTapEnable(self._tap, True)

    def forget_held(self) -> None:
        """The tap was deaf for a while (disabled, or secure input): the release of a key held then went by unheard.
        Without this the Grillo key would stay down for ever and every key typed would be a lost command, or the V of
        Grillo+V (the assistant keeps listening). On the tap's thread."""
        self._grillo, self._used = 0, False
        self._down = set()
        swallowed, self._swallowed = self._swallowed, set()
        if self.on_release:
            for vk in swallowed:
                self.on_release(vk)

    def _enable_again(self) -> None:
        self.restore()
        self.forget_held()
        log.warning("Event tap enabled again")
        if self.on_restored:
            self.on_restored()

    def close(self) -> None:
        self._closed = True
        if self._loop is not None:
            CFRunLoopStop(self._loop)

    def change_key(self, which_one: str) -> None:
        """The Grillo key changed in the settings: valid from the next key."""
        self.grillo, self.grillo_name = GRILLO_KEYS[which_one]
        self._grillo = 0

    def _check_secure(self) -> None:
        """Says once that secure input is on; again only after it has gone off. When it comes on the keys held are
        forgotten: their releases are not heard. Not when it goes off: this is noticed late, and a key held by then
        was pressed after it."""
        try:
            on = secure_input()
        except Exception:
            log.exception("Secure input not readable")
            return
        if on and not self._secure:
            self.forget_held()
            if self.on_secure:
                self.on_secure()
        self._secure = on

    def _callback(self, proxy, kind, event, refcon):
        if kind in _DISABLED:
            self._enable_again()
            return event
        self.seen_ones += 1
        try:
            keycode = Q.CGEventGetIntegerValueField(event, Q.kCGKeyboardEventKeycode)
            flags = Q.CGEventGetFlags(event)
            # A key from the keyboard comes from the HID system and from no process; one posted by a program does not.
            injected = (Q.CGEventGetIntegerValueField(event, Q.kCGEventSourceStateID)
                        != Q.kCGEventSourceStateHIDSystemState
                        or Q.CGEventGetIntegerValueField(event, Q.kCGEventSourceUnixProcessID) != 0)
            if kind == Q.kCGEventFlagsChanged:
                self._flags_changed(keycode, flags, injected)
                return event  # a modifier is never swallowed: the app must know it is up or down
            down = kind == Q.kCGEventKeyDown
            again = down and bool(Q.CGEventGetIntegerValueField(event, Q.kCGKeyboardEventAutorepeat))
            if self._key(down, keycode, flags, keymap.character(event), injected=injected, fresh=down and not again):
                return None  # eaten: it does not reach the application
        except Exception:
            log.exception("Error in the event tap")
        return event

    def _flags_changed(self, keycode: int, flags: int, injected: bool) -> None:
        """A modifier went down or up, or Caps Lock (not remapped) changed its lock."""
        if keycode == _CAPS_LOCK:
            self._key(True, keycode, flags, "", injected=injected)
            self._key(False, keycode, flags, "", injected=injected)
            return
        kind_flag, key_flag = _MODIFIERS.get(keycode, (0, 0))
        if not kind_flag:
            return  # fn, or a key we do not know
        down = bool(flags & key_flag) if flags & _DEVICE_FLAGS else bool(flags & kind_flag)
        self._key(down, keycode, flags, "", injected=injected)

    def _key(self, down: bool, keycode: int, flags: int, character: str, injected: bool = False,
             fresh: bool = False) -> bool:
        """The rules of grillo.keys.Keys._key on a Mac key. True: swallowed. fresh: macOS says it is not the repeat of
        a key held (it may be down for us: in a password field its release is not heard)."""
        vk = keymap.of_key(keycode)
        if vk is None:
            return False
        if injected:
            if vk in self.grillo and self._leave:
                self._leave -= 1
                return False
            if not self.also_injected:
                return False  # what Grillo types by itself must not be read nor interrupt the voice
        ctrl, shift = bool(flags & Q.kCGEventFlagMaskControl), bool(flags & Q.kCGEventFlagMaskShift)
        alt, cmd = bool(flags & Q.kCGEventFlagMaskAlternate), bool(flags & Q.kCGEventFlagMaskCommand)
        if vk in self.grillo and keycode != _CAPS_LOCK:  # Caps Lock not remapped cannot be swallowed
            if down:
                if not self._grillo:
                    self._grillo, self._used = keycode, False
            elif keycode == self._grillo:
                self._grillo = 0
                if not self._used:
                    self._stroke(keycode, vk)
            return True
        if not down:
            self._down.discard(vk)
            if vk in self._swallowed:
                self._swallowed.discard(vk)
                if self.on_release:
                    self.on_release(vk)
                return True
            return False
        if fresh:
            self._down.discard(vk)
            self._swallowed.discard(vk)
        repeated = vk in self._down
        self._down.add(vk)
        modifier = vk in CTRL | SHIFT | ALT | WIN
        if self.capture and not self._grillo:
            if modifier:
                return False
            self._swallowed.add(vk)
            self.capture(vk, self._character(character, ctrl, cmd))
            return True
        if self._grillo:
            if vk in CTRL | SHIFT | ALT:
                return False  # the modifiers pass: they are needed to compose the command
            self._used = True
            self._swallowed.add(vk)
            if not repeated:
                self.on_command(ctrl, shift, vk, alt)
            return True
        if vk == _ESC and self.on_esc and not (ctrl or shift or alt or cmd):
            self._swallowed.add(vk)
            self.on_esc()
            return True
        quick_ones = self.quick_ones
        if quick_ones and self.on_quick and not modifier and not cmd:
            taken = quick_match(quick_ones, ctrl, alt, shift, vk, mac=True)
            if taken is not None:  # Ctrl or Option alone are shortcuts of the browser
                held = repeated and vk in self._swallowed
                self._swallowed.add(vk)
                if not (held and vk in _ONCE):
                    self.on_quick(taken[0], shift, vk, taken[1])
                return True
        if repeated and vk in self._swallowed:
            return True  # its press was not for the app: nor are its repeats, whoever has the keys now
        self.on_key(vk, "" if modifier else self._character(character, ctrl, cmd))
        # Num Lock and Scroll Lock have no lock state on the Mac: only Caps Lock gives on_toggle.
        if keycode == _CAPS_LOCK and self.on_toggle:
            self.on_toggle(_CAPS, bool(flags & Q.kCGEventFlagMaskAlphaShift))  # the flags have the new state
        return False

    @staticmethod
    def _character(character: str, ctrl: bool, cmd: bool) -> str:
        """The character the key types, if it types one: with Ctrl or Command it is a shortcut. Option is like
        AltGr on Windows: it types symbols."""
        return "" if ctrl or cmd or not character.isprintable() else character

    def _stroke(self, keycode: int, vk: int) -> None:
        """Grillo key pressed alone: at the second close press it does what it would do on its own."""
        before, when = self._last_stroke
        now = time.monotonic()
        if before != keycode or now - when >= DOUBLE:
            self._last_stroke = (keycode, now)
            return
        self._last_stroke = (0, 0.0)
        if vk == _CAPS:
            try:
                on = not caps_lock()
                set_caps_lock(on)
            except Exception:
                log.exception("Caps Lock not changed")
                return
            if self.on_toggle:
                self.on_toggle(_CAPS, on)
            return
        self._leave += 2
        source = Q.CGEventSourceCreate(Q.kCGEventSourceStatePrivate)  # not the HID system's: seen as injected
        for pressed in (True, False):
            e = Q.CGEventCreateKeyboardEvent(source, keycode, pressed)
            Q.CGEventSetFlags(e, 0)
            Q.CGEventPost(Q.kCGHIDEventTap, e)
