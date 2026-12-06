# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
# Ported from NVDA's brailleDisplayDrivers/handyTech.py (GPL-2.0-or-later), which carries this note:
# Copyright (C) 2008-2026 NV Access Limited, Bram Duvigneau, Babbage B.V.,
# Felix Grützmacher (Handy Tech Elektronik GmbH), Leonard de Ruijter, Bill Dengler
"""The Help Tech displays (formerly Handy Tech): Active Braille, Actilino, Active Star, Basic Braille (Plus),
Braille Star, Modular (Evolution, Connect), Activator (Pro), myBraille, Connect Braille and the old
Easy Braille, Braillino and Braille Wave.

Three ways of connecting, as in NVDA:
- serial (also USB with FTDI or GoHubs chips): 19200 baud, odd parity;
- native HID (the new displays): each protocol packet goes in 0x02 reports "length, data, 0";
- HID with the serial converter inside (adapter cable, Braille Star 40, Easy Braille): writing is done as
  on native HID, but what arrives are pieces of the serial stream to be put back together.

On connection a reset (0xFF) is sent: the display answers "OK" with the model number, and the model
says how many cells it has; displays with the new protocol also say the real cells (a protocol property).
The cells are sent in an extended packet (0x79) or, on the old displays, with 0x01 and the cells; the Modular
have four status cells in front, which stay empty. Each write waits for the display's confirmation (ACK),
at most CONFIRM_WAIT, as NVDA does.

Keys arrive one at a time, pressed or released (bit 0x80): the combination starts when the first of them is
released, as in NVDA. A single key that in NVDA's map scrolls the display or changes line becomes
"indietro", "avanti", "bilanciere_su" or "bilanciere_giu"; in combinations the keys B1-B8 are the dots
(B4 B3 B2 B5 B6 B7 = dots 1-6, B1 = 7, B8 = 8) and the spaces are "spazio_sinistro" and "spazio_destro"; the
joystick has the common names; the rest keeps NVDA's name in lowercase ("escape", "left_tak_top", "n5").

Not ported: Bluetooth (Grillo does not yet search for displays by Bluetooth name), the braille
input mode, the ATC (reading position), the time and the firmness of the dots, the window
"Handy_Tech_Server" with which the Help Tech software puts the driver to sleep, the settings and the gesture
map of NVDA. Of the ActiveSplit only "no reconnect" is sent, so the display does not detach
when the number of cells changes.
"""

import dataclasses
import io
import logging
import threading
import time
from typing import Callable

from ..braille_io import DisplayDriver, HidPort, SerialPort

log = logging.getLogger("grillo.barra")

NAME = "Help Tech"

SPEED = 19200
PARITY = "O"           # serial.PARITY_ODD
WAIT = 0.2           # NVDA's timeouts: answer, read and write
CONFIRM_WAIT = 0.4  # how long to wait for the ACK of a row before going on anyway

_FTDI, _GOHUBS, _HT = 0x0403, 0x0921, 0x1FE4

# The HID-serial converters: old displays with a serial interface inside.
CONVERTERS = {(_HT, 0x0003), (_HT, 0x0074), (_HT, 0x0044)}  # adapter, Braille Star 40, Easy Braille

# The Bluetooth names NVDA recognizes (registerAutomaticDetection): the Bluetooth serial port is chosen from here.
BLUETOOTH_NAMES = ("Actilino AL", "Active Braille AB", "Active Star AS", "Basic Braille BB", "Basic Braille Plus BP",
                  "Braille Star 40 BS", "Braillino BL", "Braille Wave BW", "Easy Braille EBR", "Activator", "myBraille")
DEVICES = [
    ("seriale", _FTDI, 0x6001),   # chip FTDI
    ("seriale", _GOHUBS, 0x1200), # chip GoHubs
    *[("hid", _HT, pid) for pid in (
        0x0054,  # Active Braille
        0x0055,  # Connect Braille
        0x0061,  # Actilino
        0x0064,  # Active Star 40
        0x0081, 0x0082, 0x0083, 0x0084, 0x008A, 0x0086, 0x0087, 0x008B, 0x008C,  # Basic Braille
        0x0093, 0x0094,  # Basic Braille Plus 32, 40
        0x00A4,  # Activator
        0x00A6, 0x00A8,  # Activator Pro 64, 80
        0x00B2, 0x00B4, 0x00B6, 0x00B8,  # myBraille 24, 40, 64, 80
    )],
    *[("hid", v, p) for v, p in sorted(CONVERTERS)],
]

