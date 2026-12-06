# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
# Ported from NVDA's brailleDisplayDrivers/eurobraille/ (GPL-2.0-or-later), with these copyright notes:
# Copyright (C) 2017-2023 NV Access Limited, Babbage B.V., Eurobraille
# Copyright (C) 2017-2026 NV Access Limited, Babbage B.V., Eurobraille, Cyrille Bougot, Leonard de Ruijter
"""The Eurobraille displays (Esys, Esytime, Iris, b.note, b.book) with the manufacturer's protocol.

The protocol: packets STX, length (2 bytes, big endian, counts itself, the type and the subtype),
type, subtype, data, ETX. On serial (b.note, b.book) at 9600 baud, even parity; on HID (Esys,
Esytime) the packet is split into blocks as long as the output report minus one, after a 0 byte and
padded with 0x55. On HID with protocol 3.0 or later each packet sent has a frame number before the
ETX and the display answers with ACK and that number.

As in NVDA: on connection the system information (type, cells, protocol) is requested and the
display packets are turned off. The command keys of the Esys, Esytime, b.note and b.book make a
gesture when released (with all those held together); those of the Iris, the braille keyboard and the
routing keys make the gesture with the packet itself.

Left out compared to NVDA: Bluetooth (Bluetooth Esys show up as COM ports without VID and PID,
which Grillo does not search for yet), HID keyboard simulation (turning it on/off), the settings,
braille input and the gesture maps of inputCore: here the keys become common braille_hid names
where they do the same thing, the others have the manufacturer's name in lowercase.
"""

import logging
import re
import threading
import time

from .. import braille_io as io

log = logging.getLogger("grillo.barra")

NAME = "Eurobraille"

# NVDA's registerAutomaticDetection: HID for Esys/Esytime, serial (USB CDC) for b.note and b.book.
_HID_PID = (0x1122, 0x1123, 0x1124, 0x1125, 0x1126, 0x1127, 0x1128, 0x1129, 0x112A, 0x112B, 0x112C,
            0x112D, 0x112E, 0x112F, 0x1130, 0x1131, 0x1132)
# The Bluetooth name NVDA recognizes: the Bluetooth serial port is chosen from here.
BLUETOOTH_NAMES = ("Esys",)
DEVICES = ([("hid", 0xC251, pid) for pid in _HID_PID]
               + [("seriale", 0x28AC, pid) for pid in (0x0012, 0x0013, 0x0020, 0x0021)])

# --- protocol constants (NVDA's names, constants.py) -------------------------------------------

BAUD_RATE = 9600
TIMEOUT = 0.2

STX = b"\x02"
ETX = b"\x03"
ACK = b"\x06"
EB_SYSTEM = b"S"
EB_MODE = b"R"
EB_KEY = b"K"
EB_BRAILLE_DISPLAY = b"B"
EB_KEY_INTERACTIVE = b"I"
EB_KEY_INTERACTIVE_SINGLE_CLICK = b"\x01"
EB_KEY_INTERACTIVE_REPETITION = b"\x02"
EB_KEY_INTERACTIVE_DOUBLE_CLICK = b"\x03"
EB_KEY_BRAILLE = b"B"
EB_KEY_COMMAND = b"C"
EB_KEY_QWERTY = b"Z"
EB_KEY_USB_HID_MODE = b"U"
EB_BRAILLE_DISPLAY_STATIC = b"S"
EB_SYSTEM_IDENTITY = b"I"
EB_SYSTEM_DISPLAY_LENGTH = b"G"
EB_SYSTEM_TYPE = b"T"
EB_SYSTEM_PROTOCOL = b"P"
EB_SYSTEM_FRAME_LENGTH = b"M"
EB_ENCRYPTION_KEY = b"Z"
EB_MODE_DRIVER = b"P"
EB_MODE_INTERNAL = b"I"
EB_IRIS_TEST = b"T"
EB_IRIS_TEST_sub = b"L"
EB_VISU = b"V"
EB_VISU_DOT = b"D"
EB_CONNECTION_NAME = b"n"
EB_FALSE = b"0"
EB_TRUE = b"1"

