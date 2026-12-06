# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
# Ported from NVDA's brailleDisplayDrivers/baum.py (GPL-2.0-or-later, here under GPL-3.0-or-later):
# Copyright (C) 2010-2026 NV Access Limited, Babbage B.V., Leonard de Ruijter
"""The Baum displays, HumanWare (first-series Brailliant, Pronto!, VarioUltra), APH (Refreshabraille) and Orbit
Reader with the Baum protocol. EXPERIMENTAL: ported from NVDA without a real display to try it.

The protocol:
- serial (USB-serial FTDI and similar, 19200 baud, 8N1): each packet starts with ESC (0x1B), then the
  command and the arguments; an ESC inside the arguments is doubled;
- HID: one report per packet, whose number is the command, without ESC.

On connection the identity is requested: on serial the protocol is turned off and on again (the display answers
with name, serial number and cells), on HID the protocol is turned on (needed by the Orbit Reader 20; Pronto! and
VarioUltra do not know it) and the information is requested.

Keys arrive as bit maps per group (display keys, routing, braille keyboard,
joystick): a combination becomes a gesture when the first key is released, as in NVDA.

Not included: Bluetooth (in NVDA it is recognized by the device name; here it would need another search), the
configuration and the gesture maps of inputCore (the key names are translated below into the common ones
of braille_hid.NAMES where NVDA gives them the same command).
"""

import io
import logging

from .. import braille_io

log = logging.getLogger("grillo.barra")

NAME = "Baum"

TIMEOUT = 0.2
BAUD_RATE = 19200

ESCAPE = 0x1B

BAUM_DISPLAY_DATA = 0x01
BAUM_CELL_COUNT = 0x01
BAUM_REQUEST_INFO = 0x02
BAUM_PROTOCOL_ONOFF = 0x15
BAUM_COMMUNICATION_CHANNEL = 0x16
BAUM_POWERDOWN = 0x17
BAUM_ROUTING_KEYS = 0x22
BAUM_DISPLAY_KEYS = 0x24
BAUM_ROUTING_KEY = 0x27
BAUM_BRAILLE_KEYS = 0x33
BAUM_JOYSTICK_KEYS = 0x34
BAUM_DEVICE_ID = 0x84
BAUM_SERIAL_NUMBER = 0x8A

BAUM_RSP_LENGTHS = {
    BAUM_CELL_COUNT: 1,
    BAUM_POWERDOWN: 1,
    BAUM_COMMUNICATION_CHANNEL: 1,
    BAUM_DISPLAY_KEYS: 1,
    BAUM_ROUTING_KEY: 1,
    BAUM_BRAILLE_KEYS: 2,
    BAUM_JOYSTICK_KEYS: 1,
    BAUM_DEVICE_ID: 16,
    BAUM_SERIAL_NUMBER: 8,
}

# The key names per bit, as in NVDA but with Grillo's common names where NVDA's gesture map gives
# the same command: d2/d5 scroll back/forward, d1/d3 line before/after, the joystick does arrows and Enter.
# On the braille keyboard b1-b8 are the dots and b9/b10 the two space bars (NVDA: "space = keys & 0x3").
KEY_NAMES = {
    BAUM_ROUTING_KEYS: None,
    BAUM_ROUTING_KEY: None,
    BAUM_DISPLAY_KEYS: ("bilanciere_su", "indietro", "bilanciere_giu", "d4", "avanti", "d6"),
    BAUM_BRAILLE_KEYS: (
        "spazio", "spazio", "b11", None, "c1", "c2", "c3", "c4",                     # first byte
        "punto1", "punto2", "punto3", "punto4", "punto5", "punto6", "punto7", "punto8",  # second byte
    ),
    BAUM_JOYSTICK_KEYS: ("joystick_su", "joystick_sinistra", "joystick_giu", "joystick_destra",
                         "joystick_centro"),
}

