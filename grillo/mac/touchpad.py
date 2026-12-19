# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The rotor on the trackpad on macOS (Grillo+Shift+T): the same shape as grillo/touchpad.py on Windows.

While it is on:
- MultitouchSupport (a private framework, through ctypes) gives the fingers of every trackpad: the Touch Bar, which
  is a multitouch device too, is left out. Its callback runs on a thread of the framework and only enqueues;
- the pointer is detached from the mouse (CGAssociateMouseAndMouseCursorPosition) and an event tap, in a thread of
  its own with its run loop, discards moves, drags, clicks and the wheel. Never the gesture events nor the keys:
  the system gestures with three and four fingers (Mission Control, the desktops) stay with macOS.

Setting `active` to False lets everything pass and reattaches the pointer at once, from any thread (Esc and
Grillo+Shift+T do it from the keys thread, even if the reader's thread is stuck). If the process dies, macOS
reattaches the pointer by itself (tried on 2026-12-19).

The layout of a finger (96 bytes, as in OpenMultitouchSupport): frame int @0, timestamp double @8, identifier int @16,
state int @20, finger and hand @24 @28, normalized x, y floats @32 (y upwards), then speed, size, angle, ellipse,
millimetres and density. States 3 (lands) and 4 (touching) are a finger on the trackpad; the others are not.
"""

import ctypes
import logging
import struct
import threading
import time
import weakref
from typing import Callable

from ..gestures import Fingers
from ..i18n import _

log = logging.getLogger("grillo.mac.touchpad")

_MT_PATH = "/System/Library/PrivateFrameworks/MultitouchSupport.framework/MultitouchSupport"
_CF_PATH = "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"

FINGER_SIZE = 96
_FINGER = struct.Struct("<16xii8xff")  # identifier @16, state @20, x @32, y @36
TOUCHING = (3, 4)
TOUCH_BAR = 176      # MTDeviceGetFamilyID of the Touch Bar: not a trackpad
_MAX_FINGERS = 32    # a frame with more is not believed
_WAIT = 5.0          # seconds that turn_on() waits for the thread
_SLICE = 0.5         # seconds of each turn of the tap's run loop: it checks whether it must stop

# MTContactCallbackFunction(device, fingers, count, timestamp, frame)
_MT_CB = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_double, ctypes.c_int)


def parse_fingers(raw: bytes, count: int) -> Fingers:
    """The fingers on the trackpad in `count` structures of 96 bytes: id -> (x, y), normalized, y downwards as
    gestures.py wants. Lifting, hovering and values outside 0..1 are left out."""
    fingers: Fingers = {}
    for k in range(min(count, len(raw) // FINGER_SIZE)):
        ident, state, x, y = _FINGER.unpack_from(raw, k * FINGER_SIZE)
        if state in TOUCHING and 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0:
            fingers[ident] = (x, 1.0 - y)
    return fingers


# --- the libraries -------------------------------------------------------------------------------

_libs: tuple | None = None
_libs_lock = threading.Lock()


def _load() -> tuple:
    """MultitouchSupport and CoreFoundation through ctypes, loaded once. OSError if they do not load."""
    global _libs
    with _libs_lock:
        if _libs is None:
            mt = ctypes.CDLL(_MT_PATH)
            cf = ctypes.CDLL(_CF_PATH)
            mt.MTDeviceCreateList.restype = ctypes.c_void_p
            mt.MTDeviceCreateList.argtypes = []
            mt.MTRegisterContactFrameCallback.argtypes = [ctypes.c_void_p, _MT_CB]
            mt.MTUnregisterContactFrameCallback.argtypes = [ctypes.c_void_p, _MT_CB]
            mt.MTDeviceStart.argtypes = [ctypes.c_void_p, ctypes.c_int]
            mt.MTDeviceStop.argtypes = [ctypes.c_void_p]
            mt.MTDeviceGetFamilyID.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
            cf.CFArrayGetCount.argtypes = [ctypes.c_void_p]
            cf.CFArrayGetCount.restype = ctypes.c_long
            cf.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]
            cf.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
            _libs = (mt, cf)
        return _libs


def _device_list() -> list[tuple[int, int]]:
    """The multitouch devices: (device, family). The list is not released: the devices live in it, and it is asked
    for only when the mode turns on."""
    mt, cf = _load()
    devices = mt.MTDeviceCreateList()
    found = []
    for i in range(cf.CFArrayGetCount(devices) if devices else 0):
        dev = cf.CFArrayGetValueAtIndex(devices, i)
        family = ctypes.c_int(-1)
        mt.MTDeviceGetFamilyID(dev, ctypes.byref(family))
        found.append((dev, family.value))
    return found


def _trackpads(devices: list[tuple[int, int]]) -> list[int]:
    return [dev for dev, family in devices if dev and family != TOUCH_BAR]


def available() -> str:
    """"" if the rotor on the trackpad can be used, otherwise the sentence that says why not."""
    try:
        devices = _device_list()
    except Exception as e:
        log.warning("MultitouchSupport does not answer: %s", type(e).__name__)
        return _("The rotor on the trackpad is not available on this Mac")
    if not _trackpads(devices):
        return _("No trackpad: use the rotor from the keyboard")
    return ""


_Q = None
_quartz_lock = threading.Lock()
# PyObjC loads a function the first time it is asked for, not safely between threads (see mac.load_now).
# The constants too: the tap's thread reads them first.
_QUARTZ_NAMES = ("CGAssociateMouseAndMouseCursorPosition CGEventTapCreate CGEventTapEnable CFMachPortInvalidate "
                 "CGEventGetIntegerValueField CFMachPortCreateRunLoopSource CFRunLoopGetCurrent CFRunLoopAddSource "
                 "CFRunLoopRunInMode CFRunLoopStop kCGEventTapDisabledByTimeout kCGEventTapDisabledByUserInput "
                 "kCGEventSourceStateID kCGEventSourceStateHIDSystemState kCGEventSourceUnixProcessID kCGHIDEventTap "
                 "kCGHeadInsertEventTap kCGEventTapOptionDefault kCFRunLoopCommonModes kCFRunLoopDefaultMode "
                 "kCFRunLoopRunFinished")


def _quartz():
    global _Q
    with _quartz_lock:
        if _Q is None:
            import Quartz

            from . import load_now

            load_now(Quartz, _QUARTZ_NAMES)
            _Q = Quartz
        return _Q


def _associate(attached: bool) -> None:
    """Attaches (True) or detaches (False) the pointer from the mouse. Never raises."""
    try:
        _quartz().CGAssociateMouseAndMouseCursorPosition(attached)
    except Exception as e:
        log.warning("The pointer was not %s: %s", "attached" if attached else "detached", type(e).__name__)


def _swallowed() -> frozenset[int]:
    """The events the tap discards: the mouse and the wheel. No gesture event (types 29-32) and no key."""
    Q = _quartz()
    return frozenset((Q.kCGEventMouseMoved, Q.kCGEventLeftMouseDown, Q.kCGEventLeftMouseUp, Q.kCGEventRightMouseDown,
                      Q.kCGEventRightMouseUp, Q.kCGEventOtherMouseDown, Q.kCGEventOtherMouseUp,
                      Q.kCGEventLeftMouseDragged, Q.kCGEventRightMouseDragged, Q.kCGEventOtherMouseDragged,
                      Q.kCGEventScrollWheel))


def _injected(event) -> bool:
    """The event was posted by a program (Grillo itself clicks: review, object_activate), as in mac/keys.py: one from
    the trackpad or the mouse comes from the HID system and from no process."""
    return (_Q.CGEventGetIntegerValueField(event, _Q.kCGEventSourceStateID) != _Q.kCGEventSourceStateHIDSystemState
            or _Q.CGEventGetIntegerValueField(event, _Q.kCGEventSourceUnixProcessID) != 0)


def _mask() -> int:
    mask = 0
    for typ in _swallowed():
        mask |= 1 << typ
    return mask


# One callback for MultitouchSupport, never freed: if unregistering it fails, the framework may still call it after the
# mode is gone, and a freed ctypes callback would crash the process. It passes the frames to the modes still alive.
_modes: "weakref.WeakSet[Touchpad]" = weakref.WeakSet()
_modes_lock = threading.Lock()


def _contact_frame(dev, data, count, timestamp, frame) -> int:
    try:
        with _modes_lock:
            modes = list(_modes)
        for mode in modes:
            mode._contact_frame(dev, data, count, timestamp, frame)
    except Exception:
        pass  # never raise into the framework
    return 0


_CALLBACK = _MT_CB(_contact_frame)


# --- the mode ------------------------------------------------------------------------------------

class Touchpad:
    """on_fingers(fingers, t): a frame of fingers (t: time.perf_counter), {} when no finger touches any more.
    on_crash(): the mode ended by itself (error); the pointer is already attached again.
    Both are called from threads that are not the reader's: they must only enqueue."""

    def __init__(self, on_fingers: Callable[[Fingers, float], None], on_crash: Callable[[], None] | None = None):
        self.on_fingers, self.on_crash = on_fingers, on_crash
        self._active = False
        self._lock = threading.Lock()
        self._devices: list[int] = []
        self._frames: dict[int, Fingers] = {}  # the last fingers of each trackpad
        self._sent_empty = True                  # the last frame sent was empty: the next empty one is not sent
        self._thread: threading.Thread | None = None
        self._loop = None                        # the run loop of the tap's thread
        self._tap = None
        self._swallow: frozenset[int] = frozenset()
        self._ready = threading.Event()
        self._error: str | None = None
        self._stopped = False                    # turn_off() called: the end of the thread is not a crash
        self._crashed = False
        self._callback = _CALLBACK  # module-level: it outlives the mode (MultitouchSupport may call it back)
        with _modes_lock:
            _modes.add(self)

    @property
    def active(self) -> bool:
        return self._active

    @active.setter
    def active(self, value: bool) -> None:
        """False from any thread: the tap lets everything pass and the pointer is attached again, at once."""
        self._active = bool(value)
        if not value:
            _associate(True)

    def turn_on(self) -> None:
        """Starts the trackpads, the tap and detaches the pointer. OSError if something does not start: in that case
        everything is already as it was before."""
        if self._active:
            return
        Q = _quartz()  # loaded here, before the other threads ask for it
        self._swallow = _swallowed()
        self._stopped, self._error, self._crashed, self._sent_empty = False, None, False, True
        self._ready.clear()
        self._thread = threading.Thread(target=self._run, args=(Q,), name="touchpad", daemon=True)
        self._thread.start()
        if not self._ready.wait(_WAIT) or self._error:
            error = self._error or "the trackpad thread does not answer"
            self.turn_off()
            raise OSError(error)
        log.info("Trackpad mode on: %d trackpad(s)", len(self._devices))

    def turn_off(self) -> None:
        """Stops the trackpads and the tap and attaches the pointer. It can be called more than once, from any
        thread, and never raises."""
        try:
            self._stopped = True
            self.active = False
            th, self._thread = self._thread, None
            loop, self._loop = self._loop, None
            if loop is not None:
                _quartz().CFRunLoopStop(loop)
            if th is not None and th.is_alive() and th is not threading.current_thread():
                th.join(2)
            self._stop_devices()
            self._close_tap()
        except Exception:
            log.exception("Error turning the trackpad mode off")

    # --- the tap's thread ---

    def _run(self, Q) -> None:
        started = False
        try:
            trackpads = _trackpads(_device_list())
            if not trackpads:
                self._error = "no trackpad"
                return
            mt = _load()[0]
            for dev in trackpads:
                mt.MTRegisterContactFrameCallback(dev, self._callback)
                with self._lock:
                    self._devices.append(dev)
                mt.MTDeviceStart(dev, 0)
            tap = Q.CGEventTapCreate(Q.kCGHIDEventTap, Q.kCGHeadInsertEventTap, Q.kCGEventTapOptionDefault, _mask(),
                                     self._on_event, None)
            if tap is None:
                self._error = "event tap not created"
                return
            self._tap = tap
            loop = Q.CFRunLoopGetCurrent()
            Q.CFRunLoopAddSource(loop, Q.CFMachPortCreateRunLoopSource(None, tap, 0), Q.kCFRunLoopCommonModes)
            Q.CGEventTapEnable(tap, True)
            if self._stopped:
                return  # turn_on() stopped waiting and has already turned off: the pointer must not be detached
            self._loop = loop
            _associate(False)
            started = self._active = True
            self._ready.set()
            while not self._stopped:
                if Q.CFRunLoopRunInMode(Q.kCFRunLoopDefaultMode, _SLICE, False) == Q.kCFRunLoopRunFinished:
                    raise OSError("the tap's run loop has nothing left to run")
        except Exception:
            log.exception("Error in the trackpad thread")
            self._error = self._error or "error in the trackpad thread"
        finally:
            self.active = False
            self._stop_devices()
            self._close_tap()
            self._ready.set()
            if started and not self._stopped:
                log.error("The trackpad thread stopped by itself: back to the normal trackpad")
                self._report_crash()

    def _on_event(self, proxy, typ, event, refcon):
        # Every mouse movement passes through here: no log, only the flag and where the event comes from.
        try:
            if typ in (_Q.kCGEventTapDisabledByTimeout, _Q.kCGEventTapDisabledByUserInput):
                tap = self._tap
                if self._active and tap is not None:
                    _Q.CGEventTapEnable(tap, True)
                return event
            if self._active and typ in self._swallow and not _injected(event):
                return None
        except Exception:
            pass  # never raise into the system: the event passes
        return event

    def _close_tap(self) -> None:
        with self._lock:
            tap, self._tap = self._tap, None
        if tap is None:
            return
        try:
            Q = _quartz()
            Q.CGEventTapEnable(tap, False)
            Q.CFMachPortInvalidate(tap)
        except Exception as e:
            log.warning("The event tap was not closed: %s", type(e).__name__)

    # --- MultitouchSupport ---

    def _contact_frame(self, dev, data, count, timestamp, frame) -> int:
        """A frame of a trackpad, on a thread of the framework: only reads and enqueues. Never raises."""
        try:
            if not self._active:
                return 0
            n = max(0, min(count, _MAX_FINGERS))
            fingers = parse_fingers(ctypes.string_at(data, n * FINGER_SIZE), n) if n and data else {}
            with self._lock:
                if dev not in self._devices:
                    return 0
                self._frames[dev] = fingers
                # The trackpad's place times 1000 plus the finger's: the identifiers of more trackpads apart, and the
                # same from the first frame, also when the second trackpad sends before the first.
                merged = {self._devices.index(d) * 1000 + i: p for d, f in self._frames.items() for i, p in f.items()}
                if not merged and self._sent_empty:
                    return 0
                self._sent_empty = not merged
            self.on_fingers(merged, time.perf_counter())
        except Exception:
            log.exception("Error reading a frame of the trackpad")
            self._report_crash()
        return 0

    def _stop_devices(self) -> None:
        with self._lock:
            devices, self._devices = self._devices, []
            self._frames.clear()
        if not devices:
            return
        try:
            mt = _load()[0]
        except Exception as e:
            log.warning("MultitouchSupport is gone: %s", type(e).__name__)
            return
        for dev in devices:
            try:
                mt.MTUnregisterContactFrameCallback(dev, self._callback)
            except Exception as e:
                log.warning("MTUnregisterContactFrameCallback failed: %s", type(e).__name__)
            try:
                mt.MTDeviceStop(dev)
            except Exception as e:
                log.warning("MTDeviceStop failed: %s", type(e).__name__)

    def _report_crash(self) -> None:
        with self._lock:
            if self._crashed or self._stopped:
                return
            self._crashed = True
        self.active = False
        if self.on_crash:
            self.on_crash()