# --- protocol --------------------------------------------------------------------------

HT_PKT_BRAILLE = 0x01
HT_PKT_EXTENDED = 0x79
HT_PKT_NAK = 0x7D
HT_PKT_ACK = 0x7E
HT_PKT_OK = 0xFE
HT_PKT_OK_WITH_LENGTH = 0xFD
HT_PKT_RESET = 0xFF
HT_EXTPKT_BRAILLE = HT_PKT_BRAILLE
HT_EXTPKT_KEY = 0x04
HT_EXTPKT_CONFIRMATION = 0x07
HT_EXTPKT_GET_RTC = 0x45
HT_EXTPKT_ATC_INFO = 0x52
HT_EXTPKT_READING_POSITION = 0x55
HT_EXTPKT_GET_FIRMNESS = 0x61
HT_EXTPKT_GET_PROTOCOL_PROPERTIES = 0xC1
HT_EXTPKT_NO_RECONNECT = 0xAE
EXTENDED_END = 0x16

HT_HID_RPT_OutData = 0x01     # data from the display
HT_HID_RPT_InData = 0x02      # data to the display
HT_HID_RPT_InCommand = 0xFB   # command to the USB-HID firmware
HT_HID_CMD_FlushBuffers = 0x01

# The keys
KEY_B1, KEY_B2, KEY_B3, KEY_B4 = 0x03, 0x07, 0x0B, 0x0F
KEY_B5, KEY_B6, KEY_B7, KEY_B8 = 0x13, 0x17, 0x1B, 0x1F
KEY_LEFT, KEY_RIGHT = 0x04, 0x08
KEY_LEFT_SPACE, KEY_RIGHT_SPACE = 0x10, 0x18
KEY_ROUTING = 0x20
KEY_RELEASE_MASK = 0x80

_BASE_KEYS = {
    # the writing keys, from left to right
    KEY_B1: "b1", KEY_B2: "b2", KEY_B3: "b3", KEY_B4: "b4",
    KEY_B5: "b5", KEY_B6: "b6", KEY_B7: "b7", KEY_B8: "b8",
    KEY_LEFT_SPACE: "left_space", KEY_RIGHT_SPACE: "right_space",
    KEY_LEFT: "left", KEY_RIGHT: "right",  # Easy Braille e Braille Wave
    # the keypad of the Modular and of the Braille Star 80
    0x01: "b12", 0x09: "b13", 0x05: "n0", 0x0D: "b14", 0x11: "b11", 0x15: "n1", 0x19: "n2", 0x1D: "n3",
    0x02: "b10", 0x06: "n4", 0x0A: "n5", 0x0E: "n6", 0x12: "b9", 0x16: "n7", 0x1A: "n8", 0x1E: "n9",
}
_TAK = {0x0C: "left_tak_top", 0x14: "left_tak_bottom", 0x04: "right_tak_top", 0x08: "right_tak_bottom"}
_JOYSTICK = {0x74: "joystick_sinistra", 0x75: "joystick_destra", 0x76: "joystick_su", 0x77: "joystick_giu",
             0x78: "joystick_centro"}
_STATUS = {0x70: "status_routing1", 0x71: "status_routing2", 0x72: "status_routing3", 0x73: "status_routing4"}
_ESC_ENTER = {0x7A: "escape", 0x7B: "return"}
_WAVE = {0x0C: "escape", 0x14: "return", KEY_LEFT_SPACE: "space"}

# Alone: what NVDA's gesture map does with them, with Grillo's common names.
_ALONE = {
    **dict.fromkeys(("left_space", "left_tak_top", "right_tak_top", "b3", "left"), "indietro"),
    **dict.fromkeys(("right_space", "left_tak_bottom", "right_tak_bottom", "b6", "right"), "avanti"),
    "b4": "bilanciere_su", "b5": "bilanciere_giu",
}
# In combinations: the braille keyboard.
_PERKINS = {"b4": "punto1", "b3": "punto2", "b2": "punto3", "b5": "punto4", "b6": "punto5", "b7": "punto6",
            "b1": "punto7", "b8": "punto8", "left_space": "spazio_sinistro", "right_space": "spazio_destro",
            "space": "spazio"}


@dataclasses.dataclass(frozen=True)
class Model:
    id: int
    name: str
    cells: int
    keys: dict
    old_value: bool = False         # OldProtocolMixin: cells with 0x01, keys as single bytes
    status_cells: int = 0          # StatusCellMixin: four status cells in front
    active_split: bool = False    # ActiveSplitMixin
    side_spaces: bool = False  # Easy Braille: left and right act as space


