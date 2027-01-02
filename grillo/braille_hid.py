# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""HID standard braille bars (usage page 0x41): finding them, writing to them, reading their keys.

The standard dates from 2018 (Microsoft, Apple, Google and the manufacturers): Orbit Reader, Mantis Q40,
Focus 40, Brailliant in OpenBraille mode and others. No manufacturer driver is needed: Windows sees them
like any HID device and hid.dll does the rest. The model is NVDA's driver (hidBrailleStandard.py,
GPL-2.0-or-later), rewritten here.

Three threads, none of them the reader's:
- `Finder`: every few seconds, if there is no bar, it looks among the HID devices for the one with
  page 0x41 and opens it. If the bar is unplugged, it goes back to looking. So a bar plugged in later,
  or plugged in again, connects by itself.
- writing (`Bar._write`): keeps only the last line asked for (the old ones are no longer needed) and
  blinks the cursor (dots 7 and 8).
- reading (`Bar._read`): the key reports. A gesture starts when the first key of a combination is
  released, as in NVDA: two keys together are a single gesture.

What the reader needs reaches it through `send` (the reader's queue): ("barra", Bar | None),
("barra_tasti", Gesture, instant), ("barra_avviso", text).

Diagnostics: everything goes to the "grillo.barra" logger, which the core also writes to logs/braille.log
(see __main__.py): devices found, descriptor (cells, keys), key reports not recognized.
"""

import ctypes
import dataclasses
import errno
import logging
import sys
import threading
import time
from ctypes import wintypes
from typing import Callable

from .i18n import _

log = logging.getLogger("grillo.barra")

PAGE = 0x41
LINE, CELL_8, CELL_6, CELL_COUNT = 0x02, 0x03, 0x04, 0x05
ROUTING_1, ROUTING_2, ROUTING_3 = 0xFA, 0xFB, 0xFC
ROUTING_KEY = 0x100
CURSOR = 0xC0                # dots 7 and 8
MAC = sys.platform == "darwin"   # grillo/mac/hid.py does there what the Windows part does here
BLINK = 0.5               # seconds between on and off
EVERY = 3.0                    # seconds between one search and the next

# The names of the standard's keys (page 0x41), as Grillo calls them.
NAMES = {0x201: "punto1", 0x202: "punto2", 0x203: "punto3", 0x204: "punto4", 0x205: "punto5", 0x206: "punto6",
        0x207: "punto7", 0x208: "punto8", 0x209: "spazio", 0x20A: "spazio_sinistro", 0x20B: "spazio_destro",
        0x210: "joystick_centro", 0x211: "joystick_su", 0x212: "joystick_giu", 0x213: "joystick_sinistra",
        0x214: "joystick_destra", 0x215: "dpad_centro", 0x216: "dpad_su", 0x217: "dpad_giu",
        0x218: "dpad_sinistra", 0x219: "dpad_destra", 0x21A: "indietro", 0x21B: "avanti",
        0x21C: "bilanciere_su", 0x21D: "bilanciere_giu", 0x21E: "bilanciere_premuto"}


@dataclasses.dataclass(frozen=True)
class Gesture:
    """A combination of bar keys: the names (NAMES, or "page:usage" for those outside the standard) and the
    cells of the routing keys pressed."""
    keys: frozenset[str]
    cells: tuple[int, ...] = ()

    def __str__(self) -> str:
        names = sorted(self.keys) + [f"instrada{c + 1}" for c in self.cells]
        return "+".join(names) or "none"


@dataclasses.dataclass(frozen=True)
class Button:
    """What a report's data index (DataIndex) means: the key or the cell."""
    name: str | None
    cell: int | None = None


def buttons(caps: list[dict]) -> dict[int, Button]:
    """From the descriptor's buttons (HIDP_BUTTON_CAPS, as dictionaries: pagina, uso_min, uso_max, indice_min,
    indice_max, collezione, uso_collezione) to DataIndex -> Button.

    Windows gives the capabilities in reverse order, and the routing keys sometimes as a range of usages
    (bits from 1 that Windows merges): anything in a "Router Set 1" collection is a routing key
    (lesson from NVDA, PR 18248). The cell is counted continuously across all "Router Set 1" collections:
    on a multi-row bar with one collection per row, the first cell of the second row comes after the last
    of the first, like the cells that are written (per_report). The other routing sets (2 and 3) are for
    now only named."""
    out: dict[int, Button] = {}
    seen_cells = 0
    for c in reversed(caps):
        n = c["indice_max"] - c["indice_min"] + 1
        for k in range(n):
            index = c["indice_min"] + k
            use = c["uso_min"] + k if c["uso_max"] > c["uso_min"] else c["uso_min"]
            if c.get("uso_collezione") == ROUTING_1 and c.get("pagina_collezione", PAGE) == PAGE:
                out[index] = Button(None, seen_cells)
                seen_cells += 1
            elif c["pagina"] == PAGE and use in NAMES:
                out[index] = Button(NAMES[use])
            elif c["pagina"] == PAGE and c.get("uso_collezione") in (ROUTING_2, ROUTING_3):
                out[index] = Button(f"instradamento{c['uso_collezione'] - ROUTING_1 + 1}_{k}")
            else:
                out[index] = Button(f"{c['pagina']:X}:{use:X}")
    return out


def per_report(lines: list[tuple[int, int, int, int]], cells: list[int]) -> list[tuple[int, list]]:
    """The cells of the whole bar (one row after the other) split by output report. lines: for each row of the
    descriptor (report number, collection, usage, how many cells), in row order. Returns
    [(report number, [(collection, usage, cells of the row), ...]), ...]: rows in the same
    report are written together (as in NVDA), the others in separate reports."""
    out: list[tuple[int, list]] = []
    since = 0
    for rid, collection, use, n in lines:
        chunk = list(cells[since:since + n]) + [0] * max(0, since + n - len(cells))
        since += n
        if out and out[-1][0] == rid:
            out[-1][1].append((collection, use, chunk))
        else:
            out.append((rid, [(collection, use, chunk)]))
    return out


class Chords:
    """From the keys pressed in each report to the gestures: the combination is sent when the number of keys
    down drops, then the other releases of the same combination are ignored (as in NVDA)."""

    def __init__(self):
        self._down: frozenset[int] = frozenset()
        self._ignore = False

    def report(self, down: frozenset[int], meaning: dict[int, Button]) -> Gesture | None:
        gesture = None
        if len(down) > len(self._down):
            self._ignore = False
        elif len(down) < len(self._down) and not self._ignore:
            keys = [meaning[i] for i in self._down if i in meaning]
            gesture = Gesture(frozenset(p.name for p in keys if p.name),
                          tuple(sorted(p.cell for p in keys if p.cell is not None)))
            self._ignore = True
        self._down = down
        return gesture


def with_cursor(cells: list[int], cursor: int | None, on: bool) -> list[int]:
    if cursor is None or not on or not 0 <= cursor < len(cells):
        return cells
    out = list(cells)
    out[cursor] |= CURSOR
    return out


# --- Windows: hid.dll, SetupAPI, kernel32 -------------------------------------------------------

_HIDP_OK = 0x00110000
_INPUT, _OUTPUT = 0, 1
_GENERIC_READ, _GENERIC_WRITE = 0x80000000, 0x40000000
_SHARED = 0x00000001 | 0x00000002      # FILE_SHARE_READ | FILE_SHARE_WRITE
_OPEN_EXISTING = 3
_DIGCF = 0x00000002 | 0x00000010          # DIGCF_PRESENT | DIGCF_DEVICEINTERFACE
_INVALID = ctypes.c_void_p(-1).value
_ERROR_SHARING, _ERROR_ACCESS = 32, 5
# The errors of a display another program holds. On the Mac 5 is a device that does not answer, not a held one.
_HELD = (_ERROR_SHARING, errno.EBUSY) if MAC else (_ERROR_SHARING, _ERROR_ACCESS)
_OVERLAPPED_FLAG = 0x40000000                 # FILE_FLAG_OVERLAPPED: reading does not block the thread forever
_IN_PROGRESS, _WAIT_TIMEOUT = 997, 258     # ERROR_IO_PENDING, WAIT_TIMEOUT


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16), ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8)]


