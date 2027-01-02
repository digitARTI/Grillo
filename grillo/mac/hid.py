# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The HID devices on macOS, for the braille displays: what hid.dll and SetupAPI do in braille_hid.py and braille_io.py.

- The devices come from the registry of IOKit, which is read without opening them: no permission is asked for and the
  keyboards are never touched. A device is called "hid:<its number in the registry>".
- macOS has nothing like HidP_*: Descriptor reads the report descriptor here, and answers with the names of the
  Windows structures, so that Bar is the one of braille_hid.py with other reads and writes.
- macOS gives and takes the reports without the first byte when the device does not number them; here they always have
  it (0 in that case), as on Windows.

Nothing of IOKit is loaded until a device is looked for: the rest is tried on every system. No display of the standard
was tried on a Mac yet.
"""

import ctypes
import functools
import logging
import threading
from types import SimpleNamespace
from typing import Callable

from .. import braille_hid as h

log = logging.getLogger("grillo.barra")

INPUT, OUTPUT, FEATURE = 0, 1, 2              # IOHIDReportType
_EXCLUSIVE = 0xE00002C5                       # kIOReturnExclusiveAccess
_NOT_PERMITTED = (0xE00002E2, 0xE00002C1)     # kIOReturnNotPermitted, kIOReturnNotPrivileged
BUSY = 32                                     # the error the search reads as "held by another program"
DENIED = 1                                    # and the one it reads as "macOS does not permit it"
# Generic Desktop (keyboards, mice) and Consumer (volume, media): never a display. What is typed there is not looked at.
_TYPING = (0x01, 0x0C)
_HUMANWARE = 0x93                             # the page the Brailliant driver looks for
_LONGEST = 65536                              # bits: a field longer than this is a broken descriptor


def error(result: int, what: str) -> OSError:
    """The error of an IOKit answer."""
    result &= 0xFFFFFFFF
    if result == _EXCLUSIVE:
        return OSError(BUSY, f"{what} is held by another program")
    if result in _NOT_PERMITTED:
        return OSError(DENIED, f"macOS does not permit {what}")
    return OSError(f"{what}: IOKit error 0x{result:08X}")


# --- the report descriptor --------------------------------------------------------------------

class Descriptor:
    """The report descriptor of a device: its page, the sizes of its reports, the rows of cells and the buttons.

    Windows gives every collection of a device as a device of its own, macOS all of them together: a display with a
    keyboard is one device. Here the reports of the keyboard do not exist (size 0), and on a display of the standard
    the rows and the keys are only those of its braille collection."""

    def __init__(self, raw: bytes):
        self.page = self.usage = 0
        self.numbered = False
        self._bits: dict[tuple[int, int], int] = {}              # (kind, report) -> its bits, without the number
        self._values: dict[int, list] = {INPUT: [], OUTPUT: [], FEATURE: []}
        self._buttons: list[SimpleNamespace] = []
        self._bit_of: list[tuple[int, int, int | None]] = []     # index -> (report, bit, None), or the value of an array
        self._arrays: list[tuple[int, int, int, int, int, int]] = []   # report, bit, size, count, lowest, first index
        fields = self._parse(raw)
        pages = [top[0] for *_, top in fields] or [self.page]
        self._hidden = {(kind, state["report"]) for kind, _, state, *_, top in fields if top[0] in _TYPING}
        self._mine = (lambda page: page == h.PAGE) if h.PAGE in pages else (lambda page: page not in _TYPING)
        for kind, flags, state, usages, collection, top in fields:
            self._field(kind, flags, state, usages, collection, top[0])
        self.page, self.usage = next((top for *_, top in fields if self._mine(top[0])), (self.page, self.usage))
        self.longest_input = (max((n for (k, _), n in self._bits.items() if k == INPUT), default=0) + 7) // 8 + 1
        seen = {key: n for key, n in self._bits.items() if key not in self._hidden}
        longest = {kind: max((n for (k, _), n in seen.items() if k == kind), default=0)
                   for kind in (INPUT, OUTPUT, FEATURE)}
        sizes = {kind: (n + 7) // 8 + 1 if n else 0 for kind, n in longest.items()}
        self.caps = SimpleNamespace(UsagePage=self.page, Usage=self.usage, InputReportByteLength=sizes[INPUT],
                                    OutputReportByteLength=sizes[OUTPUT], FeatureReportByteLength=sizes[FEATURE])

    def _parse(self, raw: bytes) -> list[tuple]:
        """The fields: (kind, flags, state, usages, collection, (page, usage) of the collection that holds them all)."""
        out = []
        state = {"page": 0, "size": 0, "count": 0, "report": 0, "low": 0}
        saved: list[dict] = []
        usages: list[tuple[int, int, int]] = []                  # (page, first, last)
        first = None
        collections: list[tuple[int, int, int]] = [(0, 0, 0)]    # (number, page, usage)
        number, at = 0, 0
        while at < len(raw):
            prefix = raw[at]
            if prefix == 0xFE:                                   # a long item: nothing of ours
                at += 3 + (raw[at + 1] if at + 1 < len(raw) else 0)
                continue
            n = (0, 1, 2, 4)[prefix & 3]
            data = raw[at + 1:at + 1 + n]
            if len(data) < n:
                break                                            # cut short: what was read so far counts
            value = int.from_bytes(data, "little")
            at += 1 + n
            tag = prefix & 0xFC
            if tag in (0x08, 0x18, 0x28):                        # a usage of four bytes has its page too
                page, use = (value >> 16, value & 0xFFFF) if n == 4 else (state["page"], value)
                if tag == 0x08:
                    usages.append((page, use, use))
                elif tag == 0x18:
                    first = (page, use)
                elif first is not None:
                    usages.append((first[0], first[1], max(first[1], use)))
                    first = None
            elif tag == 0x04:
                state["page"] = value
            elif tag == 0x14:
                state["low"] = int.from_bytes(data, "little", signed=True)
            elif tag == 0x74:
                state["size"] = value
            elif tag == 0x94:
                state["count"] = value
            elif tag == 0x84:
                state["report"], self.numbered = value, True
            elif tag == 0xA4:
                saved.append(dict(state))
            elif tag == 0xB4 and saved:
                state = saved.pop()
            elif tag == 0xA0:
                page, use = usages[0][:2] if usages else (0, 0)
                number += 1
                collections.append((number, page, use))
                if number == 1:
                    self.page, self.usage = page, use
                usages, first = [], None
            elif tag == 0xC0:
                if len(collections) > 1:
                    collections.pop()
                usages, first = [], None
            elif tag in (0x80, 0x90, 0xB0):
                kind = {0x80: INPUT, 0x90: OUTPUT, 0xB0: FEATURE}[tag]
                top = collections[1][1:] if len(collections) > 1 else (0, 0)
                out.append((kind, value, dict(state), usages, collections[-1], top))
                usages, first = [], None
        return out

    def _field(self, kind: int, flags: int, state: dict, usages: list, collection: tuple,
               top: int) -> None:
        size, count, report = state["size"], state["count"], state["report"]
        if size * count > _LONGEST:
            raise OSError("the report descriptor is broken")
        bit = self._bits.get((kind, report), 0)
        self._bits[kind, report] = bit + size * count
        if flags & 1 or not usages or not size or not count:     # a constant: padding
            return
        if not self._mine(top) or (kind, report) in self._hidden:
            return
        number, page, use = collection
        common = {"ReportID": report, "LinkCollection": number, "LinkUsagePage": page, "LinkUsage": use}
        variable = bool(flags & 2)
        if size > 1 and variable:
            self._values[kind].append(SimpleNamespace(
                UsagePage=usages[0][0], u=SimpleNamespace(UsageMin=usages[0][1]), ReportCount=count, BitSize=size,
                bit=bit, **common))
            return
        if kind != INPUT:
            return
        start = len(self._bit_of)
        # Buttons: a bit for each usage (the last one is for all the bits left: the routing keys), or an array,
        # where the report holds the numbers of the ones that are down.
        left = count if variable else sum(b - a + 1 for _, a, b in usages)
        for i, (p, a, b) in enumerate(usages):
            n = min(left, b - a + 1)
            if variable and i == len(usages) - 1 and a == b:
                n = left
            if n <= 0:
                break
            at = len(self._bit_of)
            self._bit_of += [(report, bit + (at + k - start), None) if variable else (report, -1, at + k - start)
                             for k in range(n)]
            self._buttons.append(SimpleNamespace(
                UsagePage=p, IsRange=n > 1, u=SimpleNamespace(
                    UsageMin=a, UsageMax=b, DataIndexMin=at, DataIndexMax=at + n - 1), **common))
            left -= n
        if not variable:
            self._arrays.append((report, bit, size, count, state["low"], start))

    def braille(self) -> bool:
        return self.page == h.PAGE

    def values(self, kind: int) -> list:
        return self._values[kind]

    def buttons(self) -> list:
        """In the reverse order of the descriptor, as Windows gives them (braille_hid.buttons)."""
        return self._buttons[::-1]

    def size(self, kind: int, report: int) -> int:
        """How many bytes that report is, with its number; 0 if the device does not have it, or it is its keyboard's."""
        n = 0 if (kind, report) in self._hidden else self._bits.get((kind, report), 0)
        return (n + 7) // 8 + 1 if n else 0

    def down(self, report: bytes) -> frozenset[int] | None:
        """The indexes of the buttons down in an input report (its number first); None if it has no buttons."""
        rid, bits = report[0], int.from_bytes(report[1:], "little")
        out, known = set(), False
        for index, (r, bit, place) in enumerate(self._bit_of):
            if r == rid and place is None:
                known = True
                if bits >> bit & 1:
                    out.add(index)
        for r, bit, size, count, low, start in self._arrays:
            if r == rid:
                known = True
                for k in range(count):
                    index = start + (bits >> (bit + k * size) & ((1 << size) - 1)) - low
                    if start <= index < len(self._bit_of) and self._bit_of[index] == (r, -1, index - start):
                        out.add(index)
        return frozenset(out) if known else None