KEYS_STICK = {
    0x10000: "joystick1Up", 0x20000: "joystick1Down", 0x40000: "joystick1Right", 0x80000: "joystick1Left",
    0x100000: "joystick1Center",
    0x1000000: "joystick2Up", 0x2000000: "joystick2Down", 0x4000000: "joystick2Right",
    0x8000000: "joystick2Left", 0x10000000: "joystick2Center",
}
KEYS_ESYS = {
    0x01: "switch1Right", 0x02: "switch1Left", 0x04: "switch2Right", 0x08: "switch2Left",
    0x10: "switch3Right", 0x20: "switch3Left", 0x40: "switch4Right", 0x80: "switch4Left",
    0x100: "switch5Right", 0x200: "switch5Left", 0x400: "switch6Right", 0x800: "switch6Left",
    **KEYS_STICK,
}
KEYS_IRIS = {
    0x01: "l1", 0x02: "l2", 0x04: "l3", 0x08: "l4", 0x10: "l5", 0x20: "l6", 0x40: "l7", 0x80: "l8",
    0x100: "upArrow", 0x200: "downArrow", 0x400: "rightArrow", 0x800: "leftArrow",
}
KEYS_ESITIME = {
    0x01: "l1", 0x02: "l2", 0x04: "l3", 0x08: "l4", 0x10: "l5", 0x20: "l6", 0x40: "l7", 0x80: "l8",
    **KEYS_STICK,
}
KEYS_BNOTE = KEYS_ESYS
KEYS_BBOOK = KEYS_ESITIME

DEVICE_TYPES = {
    0x01: "Iris 20", 0x02: "Iris 40", 0x03: "Iris S20", 0x04: "Iris S32", 0x05: "Iris KB20", 0x06: "IrisKB 40",
    0x07: "Esys 12", 0x08: "Esys 40", 0x09: "Esys Light 40", 0x0A: "Esys 24", 0x0B: "Esys 64", 0x0C: "Esys 80",
    0x0E: "Esytime 32", 0x0F: "Esytime 32 standard", 0x10: "Esytime evo 32", 0x11: "Esytime evo 32 standard",
    0x12: "bnote", 0x13: "bnote 2", 0x14: "bbook", 0x15: "bbook 2",
}


def model_keys(kind: int) -> dict[int, str]:
    """The command keys of a display type (the byte of EB_SYSTEM_TYPE)."""
    if 0x01 <= kind <= 0x06:
        return KEYS_IRIS
    if 0x07 <= kind <= 0x0D:
        return KEYS_ESYS
    if 0x0E <= kind <= 0x11:
        return KEYS_ESITIME
    if 0x12 <= kind <= 0x13:
        return KEYS_BNOTE
    if 0x14 <= kind <= 0x15:
        return KEYS_BBOOK
    return {}


# --- packets (no I/O) ------------------------------------------------------------------------

def packet(kind: bytes, below: bytes, data: bytes = b"", frame: int | None = None) -> bytes:
    """A packet to send. With `frame` (protocol 3.0 with ACK) the number goes before the ETX; the
    length stays the one without the frame, as NVDA does."""
    length = len(data) + 4
    p = bytearray(STX + length.to_bytes(2, "big") + kind + below + bytes(data) + ETX)
    if frame is not None:
        p.insert(-1, frame)
    return bytes(p)


def frame_after(frame: int) -> int:
    """Frames go from 0x20 to 0x7F and then start again."""
    return frame + 1 if frame < 0x7F else 0x20


def hid_blocks(p: bytes, write_size: int) -> list[bytes]:
    """The packet in HID reports: 0x00, then write_size - 1 bytes of the packet padded with 0x55."""
    lock = write_size - 1
    if lock <= 0:
        raise ValueError(f"output report too short ({write_size} bytes)")
    out = []
    for i in range(0, len(p), lock):
        chunk = p[i:i + lock]
        out.append(b"\x00" + chunk + b"\x55" * (lock - len(chunk)))
    return out


