# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The common base of the drivers for braille bars with the manufacturer's protocol (braille_vendors/).

Three pieces, with the same ideas as NVDA's hwIo so that drivers can be ported from there:

- `HidPort`: an HID device opened shared. `receive(report)` arrives from a reading thread
  with each whole input report (the first byte is the report number); `write(data)` pads with
  zeros up to the length of the output report (`write_size`) and sends it; `read_feature`
  and `set_output_report` as HidD_*.
- `SerialPort`: a serial port (USB, or Bluetooth that Windows shows as COM) with pyserial.
  `receive(byte)` arrives with one byte at a time, and inside `receive` you can call `read(n)` for the
  rest of the packet, as in NVDA.
- `DisplayDriver`: what the reader sees (`name`, `cells`, `write(cells, cursor)`, `close()`,
  `blinks`), with the writing thread that keeps only the last row and blinks the cursor. A
  driver implements `_send(cells)` and calls `_gesture(...)` and `_lost()`.

Both ports have `wait_for(seconds)`: True if something arrived in the meantime and was read
(like NVDA's waitForRead, for the questions asked when connecting).
"""

import ctypes
import errno
import logging
import re
import sys
import threading
from ctypes import wintypes
from typing import Callable

from . import braille_hid as h
from .i18n import _

log = logging.getLogger("grillo.barra")
MAC = sys.platform == "darwin"


# --- who holds a display, on the Mac ----------------------------------------------------------
# There a write can be stuck for long, and a closed display is free only when its threads are done: until then the
# same device is not opened again, or its old and new writers would be together on it.

_held: set[str] = set()                     # the paths open now, closed by Grillo or not
_closing: set[threading.Thread] = set()     # the drivers saying goodbye to their display
_freed = threading.Condition()


def claim(path: str, seconds: float = 1.0) -> None:
    """Before opening a device: OSError (EAGAIN) if Grillo itself does not let go of it in time."""
    with _freed:
        if not _freed.wait_for(lambda: path not in _held, seconds):
            raise OSError(errno.EAGAIN, f"{path} is still being closed by Grillo")
        _held.add(path)


def free(path: str) -> None:
    """After closing it, when nobody reads or writes any more."""
    with _freed:
        _held.discard(path)
        _freed.notify_all()


def wait_closed(seconds: float) -> bool:
    """Waits for the displays Grillo closed to be free, for the next program or the next search. True if they are."""
    with _freed:
        return _freed.wait_for(lambda: not _held and not _closing, seconds)


class _Wait:
    """The "something arrived" flag for wait_for(): it is cleared before waiting."""

    def __init__(self):
        self._ev = threading.Event()

    def arrived(self) -> None:
        self._ev.set()

    def wait_for(self, seconds: float) -> bool:
        ok = self._ev.wait(seconds)
        self._ev.clear()
        return ok


class HidPort:
    def __init__(self, path: str, receive: Callable[[bytes], None], lost: Callable[[], None] | None = None):
        hid, __, k32 = h._win()
        self.path = path
        self._receive, self._lost = receive, lost
        self._hs, err = h._open(path, h._GENERIC_READ | h._GENERIC_WRITE)
        if self._hs is None:
            raise OSError(err, f"could not open {path}")
        self._hl, err = h._open(path, h._GENERIC_READ, h._OVERLAPPED_FLAG)
        if self._hl is None:
            k32.CloseHandle(self._hs)
            raise OSError(err, f"could not open {path} for reading")
        try:
            self._d = h._Descriptor(self._hs)
        except OSError:
            k32.CloseHandle(self._hs)
            k32.CloseHandle(self._hl)
            raise
        c = self._d.caps
        self.read_size, self.write_size, self.dim_feature = (c.InputReportByteLength, c.OutputReportByteLength,
                                                                  c.FeatureReportByteLength)
        attr = h._HIDD_ATTRIBUTES(Size=ctypes.sizeof(h._HIDD_ATTRIBUTES))
        hid.HidD_GetAttributes(self._hs, ctypes.byref(attr))
        self.vid, self.pid = attr.VendorID, attr.ProductID
        self.product = h._string(self._hs, "HidD_GetProductString")
        self._closed = False
        self._wait = _Wait()
        self._lock = threading.Lock()
        log.info('HID %04X:%04X "%s" opened: input %d, output %d, feature %d bytes', self.vid, self.pid,
                 self.product, self.read_size, self.write_size, self.dim_feature)
        threading.Thread(target=self._read, name="barra-hid-leggi", daemon=True).start()

    def write(self, data: bytes) -> None:
        __, __, k32 = h._win()
        data = bytes(data)
        if self.write_size and len(data) < self.write_size:
            data = data + bytes(self.write_size - len(data))
        buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
        with self._lock:
            # Like NVDA's hwIo: no automatic fallback to HidD_SetOutputReport (a driver that wants it
            # calls set_output_report). A report the bar does not know just gives an error.
            written = wintypes.DWORD()
            if not k32.WriteFile(self._hs, buf, len(data), ctypes.byref(written), None):
                raise OSError(ctypes.get_last_error(), "write to the display failed")

    def set_output_report(self, data: bytes) -> None:
        data = bytes(data).ljust(self.write_size, b"\0")
        buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
        if not h._win()[0].HidD_SetOutputReport(self._hs, buf, len(data)):
            raise OSError(ctypes.get_last_error(), "HidD_SetOutputReport failed")

    def read_feature(self, number: int | bytes) -> bytes:
        hid = h._win()[0]
        if not hasattr(hid.HidD_GetFeature, "argtypes") or hid.HidD_GetFeature.argtypes is None:
            hid.HidD_GetFeature.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
            hid.HidD_GetFeature.restype = wintypes.BOOLEAN
        buf = (ctypes.c_ubyte * max(1, self.dim_feature))()
        buf[0] = number[0] if isinstance(number, (bytes, bytearray)) else number
        if not hid.HidD_GetFeature(self._hs, buf, len(buf)):
            raise OSError(ctypes.get_last_error(), "HidD_GetFeature failed")
        return bytes(buf)

    def wait_for(self, seconds: float) -> bool:
        return self._wait.wait_for(seconds)

    def close(self) -> None:
        self._closed = True   # the reading thread notices within half a second and closes everything

    def _read(self) -> None:
        __, __, k32 = h._win()
        n = self.read_size
        event = k32.CreateEventW(None, True, False, None)
        buf = (ctypes.c_ubyte * max(1, n))()
        read_back = wintypes.DWORD()
        try:
            while not self._closed and n:
                ov = h._OVERLAPPED(hEvent=event)
                if not k32.ReadFile(self._hl, buf, n, None, ctypes.byref(ov)):
                    err = ctypes.get_last_error()
                    if err != h._IN_PROGRESS:
                        self._end(f"read failed (error {err})")
                        return
                while k32.WaitForSingleObject(event, 500) == h._WAIT_TIMEOUT:
                    if self._closed:
                        k32.CancelIoEx(self._hl, ctypes.byref(ov))
                        k32.GetOverlappedResult(self._hl, ctypes.byref(ov), ctypes.byref(read_back), True)
                        return
                if not k32.GetOverlappedResult(self._hl, ctypes.byref(ov), ctypes.byref(read_back), False):
                    self._end(f"read failed (error {ctypes.get_last_error()})")
                    return
                try:
                    self._receive(bytes(buf[:read_back.value]))
                except Exception:
                    log.exception("Display report not handled: %s", bytes(buf[:read_back.value]).hex())
                self._wait.arrived()
        finally:
            k32.CloseHandle(event)
            k32.CloseHandle(self._hl)
            k32.CloseHandle(self._hs)
            self._d.release()

    def _end(self, why: str) -> None:
        if not self._closed:
            self._closed = True
            log.warning("HID display %s: %s", self.path, why)
            if self._lost:
                self._lost()


if MAC:
    from .mac import hid as _mac_hid

    HidPort = _mac_hid.HidPort  # noqa: F811  (the same port, on IOKit)


class SerialPort:
    def __init__(self, port: str, receive: Callable[[bytes], None], lost: Callable[[], None] | None = None,
                 speed: int = 9600, parity: str = "N", wait: float = 0.2, write_wait: float | None = None):
        import serial  # pyserial: it is already in the dependencies

        self.port = port
        self._receive, self._lost = receive, lost
        if MAC:
            claim(port)
        try:
            self._s = serial.Serial(port, baudrate=speed, parity=parity, timeout=wait,
                                    write_timeout=write_wait)
        except BaseException:
            if MAC:
                free(port)
            raise
        self._closed = False
        self._wait = _Wait()
        log.info("Port %s opened at %d baud, parity %s", port, speed, parity)
        threading.Thread(target=self._read, name="barra-seriale-leggi", daemon=True).start()

    def write(self, data: bytes) -> None:
        self._s.write(bytes(data))

    def read(self, n: int) -> bytes:
        """Inside receive(): the rest of a packet. Fewer bytes if they do not arrive in time."""
        return self._s.read(n)

    def wait_for(self, seconds: float) -> bool:
        return self._wait.wait_for(seconds)

    def close(self) -> None:
        self._closed = True
        try:
            self._s.cancel_read()
        except Exception:
            pass

    def _read(self) -> None:
        try:
            while not self._closed:
                try:
                    b = self._s.read(1)
                except Exception as e:
                    if not self._closed:
                        self._closed = True
                        log.warning("Port %s: read failed (%s)", self.port, e)
                        if self._lost:
                            self._lost()
                    return
                if not b:
                    continue
                try:
                    self._receive(b)
                except Exception:
                    log.exception("Display data not handled (port %s)", self.port)
                self._wait.arrived()
        finally:
            for done in ((self._s.cancel_write,) if MAC else ()) + (self._s.close,):
                try:
                    done()
                except Exception:
                    pass
            if MAC:
                free(self.port)


class DisplayDriver:
    """The common part of the drivers: writing with the last row and the blinking cursor, gestures, loss.

    A driver: in its __init__ calls DisplayDriver.__init__, opens the port, finds out `name` and `cells`, then
    calls `self._start()`. It implements `_send(cells)` (cells already with the cursor) and `_turn_off()` (closes the
    port). When a key combination arrives it calls `self._gesture(names, routing_cells)`."""

    name = "barra braille"
    cells = 0

    def __init__(self, on_gesture: Callable[[h.Gesture], None], on_lost: Callable[["DisplayDriver"], None],
                 blinks: bool = True):
        self._on_gesture, self._on_lost = on_gesture, on_lost
        self.blinks = blinks
        self._line: tuple[list[int], int | None] | None = None
        self._new = threading.Event()
        self._closed = False
        self._lock = threading.Lock()
        self._last: list[int] | None = None   # the last row really sent

    def _start(self) -> None:
        log.info("Display %s connected with driver %s: %d cells", self.name, type(self).__module__, self.cells)
        threading.Thread(target=self._write, name="barra-scrivi", daemon=True).start()

    def write(self, cells: list[int], cursor: int | None) -> None:
        self._line = (list(cells[:self.cells]) + [0] * max(0, self.cells - len(cells)), cursor)
        self._new.set()

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._new.set()
        if not MAC:
            self._shut()
            return
        # Some displays want a pause, and a write may be stuck: not on the reader's thread. Who needs the display
        # free calls wait_closed().
        t = threading.Thread(target=self._shut, name="display-close", daemon=True)
        port = getattr(self, "_convert", None)
        if port is not None:
            port.only = t       # from now on only the goodbye: a row cut by a stuck write does not go on
        with _freed:
            _closing.add(t)
        t.start()

    def _shut(self) -> None:
        try:
            self._turn_off()
        except Exception:
            log.exception("Closing the display failed")
        finally:
            with _freed:
                _closing.discard(threading.current_thread())
                _freed.notify_all()

    def redraw(self) -> None:
        """Rewrites the row even if it is the same as the last one: the bar lost it (mode change, new cells)."""
        self._last = None
        self._new.set()

    def _send(self, cells: list[int]) -> None:
        raise NotImplementedError

    def _turn_off(self) -> None:
        raise NotImplementedError

    def _gesture(self, names, cells=()) -> None:
        g = h.Gesture(frozenset(names), tuple(sorted(cells)))
        try:
            self._on_gesture(g)
        except Exception:
            log.exception("Display gesture not handled")

    def _lost(self) -> None:
        with self._lock:
            if self._closed:
                return
        self._on_lost(self)

    def _write(self) -> None:
        on = True
        while not self._closed:
            line = self._line
            blinks = self.blinks and line is not None and line[1] is not None
            arrived = self._new.wait(h.BLINK if blinks else None)
            self._new.clear()
            if self._closed:
                return
            line = self._line
            if line is None:
                continue
            on = True if arrived else (not on if blinks else True)
            n = self.cells   # can change after connecting (Help Tech reports the real cells later)
            cells = h.with_cursor(line[0][:n] + [0] * max(0, n - len(line[0])), line[1], on)
            if cells == self._last:
                continue
            try:
                self._send(cells)
                self._last = cells
            except Exception as e:
                log.warning("Write to display %s failed: %s", self.name, e)
                self._lost()
                return


# --- what is plugged in -------------------------------------------------------------------

class Found:
    """A USB device that might be a bar: kind "hid" or "serial", VID, PID, where (the HID path
    or the COM port), the product name and, for HID, the usage page."""

    def __init__(self, kind: str, vid: int, pid: int, where: str, name: str = "", page: int = 0):
        self.kind, self.vid, self.pid, self.where, self.name, self.page = kind, vid, pid, where, name, page
        self.bluetooth = False
        self.squeezed = False    # the name comes from a port of the Mac: only letters and digits are sure

    def __repr__(self) -> str:
        return f"{self.kind} {self.vid:04X}:{self.pid:04X} {self.name!r} {self.where}"


def hid_present(skip: set[str] | None = None, failed: set[str] | None = None) -> list[Found]:
    """The HID devices, with VID, PID and page. Those in `skip` are not even opened; those that do not
    open end up in `failed`."""
    if MAC:
        from .mac import hid as mac_hid

        return mac_hid.present(skip)
    hid, __, k32 = h._win()
    out = []
    for p in h.paths():
        if skip and p in skip:
            continue
        hd, __ = h._open(p, 0)
        if hd is None:
            if failed is not None:
                failed.add(p)
            continue
        try:
            d = h._Descriptor(hd)
            page = d.caps.UsagePage
            d.release()
        except OSError:
            page = 0
        attr = h._HIDD_ATTRIBUTES(Size=ctypes.sizeof(h._HIDD_ATTRIBUTES))
        hid.HidD_GetAttributes(hd, ctypes.byref(attr))
        name = h._string(hd, "HidD_GetProductString")
        k32.CloseHandle(hd)
        out.append(Found("hid", attr.VendorID, attr.ProductID, p, name, page))
    return out


def serials_present() -> list[Found]:
    """The USB serial ports with VID and PID (pyserial). Bluetooth ones have no VID and PID: they are not there."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    return [Found("seriale", p.vid, p.pid, p.device, p.product or p.description or "")
            for p in list_ports.comports() if p.vid is not None and p.pid is not None]