def _model(id, name, cells, *extra, **options) -> Model:
    keys = dict(_BASE_KEYS)
    for e in extra:
        keys.update(e)
    return Model(id, name, cells, keys, **options)


def _list() -> dict[int, Model]:
    m = [
        _model(0x3A, "Modular Connect 88", 88, _TAK),
        _model(0x36, "Modular Evolution 64", 64, _TAK),
        _model(0x38, "Modular Evolution 88", 88, _TAK),
        _model(0x44, "Easy Braille", 40, old_value=True, side_spaces=True),
        _model(0x54, "Active Braille", 40, _TAK, _JOYSTICK),
        _model(0x55, "Connect Braille", 40, _TAK),
        _model(0x61, "Actilino", 16, _TAK, _JOYSTICK),
        _model(0x64, "Active Star 40", 40, _TAK),
        _model(0x72, "Braillino", 20, _TAK, old_value=True),
        _model(0x05, "Braille Wave", 40, _WAVE, old_value=True),
        *[_model(i, f"Basic Braille {n}", n) for i, n in
          ((0x81, 16), (0x82, 20), (0x83, 32), (0x84, 40), (0x8A, 48), (0x86, 64), (0x87, 80), (0x8B, 160),
           (0x8C, 84))],
        *[_model(i, f"Basic Braille Plus {n}", n, _TAK) for i, n in ((0x93, 32), (0x94, 40))],
        _model(0x74, "Braille Star 40", 40, _TAK),
        _model(0x78, "Braille Star 80", 80, _TAK),
        *[_model(i, f"Modular {n}", n, _TAK, _STATUS, old_value=True, status_cells=4) for i, n in
          ((0x80, 20), (0x89, 40), (0x88, 80))],
        _model(0xA4, "Activator", 40, _TAK, _JOYSTICK, _ESC_ENTER, active_split=True),
        *[_model(i, f"Activator Pro {n}", n, _TAK, _ESC_ENTER, active_split=True) for i, n in
          ((0xA6, 64), (0xA8, 80))],
        *[_model(i, f"myBraille {n}", n, _TAK, _JOYSTICK, _ESC_ENTER, active_split=True) for i, n in
          ((0xB2, 24), (0xB4, 40), (0xB6, 64), (0xB8, 80))],
    ]
    return {x.id: x for x in m}


MODELS = _list()


# --- packets (no I/O) -----------------------------------------------------------------

def extended_packet(kind: int, data: bytes = b"", model: int | None = None) -> bytes:
    """0x79, the model (if already known), the length, the type, the data and 0x16."""
    head = bytes([HT_PKT_EXTENDED]) + (bytes([model]) if model is not None else b"")
    return head + bytes([len(data) + 1, kind]) + bytes(data) + bytes([EXTENDED_END])


def cells_packet_out(model: Model, cells: list[int]) -> bytes:
    """The packet that shows the cells (without the HID transport)."""
    data = bytes([0] * model.status_cells + list(cells))
    if model.old_value:
        return bytes([HT_PKT_BRAILLE]) + data
    return extended_packet(HT_EXTPKT_BRAILLE, data, model.id)


def hid_reports(packet: bytes, write_size: int) -> list[bytes]:
    """A packet in HID reports: 0x02, the length of the piece, the piece and a zero."""
    lock = max(1, write_size - 3)
    return [bytes([HT_HID_RPT_InData, len(packet[i:i + lock])]) + packet[i:i + lock] + b"\0"
            for i in range(0, len(packet), lock)]