# (kind, vid, pid) like NVDA's registerAutomaticDetection. Some (Orbit Reader, Refreshabraille,
# VarioUltra) can also do standard braille HID, which Grillo already handles: as in NVDA the manufacturer's
# driver is tried first.
_HID = (
    (0x0904, 0x3001),  # RefreshaBraille 18
    (0x0904, 0x6101),  # VarioUltra 20
    (0x0904, 0x6103),  # VarioUltra 32
    (0x0904, 0x6102),  # VarioUltra 40
    (0x0904, 0x4004),  # Pronto! 18 V3
    (0x0904, 0x4005),  # Pronto! 40 V3
    (0x0904, 0x4007),  # Pronto! 18 V4
    (0x0904, 0x4008),  # Pronto! 40 V4
    (0x0904, 0x6001),  # SuperVario2 40
    (0x0904, 0x6002),  # SuperVario2 24
    (0x0904, 0x6003),  # SuperVario2 32
    (0x0904, 0x6004),  # SuperVario2 64
    (0x0904, 0x6005),  # SuperVario2 80
    (0x0904, 0x6006),  # Brailliant2 40
    (0x0904, 0x6007),  # Brailliant2 24
    (0x0904, 0x6008),  # Brailliant2 32
    (0x0904, 0x6009),  # Brailliant2 64
    (0x0904, 0x600A),  # Brailliant2 80
    (0x0904, 0x6201),  # Vario 340
    (0x0483, 0xA1D3),  # Orbit Reader 20
    (0x0483, 0xA366),  # Orbit Reader 40
    (0x0904, 0x6301),  # Vario 4
)
_SERIAL = (
    (0x0403, 0xFE70),  # Vario 40
    (0x0403, 0xFE71),  # PocketVario
    (0x0403, 0xFE72),  # SuperVario/Brailliant 40
    (0x0403, 0xFE73),  # SuperVario/Brailliant 32
    (0x0403, 0xFE74),  # SuperVario/Brailliant 64
    (0x0403, 0xFE75),  # SuperVario/Brailliant 80
    (0x0904, 0x2001),  # EcoVario 24
    (0x0904, 0x2002),  # EcoVario 40
    (0x0904, 0x2007),  # VarioConnect/BrailleConnect 40
    (0x0904, 0x2008),  # VarioConnect/BrailleConnect 32
    (0x0904, 0x2009),  # VarioConnect/BrailleConnect 24
    (0x0904, 0x2010),  # VarioConnect/BrailleConnect 64
    (0x0904, 0x2011),  # VarioConnect/BrailleConnect 80
    (0x0904, 0x2014),  # EcoVario 32
    (0x0904, 0x2015),  # EcoVario 64
    (0x0904, 0x2016),  # EcoVario 80
    (0x0904, 0x3000),  # RefreshaBraille 18
)
# The Bluetooth names NVDA recognizes (registerAutomaticDetection): the Bluetooth serial port is chosen from here.
BLUETOOTH_NAMES = ("Baum SuperVario", "Baum PocketVario", "Baum SVario", "HWG Brailliant", "Refreshabraille",
                  "VarioConnect", "BrailleConnect", "Pronto!", "VarioUltra", "Orbit Reader 20", "Orbit Reader 40",
                  "Vario 4")
DEVICES = [("hid", v, p) for v, p in _HID] + [("seriale", v, p) for v, p in _SERIAL]

# The ports: module names, so the tests can replace them.
HidPort = braille_io.HidPort
SerialPort = braille_io.SerialPort


# --- pure parts of the protocol --------------------------------------------------------------

def double_esc(data: bytes) -> bytes:
    """On serial an ESC in the arguments is sent twice."""
    return bytes(data).replace(bytes([ESCAPE]), bytes([ESCAPE, ESCAPE]))


def packet(command: int, arg: bytes = b"", hid: bool = False) -> bytes:
    """A command for the display: on HID the report (number = command), on serial ESC, command, arguments."""
    arg = bytes(arg)
    if hid:
        return bytes([command]) + arg
    return bytes([ESCAPE, command]) + double_esc(arg)


def length(command: int, cells: int) -> int:
    """How many argument bytes follow the command (like NVDA's _onReceive)."""
    if command == BAUM_ROUTING_KEYS:
        return 10 if cells > 40 else 5
    return BAUM_RSP_LENGTHS.get(command, 0)


def read_arg(read, n: int) -> bytes:
    """From a serial port, n argument bytes removing the doubling of ESC (BRLTTY does the same;
    NVDA does not, but a bit map with 0x1B would throw it off)."""
    out = bytearray()
    while len(out) < n:
        b = read(1)
        if not b:
            break
        if b[0] == ESCAPE:
            after = read(1)
            if after and after[0] != ESCAPE:
                log.debug("Baum: ESC not doubled in the arguments (%s)", after.hex())
        out += b
    return bytes(out)


def identity(arg: bytes) -> str:
    """The name the display gives of itself: short names end with zeros or spaces."""
    return bytes(arg).rstrip(b"\0 ").decode("latin-1")


def key_names(command: int, value: int, cells: int = 0) -> tuple[list[str], list[int]]:
    """From a group of pressed keys (bit map) to the names and the routing cells (from 0)."""
    if command in (BAUM_ROUTING_KEYS, BAUM_ROUTING_KEY):
        limit = cells if cells > 0 else value.bit_length()
        return [], [i for i in range(limit) if value & (1 << i)]
    names = []
    for i, name in enumerate(KEY_NAMES.get(command) or ()):
        if name and value & (1 << i) and name not in names:
            names.append(name)
    return names, []