def cells_packet(cells: list[int], frame: int | None = None) -> bytes:
    """The packet that writes the cells to the display."""
    return packet(EB_BRAILLE_DISPLAY, EB_BRAILLE_DISPLAY_STATIC, bytes(c & 0xFF for c in cells), frame)


def hid_report(report: bytes, rest: bytes = b"") -> tuple[tuple | None, bytes]:
    """An HID input report (with the 0 of the report number in front). Gives (what, rest):
    what is ("ack", frame), ("pacchetto", type, subtype, data) or None; rest is a half packet that
    continues in the next report (NVDA meant to do it, but a typo prevented it)."""
    if not report or report[0] != 0:
        return None, b""
    data = (rest + report[1:]) if rest else report[1:]
    if data[:1] == ACK:
        return (("ack", data[1]) if len(data) > 1 else None), b""
    if data[:1] != STX or len(data) < 3:
        return None, b""
    length = int.from_bytes(data[1:3], "big") - 2
    body = data[3:3 + length]
    if len(body) < length or data[3 + length:4 + length] != ETX:
        if len(body) < length and len(data) < 1024:
            return None, data   # continues in the next report
        return None, b""
    return ("pacchetto", body[:1], body[1:2], body[2:]), b""


def serial_body(first: bytes, read) -> tuple | None:
    """A packet from serial: `first` is the byte that arrived, `read(n)` gives the following ones. As in NVDA,
    the ETX is not read here: it arrives later as a byte of its own and is ignored."""
    if first == ACK:
        f = read(1)
        return ("ack", f[0]) if f else None
    if first != STX:
        return None
    n = read(2)
    if len(n) < 2:
        return None
    length = int.from_bytes(n, "big") - 2
    body = read(length) if length > 0 else b""
    if len(body) < length:
        log.debug("Eurobraille: incomplete packet %s", (first + n + body).hex())
        return None
    return ("pacchetto", body[:1], body[1:2], body[2:])


# --- keys (no I/O) ---------------------------------------------------------------------------

class KeyState:
    """The keys pressed, per group, and when they become a gesture: the logic of NVDA's _handleKeyPacket.
    `packet(group, data)` gives the snapshot of the gesture keys (group -> bit) or None."""

    def __init__(self, iris: bool = False):
        self.iris = iris
        self.down: dict[bytes, int] = {}
        self._ignore_releases = False

    def packet(self, group: bytes, data: bytes) -> dict[bytes, int] | None:
        if group in (EB_KEY_USB_HID_MODE, EB_KEY_QWERTY):
            return None
        if group == EB_KEY_INTERACTIVE and data[:1] == EB_KEY_INTERACTIVE_REPETITION:
            return None
        arg = int.from_bytes(data, "big")
        if arg == self.down.get(group, 0):
            return None   # repeat
        self.down[group] = self.down.get(group, 0) | arg
        command = not self.iris and group == EB_KEY_COMMAND
        gesture = None
        if command and arg >= self.down[group]:
            self._ignore_releases = False   # starts a gesture with command keys
            return None
        if not command or not self._ignore_releases:
            gesture = {g: v for g, v in self.down.items() if v}
            self._ignore_releases = not self.iris and (
                group == EB_KEY_COMMAND or self.down.get(EB_KEY_COMMAND, 0) > 0)
        if command:
            self.down[group] = arg
        else:
            del self.down[group]
        return gesture


def nvda_names(down: dict[bytes, int], keys: dict[int, str]) -> tuple[list[str], list[int]]:
    """NVDA's names (gestures.InputGesture) and the routing cells of a key snapshot."""
    names, cells = [], []
    for group, v in down.items():
        if group == EB_KEY_BRAILLE:
            names.extend(f"dot{i + 1}" for i in range(8) if v & (1 << i))
            if v & 0x200:
                names.append("space")
            if v & 0x100:
                names.append("backSpace")
        elif group == EB_KEY_INTERACTIVE:
            cells.append((v & 0xFF) - 1)
            names.append("doubleRouting" if v >> 8 == EB_KEY_INTERACTIVE_DOUBLE_CLICK[0] else "routing")
        elif group == EB_KEY_COMMAND:
            names.extend(n for bit, n in keys.items() if v & bit)
    return names, cells