class _SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("InterfaceClassGuid", _GUID), ("Flags", ctypes.c_uint32),
                ("Reserved", ctypes.c_size_t)]


class _OVERLAPPED(ctypes.Structure):
    _fields_ = [("Internal", ctypes.c_size_t), ("InternalHigh", ctypes.c_size_t), ("Offset", ctypes.c_uint32),
                ("OffsetHigh", ctypes.c_uint32), ("hEvent", wintypes.HANDLE)]


class _HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Size", ctypes.c_uint32), ("VendorID", wintypes.USHORT), ("ProductID", wintypes.USHORT),
                ("VersionNumber", wintypes.USHORT)]


class HIDP_CAPS(ctypes.Structure):
    _fields_ = [("Usage", wintypes.USHORT), ("UsagePage", wintypes.USHORT),
                ("InputReportByteLength", wintypes.USHORT), ("OutputReportByteLength", wintypes.USHORT),
                ("FeatureReportByteLength", wintypes.USHORT), ("Reserved", wintypes.USHORT * 17),
                ("NumberLinkCollectionNodes", wintypes.USHORT), ("NumberInputButtonCaps", wintypes.USHORT),
                ("NumberInputValueCaps", wintypes.USHORT), ("NumberInputDataIndices", wintypes.USHORT),
                ("NumberOutputButtonCaps", wintypes.USHORT), ("NumberOutputValueCaps", wintypes.USHORT),
                ("NumberOutputDataIndices", wintypes.USHORT), ("NumberFeatureButtonCaps", wintypes.USHORT),
                ("NumberFeatureValueCaps", wintypes.USHORT), ("NumberFeatureDataIndices", wintypes.USHORT)]


class _Range(ctypes.Structure):
    # The Range/NotRange union of hidpi.h: with NotRange, UsageMin is Usage and DataIndexMin is DataIndex.
    _fields_ = [("UsageMin", wintypes.USHORT), ("UsageMax", wintypes.USHORT),
                ("StringMin", wintypes.USHORT), ("StringMax", wintypes.USHORT),
                ("DesignatorMin", wintypes.USHORT), ("DesignatorMax", wintypes.USHORT),
                ("DataIndexMin", wintypes.USHORT), ("DataIndexMax", wintypes.USHORT)]


class HIDP_BUTTON_CAPS(ctypes.Structure):
    _fields_ = [("UsagePage", wintypes.USHORT), ("ReportID", ctypes.c_ubyte), ("IsAlias", ctypes.c_ubyte),
                ("BitField", wintypes.USHORT), ("LinkCollection", wintypes.USHORT),
                ("LinkUsage", wintypes.USHORT), ("LinkUsagePage", wintypes.USHORT),
                ("IsRange", ctypes.c_ubyte), ("IsStringRange", ctypes.c_ubyte),
                ("IsDesignatorRange", ctypes.c_ubyte), ("IsAbsolute", ctypes.c_ubyte),
                ("ReportCount", wintypes.USHORT), ("Reserved2", wintypes.USHORT),
                ("Reserved", ctypes.c_uint32 * 9), ("u", _Range)]