# --- IOKit --------------------------------------------------------------------------------------

_CALLBACK = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_int32, ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32,
                             ctypes.POINTER(ctypes.c_uint8), ctypes.c_long)


@functools.lru_cache(maxsize=1)
def _kit():
    """(IOKit, CoreFoundation, the name of the default run loop mode)."""
    io = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
    cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    p, u32, i32, n = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int32, ctypes.c_long
    for lib, name, back, takes in (
            (io, "IOServiceMatching", p, [ctypes.c_char_p]),
            (io, "IOServiceGetMatchingServices", i32, [u32, p, ctypes.POINTER(u32)]),
            (io, "IOServiceGetMatchingService", u32, [u32, p]),
            (io, "IOIteratorNext", u32, [u32]),
            (io, "IOObjectRelease", i32, [u32]),
            (io, "IORegistryEntryGetRegistryEntryID", i32, [u32, ctypes.POINTER(ctypes.c_uint64)]),
            (io, "IORegistryEntryIDMatching", p, [ctypes.c_uint64]),
            (io, "IORegistryEntryCreateCFProperty", p, [u32, p, p, u32]),
            (io, "IOHIDDeviceCreate", p, [p, u32]),
            (io, "IOHIDDeviceOpen", i32, [p, u32]),
            (io, "IOHIDDeviceClose", i32, [p, u32]),
            (io, "IOHIDDeviceSetReport", i32, [p, i32, n, p, n]),
            (io, "IOHIDDeviceGetReport", i32, [p, i32, n, p, ctypes.POINTER(n)]),
            (io, "IOHIDDeviceRegisterInputReportCallback", None, [p, p, n, p, p]),
            (io, "IOHIDDeviceScheduleWithRunLoop", None, [p, p, p]),
            (io, "IOHIDDeviceUnscheduleFromRunLoop", None, [p, p, p]),
            (cf, "CFRunLoopGetCurrent", p, []),
            (cf, "CFRunLoopRunInMode", i32, [p, ctypes.c_double, ctypes.c_bool]),
            (cf, "CFStringCreateWithCString", p, [p, ctypes.c_char_p, u32]),
            (cf, "CFRelease", None, [p])):
        f = getattr(lib, name)
        f.restype, f.argtypes = back, takes
    return io, cf, p.in_dll(cf, "kCFRunLoopDefaultMode")