_BT_ADDRESS = re.compile(r"&([0-9A-F]{12})_", re.IGNORECASE)


def bluetooth_name(address: str) -> str:
    """The name a paired Bluetooth device introduced itself with (from the registry, as NVDA does)."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            rf"SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters\Devices\{address.lower()}") as k:
            raw, __ = winreg.QueryValueEx(k, "Name")
        if isinstance(raw, bytes):
            raw = raw.split(b"\0", 1)[0].decode("utf-8", "replace")
        return str(raw).strip()
    except OSError:
        return ""


def bluetooth_address(hwid: str) -> str | None:
    """The device address from a Bluetooth serial port (BTHENUM\\...&0007800C1234_C...). None for incoming
    ports, which have no device on the other end (address all zeros)."""
    if "BTHENUM" not in (hwid or "").upper():
        return None
    m = _BT_ADDRESS.search(hwid)
    if not m or int(m.group(1), 16) == 0:
        return None
    return m.group(1)


# Ports every Mac has, with no device on the other end.
_NOT_DEVICES = ("bluetooth-incoming-port", "debug-console", "wlan-debug")


def mac_bluetooth(port: str) -> Found | None:
    """A port of the Mac without VID and PID: macOS names it after the paired device (/dev/cu.OrbitReader20)."""
    name = port.removeprefix("/dev/cu.")
    if name == port or name.lower() in _NOT_DEVICES:
        return None
    t = Found("seriale", 0, 0, port, name)
    t.bluetooth = t.squeezed = True
    return t


def ports_present() -> tuple[list[Found], list[Found]]:
    """The USB serial ports (with VID and PID) and the Bluetooth ones (with the name), asking Windows only once:
    the list of ports is slow."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return [], []
    usb, bt = [], []
    for p in list_ports.comports():
        address = bluetooth_address(p.hwid)
        if address:
            t = Found("seriale", 0, 0, p.device, bluetooth_name(address))
            t.bluetooth = True
            bt.append(t)
        elif MAC and p.vid is None:
            t = mac_bluetooth(p.device)
            if t is not None:
                bt.append(t)
        elif p.vid is not None and p.pid is not None:
            usb.append(Found("seriale", p.vid, p.pid, p.device, p.product or p.description or ""))
    return usb, bt