class HIDP_VALUE_CAPS(ctypes.Structure):
    _fields_ = [("UsagePage", wintypes.USHORT), ("ReportID", ctypes.c_ubyte), ("IsAlias", ctypes.c_ubyte),
                ("BitField", wintypes.USHORT), ("LinkCollection", wintypes.USHORT),
                ("LinkUsage", wintypes.USHORT), ("LinkUsagePage", wintypes.USHORT),
                ("IsRange", ctypes.c_ubyte), ("IsStringRange", ctypes.c_ubyte),
                ("IsDesignatorRange", ctypes.c_ubyte), ("IsAbsolute", ctypes.c_ubyte),
                ("HasNull", ctypes.c_ubyte), ("Reserved", ctypes.c_ubyte),
                ("BitSize", wintypes.USHORT), ("ReportCount", wintypes.USHORT),
                ("Reserved2", wintypes.USHORT * 5), ("UnitsExp", ctypes.c_uint32), ("Units", ctypes.c_uint32),
                ("LogicalMin", ctypes.c_int32), ("LogicalMax", ctypes.c_int32),
                ("PhysicalMin", ctypes.c_int32), ("PhysicalMax", ctypes.c_int32), ("u", _Range)]


class HIDP_DATA(ctypes.Structure):
    _fields_ = [("DataIndex", wintypes.USHORT), ("Reserved", wintypes.USHORT), ("RawValue", ctypes.c_uint32)]



_dll: dict = {}


def _win():
    """hid.dll, setupapi.dll and kernel32 with the argument types: loaded only when needed."""
    if _dll:
        return _dll["hid"], _dll["setup"], _dll["k32"]
    hid = ctypes.WinDLL("hid")
    setup = ctypes.WinDLL("setupapi", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    P, H = ctypes.c_void_p, wintypes.HANDLE
    hid.HidD_GetHidGuid.argtypes = [ctypes.POINTER(_GUID)]
    hid.HidD_GetPreparsedData.argtypes = [H, ctypes.POINTER(P)]
    hid.HidD_GetPreparsedData.restype = wintypes.BOOLEAN
    hid.HidD_FreePreparsedData.argtypes = [P]
    hid.HidD_GetAttributes.argtypes = [H, ctypes.POINTER(_HIDD_ATTRIBUTES)]
    hid.HidD_GetAttributes.restype = wintypes.BOOLEAN
    for f in ("HidD_GetProductString", "HidD_GetManufacturerString"):
        getattr(hid, f).argtypes = [H, P, wintypes.ULONG]
        getattr(hid, f).restype = wintypes.BOOLEAN
    hid.HidD_SetOutputReport.argtypes = [H, P, wintypes.ULONG]
    hid.HidD_SetOutputReport.restype = wintypes.BOOLEAN
    hid.HidP_GetCaps.argtypes = [P, ctypes.POINTER(HIDP_CAPS)]
    hid.HidP_GetCaps.restype = ctypes.c_long
    hid.HidP_GetButtonCaps.argtypes = [ctypes.c_int, ctypes.POINTER(HIDP_BUTTON_CAPS),
                                       ctypes.POINTER(wintypes.USHORT), P]
    hid.HidP_GetButtonCaps.restype = ctypes.c_long
    hid.HidP_GetValueCaps.argtypes = [ctypes.c_int, ctypes.POINTER(HIDP_VALUE_CAPS),
                                      ctypes.POINTER(wintypes.USHORT), P]
    hid.HidP_GetValueCaps.restype = ctypes.c_long
    hid.HidP_MaxDataListLength.argtypes = [ctypes.c_int, P]
    hid.HidP_MaxDataListLength.restype = wintypes.ULONG
    hid.HidP_GetData.argtypes = [ctypes.c_int, ctypes.POINTER(HIDP_DATA), ctypes.POINTER(wintypes.ULONG), P,
                                 P, wintypes.ULONG]
    hid.HidP_GetData.restype = ctypes.c_long
    hid.HidP_SetUsageValueArray.argtypes = [ctypes.c_int, wintypes.USHORT, wintypes.USHORT, wintypes.USHORT, P,
                                            wintypes.USHORT, P, P, wintypes.ULONG]
    hid.HidP_SetUsageValueArray.restype = ctypes.c_long
    setup.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(_GUID), wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
    setup.SetupDiGetClassDevsW.restype = P
    setup.SetupDiEnumDeviceInterfaces.argtypes = [P, P, ctypes.POINTER(_GUID), wintypes.DWORD,
                                                  ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA)]
    setup.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOL
    setup.SetupDiGetDeviceInterfaceDetailW.argtypes = [P, ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA), P,
                                                       wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), P]
    setup.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOL
    setup.SetupDiDestroyDeviceInfoList.argtypes = [P]
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, P, wintypes.DWORD,
                                wintypes.DWORD, H]
    k32.CreateFileW.restype = H
    k32.ReadFile.argtypes = [H, P, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), P]
    k32.ReadFile.restype = wintypes.BOOL
    k32.WriteFile.argtypes = [H, P, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), P]
    k32.WriteFile.restype = wintypes.BOOL
    k32.CancelIoEx.argtypes = [H, P]
    k32.CreateEventW.argtypes = [P, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    k32.CreateEventW.restype = H
    k32.WaitForSingleObject.argtypes = [H, wintypes.DWORD]
    k32.WaitForSingleObject.restype = wintypes.DWORD
    k32.GetOverlappedResult.argtypes = [H, ctypes.POINTER(_OVERLAPPED), ctypes.POINTER(wintypes.DWORD), wintypes.BOOL]
    k32.GetOverlappedResult.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [H]
    _dll.update(hid=hid, setup=setup, k32=k32)
    return hid, setup, k32


def paths() -> list[str]:
    """The paths of all the HID devices present."""
    if MAC:
        from .mac import hid as mac_hid

        return mac_hid.paths()
    hid, setup, __ = _win()
    guid = _GUID()
    hid.HidD_GetHidGuid(ctypes.byref(guid))
    h = setup.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, _DIGCF)
    if not h or h == _INVALID:
        return []
    out = []
    try:
        i = 0
        while True:
            data = _SP_DEVICE_INTERFACE_DATA(cbSize=ctypes.sizeof(_SP_DEVICE_INTERFACE_DATA))
            if not setup.SetupDiEnumDeviceInterfaces(h, None, ctypes.byref(guid), i, ctypes.byref(data)):
                break
            i += 1
            serve = wintypes.DWORD()
            setup.SetupDiGetDeviceInterfaceDetailW(h, ctypes.byref(data), None, 0, ctypes.byref(serve), None)
            if not serve.value:
                continue
            buf = ctypes.create_string_buffer(serve.value)
            # SP_DEVICE_INTERFACE_DETAIL_DATA_W: cbSize is 8 on 64 bits, 6 on 32 (a DWORD and a WCHAR, aligned).
            ctypes.c_uint32.from_buffer(buf).value = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if setup.SetupDiGetDeviceInterfaceDetailW(h, ctypes.byref(data), buf, serve, None, None):
                out.append(ctypes.wstring_at(ctypes.addressof(buf) + 4))
    finally:
        setup.SetupDiDestroyDeviceInfoList(h)
    return out