# Where NVDA's gesture map gives a key scrolling, the line or an arrow/Enter, the common name.
_COMMON = {
    "switch1Left": "indietro", "l1": "indietro", "switch1Right": "avanti", "l8": "avanti",
    "joystick1Up": "bilanciere_su", "joystick1Down": "bilanciere_giu",
    "joystick2Up": "joystick_su", "joystick2Down": "joystick_giu", "joystick2Left": "joystick_sinistra",
    "joystick2Right": "joystick_destra", "joystick2Center": "joystick_centro",
    "upArrow": "joystick_su", "downArrow": "joystick_giu", "leftArrow": "joystick_sinistra",
    "rightArrow": "joystick_destra",
    "space": "spazio", **{f"dot{i}": f"punto{i}" for i in range(1, 9)},
}
_COMMON_BNOTE = {"joystick1Left": "indietro", "joystick1Right": "avanti"}


def common_names(names: list[str], model: str = "") -> set[str]:
    """From NVDA's names to those of Grillo's gesture. "routing" has no name: it is the cell."""
    special = _COMMON_BNOTE if model.lower().startswith("bnote") else {}
    out = set()
    for n in names:
        if n == "routing":
            continue
        out.add(special.get(n) or _COMMON.get(n) or n.lower())
    return out


# --- the driver ------------------------------------------------------------------------------