class Keys:
    """The state of the keys down per group, like NVDA's _handleResponse: the first release sends the whole
    combination, the other releases of the same combination are ignored."""

    def __init__(self):
        self.down: dict[int, int] = {}
        self._ignore = False

    def packet(self, command: int, arg: bytes, cells: int = 0) -> tuple[list[str], list[int]] | None:
        """A key packet; returns (names, cells) if a gesture starts."""
        value = sum(b << (i * 8) for i, b in enumerate(arg))
        before = self.down.get(command, 0)
        if command == BAUM_ROUTING_KEY and value > 0:
            # BAUM_ROUTING_KEY gives the key number (from 1), not a map: it accumulates.
            value = before | (1 << (value - 1))
        gesture = None
        if value < before:
            if not self._ignore:
                names, route = [], []
                for group, v in self.down.items():
                    n, c = key_names(group, v, cells)
                    names += n
                    route += c
                gesture = (names, route)
                self._ignore = True
        else:
            self._ignore = False
        if value > 0:
            self.down[command] = value
        elif before:
            del self.down[command]  # NVDA #3541: a group with no keys down no longer counts
        return gesture


# --- the driver -----------------------------------------------------------------------------

class Driver(braille_io.DisplayDriver):
    def __init__(self, found_item, on_gesture, on_lost, blinks: bool = True):
        super().__init__(on_gesture, on_lost, blinks)
        self._hid = found_item.kind == "hid"
        self._cells = 0
        self._id: str | None = None
        self._keys = Keys()
        self._convert = None
        if self._hid:
            port = HidPort(found_item.where, self._receive, self._lost)
        else:
            port = SerialPort(found_item.where, self._receive, self._lost, speed=BAUD_RATE, parity="N",
                                 wait=TIMEOUT, write_wait=TIMEOUT)
        self._convert = port
        try:
            if self._hid:
                try:
                    self._open_request(BAUM_PROTOCOL_ONOFF, b"\x01")  # essential for the Orbit Reader 20
                except OSError:
                    pass  # Pronto! and VarioUltra do not know BAUM_PROTOCOL_ONOFF
                # Even where it exists, turning the protocol on does not always give the information: it is requested.
                self._open_request(BAUM_REQUEST_INFO, b"\x00")
            else:
                # If the protocol is already on, turning it on again gives nothing: first it is turned off.
                self._open_request(BAUM_PROTOCOL_ONOFF, b"\x00")
                # This makes identity, serial number and cells arrive; twice if the first is lost.
                self._open_request(BAUM_PROTOCOL_ONOFF, b"\x01")
                self._open_request(BAUM_PROTOCOL_ONOFF, b"\x01")
            for _ in range(3):
                port.wait_for(TIMEOUT)
                if self._cells and self._id:
                    break
        except Exception:
            port.close()
            raise
        if not self._cells:
            port.close()
            raise OSError("no response")
        self.cells = self._cells
        self.name = self._id or f"Baum {found_item.name}".strip()
        log.info("Baum: found %s with %d cells (%s %s)", self.name, self.cells, found_item.kind, found_item.where)
        self._start()

    def _open_request(self, command: int, arg: bytes = b"") -> None:
        self._convert.write(packet(command, arg, self._hid))

    def _send(self, cells: list[int]) -> None:
        self._open_request(BAUM_DISPLAY_DATA, bytes(c & 0xFF for c in cells))

    def _turn_off(self) -> None:
        try:
            self._open_request(BAUM_PROTOCOL_ONOFF, b"\x00")
        except OSError:
            pass  # some displays do not know BAUM_PROTOCOL_ONOFF
        finally:
            self._convert.close()

    def _receive(self, data: bytes) -> None:
        port = self._convert
        if self._hid:
            stream = io.BytesIO(data)  # the whole report: the first byte is the command
            read = stream.read
        else:
            if data != bytes([ESCAPE]):
                log.debug("Baum: byte before ESC ignored: %s", bytes(data).hex())
                return
            if port is None:
                return

            def read(n, _p=port):
                return read_arg(_p.read, n)
        c = read(1)
        if not c:
            return
        command = c[0]
        arg = read(length(command, self._cells))
        if self._hid and command == BAUM_DEVICE_ID and arg == b"Refreshabraille ":
            # The Refreshabraille has 18 identity bytes instead of 16. (In NVDA the comparison is with a
            # string and never succeeds; on HID the rest is in the same report, so here it is taken.)
            arg += read(2)
        self._answer(command, arg)

    def _answer(self, command: int, arg: bytes) -> None:
        if command == BAUM_CELL_COUNT:
            if arg:
                self._cells = arg[0]
                if self.cells and arg[0] != self.cells:
                    log.info("Baum: the display says %d cells (was %d)", arg[0], self.cells)
        elif command == BAUM_DEVICE_ID:
            self._id = identity(arg)
            log.info('Baum: identity "%s"', self._id)
        elif command in KEY_NAMES:
            gesture = self._keys.packet(command, arg, self._cells)
            if gesture is not None:
                self._gesture(*gesture)
        elif command == BAUM_POWERDOWN:
            log.debug("Baum: shutting down")
        elif command in (BAUM_COMMUNICATION_CHANNEL, BAUM_SERIAL_NUMBER):
            pass
        else:
            log.debug("Baum: unknown packet %02x %s", command, arg.hex())