def read_packet(kind: int, read: Callable[[int], bytes], old_value: bool) -> list[tuple]:
    """A packet from the display, from the type byte; `read(n)` gives the rest. The events:
    ("modello", id, cells or None), ("tasto", code with bit 0x80 if released), ("ack",), ("nak",),
    ("celle", n), ("ignora",), ("sconosciuto", byte)."""
    out: list[tuple] = []
    if kind in (HT_PKT_OK, HT_PKT_EXTENDED, HT_PKT_OK_WITH_LENGTH):
        m = read(1)
        if not m:
            return [("sconosciuto", bytes([kind]))]
        cells = None
        if kind == HT_PKT_OK_WITH_LENGTH:
            n = read(1)
            cells = n[0] if n else None
        out.append(("modello", m[0], cells))
    if kind in (HT_PKT_OK, HT_PKT_OK_WITH_LENGTH):
        return out
    if kind == HT_PKT_ACK:
        return [("ack",)]
    if kind == HT_PKT_NAK:
        return [("nak",)]
    if kind == HT_PKT_EXTENDED:
        n = read(1)
        packet = read(n[0]) if n else b""
        end = read(1)
        raw = bytes([kind, out[0][1]]) + n + packet + end
        if not n or len(packet) != n[0] or end != bytes([EXTENDED_END]) or not packet:
            return out + [("sconosciuto", raw)]
        extension = packet[0]
        if extension == HT_EXTPKT_CONFIRMATION:
            conf = packet[1:2]
            out.append(("ack",) if conf == bytes([HT_PKT_ACK]) else ("nak",) if conf == bytes([HT_PKT_NAK])
                       else ("sconosciuto", raw))
        elif extension == HT_EXTPKT_KEY and len(packet) >= 2:
            out.append(("tasto", packet[1]))
        elif extension == HT_EXTPKT_GET_PROTOCOL_PROPERTIES and len(packet) >= 4:
            out.append(("celle", packet[3]))
        elif extension in (HT_EXTPKT_ATC_INFO, HT_EXTPKT_READING_POSITION, HT_EXTPKT_GET_RTC, HT_EXTPKT_GET_FIRMNESS):
            out.append(("ignora",))
        else:
            out.append(("sconosciuto", raw))
        return out
    if old_value and kind & ~KEY_RELEASE_MASK < HT_PKT_EXTENDED:
        return [("tasto", kind)]
    return [("sconosciuto", bytes([kind]))]


def hid_packet(report: bytes) -> tuple[int, Callable[[int], bytes]] | None:
    """An input report of native HID: the type (third byte) and the rest to read."""
    if len(report) < 3:
        return None
    return report[2], io.BytesIO(report[3:]).read


class ConverterStream:
    """The HID-serial converter puts one or two bytes of the serial stream in each report (the second
    byte is how many): here they are put back together and whole packets come out."""

    def __init__(self):
        self._buf = b""

    def add(self, report: bytes) -> list[bytes]:
        if len(report) >= 2:
            self._buf += report[2:2 + report[1]]
        out = []
        while self._buf:
            kind = self._buf[0]
            if kind == HT_PKT_EXTENDED:
                if len(self._buf) < 5:
                    break
                length_byte = self._buf[2] + 4   # 0x79, model, length, data, 0x16
            else:
                # NVDA counts 2 bytes only for OK; OK with the length has 3.
                length_byte = {HT_PKT_OK: 2, HT_PKT_OK_WITH_LENGTH: 3}.get(kind, 1)
            if len(self._buf) < length_byte:
                break
            out.append(self._buf[:length_byte])
            self._buf = self._buf[length_byte:]
        return out


class Combination:
    """The keys pressed: the combination comes out when the first of them is released, the other releases are ignored
    (like NVDA's _handleInput and _handleKeyRelease)."""

    def __init__(self):
        self._down: set[int] = set()
        self._ignore = False

    def key(self, code: int) -> frozenset[int] | None:
        if code & KEY_RELEASE_MASK:
            code ^= KEY_RELEASE_MASK
            out = None
            if not self._ignore and self._down:
                out = frozenset(self._down)
                self._ignore = True
            self._down.discard(code)
            return out
        self._ignore = False
        self._down.add(code)
        return None


def names(model: Model, keys: frozenset[int]) -> tuple[set[str], list[int]]:
    """Grillo's names and the cells (from 0) of a combination."""
    cells = sorted(k - KEY_ROUTING for k in keys if KEY_ROUTING <= k < KEY_ROUTING + model.cells)
    others = [k for k in keys if not KEY_ROUTING <= k < KEY_ROUTING + model.cells]
    vendor = []
    for k in others:
        n = model.keys.get(k)
        if n is None:
            log.debug("Help Tech %s: unknown key 0x%02X", model.name, k)
            n = f"tasto_{k:02x}"
        vendor.append(n)
    if len(vendor) == 1 and not cells and vendor[0] in _ALONE:
        return {_ALONE[vendor[0]]}, []
    out = set()
    for n in vendor:
        if model.side_spaces and n in ("left", "right"):
            out.add("spazio_sinistro" if n == "left" else "spazio_destro")
        else:
            out.add(_PERKINS.get(n, n))
    return out, cells


# --- the driver -----------------------------------------------------------------------