@functools.lru_cache(maxsize=32)
def _name(s: str) -> int:
    return _kit()[1].CFStringCreateWithCString(None, s.encode(), 0x08000100)   # UTF-8


def _plain(value):
    if isinstance(value, (int, float)):
        return int(value)
    return str(value) if isinstance(value, str) else bytes(value)


def _property(service: int, name: str, convert: Callable = _plain):
    """A property of a registry entry: a number, a text or bytes; None if it is not there."""
    import objc

    io, cf, _ = _kit()
    found = io.IORegistryEntryCreateCFProperty(service, _name(name), None, 0)
    if not found:
        return None
    try:
        with objc.autorelease_pool():
            return convert(objc.objc_object(c_void_p=found))
    except (TypeError, ValueError, AttributeError):
        return None
    finally:
        cf.CFRelease(found)


def _number(service: int, name: str) -> int:
    v = _property(service, name)
    return v if isinstance(v, int) else 0


def _text(service: int, name: str) -> str:
    v = _property(service, name)
    return v.strip() if isinstance(v, str) else ""


def _pairs(service: int) -> list[tuple[int, int]]:
    """(page, usage) of every collection of a device. PrimaryUsagePage is only the first: a display with a keyboard
    may call itself a keyboard."""
    def convert(array):
        dicts = [array.objectAtIndex_(i) for i in range(array.count())]
        return [(int(d.objectForKey_("DeviceUsagePage")), int(d.objectForKey_("DeviceUsage"))) for d in dicts]

    return (_property(service, "DeviceUsagePairs", convert)
            or [(_number(service, "PrimaryUsagePage"), _number(service, "PrimaryUsage"))])