def _open(path: str, access: int, flag: int = 0) -> tuple[int | None, int]:
    __, __, k32 = _win()
    h = k32.CreateFileW(path, access, _SHARED, None, _OPEN_EXISTING, flag, None)
    if not h or h == _INVALID:
        return None, ctypes.get_last_error()
    return h, 0


def _string(h: int, f: str) -> str:
    hid, __, __ = _win()
    buf = ctypes.create_unicode_buffer(256)
    return buf.value.strip() if getattr(hid, f)(h, buf, ctypes.sizeof(buf)) else ""


class _Descriptor:
    """What hid.dll knows about a device: capabilities, cells, buttons."""

    def __init__(self, h: int):
        hid, __, __ = _win()
        self.pp = ctypes.c_void_p()
        if not hid.HidD_GetPreparsedData(h, ctypes.byref(self.pp)):
            raise OSError("HidD_GetPreparsedData failed")
        self.caps = HIDP_CAPS()
        if hid.HidP_GetCaps(self.pp, ctypes.byref(self.caps)) != _HIDP_OK:
            self.release()
            raise OSError("HidP_GetCaps failed")

    def braille(self) -> bool:
        return self.caps.UsagePage == PAGE

    def values(self, kind: int) -> list:
        hid, __, __ = _win()
        n = self.caps.NumberOutputValueCaps if kind == _OUTPUT else self.caps.NumberInputValueCaps
        if not n:
            return []
        arr, amount = (HIDP_VALUE_CAPS * n)(), wintypes.USHORT(n)
        if hid.HidP_GetValueCaps(kind, arr, ctypes.byref(amount), self.pp) != _HIDP_OK:
            return []
        return list(arr[:amount.value])

    def buttons(self) -> list:
        hid, __, __ = _win()
        n = self.caps.NumberInputButtonCaps
        if not n:
            return []
        arr, amount = (HIDP_BUTTON_CAPS * n)(), wintypes.USHORT(n)
        if hid.HidP_GetButtonCaps(_INPUT, arr, ctypes.byref(amount), self.pp) != _HIDP_OK:
            return []
        return list(arr[:amount.value])

    def release(self) -> None:
        if self.pp:
            _win()[0].HidD_FreePreparsedData(self.pp)
            self.pp = ctypes.c_void_p()


def _display_name(p: str) -> str | None:
    """The name of a display of the standard; None if the device is something else, or does not open."""
    if MAC:
        from .mac import hid as mac_hid

        return mac_hid.display_name(p)
    hid, __, k32 = _win()
    h, err = _open(p, 0)  # only to ask: a keyboard or a mouse is opened too
    if h is None:
        return None
    try:
        d = _Descriptor(h)
    except OSError:
        k32.CloseHandle(h)
        return None
    braille = d.braille()
    attr = _HIDD_ATTRIBUTES(Size=ctypes.sizeof(_HIDD_ATTRIBUTES))
    hid.HidD_GetAttributes(h, ctypes.byref(attr))
    name = " ".join(x for x in (_string(h, "HidD_GetManufacturerString"),
                                _string(h, "HidD_GetProductString")) if x) or _("braille display")
    d.release()
    k32.CloseHandle(h)
    if not braille:
        return None
    log.info("Found %s (VID %04X PID %04X, version %04X): %s", name, attr.VendorID, attr.ProductID,
             attr.VersionNumber, p)
    return name