class Driver(DisplayDriver):
    def __init__(self, found_item, on_gesture, on_lost, blinks: bool = True):
        super().__init__(on_gesture, on_lost, blinks)
        self._model: Model | None = None
        self._cells = 0
        self._unknown: int | None = None
        self._combination = Combination()
        self._confirm_asked = threading.Event()
        self._convert = None
        self._hid = found_item.kind == "hid"
        self._converter = self._hid and (found_item.vid, found_item.pid) in CONVERTERS
        self._stream = ConverterStream()
        if self._converter:
            port = HidPort(found_item.where, self._receive_converter, self._lost)
        elif self._hid:
            port = HidPort(found_item.where, self._receive_hid, self._lost)
        else:
            port = SerialPort(found_item.where, self._receive_serial, self._lost, speed=SPEED,
                                 parity=PARITY, wait=WAIT, write_wait=WAIT)
        self._convert = port
        try:
            if self._converter:
                # Opens the converter's serial channel.
                port.write(bytes([HT_HID_RPT_InCommand, HT_HID_CMD_FlushBuffers]))
            self._send_packet(bytes([HT_PKT_RESET]))
            for _ in range(3):
                port.wait_for(WAIT)
                if self._cells and self._model:
                    break
            if not (self._cells and self._model):
                if self._unknown is not None:
                    raise OSError(f"model 0x{self._unknown:02X} not supported")
                raise OSError("no response")
            if not self._model.old_value:
                self._send_packet(extended_packet(HT_EXTPKT_GET_PROTOCOL_PROPERTIES, b"", self._model.id))
                port.wait_for(WAIT)
            if self._model.active_split:
                self._send_packet(extended_packet(HT_EXTPKT_NO_RECONNECT, b"", self._model.id))
        except Exception:
            port.close()
            raise
        self.name = f"Help Tech {self._model.name}"
        self.cells = self._cells
        log.info("Help Tech: found %s (model 0x%02X, %d cells) on %s %s", self._model.name,
                 self._model.id, self.cells, found_item.kind, found_item.where)
        self._start()

    # writing

    def _send_packet(self, packet: bytes) -> None:
        if self._hid:
            for r in hid_reports(packet, self._convert.write_size):
                self._convert.write(r)
        else:
            self._convert.write(packet)

    def _send(self, cells: list[int]) -> None:
        self._confirm_asked.clear()
        self._send_packet(cells_packet_out(self._model, cells))
        self._confirm_asked.wait(CONFIRM_WAIT)

    def _turn_off(self) -> None:
        # As NVDA: a pause before and after closing, or some displays do not reconnect.
        time.sleep(WAIT)
        self._convert.close()
        time.sleep(WAIT)

    # reading

    def _receive_serial(self, b: bytes) -> None:
        port = self._convert
        if port is None:
            return
        self._packet(b[0], port.read)

    def _receive_hid(self, report: bytes) -> None:
        p = hid_packet(report)
        if p is None:
            log.debug("Help Tech: short report %s", report.hex())
            return
        self._packet(*p)

    def _receive_converter(self, report: bytes) -> None:
        for p in self._stream.add(report):
            self._packet(p[0], io.BytesIO(p[1:]).read)

    def _packet(self, kind: int, read: Callable[[int], bytes]) -> None:
        old_value = self._model is not None and self._model.old_value
        for ev in read_packet(kind, read, old_value):
            self._event(ev)

    def _event(self, ev: tuple) -> None:
        kind = ev[0]
        if kind == "modello":
            _, id, cells = ev
            if self._model is None:
                m = MODELS.get(id)
                if m is None:
                    log.warning("Help Tech: unknown model 0x%02X", id)
                    self._unknown = id
                    return
                self._model = m
                self._cells = cells or m.cells
            elif id != self._model.id:
                # Another display on the same port: NVDA closes the driver.
                log.warning("Help Tech: the model changed (0x%02X instead of 0x%02X)", id, self._model.id)
                self._lost()
        elif kind == "ack":
            self._confirm_asked.set()
        elif kind == "nak":
            log.debug("Help Tech: NAK")
            self._confirm_asked.set()
        elif kind == "celle":
            if ev[1]:
                self._cells = ev[1]
                if self.cells and self.cells != ev[1]:
                    log.info("Help Tech: now %d cells", ev[1])
                    self.cells = ev[1]
                    self.redraw()
        elif kind == "tasto":
            if self._model is None:
                return
            keys = self._combination.key(ev[1])
            if keys:
                n, cells = names(self._model, keys)
                self._gesture(n, cells)
        elif kind == "sconosciuto":
            log.debug("Help Tech: unknown packet %s", ev[1].hex())
