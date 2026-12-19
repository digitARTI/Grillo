# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The screen reader's global keyboard: the "Grillo key" and the echo of what is typed.

As in NVDA, Ins and Caps Lock act as a modifier: held together with another key they
give the reader a command, and those keys do not reach the application. Pressed twice
in a row they do their normal job. A low-level keyboard hook is needed: RegisterHotKey
does not allow a modifier of its own nor hearing all the keys.

The hook must return in a few milliseconds (Windows detaches it if it is slow): here we only decide
whether the key is for Grillo, the rest is done elsewhere.
"""

import ctypes
import logging
import sys
import threading
import time
from collections.abc import Mapping
from ctypes import wintypes
from typing import Callable

from . import key_guard
from .i18n import _, current_language
from .settings import read

log = logging.getLogger("grillo.keys")

WINDOWS = sys.platform == "win32"

# On macOS these Windows libraries do not exist: the functions that use them are not called there.
user32 = ctypes.WinDLL("user32", use_last_error=True) if WINDOWS else None
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True) if WINDOWS else None
HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM) if WINDOWS else None


class _KBD(ctypes.Structure):
    _fields_ = [("vk", wintypes.DWORD), ("scan", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_void_p)]


if WINDOWS:
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, ctypes.c_void_p, wintypes.DWORD]
    user32.SetWindowsHookExW.restype = ctypes.c_void_p
    user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    user32.CallNextHookEx.restype = ctypes.c_ssize_t
    user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
    user32.GetKeyboardLayout.restype = ctypes.c_void_p
    user32.ToUnicodeEx.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.LPWSTR, ctypes.c_int,
                                   wintypes.UINT, ctypes.c_void_p]
    kernel32.GetModuleHandleW.restype = ctypes.c_void_p
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]

_DOWN = (0x0100, 0x0104)  # WM_KEYDOWN, WM_SYSKEYDOWN
_REINSTALL = 0x8001        # WM_APP + 1: to the hook's thread, "put the hook back"
# The hook is considered detached if in the last two guard checks (one per second) the keyboard,
# seen with raw input, sent at least MINIMUM events (a key pressed and released makes two) and the hook
# none. Over two seconds, a key straddling two checks is not enough to get it wrong.
# It is put back at most once every RESTORE_EVERY seconds.
MINIMUM, RESTORE_EVERY = 3, 10.0
_INJECTED = 0x10            # key sent by a program (also by Grillo when it types)


class TablePerLanguage(Mapping):
    """A table of texts said aloud, built at the time of use in Grillo's language: build() calls
    _(), and the result is kept per language. This way a module-level table does not fix the language
    at import (it is chosen later, from the settings)."""

    def __init__(self, build: Callable[[], dict]):
        self._build = build
        self._per_language: dict[str, dict] = {}

    def _data(self) -> dict:
        language = current_language()
        if language not in self._per_language:
            self._per_language[language] = self._build()
        return self._per_language[language]

    def __getitem__(self, key):
        return self._data()[key]

    def __iter__(self):
        return iter(self._data())

    def __len__(self) -> int:
        return len(self._data())


def _grillo_keys() -> dict:
    return {"both": ((0x2D, 0x14), _("Insert or Caps Lock")), "insert": ((0x2D,), _("Insert")),
            "capslock": ((0x14,), _("Caps Lock")),
            # Two keys that NVDA, JAWS and Narrator do not use: for whoever wants to keep them on together with Grillo.
            "applications": ((0x5D,), _("the Applications key")), "scrolllock": ((0x91,), _("Scroll Lock"))}


# The Grillo key (keyboard.grillo_key in the settings) -> (keys, how they are said aloud)
GRILLO_KEYS = TablePerLanguage(_grillo_keys)
CTRL, SHIFT, ALT, WIN = {0x11, 0xA2, 0xA3}, {0x10, 0xA0, 0xA1}, {0x12, 0xA4, 0xA5}, {0x5B, 0x5C}
_ALTGR = 0xA5
_ESC = 0x1B
_NEUTRAL = 0xFF           # a code that is no key: sends Alt to nothing (see Keys._key)
DOUBLE = 0.5             # seconds within which the second press of the Grillo key lets it through
TOGGLES = {0x14, 0x90, 0x91}  # Caps Lock, Num Lock, Scroll Lock: each press turns them on or off

# Names of the keys used in the commands (see reader.COMMANDS).
VK = {"tab": 0x09, "invio": 0x0D, "esc": 0x1B, "spazio": 0x20, "pagsu": 0x21, "paggiu": 0x22, "fine": 0x23,
      "inizio": 0x24, "sinistra": 0x25, "su": 0x26, "destra": 0x27, "giu": 0x28, "canc": 0x2E, "f1": 0x70, "f3": 0x72,
      "f5": 0x74,
      "f12": 0x7B,
      **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}


def quick_match(quick_ones, ctrl: bool, alt: bool, shift: bool, vk: int, mac: bool) -> tuple[bool, bool] | None:
    """Whether a key goes to the reader inside a page: (with Ctrl+Alt, by word), or None if it goes to the program.
    Ctrl or Alt alone are shortcuts of the browser, and Shift with an arrow selects: those pass."""
    if ctrl == alt and (ctrl, vk) in quick_ones:
        return ctrl, False
    if shift:
        return None
    if not (ctrl or alt) and ("bare", vk) in quick_ones:
        return False, False
    word_key = (alt and not ctrl) if mac else (ctrl and not alt)  # Option+arrow on the Mac, Ctrl+arrow on Windows
    if word_key and ("word", vk) in quick_ones:
        return False, True
    return None


class Keys:
    """on_key(vk, character): a key that reached the application. on_command(ctrl, shift, vk, alt):
    a key pressed together with the Grillo key. Both called from the hook's thread: they must
    only queue."""

    # A lock key pressed (TOGGLES): on_toggle(vk, on), with how it will be after this press. From the hook's thread.
    on_toggle: Callable[[int, bool], None] | None = None

    def __init__(self, on_key: Callable[[int, str], None], on_command: Callable[[bool, bool, int, bool], None],
                 also_injected: bool = False, on_quick: Callable[[bool, bool, int, bool], None] | None = None):
        self.on_key, self.on_command, self.on_quick = on_key, on_command, on_quick
        # In web pages: the keys (with Ctrl+Alt, key) that go to the reader instead of the browser,
        # without the Grillo key. Whoever sets it replaces it whole: the hook reads it from another thread.
        self.quick_ones: frozenset[tuple[bool | str, int]] | None = None
        self.also_injected = also_injected  # for tests: it also reacts to keys sent by a program
        self.grillo, self.grillo_name = GRILLO_KEYS[read("keyboard.grillo_key")]
        # The release of a key given as a command (Grillo+V held: speaks to the assistant as long as you hold it).
        self.on_release: Callable[[int], None] | None = None
        self.ready_flag = threading.Event()
        # If set, it receives (vk, character) of every key and the application does not see it: used
        # to type something to the reader (the text to search for) without typing it into the document.
        self.capture: Callable[[int, str], None] | None = None
        # If set, Esc alone goes here and not to the application; the other keys pass (touchpad mode).
        self.on_esc: Callable[[], None] | None = None
        self._down: set[int] = set()
        self._grillo = 0           # the Grillo key held down (0: none)
        self._used = False        # a command was given with that key down
        self._swallowed: set[int] = set()
        self._last_stroke = (0, 0.0)
        self._leave = 0           # Grillo keys we are sending ourselves and must pass
        self.ok = False            # true when Windows has given us the keyboard hook
        # Windows silently detaches a hook that answers too slowly (LowLevelHooksTimeout): from then on
        # Grillo would no longer hear the keys. on_restored() when the guard has put it back and it works.
        self.on_restored: Callable[[], None] | None = None
        self.seen_ones = 0             # the events the hook has seen (the guard counts them)
        self._reinstalled_at = 0.0      # when the guard last put it back
        self._to_say = False      # put back: said at the first key the hook sees again
        self._thread = threading.Thread(target=self._run, name="tasti", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        self._proc = HOOKPROC(self._hook)  # kept alive: Windows calls it back
        self._h = self._install_hook()
        if not self._h:
            log.error("Keyboard hook not installed (error %d)", ctypes.get_last_error())
            self.ready_flag.set()
            return
        log.info("Keyboard listening (Grillo key: %s)", self.grillo_name)
        self.ok = True
        self.ready_flag.set()
        key_guard.start(self)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == _REINSTALL:  # from the guard: the hook must be put back, from this thread
                user32.UnhookWindowsHookEx(self._h)  # if Windows has already removed it, it does nothing
                new = self._install_hook()
                if new:
                    self._h, self._to_say = new, True
                    log.warning("Keyboard hook reinstalled")
                else:
                    log.error("Keyboard hook not reinstalled (error %d)", ctypes.get_last_error())
        user32.UnhookWindowsHookEx(self._h)

    def _install_hook(self):
        return user32.SetWindowsHookExW(13, self._proc, kernel32.GetModuleHandleW(None), 0)  # WH_KEYBOARD_LL

    def restore(self) -> None:
        """Puts the hook back (done by its thread, which is the one that receives the keys)."""
        self._reinstalled_at = time.monotonic()
        user32.PostThreadMessageW(self._thread.ident, _REINSTALL, 0, 0)

    def detached(self, raw_count: int, seen_ones: int, now: float) -> bool:
        """True if in a control window the keyboard sent raw events (from raw input) and the
        hook saw none. It says nothing about the foreground: see key_guard."""
        return self.ok and raw_count >= MINIMUM and seen_ones == 0 and now - self._reinstalled_at >= RESTORE_EVERY

    def close(self) -> None:
        user32.PostThreadMessageW(self._thread.ident, 0x0012, 0, 0)  # WM_QUIT

    def change_key(self, which_one: str) -> None:
        """The Grillo key changed in the settings: valid from the next key."""
        self.grillo, self.grillo_name = GRILLO_KEYS[which_one]
        self._grillo = 0

    def forget_held(self) -> None:
        """Windows is changing desktop (Win+L, Ctrl+Alt+Del, a UAC prompt): the releases of the keys held now go there.
        Without this Ctrl would stay down for ever (no echo), or the Grillo key (every letter a command), or the V of
        Grillo+V (the assistant keeps listening). From the guard's thread: the sets are replaced, not emptied, so the
        hook never sees one change under it."""
        self._grillo, self._used = 0, False
        self._down = set()
        swallowed, self._swallowed = self._swallowed, set()
        if self.on_release:
            for vk in swallowed:
                self.on_release(vk)  # it must only queue, like the others

    def _hook(self, code: int, wparam: int, lparam: int) -> int:
        self.seen_ones += 1
        if self._to_say:
            self._to_say = False
            if self.on_restored:
                self.on_restored()  # it must only queue, like the others
        try:
            if code == 0 and self._key(wparam in _DOWN, ctypes.cast(lparam, ctypes.POINTER(_KBD)).contents):
                return 1  # eaten: it does not reach the application
        except Exception:
            log.exception("Error in the keyboard hook")
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _key(self, down: bool, k: _KBD) -> bool:
        vk = k.vk
        if k.flags & _INJECTED:
            if vk in self.grillo and self._leave:
                self._leave -= 1
                return False
            if not self.also_injected:
                return False  # what Grillo types by itself must not be read nor interrupt the voice
        if vk in self.grillo:
            if down:
                if not self._grillo:
                    self._grillo, self._used = vk, False
            elif vk == self._grillo:
                self._grillo = 0
                if not self._used:
                    self._stroke(vk)
            return True
        if k.flags & _INJECTED and vk == _NEUTRAL:
            return False  # the neutral key we send (see below): it is nobody's
        if not down:
            self._down.discard(vk)
            if vk in self._swallowed:
                self._swallowed.discard(vk)
                if self.on_release:
                    self.on_release(vk)
                return True
            return False
        repeated = vk in self._down
        self._down.add(vk)
        if self.capture and not self._grillo:
            if vk in CTRL | SHIFT | ALT | WIN:
                return False
            self._swallowed.add(vk)
            self.capture(vk, self._character(vk, k.scan))
            return True
        if self._grillo:
            if vk in CTRL | SHIFT | ALT:
                return False  # the modifiers pass: they are needed to compose the command
            self._used = True
            self._swallowed.add(vk)
            alt = bool(self._down & ALT)
            if not repeated:
                if alt:
                    # Alt held: the application saw it go down and will not see this key, so on release it
                    # would open the menu bar. A key that does nothing, now that Alt is still down,
                    # prevents it (the same trick as NVDA). On release it would be too late: what the hook sends
                    # arrives after the current event, that is, after Alt up.
                    user32.keybd_event(_NEUTRAL, 0, 0, 0)
                    user32.keybd_event(_NEUTRAL, 0, 2, 0)
                self.on_command(bool(self._down & CTRL), bool(self._down & SHIFT), vk, alt)
            return True
        if vk == _ESC and self.on_esc and not self._down & (CTRL | SHIFT | ALT | WIN):
            self._swallowed.add(vk)
            self.on_esc()
            return True
        quick_ones = self.quick_ones
        if quick_ones and self.on_quick and vk not in CTRL | SHIFT | ALT | WIN and not self._down & WIN:
            ctrl, alt, shift = bool(self._down & CTRL), bool(self._down & ALT), bool(self._down & SHIFT)
            taken = quick_match(quick_ones, ctrl, alt, shift, vk, mac=False)
            if taken is not None:  # Ctrl or Alt alone are browser shortcuts
                self._swallowed.add(vk)
                self.on_quick(taken[0], shift, vk, taken[1])
                return True
        self.on_key(vk, "" if vk in CTRL | SHIFT | ALT | WIN else self._character(vk, k.scan))
        if vk in TOGGLES and not repeated:
            self._toggled(vk)
        return False

    def _toggled(self, vk: int) -> None:
        """A lock key goes down: the hook runs before Windows changes its state, so it will be the opposite."""
        if self.on_toggle:
            self.on_toggle(vk, not (user32.GetKeyState(vk) & 1))

    def _stroke(self, vk: int) -> None:
        """Grillo key pressed alone: at the second close press it does what it would do on its own."""
        before, when = self._last_stroke
        now = time.monotonic()
        if before == vk and now - when < DOUBLE:
            self._last_stroke = (0, 0.0)
            self._leave += 2
            if vk in TOGGLES:
                self._toggled(vk)   # Caps Lock or Scroll Lock as the Grillo key: it changes now
            user32.keybd_event(vk, 0, 0, 0)
            user32.keybd_event(vk, 0, 2, 0)
        else:
            self._last_stroke = (vk, now)

    def _character(self, vk: int, scan: int) -> str:
        """The character this key types, if it types one (with Ctrl or Alt it is a shortcut)."""
        altgr = _ALTGR in self._down
        if (self._down & (CTRL | ALT | WIN)) and not altgr:
            return ""
        state = (ctypes.c_ubyte * 256)()
        if self._down & SHIFT:
            state[0x10] = 0x80
        if user32.GetKeyState(0x14) & 1:
            state[0x14] = 1
        if altgr:
            state[0x11] = state[0x12] = 0x80
        buf = ctypes.create_unicode_buffer(8)
        window = user32.GetForegroundWindow()
        layout = user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(window, None))
        # 4: do not touch the keyboard state, otherwise dead accents break
        n = user32.ToUnicodeEx(vk, scan, state, buf, 8, 4, layout)
        return buf.value[:n] if n > 0 and buf.value[:n].isprintable() else ""