class Bar:
    """An open HID braille bar. `cells`, `name`, `write(cells, cursor)`, `close()`."""

    def __init__(self, path: str, h_write: int, h_read: int, d: _Descriptor, name: str,
                 on_gesture: Callable[[Gesture], None], on_lost: Callable[["Bar"], None],
                 blinks: bool = True):
        self.path, self.name, self._d = path, name, d
        self._hs, self._hl = h_write, h_read
        self._on_gesture, self._on_lost = on_gesture, on_lost
        self.blinks = blinks
        lines = [v for v in d.values(_OUTPUT) if v.UsagePage == PAGE and v.LinkUsage == LINE
                 and v.u.UsageMin in (CELL_8, CELL_6) and v.ReportCount > 0]
        if not lines:
            raise OSError("the display has no cell rows in its descriptor")
        # Multi-row bars (Monarch, Dot Pad as HID): all the rows, if they have the same cells (as NVDA);
        # the text continues from one row to the next.
        equal = [r for r in lines if r.ReportCount == lines[0].ReportCount]
        if len(equal) != len(lines):
            log.warning("Rows of different lengths (%s): using only the first", [r.ReportCount for r in lines])
            equal = lines[:1]
        self._lines = equal
        self.lines, self.columns = len(equal), equal[0].ReportCount
        self.cells = self.lines * self.columns
        self._meaning = buttons([{
            "pagina": b.UsagePage, "uso_min": b.u.UsageMin, "uso_max": b.u.UsageMax if b.IsRange else b.u.UsageMin,
            "indice_min": b.u.DataIndexMin, "indice_max": b.u.DataIndexMax if b.IsRange else b.u.DataIndexMin,
            "collezione": b.LinkCollection, "uso_collezione": b.LinkUsage, "pagina_collezione": b.LinkUsagePage,
        } for b in d.buttons()])
        log.info("Display %s: %d rows of %d cells, output reports %d bytes, input %d bytes, %d known keys",
                 name, self.lines, self.columns, d.caps.OutputReportByteLength, d.caps.InputReportByteLength,
                 len(self._meaning))
        log.info("Display keys: %s", ", ".join(
            f"{i}={p.name or f'cell{p.cell + 1}'}" for i, p in sorted(self._meaning.items())))
        self._chords = Chords()
        self._line: tuple[list[int], int | None] | None = None
        self._new = threading.Event()
        self._closed = False
        self._alive = 2                     # threads still open: the last one out frees the descriptor
        self._lock = threading.Lock()
        self._use_set_report = False
        threading.Thread(target=self._write, name="barra-scrivi", daemon=True).start()
        threading.Thread(target=self._read, name="barra-leggi", daemon=True).start()

    # --- from the reader's thread -----------------------------------------------------------------

    def write(self, cells: list[int], cursor: int | None) -> None:
        self._line = (list(cells[:self.cells]) + [0] * max(0, self.cells - len(cells)), cursor)
        self._new.set()

    def close(self) -> None:
        """Can be called from any thread: each of the two threads closes its own handle as it exits."""
        self._closed = True
        self._new.set()

    def _exits(self, h: int) -> None:
        _win()[2].CloseHandle(h)
        with self._lock:
            self._alive -= 1
            last = self._alive == 0
        if last:
            self._d.release()

    # --- writing -------------------------------------------------------------------------------

    def _write(self) -> None:
        try:
            self._write_while_open()
        finally:
            self._exits(self._hs)

    def _write_while_open(self) -> None:
        on, last = True, None
        while not self._closed:
            line = self._line
            blinks = self.blinks and line is not None and line[1] is not None
            arrived = self._new.wait(BLINK if blinks else None)
            self._new.clear()
            if self._closed:
                return
            line = self._line
            if line is None:
                continue
            on = True if arrived else (not on if blinks else True)
            cells = with_cursor(line[0], line[1], on)
            if cells == last:
                continue
            try:
                self._send(cells)
                last = cells
            except OSError as e:
                if not self._closed:
                    log.warning("Write to the display failed: %s", e)
                    self._lost()
                return

    def _send(self, cells: list[int]) -> None:
        lines = [(r.ReportID, r.LinkCollection, r.u.UsageMin, r.ReportCount) for r in self._lines]
        for rid, chunks in per_report(lines, cells):
            self._send_report(rid, chunks)

    def _send_report(self, rid: int, chunks: list) -> None:
        hid, __, k32 = _win()
        n = self._d.caps.OutputReportByteLength
        report = (ctypes.c_ubyte * n)()
        report[0] = rid
        for collection, use, chunk in chunks:
            data = (ctypes.c_ubyte * len(chunk))(*chunk)
            st = hid.HidP_SetUsageValueArray(_OUTPUT, PAGE, collection, use, data, len(chunk), self._d.pp, report, n)
            if st != _HIDP_OK:
                raise OSError(f"HidP_SetUsageValueArray: 0x{st & 0xFFFFFFFF:08X}")
        if not self._use_set_report:
            written = wintypes.DWORD()
            if k32.WriteFile(self._hs, report, n, ctypes.byref(written), None):
                return
            log.info("WriteFile to the display failed (error %d): trying HidD_SetOutputReport",
                     ctypes.get_last_error())
            self._use_set_report = True
        if not hid.HidD_SetOutputReport(self._hs, report, n):
            raise OSError(f"HidD_SetOutputReport failed (error {ctypes.get_last_error()})")

    # --- reading ---------------------------------------------------------------------------------

    def _read(self) -> None:
        try:
            self._read_while_open()
        finally:
            self._exits(self._hl)

    def _report(self, buf, n: int, ov: _OVERLAPPED) -> int | None:
        """A report into buf: how many bytes. None if the bar is closed or lost."""
        __, __, k32 = _win()
        read_back = wintypes.DWORD()
        if not k32.ReadFile(self._hl, buf, n, None, ctypes.byref(ov)):
            err = ctypes.get_last_error()
            if err != _IN_PROGRESS:
                if not self._closed:
                    log.warning("Read from the display failed (error %d)", err)
                    self._lost()
                return None
        while k32.WaitForSingleObject(ov.hEvent, 500) == _WAIT_TIMEOUT:
            if self._closed:
                k32.CancelIoEx(self._hl, ctypes.byref(ov))
                k32.GetOverlappedResult(self._hl, ctypes.byref(ov), ctypes.byref(read_back), True)
                return None
        if not k32.GetOverlappedResult(self._hl, ctypes.byref(ov), ctypes.byref(read_back), False):
            if not self._closed:
                log.warning("Read from the display failed (error %d)", ctypes.get_last_error())
                self._lost()
            return None
        return read_back.value

    def _read_while_open(self) -> None:
        hid, __, k32 = _win()
        n = self._d.caps.InputReportByteLength
        if not n:
            log.info("The display does not send key reports")
            return
        max_count = hid.HidP_MaxDataListLength(_INPUT, self._d.pp) or 64
        buf = (ctypes.c_ubyte * n)()
        event = k32.CreateEventW(None, True, False, None)
        try:
            while not self._closed:
                ov = _OVERLAPPED(hEvent=event)
                read_back = self._report(buf, n, ov)
                if read_back is None:
                    return
                self._interpret(buf, read_back, max_count)
        finally:
            k32.CloseHandle(event)

    def _interpret(self, buf, read_back: int, max_count: int) -> None:
        hid, __, __ = _win()
        data = (HIDP_DATA * max_count)()
        amount = wintypes.ULONG(max_count)
        st = hid.HidP_GetData(_INPUT, data, ctypes.byref(amount), self._d.pp, buf, read_back)
        if st != _HIDP_OK:
            log.info("Display report not read (0x%08X): %s", st & 0xFFFFFFFF, bytes(buf[:read_back]).hex())
            return
        down = frozenset(d.DataIndex for d in data[:amount.value]
                        if d.DataIndex in self._meaning and d.RawValue & 0xFF)
        unknown_pieces = [d.DataIndex for d in data[:amount.value] if d.DataIndex not in self._meaning]
        if unknown_pieces:
            log.debug("Display data without meaning: %s", unknown_pieces)
        g = self._chords.report(down, self._meaning)
        if g is not None:
            try:
                self._on_gesture(g)
            except Exception:
                log.exception("Display gesture not handled")

    def _lost(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._new.set()
        self._on_lost(self)


def _port(port: str | None) -> str:
    """The port of the settings: COM5, AUTO, or a path of the Mac, which keeps its case."""
    return port if port and port.startswith("/") else (port or "auto").upper()


class Finder:
    """Looks for the bar and keeps it connected. Talks to the reader only through `send`."""

    def __init__(self, send: Callable[[tuple], None], blinks: bool = True, each: float = EVERY,
                 vendors: bool = False, exclude: set[str] | None = None, driver: str = "auto",
                 port: str = "auto", brltty: bool = False, attempts: int | None = None):
        """attempts: after so many searches without a bar the finder stops (the copy on the secure desktop: the
        bar the user's Grillo did not leave is not waited for); None, it looks for ever."""
        self._send, self.blinks, self._every = send, blinks, each
        self.attempts = attempts
        self.vendors = vendors       # manufacturer drivers first (braille_vendors/, experimental)
        # Chosen by hand (braille.driver, braille.port): only that family, and on that port if there is one.
        self.driver, self.port = driver or "auto", _port(port)
        self.brltty = brltty               # last attempt: BRLTTY, if it runs on the PC (braille_brlapi.py)
        self._brltty_said = False
        self._brltty_after = 0.0            # without BRLTTY it is tried again now and then, not on every pass
        self._port_said = False
        self._bt_after: dict[str, float] = {}     # Bluetooth ports: when to try them again (a bar that is off turns on later)
        self._unsupported: set[tuple[int, int]] = set()   # already announced, while they stay connected
        self._seen_usb: set[tuple[int, int]] = set()
        self._usb_after = 0.0
        self._hid_after: dict[str, float] = {}   # HID devices that do not open: tried again now and then
        self._modules: list | None = None
        self._discarded_vendors: set[str] = set()
        self._tries: dict[str, int] = {}    # manufacturer bars that did not answer, and how many times
        self._lock = threading.Lock()         # self.bar between the finding thread and whoever loses or stops it
        self._lost_early: set[int] = set()    # bars lost while they were still connecting
        # Ports never to touch: Grillo's board (board.port). Help Tech's FTDI chip is also in
        # many other boards, and sending it a bar's commands would disturb them.
        self._exclude = {p.upper() for p in (exclude or ()) if p}
        self._stop = threading.Event()
        self._wake = threading.Event()
        self.bar: Bar | None = None
        self._discarded: set[str] = set()   # devices already seen that are not bars
        self._busy: set[str] = set()   # bars another program holds open: announced once
        self._denied: set[str] = set()   # bars macOS does not let Grillo open: announced once
        threading.Thread(target=self._run, name="barra-cerca", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        with self._lock:
            b, self.bar = self.bar, None
        if b:
            b.close()

    def _run(self) -> None:
        if sys.platform not in ("win32", "darwin"):
            return
        from . import braille_io

        log.info("Looking for an HID braille display")
        searches = 0
        while not self._stop.is_set():
            if self.bar is None:
                braille_io.wait_closed(2)   # the pauses some displays want; one still stuck is not opened: claim()
                if self._stop.is_set():
                    return
                try:
                    self._find()
                    self._warn_unsupported()
                except Exception:
                    log.exception("Display search failed")
                searches += 1
                if self.bar is None and self.attempts is not None and searches >= self.attempts:
                    log.info("No braille display after %d searches: stopped", searches)
                    self.stop()
                    return
            self._wake.wait(self._every)
            self._wake.clear()

    def _find(self) -> None:
        if self.driver == "brltty":
            self._try_brltty(say_it=True)
            return
        if self.driver not in ("auto", "hid"):
            if self.port != "AUTO":
                self._try_port()
            else:
                self._try_vendors(only=self.driver)
            return
        if self.driver == "auto" and self.vendors and self._try_vendors():
            return
        present_ones = paths()
        self._discarded &= set(present_ones)
        self._busy &= set(present_ones)
        self._denied &= set(present_ones)
        for p in present_ones:
            if p in self._discarded or self._stop.is_set():
                continue
            name = _display_name(p)
            if name is None:
                self._discarded.add(p)
                continue
            if self._connect(p, name):
                return
        if (self.driver == "auto" and self.brltty and self.bar is None and not self._stop.is_set()
                and time.monotonic() >= self._brltty_after):
            if not self._try_brltty():
                self._brltty_after = time.monotonic() + 30.0

    def _say_busy(self, p: str, name: str) -> None:
        """Once for each display another program holds."""
        if p not in self._busy:
            self._busy.add(p)
            self._send(("barra_avviso", _("Braille display {name} is in use by another program").format(name=name)))

    def _say_denied(self, p: str, name: str) -> None:
        """Once for each display macOS does not let Grillo open."""
        if p not in self._denied:
            self._denied.add(p)
            self._send(("barra_avviso", _("macOS does not let Grillo use the braille display {name}. In System Settings, "
                                          "Privacy and security, Input monitoring, turn on Grillo or the program you "
                                          "started it from").format(name=name)))

    def _connect_mac(self, p: str, name: str) -> bool:
        from . import braille_io
        from .mac import hid as mac_hid

        device = None
        try:
            braille_io.claim(p)
        except OSError as e:
            log.info("The display %s: %s", name, e)
            return False     # a write to it is stuck: at the next pass
        try:
            device = mac_hid.Device(p)
            bar = mac_hid.Bar(p, device, name, self._gesture, self._lost, self.blinks)
        except BaseException as e:
            if device is not None:
                device.release()
            braille_io.free(p)
            if not isinstance(e, OSError):
                raise
            log.warning("The display %s cannot be used: %s", name, e)
            if device is not None:
                self._discarded.add(p)
            elif e.errno == mac_hid.BUSY:
                self._say_busy(p, name)
            elif e.errno == mac_hid.DENIED:
                self._say_denied(p, name)
            return False
        return self._keep(bar)

    def _connect(self, p: str, name: str) -> bool:
        if MAC:
            return self._connect_mac(p, name)
        __, __, k32 = _win()
        hs, err = _open(p, _GENERIC_READ | _GENERIC_WRITE)
        hl = None
        if hs is not None:
            hl, err = _open(p, _GENERIC_READ, _OVERLAPPED_FLAG)
        if hs is None or hl is None:
            if hs is not None:
                k32.CloseHandle(hs)
            log.warning("Cannot open %s (error %d)", name, err)
            if err in (_ERROR_SHARING, _ERROR_ACCESS):
                self._say_busy(p, name)
            return False
        try:
            d = _Descriptor(hs)
            bar = Bar(p, hs, hl, d, name, self._gesture, self._lost, self.blinks)
        except Exception as e:
            log.warning("The display %s cannot be used: %s", name, e)
            k32.CloseHandle(hs)
            k32.CloseHandle(hl)
            self._discarded.add(p)
            return False
        return self._keep(bar)

    def _try_brltty(self, say_it: bool = False) -> bool:
        """BRLTTY, if it runs: the bar it holds (the families Grillo cannot use on its own). Without BRLTTY the
        pipe is not there and the attempt costs almost nothing."""
        from . import braille_brlapi

        with self._lock:
            self._lost_early.clear()
        try:
            bar = braille_brlapi.Driver(self._gesture, self._lost, self.blinks)
        except Exception as e:
            (log.warning if say_it and not self._brltty_said else log.debug)("BRLTTY not available: %s", e)
            if say_it and not self._brltty_said:
                self._brltty_said = True
                self._send(("barra_avviso", _("BRLTTY is not answering: check that it is installed and on. I will keep trying")))
            return False
        self._brltty_said = False
        return self._keep(bar)

    def _warn_unsupported(self) -> None:
        """A bar Grillo recognizes but cannot use: says so once, as soon as it is connected."""
        if self.bar is not None:
            return
        from . import braille_io

        now = time.monotonic()
        if now < self._usb_after:
            return
        self._usb_after = now + 10.0   # listing all the USB devices is costly: not on every pass
        present_ones = {vp for vp in braille_io.usb_present() if vp[0] in braille_io.UNSUPPORTED}
        self._unsupported &= present_ones
        seen_before, self._seen_usb = self._seen_usb, present_ones
        for vid, pid in sorted(present_ones - self._unsupported):
            # Only if it was already there on the previous pass and has not connected in the meantime: a recent Focus just plugged in
            # shows up as USB a moment before its HID part, which Grillo then uses.
            if (vid, pid) in seen_before:
                self._unsupported.add((vid, pid))
                log.info("Unsupported display connected: %04X:%04X", vid, pid)
                self._send(("barra_avviso", braille_io.unsupported_warning(vid)))

    def _loaded_modules(self, only: str | None = None) -> list:
        from . import braille_vendors

        if self._modules is None:
            self._modules = braille_vendors.driver()
            log.info("Manufacturer drivers: %s", ", ".join(m.NAME for m in self._modules) or "none")
        return [m for m in self._modules if only is None or m.__name__.rsplit(".", 1)[-1] == only]

    def _try_port(self) -> bool:
        """The family and port chosen by hand (a bar over Bluetooth, or on a serial cable): that one is tried,
        until the bar answers."""
        from . import braille_io

        app_modules = self._loaded_modules(self.driver)
        if not app_modules:
            return False
        m = app_modules[0]
        t = braille_io.Found("seriale", 0, 0, self.port, _("{name} on {port}").format(name=m.NAME, port=self.port))
        with self._lock:
            self._lost_early.clear()
        try:
            bar = m.Driver(t, self._gesture, self._lost, self.blinks)
        except Exception as e:
            (log.debug if self._port_said else log.warning)("Driver %s on port %s: %s", m.NAME, self.port, e)
            if not self._port_said:
                self._port_said = True
                self._send(("barra_avviso", _("No {name} display answers on port {port}. I will keep trying").format(
                    name=m.NAME, port=self.port)))
            return False
        self._port_said = False
        return self._keep(bar)

    def _try_vendors(self, only: str | None = None) -> bool:
        """Bars with the manufacturer's protocol, recognized by VID and PID as NVDA does. only: a family
        chosen by hand (braille.driver)."""
        from . import braille_io, braille_vendors

        with self._lock:
            self._lost_early.clear()   # only the ones lost during this pass count
        chosen_modules = self._loaded_modules(only)
        now = time.monotonic()
        skip = self._discarded_vendors | {p for p, when in self._hid_after.items() if now < when}
        failed: set[str] = set()
        serials, bluetooth = braille_io.ports_present()
        found_ones = braille_io.hid_present(skip, failed) + serials + bluetooth
        for p in failed:
            self._hid_after[p] = now + 30.0
        present_ones = {t.where for t in found_ones} | set(paths())
        self._discarded_vendors &= present_ones
        now = time.monotonic()
        for t in found_ones:
            closing = False     # Grillo itself has not let go of it yet
            if t.where in self._discarded_vendors or t.where.upper() in self._exclude or self._stop.is_set():
                continue
            if t.bluetooth and now < self._bt_after.get(t.where, 0.0):
                continue
            app_modules = braille_vendors.for_device(t, chosen_modules)
            if not app_modules:
                if t.bluetooth and not t.name:
                    self._bt_after[t.where] = now + 30.0   # the pairing's name cannot be read yet: later
                else:
                    self._discarded_vendors.add(t.where)   # it is not in any family: not reopened while it stays plugged in
                continue
            log.info("Possible display %s: %s", "/".join(m.NAME for m in app_modules), t)
            retry = False
            for m in app_modules:
                try:
                    bar = m.Driver(t, self._gesture, self._lost, self.blinks)
                except OSError as e:
                    log.warning("Driver %s on %s: %s", m.NAME, t.where, e)
                    if e.errno in _HELD:
                        retry = True   # another reader holds it: when it lets go, it is taken
                        self._say_busy(t.where, t.name or m.NAME)
                    elif MAC and e.errno == errno.EAGAIN:
                        closing = True
                        break
                    elif MAC and t.kind == "hid" and e.errno == 1:
                        self._say_denied(t.where, t.name or m.NAME)
                    elif "no response" in str(e):
                        retry = True   # just plugged in, or still half on: tried a few times more
                    continue
                except Exception:
                    log.exception("Driver %s on %s failed", m.NAME, t.where)
                    continue
                if self._keep(bar):
                    self._tries.pop(t.where, None)
                    return True
            if closing:
                continue
            if t.bluetooth:
                # Paired but off or far away: the port stays, tried now and then (opening it takes seconds).
                self._bt_after[t.where] = time.monotonic() + 30.0
                continue
            n = self._tries.get(t.where, 0) + 1
            if retry and n < 3 or t.where in self._busy or t.where in self._denied:
                self._tries[t.where] = n
            else:
                self._tries.pop(t.where, None)
                self._discarded_vendors.add(t.where)
        return False

    def _keep(self, bar) -> bool:
        """The newly connected bar becomes Grillo's, if it was not lost in the meantime and nobody
        stopped the search."""
        with self._lock:
            lost = id(bar) in self._lost_early
            self._lost_early.discard(id(bar))
            if lost or self._stop.is_set():
                keep = False
            else:
                self.bar, keep = bar, True
        if not keep:
            bar.close()
            return False
        self._send(("barra", bar))
        return True

    def _gesture(self, g: Gesture) -> None:
        self._send(("barra_tasti", g, time.perf_counter()))

    def _lost(self, bar) -> None:
        with self._lock:
            if bar is not self.bar:
                # Still connecting (or already replaced): the search discards it as soon as it finishes connecting it.
                self._lost_early.add(id(bar))
                return
            self.bar = None
        bar.close()
        log.info("Display %s unplugged", bar.name)
        self._send(("barra", None))
        self._wake.set()