def _page(service: int) -> int | None:
    """The page a driver of a manufacturer finds: its own, else the one of the standard. None for a keyboard, a mouse
    or a remote control alone: no driver is tried on them, whatever their VID and PID."""
    pages = [page for page, _ in _pairs(service) if page not in _TYPING]
    return min(pages, key=lambda page: (page != _HUMANWARE, page == h.PAGE), default=None)


def _each(kind: str, look: Callable[[int], object]) -> list:
    """look(service) for every service of that class present now."""
    io, _, _ = _kit()
    services, out = ctypes.c_uint32(), []
    if io.IOServiceGetMatchingServices(0, io.IOServiceMatching(kind.encode()), ctypes.byref(services)) != 0:
        return out
    try:
        while service := io.IOIteratorNext(services):
            try:
                out.append(look(service))
            finally:
                io.IOObjectRelease(service)
    finally:
        io.IOObjectRelease(services)
    return out


def _path(service: int) -> str:
    n = ctypes.c_uint64()
    _kit()[0].IORegistryEntryGetRegistryEntryID(service, ctypes.byref(n))
    return f"hid:{n.value:x}"


def _service(path: str) -> int:
    """The service of a path, to be released; OSError if it is not there any more."""
    io, _, _ = _kit()
    service = io.IOServiceGetMatchingService(0, io.IORegistryEntryIDMatching(int(path.removeprefix("hid:"), 16)))
    if not service:
        raise OSError(f"{path} is not there any more")
    return service


def paths() -> list[str]:
    """The names of all the HID devices present."""
    return _each("IOHIDDevice", _path)


def present(skip: set[str] | None = None) -> list:
    """The HID devices that can be a display, as braille_io.hid_present gives them."""
    from ..braille_io import Found

    def look(service):
        path = _path(service)
        page = None if skip and path in skip else _page(service)
        if page is None:
            return None
        return Found("hid", _number(service, "VendorID"), _number(service, "ProductID"), path, _text(service, "Product"),
                     page)

    return [t for t in _each("IOHIDDevice", look) if t is not None]


def usb_present() -> list[tuple[int, int]]:
    """VID and PID of all the USB devices connected."""
    return _each("IOUSBHostDevice", lambda s: (_number(s, "idVendor"), _number(s, "idProduct")))


def display_name(path: str) -> str | None:
    """The name of a display of the standard; None if the device is something else."""
    from ..i18n import _

    try:
        service = _service(path)
    except OSError:
        return None
    try:
        if h.PAGE not in (page for page, _usage in _pairs(service)):
            return None
        name = " ".join(x for x in (_text(service, "Manufacturer"), _text(service, "Product")) if x)
        log.info("Found %s (VID %04X PID %04X): %s", name, _number(service, "VendorID"), _number(service, "ProductID"), path)
        return name or _("braille display")
    finally:
        _kit()[0].IOObjectRelease(service)


