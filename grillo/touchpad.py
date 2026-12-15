# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Touchpad mode: fingers on the precision touchpad become rotor gestures (gestures.py).

While it is on:
- the Windows touchpad gestures (tap, tap and drag, two-finger tap, scroll, zoom)
  are turned off with SPI_SETTOUCHPADPARAMETERS, because Chrome and Edge read them without going through the
  mouse. How they were before is also kept in %APPDATA%\\Grillo\\touchpad_ripristino.json: if Grillo falls,
  at the next start of the reader reset_if_needed() puts them back;
- a low-level mouse hook discards moves, clicks and wheel (of the touchpad and of the mouse:
  Windows does not say reliably where they come from);
- Raw Input (page 0x0D, usage 0x05) gives the contacts, which hid.dll decodes.

Raw Input and the decoding run in a thread of their own, with a message-only window; the mouse hook in
another thread that does nothing but wait for messages: if it were busy decoding, Windows
could silently unhook it (LowLevelHooksTimeout) and the touches would reach the application.
If the process falls, Windows removes the hook and the registration by itself: the mouse is never left blocked.

The decoding is in two parts: the HidP_* calls (_Device) extract from each report the
values of each finger collection; Assembly, without Windows, makes frames of normalized fingers from them,
even when a frame arrives in more reports (the "hybrid mode" of precision touchpads).
"""

import ctypes
import json
import logging
import os
import sys
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .gestures import Fingers
from .i18n import _

log = logging.getLogger("grillo.touchpad")

WINDOWS = sys.platform == "win32"

# On macOS these Windows libraries do not exist: the functions that use them are not called there.
user32 = ctypes.WinDLL("user32", use_last_error=True) if WINDOWS else None
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True) if WINDOWS else None
hid = ctypes.WinDLL("hid") if WINDOWS else None


_SPI_GET, _SPI_SET = 0x00AE, 0x00AF            # SPI_GETTOUCHPADPARAMETERS, SPI_SETTOUCHPADPARAMETERS
_SPIF_SENDCHANGE = 0x02                       # without SPIF_UPDATEINIFILE: the user's profile is not touched
# The Windows gestures turned off during the mode (names of the TOUCHPAD_PARAMETERS fields).
WINDOWS_GESTURES = ("tapEnabled", "tapAndDragEnabled", "twoFingerTapEnabled", "panEnabled", "zoomEnabled")

_WH_MOUSE_LL = 14
_WM_INPUT, _WM_QUIT = 0x00FF, 0x0012
_RIDEV_REMOVE, _RIDEV_INPUTSINK = 0x00000001, 0x00000100
_RID_INPUT, _RIDI_PREPARSEDDATA, _RIM_TYPEHID = 0x10000003, 0x20000005, 2
_HWND_MESSAGE = -3
_HIDP_INPUT, _HIDP_OK = 0, 0x00110000
_DIGITIZER_PAGE, _GENERIC_PAGE = 0x0D, 0x01
_TOUCHPAD, _X, _Y, _TIP, _CONFIDENCE, _CONTACT_ID, _COUNT = 0x05, 0x30, 0x31, 0x42, 0x47, 0x51, 0x54
_LLMHF_INJECTED = 0x01                        # in the mouse hook: event sent by a program (also by Grillo)
_WAIT = 5.0                                 # seconds that turn_on() waits for the thread


class TOUCHPAD_PARAMETERS(ctypes.Structure):
    """TOUCHPAD_PARAMETERS version 1 (winuser.h, Windows 11)."""
    _fields_ = [("versionNumber", wintypes.UINT), ("maxSupportedContacts", wintypes.UINT),
                ("legacyTouchpadFeatures", ctypes.c_int),
                ("touchpadPresent", ctypes.c_uint, 1), ("legacyTouchpadPresent", ctypes.c_uint, 1),
                ("externalMousePresent", ctypes.c_uint, 1), ("touchpadEnabled", ctypes.c_uint, 1),
                ("touchpadActive", ctypes.c_uint, 1), ("feedbackSupported", ctypes.c_uint, 1),
                ("clickForceSupported", ctypes.c_uint, 1), ("Reserved1", ctypes.c_uint, 25),
                ("allowActiveWhenMousePresent", ctypes.c_uint, 1), ("feedbackEnabled", ctypes.c_uint, 1),
                ("tapEnabled", ctypes.c_uint, 1), ("tapAndDragEnabled", ctypes.c_uint, 1),
                ("twoFingerTapEnabled", ctypes.c_uint, 1), ("rightClickZoneEnabled", ctypes.c_uint, 1),
                ("mouseAccelSettingHonored", ctypes.c_uint, 1), ("panEnabled", ctypes.c_uint, 1),
                ("zoomEnabled", ctypes.c_uint, 1), ("scrollDirectionReversed", ctypes.c_uint, 1),
                ("Reserved2", ctypes.c_uint, 22),
                ("sensitivityLevel", ctypes.c_int), ("cursorSpeed", wintypes.UINT),
                ("feedbackIntensity", wintypes.UINT), ("clickForceSensitivity", wintypes.UINT),
                ("rightClickZoneWidth", wintypes.UINT), ("rightClickZoneHeight", wintypes.UINT)]


class HIDP_CAPS(ctypes.Structure):
    _fields_ = [("Usage", wintypes.USHORT), ("UsagePage", wintypes.USHORT),
                ("InputReportByteLength", wintypes.USHORT), ("OutputReportByteLength", wintypes.USHORT),
                ("FeatureReportByteLength", wintypes.USHORT), ("Reserved", wintypes.USHORT * 17),
                ("NumberLinkCollectionNodes", wintypes.USHORT), ("NumberInputButtonCaps", wintypes.USHORT),
                ("NumberInputValueCaps", wintypes.USHORT), ("NumberInputDataIndices", wintypes.USHORT),
                ("NumberOutputButtonCaps", wintypes.USHORT), ("NumberOutputValueCaps", wintypes.USHORT),
                ("NumberOutputDataIndices", wintypes.USHORT), ("NumberFeatureButtonCaps", wintypes.USHORT),
                ("NumberFeatureValueCaps", wintypes.USHORT), ("NumberFeatureDataIndices", wintypes.USHORT)]


class HIDP_VALUE_CAPS(ctypes.Structure):
    # Of the Range/NotRange union only the first two fields are needed: Usage (or UsageMin) and UsageMax.
    _fields_ = [("UsagePage", wintypes.USHORT), ("ReportID", ctypes.c_ubyte), ("IsAlias", ctypes.c_ubyte),
                ("BitField", wintypes.USHORT), ("LinkCollection", wintypes.USHORT),
                ("LinkUsage", wintypes.USHORT), ("LinkUsagePage", wintypes.USHORT),
                ("IsRange", ctypes.c_ubyte), ("IsStringRange", ctypes.c_ubyte),
                ("IsDesignatorRange", ctypes.c_ubyte), ("IsAbsolute", ctypes.c_ubyte),
                ("HasNull", ctypes.c_ubyte), ("Reserved", ctypes.c_ubyte),
                ("BitSize", wintypes.USHORT), ("ReportCount", wintypes.USHORT),
                ("Reserved2", wintypes.USHORT * 5), ("UnitsExp", wintypes.ULONG), ("Units", wintypes.ULONG),
                ("LogicalMin", wintypes.LONG), ("LogicalMax", wintypes.LONG),
                ("PhysicalMin", wintypes.LONG), ("PhysicalMax", wintypes.LONG),
                ("UsageMin", wintypes.USHORT), ("UsageMax", wintypes.USHORT), ("_resto", wintypes.USHORT * 6)]


class _RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", wintypes.USHORT), ("usUsage", wintypes.USHORT), ("dwFlags", wintypes.DWORD),
                ("hwndTarget", wintypes.HWND)]


class _RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", wintypes.DWORD), ("dwSize", wintypes.DWORD), ("hDevice", wintypes.HANDLE),
                ("wParam", wintypes.WPARAM)]


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM) if WINDOWS else None
if WINDOWS:
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, ctypes.c_void_p, wintypes.DWORD]
    user32.SetWindowsHookExW.restype = ctypes.c_void_p
    user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    user32.CallNextHookEx.restype = ctypes.c_ssize_t
    user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                                       ctypes.c_void_p, ctypes.c_void_p]
    user32.CreateWindowExW.restype = ctypes.c_void_p
    user32.DestroyWindow.argtypes = [ctypes.c_void_p]
    user32.GetRawInputData.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, ctypes.POINTER(wintypes.UINT),
                                       wintypes.UINT]
    user32.GetRawInputData.restype = wintypes.UINT
    user32.GetRawInputDeviceInfoW.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p,
                                              ctypes.POINTER(wintypes.UINT)]
    user32.GetRawInputDeviceInfoW.restype = wintypes.UINT
    kernel32.GetModuleHandleW.restype = ctypes.c_void_p
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
    hid.HidP_GetCaps.restype = ctypes.c_long
    hid.HidP_GetValueCaps.argtypes = [ctypes.c_int, ctypes.POINTER(HIDP_VALUE_CAPS), ctypes.POINTER(wintypes.USHORT),
                                      ctypes.c_void_p]
    hid.HidP_GetValueCaps.restype = ctypes.c_long
    hid.HidP_GetUsageValue.argtypes = [ctypes.c_int, wintypes.USHORT, wintypes.USHORT, wintypes.USHORT,
                                       ctypes.POINTER(wintypes.ULONG), ctypes.c_void_p, ctypes.c_void_p, wintypes.ULONG]
    hid.HidP_GetUsageValue.restype = ctypes.c_long
    hid.HidP_GetUsages.argtypes = [ctypes.c_int, wintypes.USHORT, wintypes.USHORT, ctypes.POINTER(wintypes.USHORT),
                                   ctypes.POINTER(wintypes.ULONG), ctypes.c_void_p, ctypes.c_void_p, wintypes.ULONG]
    hid.HidP_GetUsages.restype = ctypes.c_long
    hid.HidP_GetSpecificButtonCaps.argtypes = [ctypes.c_int, wintypes.USHORT, wintypes.USHORT, wintypes.USHORT,
                                               ctypes.c_void_p, ctypes.POINTER(wintypes.USHORT), ctypes.c_void_p]
    hid.HidP_GetSpecificButtonCaps.restype = ctypes.c_long
_DIM_BUTTON_CAPS = 72                         # sizeof(HIDP_BUTTON_CAPS): we only need to know whether it is there


# --- the Windows gestures and the restore file ----------------------------------------------

def _file() -> Path:
    appdata = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    return appdata / "Grillo" / "touchpad_ripristino.json"


def _read_parameters() -> TOUCHPAD_PARAMETERS | None:
    p = TOUCHPAD_PARAMETERS()
    p.versionNumber = 1
    if not user32.SystemParametersInfoW(_SPI_GET, ctypes.sizeof(p), ctypes.byref(p), 0):
        return None
    return p


def _write_parameters(p: TOUCHPAD_PARAMETERS) -> bool:
    return bool(user32.SystemParametersInfoW(_SPI_SET, ctypes.sizeof(p), ctypes.byref(p), _SPIF_SENDCHANGE))


def _turn_off_gestures() -> dict[str, bool]:
    """Saves how the Windows gestures were (also to the file), then turns them off. OSError if it cannot:
    in that case nothing has changed."""
    if _file().exists():
        # A restore left behind: it must be done first, otherwise the already off gestures would be saved instead
        # of the real ones. If it fails, the file (with the real values) stays and the mode does not start.
        reset_if_needed()
        if _file().exists():
            raise OSError("Touchpad gestures from an earlier run were not restored")
    p = _read_parameters()
    if p is None:
        raise OSError("Touchpad settings could not be read")
    saved = {n: bool(getattr(p, n)) for n in WINDOWS_GESTURES}
    _file().parent.mkdir(parents=True, exist_ok=True)
    _file().write_text(json.dumps(saved), encoding="utf-8")  # before changing them: if it falls afterwards, they are put back
    for n in WINDOWS_GESTURES:
        setattr(p, n, 0)
    if not _write_parameters(p):
        _file().unlink(missing_ok=True)
        raise OSError("Touchpad settings could not be changed")
    return saved


def _restore(saved: dict) -> bool:
    """Puts the gestures back as they were and removes the file. Only those fields: the rest may have been changed by the user.
    If Windows does not respond the file stays, and it is retried at the next start."""
    p = _read_parameters()
    if p is None:
        log.error("Touchpad gestures not restored: settings could not be read")
        return False
    for n in WINDOWS_GESTURES:
        if n in saved:
            setattr(p, n, int(bool(saved[n])))
    if not _write_parameters(p):
        log.error("Touchpad gestures not restored")
        return False
    _file().unlink(missing_ok=True)
    log.info("Touchpad gestures restored")
    return True


def reset_if_needed() -> bool:
    """At reader startup: if Grillo fell in touchpad mode, puts the Windows gestures back."""
    f = _file()
    if not f.exists():
        return False
    try:
        saved = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(saved, dict):
            raise ValueError("not a dictionary")
    except (OSError, ValueError):
        log.exception("Touchpad restore file is damaged: removing it")
        f.unlink(missing_ok=True)
        return False
    return _restore(saved)


def available() -> str | None:
    """None if touchpad mode can be used, otherwise the sentence that says why not."""
    if sys.getwindowsversion().build < 22000:
        return _("Touchpad mode needs Windows 11")
    p = _read_parameters()
    if p is None or not p.touchpadPresent:
        return _("No precision touchpad: use the rotor from the keyboard")
    return None


# --- from the values of a report to the fingers (without Windows) ------------------------------

@dataclass
class Contact:
    """The values of a finger collection of a report, and the logical limits of X and Y (min x, max x, min y, max y).
    false confidence: the touchpad says it is not a finger (the resting palm); whoever does not give it always counts as true."""
    id: int
    points_to: bool
    x: int
    y: int
    limits: tuple[int, int, int, int]
    confidence: bool = True


def _normalize(v: int, minimum: int, maximum: int) -> float:
    if maximum <= minimum:
        return 0.0
    return min(1.0, max(0.0, (v - minimum) / (maximum - minimum)))


class Assembly:
    """Puts the reports together into frames. The first report of a frame carries the count of
    contacts; if they are more than the report's finger collections, the following ones have count 0 and
    carry the rest (hybrid mode). The collections beyond the count do not count."""

    def __init__(self):
        self._expected = 0
        self._seen = 0
        self._fingers: Fingers = {}

    def report(self, count: int | None, contacts: list[Contact]) -> Fingers | None:
        """The fingers of the frame, when it is complete; None if it is waiting for more reports (or if the report
        is a continuation without a start). count None: the device does not give it, each report
        is a whole frame."""
        if count is None:
            self._expected = 0
            return self._fingers_of(contacts)
        if count > 0:
            self._expected, self._seen, self._fingers = count, 0, {}
        elif not self._expected:
            return None
        amount = min(len(contacts), self._expected - self._seen)
        self._fingers.update(self._fingers_of(contacts[:amount]))
        self._seen += amount
        if self._seen < self._expected:
            return None
        self._expected = 0
        return self._fingers

    @staticmethod
    def _fingers_of(contacts: list[Contact]) -> Fingers:
        return {c.id: (_normalize(c.x, c.limits[0], c.limits[1]), _normalize(c.y, c.limits[2], c.limits[3]))
                for c in contacts if c.points_to and c.confidence}


# --- from the HID reports to the values (hid.dll) ----------------------------------------------

def _covers(c: HIDP_VALUE_CAPS, page: int, use: int) -> bool:
    if c.UsagePage != page:
        return False
    return c.UsageMin <= use <= c.UsageMax if c.IsRange else c.UsageMin == use


class _Device:
    """A touchpad as seen by Raw Input: the prepared data of hid.dll and its finger collections."""

    def __init__(self, h: int):
        n = wintypes.UINT(0)
        user32.GetRawInputDeviceInfoW(h, _RIDI_PREPARSEDDATA, None, ctypes.byref(n))
        self._pp = ctypes.create_string_buffer(n.value)
        if not n.value or user32.GetRawInputDeviceInfoW(h, _RIDI_PREPARSEDDATA, self._pp, ctypes.byref(n)) in (
                0, 0xFFFFFFFF):
            raise OSError("Touchpad data could not be read")
        caps = HIDP_CAPS()
        if hid.HidP_GetCaps(self._pp, ctypes.byref(caps)) != _HIDP_OK:
            raise OSError("HidP_GetCaps failed")
        amount = wintypes.USHORT(caps.NumberInputValueCaps)
        values = (HIDP_VALUE_CAPS * max(1, amount.value))()
        if hid.HidP_GetValueCaps(_HIDP_INPUT, values, ctypes.byref(amount), self._pp) != _HIDP_OK:
            raise OSError("HidP_GetValueCaps failed")
        values = values[:amount.value]
        self.count = next((c.LinkCollection for c in values if _covers(c, _DIGITIZER_PAGE, _COUNT)),
                              None)
        # The finger collections: those that have an X. In the report's order. (lc, limits, gives confidence)
        self.fingers: list[tuple[int, tuple[int, int, int, int], bool]] = []
        for lc in sorted({c.LinkCollection for c in values if _covers(c, _GENERIC_PAGE, _X)}):
            x = next(c for c in values if c.LinkCollection == lc and _covers(c, _GENERIC_PAGE, _X))
            y = next((c for c in values if c.LinkCollection == lc and _covers(c, _GENERIC_PAGE, _Y)), None)
            if y is not None:
                self.fingers.append((lc, (x.LogicalMin, x.LogicalMax, y.LogicalMin, y.LogicalMax), self._ha(lc, _CONFIDENCE)))
        if not self.fingers:
            raise OSError("No finger collection in the touchpad")
        for lc, (x0, x1, y0, y1), with_confidence in self.fingers:  # for the live test: a new touchpad, once
            log.info("Touchpad %#x, finger collection %d: x from %d to %d, y from %d to %d%s", h, lc, x0, x1, y0, y1,
                     ", with confidence" if with_confidence else "")
        self.assembly = Assembly()

    def _ha(self, lc: int, use: int) -> bool:
        """The collection has this digitizer button (for confidence: not all give it)."""
        buf = ctypes.create_string_buffer(_DIM_BUTTON_CAPS * 8)
        n = wintypes.USHORT(8)
        return (hid.HidP_GetSpecificButtonCaps(_HIDP_INPUT, _DIGITIZER_PAGE, lc, use, buf, ctypes.byref(n),
                                               self._pp) == _HIDP_OK and n.value > 0)

    def _value(self, page: int, lc: int, use: int, report, n: int) -> int | None:
        v = wintypes.ULONG()
        if hid.HidP_GetUsageValue(_HIDP_INPUT, page, lc, use, ctypes.byref(v), self._pp, report, n) != _HIDP_OK:
            return None
        return v.value

    def read(self, report, n: int) -> tuple[int | None, list[Contact]] | None:
        """(count, contacts) of a report, or None if the report is not of fingers (another ID)."""
        count = None
        if self.count is not None:
            count = self._value(_DIGITIZER_PAGE, self.count, _COUNT, report, n)
            if count is None:
                return None
        contacts = []
        for lc, limits, with_confidence in self.fingers:
            x = self._value(_GENERIC_PAGE, lc, _X, report, n)
            y = self._value(_GENERIC_PAGE, lc, _Y, report, n)
            i = self._value(_DIGITIZER_PAGE, lc, _CONTACT_ID, report, n)
            if x is None or y is None or i is None:
                continue
            uses = (wintypes.USHORT * 16)()
            amount = wintypes.ULONG(16)
            ok = hid.HidP_GetUsages(_HIDP_INPUT, _DIGITIZER_PAGE, lc, uses, ctypes.byref(amount), self._pp,
                                    report, n) == _HIDP_OK
            turned_on = uses[:amount.value] if ok else []
            contacts.append(Contact(i, _TIP in turned_on, x, y, limits, not with_confidence or _CONFIDENCE in turned_on))
        if count is None and not contacts:
            return None
        return count, contacts


# --- the thread: message-only window, Raw Input and mouse hook ------------------------------

class Touchpad:
    """on_fingers(fingers, t): a frame of fingers (t: time.perf_counter), {} when no finger touches.
    on_crash(): the thread ended by itself (error); the Windows gestures have already been put back.
    Both called from the touchpad thread: they must only enqueue."""

    def __init__(self, on_fingers: Callable[[Fingers, float], None], on_crash: Callable[[], None] | None = None):
        self.on_fingers, self.on_crash = on_fingers, on_crash
        self.active = False             # read by the mouse hook: true = everything stopped
        self._saved: dict | None = None
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._mouse_thread: threading.Thread | None = None  # the mouse hook thread
        self._mouse_quit = threading.Event()                 # the hook thread must end
        self._ready_event = threading.Event()
        self._error: str | None = None
        self._stopped = False             # turn_off() called: the end of the thread is not a crash
        self._devices: dict[int, _Device | None] = {}
        self._proc = HOOKPROC(self._mouse_hook)  # kept alive: Windows calls it back

    def turn_on(self) -> None:
        """Turns off the Windows gestures, then Raw Input and the hook. OSError if something does not start: in that
        case everything is already as it was before."""
        if self.active:
            return
        self._saved = _turn_off_gestures()
        self._stopped, self._error = False, None
        self._ready_event.clear()
        self._thread = threading.Thread(target=self._run, name="touchpad", daemon=True)
        self._thread.start()
        if not self._ready_event.wait(_WAIT) or self._error:
            error = self._error or "the touchpad thread does not answer"
            self.turn_off()
            raise OSError(error)
        log.info("Touchpad mode on")

    def turn_off(self) -> None:
        """Removes the hook and Raw Input and puts the Windows gestures back. It can be called more than once, from any thread."""
        self.active = False
        self._stopped = True
        th, self._thread = self._thread, None
        if th is not None and th.is_alive():
            user32.PostThreadMessageW(th.native_id, _WM_QUIT, 0, 0)
            if th is not threading.current_thread():
                th.join(2)
        self._stop_mouse()  # usually the touchpad thread has already stopped it; if it is blocked, here
        self._restore()

    def _restore(self) -> None:
        with self._lock:
            saved, self._saved = self._saved, None
        if saved is not None:
            _restore(saved)

    def _mouse_hook(self, code: int, wparam: int, lparam: int) -> int:
        # Every mouse movement passes through here: no log, no work, only the flag. Clicks sent by
        # a program pass (Grillo itself clicks: review.click, screen.py): flags of MSLLHOOKSTRUCT, at +12.
        if code == 0 and self.active and not ctypes.c_uint32.from_address(lparam + 12).value & _LLMHF_INJECTED:
            return 1
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _run_mouse(self, ready_flag: threading.Event, go: threading.Event, touchpad_tid: int) -> None:
        """The mouse hook thread: only GetMessage, so Windows always finds it ready to respond."""
        hook = None
        try:
            user32.PeekMessageW(ctypes.byref(wintypes.MSG()), None, 0, 0, 0)  # the queue, before the WM_QUIT
            hook = user32.SetWindowsHookExW(_WH_MOUSE_LL, self._proc, kernel32.GetModuleHandleW(None), 0)
            if not hook:
                self._error = f"mouse hook not installed (error {ctypes.get_last_error()})"
                return
            if go.is_set():
                return  # stopped while installing (a WM_QUIT may have been lost)
            ready_flag.set()
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        except Exception:
            log.exception("Error in the mouse hook thread")
        finally:
            self.active = False
            if hook:
                user32.UnhookWindowsHookEx(hook)
            ready_flag.set()
            if not go.is_set():
                # Ended by itself: the touchpad thread stops too, and it reports the crash.
                user32.PostThreadMessageW(touchpad_tid, _WM_QUIT, 0, 0)

    def _stop_mouse(self) -> None:
        """Removes the mouse hook and waits for its thread. It can be called more than once, from any thread."""
        th, self._mouse_thread = self._mouse_thread, None
        if th is None:
            return
        self._mouse_quit.set()
        if th.is_alive():
            user32.PostThreadMessageW(th.native_id, _WM_QUIT, 0, 0)
            if th is not threading.current_thread():
                th.join(2)

    def _run(self) -> None:
        hwnd = None
        registered = started = False
        try:
            # The thread's message queue, right away: the WM_QUIT of turn_off() must not be lost.
            user32.PeekMessageW(ctypes.byref(wintypes.MSG()), None, 0, 0, 0)
            hmod = kernel32.GetModuleHandleW(None)
            hwnd = user32.CreateWindowExW(0, "STATIC", "Grillo touchpad", 0, 0, 0, 0, 0,
                                          ctypes.c_void_p(_HWND_MESSAGE), None, hmod, None)
            if not hwnd:
                self._error = f"window not created (error {ctypes.get_last_error()})"
                return
            dev = (_RAWINPUTDEVICE * 1)(_RAWINPUTDEVICE(_DIGITIZER_PAGE, _TOUCHPAD, _RIDEV_INPUTSINK, hwnd))
            if not user32.RegisterRawInputDevices(dev, 1, ctypes.sizeof(_RAWINPUTDEVICE)):
                self._error = f"Raw Input not registered (error {ctypes.get_last_error()})"
                return
            registered = True
            mouse_ready, self._mouse_quit = threading.Event(), threading.Event()
            self._mouse_thread = threading.Thread(target=self._run_mouse, name="touchpad-mouse", daemon=True,
                                                 args=(mouse_ready, self._mouse_quit, threading.get_native_id()))
            self._mouse_thread.start()
            if not mouse_ready.wait(_WAIT):
                self._error = "the mouse hook does not answer"
                return
            if self._error:
                return
            if self._stopped:
                return  # turn_on() stopped waiting and has already turned off: the mouse must not be stopped
            started = self.active = True
            self._ready_event.set()
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == _WM_INPUT:
                    self._input(msg.lParam)
                user32.DispatchMessageW(ctypes.byref(msg))  # WM_INPUT wants DefWindowProc to free the data
        except Exception:
            log.exception("Error in the touchpad thread")
            self._error = self._error or "error in the touchpad thread"
        finally:
            self.active = False
            self._stop_mouse()
            if registered:
                go = (_RAWINPUTDEVICE * 1)(_RAWINPUTDEVICE(_DIGITIZER_PAGE, _TOUCHPAD, _RIDEV_REMOVE, None))
                user32.RegisterRawInputDevices(go, 1, ctypes.sizeof(_RAWINPUTDEVICE))
            if hwnd:
                user32.DestroyWindow(hwnd)
            self._ready_event.set()
            if started and not self._stopped:
                log.error("The touchpad thread stopped by itself: back to the normal touchpad")
                self._restore()
                if self.on_crash:
                    self.on_crash()

    def _input(self, h) -> None:
        """A WM_INPUT: the touchpad reports -> frames of fingers."""
        try:
            n = wintypes.UINT(0)
            dim = ctypes.sizeof(_RAWINPUTHEADER)
            user32.GetRawInputData(h, _RID_INPUT, None, ctypes.byref(n), dim)
            buf = ctypes.create_string_buffer(n.value)
            if not n.value or user32.GetRawInputData(h, _RID_INPUT, buf, ctypes.byref(n), dim) in (0, 0xFFFFFFFF):
                return
            head = _RAWINPUTHEADER.from_buffer(buf)
            if head.dwType != _RIM_TYPEHID:
                return
            d = self._device(head.hDevice or 0)
            if d is None:
                return
            # RAWHID: size of a report, how many reports, then the reports one after the other.
            dim_hid, amount = (wintypes.DWORD * 2).from_buffer(buf, dim)
            t = time.perf_counter()
            for k in range(amount):
                report = ctypes.addressof(buf) + dim + 8 + k * dim_hid
                read_value = d.read(report, dim_hid)
                if read_value is None:
                    continue
                fingers = d.assembly.report(*read_value)
                if fingers is not None:
                    self.on_fingers(dict(fingers), t)
        except Exception:
            log.exception("Touchpad report could not be decoded")

    def _device(self, h: int) -> _Device | None:
        if h not in self._devices:
            try:
                self._devices[h] = _Device(h)
            except OSError:
                log.exception("Touchpad %#x is not usable", h)
                self._devices[h] = None  # only once: it is not retried at every report
        return self._devices[h]