def bluetooth_present() -> list[Found]:
    """The outgoing Bluetooth serial ports, with the name of the paired device (VID and PID are not there)."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    out = []
    for p in list_ports.comports():
        address = bluetooth_address(p.hwid)
        if address:
            t = Found("seriale", 0, 0, p.device, bluetooth_name(address))
            t.bluetooth = True
            out.append(t)
    return out


# Bars that Grillo recognizes but cannot use yet: this is said as soon as they are connected, instead of staying silent.
UNSUPPORTED = {0x0F4E: "Freedom Scientific Focus", 0x0798: "Optelec ALVA"}   # the VIDs and the models


def unsupported_warning(vid: int) -> str:
    """What is said about a bar that is recognized but not supported (see UNSUPPORTED)."""
    if vid == 0x0F4E:
        return _("You connected a Freedom Scientific Focus. For now Grillo only uses it if it is a recent "
                 "model set to HID braille")
    return _("You connected an Optelec ALVA. Grillo cannot use it yet")


def usb_present() -> list[tuple[int, int]]:
    """VID and PID of all the USB devices connected (also those without a driver, which are not HID)."""
    if MAC:
        from .mac import hid as mac_hid

        return mac_hid.usb_present()
    __, setup, __ = h._win()
    if not hasattr(setup, "_instance_ready"):
        setup.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.HWND, ctypes.c_uint32]
        setup.SetupDiEnumDeviceInfo.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
        setup.SetupDiEnumDeviceInfo.restype = wintypes.BOOL
        setup.SetupDiGetDeviceInstanceIdW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p,
                                                      ctypes.c_uint32, ctypes.c_void_p]
        setup.SetupDiGetDeviceInstanceIdW.restype = wintypes.BOOL
        setup._instance_ready = True

    class _SP_DEVINFO_DATA(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint32), ("ClassGuid", h._GUID), ("DevInst", ctypes.c_uint32),
                    ("Reserved", ctypes.c_size_t)]

    listing = setup.SetupDiGetClassDevsW(None, "USB", None, 0x02 | 0x04)   # DIGCF_PRESENT | DIGCF_ALLCLASSES
    if not listing or listing == h._INVALID:
        return []
    out = []
    try:
        i = 0
        while True:
            info = _SP_DEVINFO_DATA(cbSize=ctypes.sizeof(_SP_DEVINFO_DATA))
            if not setup.SetupDiEnumDeviceInfo(listing, i, ctypes.byref(info)):
                break
            i += 1
            buf = ctypes.create_unicode_buffer(512)
            if setup.SetupDiGetDeviceInstanceIdW(listing, ctypes.byref(info), buf, 512, None):
                m = re.search(r"VID_([0-9A-F]{4})&PID_([0-9A-F]{4})", buf.value, re.IGNORECASE)
                if m:
                    out.append((int(m.group(1), 16), int(m.group(2), 16)))
    finally:
        setup.SetupDiDestroyDeviceInfoList(listing)
    return out