class Device:
    """An open HID device. release() when nobody reads or writes any more."""

    def __init__(self, path: str):
        io, cf, _ = _kit()
        self.path = path
        service = _service(path)
        try:
            self.vid, self.pid = _number(service, "VendorID"), _number(service, "ProductID")
            self.product = _text(service, "Product")
            self.d = Descriptor(_property(service, "ReportDescriptor") or b"")
            self._ref = io.IOHIDDeviceCreate(None, service)
        finally:
            io.IOObjectRelease(service)
        if not self._ref:
            raise OSError(f"{path} could not be opened")
        result = io.IOHIDDeviceOpen(self._ref, 0)       # shared: VoiceOver may hold it for itself
        if result != 0:
            cf.CFRelease(self._ref)
            self._ref = None
            raise error(result, path)

    def send(self, report: bytes, kind: int = OUTPUT) -> None:
        """A whole report, its number first. OSError if the device does not take it."""
        data = report if self.d.numbered else report[1:]
        buf = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
        result = _kit()[0].IOHIDDeviceSetReport(self._ref, kind, report[0], buf, len(data))
        if result != 0:
            raise error(result, "write to the display")

    def get(self, kind: int, number: int) -> bytes:
        size = (self.d.size(kind, number) or 2) - (not self.d.numbered)
        buf, n = (ctypes.c_uint8 * size)(), ctypes.c_long(size)
        if self.d.numbered:
            buf[0] = number
        result = _kit()[0].IOHIDDeviceGetReport(self._ref, kind, number, buf, ctypes.byref(n))
        if result != 0:
            raise error(result, "read from the display")
        return (b"" if self.d.numbered else b"\0") + bytes(buf[:n.value])

    def read(self, receive: Callable[[bytes], None], closed: Callable[[], bool]) -> bool:
        """Gives receive every input report, its number first, until closed(): True. False if the device went away.
        macOS brings the reports to the run loop of a thread: it is the one of whoever calls."""
        io, cf, mode = _kit()
        size = max(self.d.longest_input, 64)
        buf = (ctypes.c_uint8 * size)()

        def arrived(_context, result, _sender, _kind, _number, report, n):
            if result == 0 and n > 0:
                data = bytes(report[:n])
                try:
                    receive(data if self.d.numbered else b"\0" + data)
                except Exception:
                    log.exception("Display report %d not handled (%d bytes)", data[0] if self.d.numbered else 0, n)

        callback = _CALLBACK(arrived)
        loop = cf.CFRunLoopGetCurrent()
        io.IOHIDDeviceRegisterInputReportCallback(self._ref, buf, size, ctypes.cast(callback, ctypes.c_void_p), None)
        io.IOHIDDeviceScheduleWithRunLoop(self._ref, loop, mode)
        try:
            while not closed():
                if cf.CFRunLoopRunInMode(mode, 0.5, False) == 1:     # kCFRunLoopRunFinished: no device in the loop
                    return False
                if self._gone():
                    return False
            return True
        finally:
            io.IOHIDDeviceRegisterInputReportCallback(self._ref, buf, size, None, None)
            io.IOHIDDeviceUnscheduleFromRunLoop(self._ref, loop, mode)

    def _gone(self) -> bool:
        try:
            _kit()[0].IOObjectRelease(_service(self.path))
            return False
        except OSError:
            return True

    def release(self) -> None:
        io, cf, _ = _kit()
        ref, self._ref = self._ref, None
        if ref:
            io.IOHIDDeviceClose(ref, 0)
            cf.CFRelease(ref)


# --- what the search and the drivers use -----------------------------------------------------------