class Driver(io.DisplayDriver):
    def __init__(self, found_item, on_gesture, on_lost, blinks: bool = True):
        super().__init__(on_gesture, on_lost, blinks)
        self._hid = found_item.kind == "hid"
        self._convert = None
        self._rest = b""
        self._type: str | None = None
        self._keys: dict[int, str] = {}
        self._state = KeyState()
        self._system_data: dict[bytes, bytes] = {}
        self._with_ack = False
        self._frame = 0x20
        self._waiting: dict[int, bytes] = {}
        self._ack = threading.Event()
        self._write_lock = threading.Lock()
        if self._hid:
            port = io.HidPort(found_item.where, self._receive, self._lost)
        else:
            port = io.SerialPort(found_item.where, self._receive, self._lost, speed=BAUD_RATE, parity="E",
                                    wait=TIMEOUT, write_wait=TIMEOUT)
        self._convert = port
        try:
            for _ in range(3):
                self._send_packet(EB_SYSTEM, EB_SYSTEM_IDENTITY)
                self._send_packet(EB_VISU, EB_VISU_DOT, EB_FALSE)
                # The identification arrives in several packets: wait for them to stop.
                while port.wait_for(2 * TIMEOUT):
                    continue
                if self.cells and self._type:
                    break
        except Exception:
            port.close()
            raise
        if not (self.cells and self._type):
            port.close()
            raise OSError("no response")
        self.name = f"Eurobraille {self._type}"
        self._state = KeyState(iris=self._type.startswith("Iris"))
        log.info("Eurobraille: found %s (%s, %s), %d cells, protocol %s, ACK %s", self._type,
                 found_item.kind, found_item.where, self.cells,
                 self._system_data.get(EB_SYSTEM_PROTOCOL, b"?").decode("latin-1"), self._with_ack)
        if self._bnote_bbook():
            self._send_packet(EB_SYSTEM, EB_CONNECTION_NAME, connection_name(found_item.where))
        self._start()

    def _bnote_bbook(self) -> bool:
        return bool(self._type) and self._type.startswith(("bnote", "bbook"))

    # writing

    def _send_packet(self, kind: bytes, below: bytes, data: bytes = b"") -> int | None:
        with self._write_lock:
            frame = None
            if self._with_ack:
                frame = self._frame
                self._frame = frame_after(frame)
            p = packet(kind, below, data, frame)
            if frame is not None:
                self._waiting[frame] = p
                self._ack.clear()
            if self._hid:
                for b in hid_blocks(p, self._convert.write_size):
                    self._convert.write(b)
            else:
                self._convert.write(p)
            return frame

    def _send(self, cells: list[int]) -> None:
        frame = self._send_packet(EB_BRAILLE_DISPLAY, EB_BRAILLE_DISPLAY_STATIC, bytes(cells[:self.cells]))
        if frame is not None and not self._ack.wait(TIMEOUT):
            # Like the ACK timeout in NVDA: go on anyway.
            log.debug("Eurobraille: no ACK for frame %#x", frame)
            self._waiting.pop(frame, None)

    def _turn_off(self) -> None:
        try:
            if self._bnote_bbook():
                self._send_packet(EB_SYSTEM, EB_CONNECTION_NAME, b"")
        except Exception:
            log.debug("Eurobraille: connection name not removed", exc_info=True)
        finally:
            # As NVDA: closing right away can leave the display in a state from which it does not reconnect.
            time.sleep(TIMEOUT)
            self._convert.close()

    # reading

    def _receive(self, data: bytes) -> None:
        if self._hid:
            what, self._rest = hid_report(data, self._rest)
        else:
            port = self._convert
            if port is None:
                return
            what = serial_body(data[:1], port.read)
        if what is None:
            if self._hid and not self._rest and data[1:2] not in (b"", b"\x00", b"\x55"):
                log.debug("Eurobraille: report ignored %s", data.hex())
            return
        if what[0] == "ack":
            self._on_ack(what[1])
        else:
            self._packet(*what[1:])

    def _on_ack(self, frame: int) -> None:
        if not self._with_ack:
            log.debug("Eurobraille: ACK for frame %#x with no ACK pending", frame)
            return
        if self._waiting.pop(frame, None) is None:
            log.debug("Eurobraille: unexpected ACK for frame %#x", frame)
        self._ack.set()

    def _packet(self, kind: bytes, below: bytes, data: bytes) -> None:
        if kind == EB_SYSTEM:
            self._system(below, data)
        elif kind == EB_MODE:
            if below == EB_MODE_DRIVER:
                log.debug("Eurobraille: the display went back to the driver")
                self.redraw()   # the display lost the row while it was in its internal mode
            elif below == EB_MODE_INTERNAL:
                log.debug("Eurobraille: the display switched to internal mode")
        elif kind == EB_KEY:
            self._key(below, data)
        elif kind == EB_IRIS_TEST and below == EB_IRIS_TEST_sub:
            # The Iris sends a ping every two seconds: it is sent back.
            self._send_packet(kind, below, data)
        elif kind in (EB_VISU, EB_ENCRYPTION_KEY):
            pass
        else:
            log.debug("Eurobraille: packet ignored %s", (kind + below + data).hex())

    def _system(self, below: bytes, data: bytes) -> None:
        if below == EB_SYSTEM_TYPE and data:
            self._type = DEVICE_TYPES.get(data[0], f"tipo {data[0]:#04x}")
            self._keys = model_keys(data[0])
            if not self._keys:
                log.debug("Eurobraille: unknown display type %s", data.hex())
        elif below == EB_SYSTEM_DISPLAY_LENGTH and data:
            self.cells = data[0]
        elif below == EB_SYSTEM_PROTOCOL and self._hid:
            try:
                self._with_ack = float(data.rstrip(b"\x00 ")[:4]) >= 3.0
            except ValueError:
                pass
        elif below == EB_SYSTEM_IDENTITY:
            return   # end of the system information
        self._system_data[below] = data.rstrip(b"\x00 ")

    def _key(self, group: bytes, data: bytes) -> None:
        if not self._type:
            return
        if group == EB_KEY_USB_HID_MODE:
            log.debug("Eurobraille: HID keyboard simulation %s", data == EB_TRUE)
            return
        photo = self._state.packet(group, data)
        if photo is None:
            return
        names, cells = nvda_names(photo, self._keys)
        self._gesture(common_names(names, self._type), [c for c in cells if c >= 0])


def connection_name(port: str) -> bytes:
    """The name that b.note and b.book show for the connection: like NVDA ("NVDA/05" for COM5), with Grillo."""
    m = re.match(r".*?([0-9]+)$", port or "")
    return f"Grillo/{int(m.group(1)):02d}".encode() if m else b"Grillo"