class Bar(h.Bar):
    """A display of the standard on macOS: the Bar of Windows, with the reports made and read here."""

    def __init__(self, path: str, device: Device, name: str, on_gesture, on_lost, blinks: bool = True):
        self._device = device
        super().__init__(path, None, None, device.d, name, on_gesture, on_lost, blinks)

    def _exits(self, _handle) -> None:
        with self._lock:
            self._alive -= 1
            last = self._alive == 0
        if last:
            from .. import braille_io

            self._device.release()
            braille_io.free(self.path)

    def _send_report(self, rid: int, chunks: list) -> None:
        if self._closed:
            raise OSError("the display is closed")     # after a stuck write: the other rows are old
        rows = {(r.LinkCollection, r.u.UsageMin): r for r in self._lines if r.ReportID == rid}
        bits = 0
        for collection, use, chunk in chunks:
            row = rows[collection, use]
            for k, cell in enumerate(chunk):
                bits |= (cell & ((1 << row.BitSize) - 1)) << (row.bit + k * row.BitSize)
        self._device.send(bytes([rid]) + bits.to_bytes(self._d.size(OUTPUT, rid) - 1, "little"))

    def _read_while_open(self) -> None:
        if not self._device.read(self._report_in, lambda: self._closed) and not self._closed:
            log.warning("The display %s went away", self.name)
            self._lost()

    def _report_in(self, report: bytes) -> None:
        down = self._d.down(report)
        if down is None:
            return    # of its keyboard, or without keys: what it holds may be what is typed, and is not logged
        g = self._chords.report(down, self._meaning)
        if g is not None:
            self._on_gesture(g)


class HidPort:
    """braille_io.HidPort on macOS: the same names and the same reports, for the drivers of the manufacturers."""

    def __init__(self, path: str, receive: Callable[[bytes], None], lost: Callable[[], None] | None = None):
        from .. import braille_io

        self.path = path
        self._receive, self._lost = receive, lost
        self.only: threading.Thread | None = None      # while closing: the one thread that may still write
        braille_io.claim(path)
        try:
            self._device = d = Device(path)
            if d.d.page in _TYPING:
                d.release()
                raise OSError(f"{path} is a keyboard, a mouse or a remote control")
        except BaseException:
            braille_io.free(path)
            raise
        c = d.d.caps
        self.read_size, self.write_size, self.dim_feature = (c.InputReportByteLength, c.OutputReportByteLength,
                                                             c.FeatureReportByteLength)
        self.vid, self.pid, self.product = d.vid, d.pid, d.product
        self._closed = False
        self._arrived = threading.Event()
        self._lock = threading.Lock()
        log.info('HID %04X:%04X "%s" opened: input %d, output %d, feature %d bytes', self.vid, self.pid,
                 self.product, self.read_size, self.write_size, self.dim_feature)
        threading.Thread(target=self._read, name="display-hid-read", daemon=True).start()

    def write(self, data: bytes) -> None:
        # Each report as long as the descriptor says: what Windows does by itself with the ones filled up to the longest.
        data = bytes(data)
        size = self._device.d.size(OUTPUT, data[0]) if data else 0
        if not size:
            raise OSError("the device has no such output report")
        with self._lock:
            if self._closed or self.only not in (None, threading.current_thread()):
                raise OSError("the display is closed")
            self._device.send(data[:size].ljust(size, b"\0"))

    set_output_report = write

    def read_feature(self, number: int | bytes) -> bytes:
        number = number[0] if isinstance(number, (bytes, bytearray)) else number
        with self._lock:
            if self._closed:
                raise OSError("the display is closed")
            return self._device.get(FEATURE, number).ljust(self.dim_feature, b"\0")

    def wait_for(self, seconds: float) -> bool:
        ok = self._arrived.wait(seconds)
        self._arrived.clear()
        return ok

    def close(self) -> None:
        self._closed = True   # the reading thread notices within half a second and closes the device

    def _take(self, report: bytes) -> None:
        if not self._device.d.size(INPUT, report[0]):
            return    # of its keyboard
        try:
            self._receive(report.ljust(self.read_size, b"\0"))
        finally:
            self._arrived.set()

    def _read(self) -> None:
        there = True
        try:
            there = self._device.read(self._take, lambda: self._closed)
        finally:
            from .. import braille_io

            with self._lock:      # nobody is writing
                lost, self._closed = not there and not self._closed, True
                self._device.release()
            braille_io.free(self.path)
        if lost:
            log.warning("HID display %s went away", self.path)
            if self._lost:
                self._lost()
