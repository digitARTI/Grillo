# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
# Ported from NVDA's brailleDisplayDrivers/brailliantB.py (GPL-2.0-or-later, here under GPL-3.0-or-later):
# Copyright (C) 2012-2026 NV Access Limited, Babbage B.V., Leonard de Ruijter
"""The HumanWare displays with the HumanWare protocol: Brailliant BI 14, BI 32/40/80, BI 20X/40X, BrailleNote
Touch, BrailleOne 20, NLS eReader 20, APH Mantis Q40 and Chameleon 20. EXPERIMENTAL: ported from NVDA without
a real display to try it.

Two ways of talking, as in NVDA:
- HID: the cells with an output report (HR_BRAILLE, module 1, position 0, length, cells) sent with
  HidD_SetOutputReport; the keys down in an input report (HR_KEYS) with their codes up to the first
  zero; the number of cells from the HR_CAPS feature (byte 24) or, if that is zero, from the length of the
  output report minus 4;
- serial (115200 baud, even parity): packets ESC, type, length, data. MSG_INIT asks who is there, the
  answer MSG_INIT_RESP has the permission in byte 0 and the cells in byte 2; MSG_KEY_DOWN and MSG_KEY_UP
  carry one key at a time.

Bluetooth is not there: NVDA recognizes those displays by the Bluetooth name or the HID manufacturer, and Grillo for now
finds only USB devices with VID and PID.

Mantis Q40, Chameleon 20 and Brailliant BI 20X/40X also have (or only, in OpenBraille mode) the standard
braille HID interface (page 0x41), which Grillo already knows how to use: as NVDA does, here only the collection
with the HumanWare page (0x93) is taken, and the others are refused so the standard HID driver takes them.
"""

import logging
import time

from .. import braille_io

log = logging.getLogger("grillo.barra")

NAME = "HumanWare Brailliant"

VID = 0x1C71

# The devices that also have the standard HID: of these only the HumanWare collection is taken.
HID_HUMANWARE_PAGE = {
    0xC111: "APH Mantis Q40",
    0xC101: "APH Chameleon 20",
    0xC131: "Brailliant BI 40X",
    0xC141: "Brailliant BI 20X",
}
# The other HID ones (NVDA takes them without looking at the page).
HID_OTHERS = {
    0xC121: "HumanWare BrailleOne 20",
    0xCE01: "NLS eReader 20",
    0xC006: "Brailliant BI 32/40/80",
    0xC022: "Brailliant BI 14",
    0xC00A: "BrailleNote Touch",
    0xC00E: "BrailleNote Touch v2",
}
SERIALS = {
    0xC005: "Brailliant BI 32/40/80",
    0xC021: "Brailliant BI 14",
}
MODELS = {**HID_HUMANWARE_PAGE, **HID_OTHERS}

# The Bluetooth names of the serial ports that NVDA recognizes ("Brailliant 80" is a whole name, not a prefix,
# but no other name starts like that). Brailliant over Bluetooth HID goes through the HID list.
BLUETOOTH_NAMES = ("Brailliant B", "Brailliant 80", "BrailleNote Touch")
DEVICES = ([("hid", VID, pid) for pid in HID_HUMANWARE_PAGE]
               + [("hid", VID, pid) for pid in HID_OTHERS]
               + [("seriale", VID, pid) for pid in SERIALS])

# Serial timings and parameters (as in NVDA).
TIMEOUT = 0.2
BAUD_RATE = 115200
PARITY = "E"
WAIT_AFTER_OPEN = 1.0    # the Brailliant may not answer if spoken to right after opening
TRIES = 3
WAIT_BETWEEN_TRIES = 0.2

# Serial
HEADER = b"\x1b"
MSG_INIT = b"\x00"
MSG_INIT_RESP = b"\x01"
MSG_DISPLAY = b"\x02"
MSG_KEY_DOWN = b"\x05"
MSG_KEY_UP = b"\x06"

# HID
HR_CAPS = b"\x01"
HR_KEYS = b"\x04"
HR_BRAILLE = b"\x05"
HR_POWEROFF = b"\x07"
HID_USAGE_PAGE = 0x93
STANDARD_PAGE = 0x41        # the standard braille HID: braille_hid uses it
CAPS_CELLS = 24               # the byte of the HR_CAPS feature with the number of cells

# The key codes, with NVDA's names.
KEY_NAMES = {
    1: "power",  # Brailliant BI 32, 40 and 80.
    # Braille keyboard (all except the Brailliant 80).
    2: "dot1", 3: "dot2", 4: "dot3", 5: "dot4", 6: "dot5", 7: "dot6", 8: "dot7", 9: "dot8",
    10: "space",
    # Command keys (Brailliant BI 32, 40 and 80).
    11: "c1", 12: "c2", 13: "c3", 14: "c4", 15: "c5", 16: "c6",
    # Thumb keys (all).
    17: "up", 18: "left", 19: "right", 20: "down",
    # Joystick (Brailliant BI 14).
    21: "stickUp", 22: "stickDown", 23: "stickLeft", 24: "stickRight", 25: "stickAction",
    # BrailleNote Touch calibration.
    30: "calibrationOk", 31: "calibrationFail", 32: "calibrationEmpty", 34: "calibrationReset",
}
FIRST_ROUTING_KEY = 80
DOT1_KEY = 2
DOT8_KEY = 9
SPACE_KEY = 10

# The keys that do what has a common name in Grillo (braille_hid.NAMES): in NVDA the left and right
# thumbs scroll back and forward, up and down go to the line before and after, the BI 14 joystick
# does the arrows and Enter.
_COMMON = {
    "left": "indietro", "right": "avanti", "up": "bilanciere_su", "down": "bilanciere_giu",
    # On the BI 32/40/80 the command keys do the same (as in NVDA's map).
    "c2": "indietro", "c5": "avanti", "c1": "bilanciere_su", "c3": "bilanciere_giu",
    "stickUp": "joystick_su", "stickDown": "joystick_giu", "stickLeft": "joystick_sinistra",
    "stickRight": "joystick_destra", "stickAction": "joystick_centro",
}


def key_name(code: int) -> str | None:
    """The Grillo name of a key that is not a routing key; None if the code is not known."""
    if DOT1_KEY <= code <= DOT8_KEY:
        return f"punto{code - DOT1_KEY + 1}"
    if code == SPACE_KEY:
        return "spazio"
    nvda = KEY_NAMES.get(code)
    if nvda is None:
        return None
    return _COMMON.get(nvda, nvda.lower())


def decode(codes) -> tuple[frozenset[str], tuple[int, ...]]:
    """From the key codes of a combination to the names and cells (from 0) of the routing keys."""
    names, cells = set(), []
    for k in codes:
        if k >= FIRST_ROUTING_KEY:
            cells.append(k - FIRST_ROUTING_KEY)
            continue
        n = key_name(k)
        if n is None:
            log.debug("Brailliant: unknown key %d", k)
        else:
            names.add(n)
    return frozenset(names), tuple(sorted(cells))


def hid_keys(report: bytes) -> frozenset[int]:
    """The keys down in an HR_KEYS report: the codes after the report number, up to the first zero."""
    return frozenset(report[1:].split(b"\x00", 1)[0])


def packet(kind: bytes, data: bytes = b"") -> bytes:
    """A serial packet: ESC, type, length, data."""
    data = bytes(data)
    if len(data) > 255:
        raise ValueError("packet too long")
    return HEADER + bytes(kind) + bytes([len(data)]) + data


def cells_packet_out(cells: list[int]) -> bytes:
    return packet(MSG_DISPLAY, bytes(c & 0xFF for c in cells))


def cells_report(cells: list[int], n: int) -> bytes:
    """The HID output report with the cells: id, module 1, position 0, length, cells."""
    return HR_BRAILLE + b"\x01\x00" + bytes([n & 0xFF]) + bytes(c & 0xFF for c in cells)


def cells_from_caps(caps: bytes, write_size: int) -> int:
    """The cells of an HID display: those of the HR_CAPS feature, or if they are not there the length of the
    output report minus 4 (id, module, position, length)."""
    if len(caps) > CAPS_CELLS and caps[CAPS_CELLS] > 0:
        return caps[CAPS_CELLS]
    log.debug("Brailliant: HR_CAPS without a cell count, using the output report length")
    return max(0, (write_size or 0) - 4)


def cells_from_init(data: bytes) -> int | None:
    """The cells from the serial answer MSG_INIT_RESP; None if the display does not allow communication."""
    if len(data) < 3:
        return None
    if data[0] != 0:
        log.debug("Brailliant: the display says communication is not allowed")
        return None
    return data[2]


def hid_accepted(found_item) -> bool:
    """Like NVDA's filters: for devices that also have the standard HID only the collection with the
    HumanWare page; for the others any collection, except the standard braille one."""
    if found_item.pid in HID_HUMANWARE_PAGE:
        return found_item.page == HID_USAGE_PAGE
    # Neither standard braille nor keyboard (0x01) or media keys (0x0C): Windows does not let those collections
    # be opened, and it would look like a display "used by another program".
    return found_item.page not in (STANDARD_PAGE, 0x01, 0x0C)


class Combinations:
    """The keys down and when to send the gesture: at the first release of a combination, then the
    other releases are ignored until a key is pressed again (like NVDA's _handleKeyRelease)."""

    def __init__(self):
        self.down: frozenset[int] = frozenset()
        self._ignore = False

    def _release(self) -> frozenset[int] | None:
        if self._ignore or not self.down:
            return None
        self._ignore = True
        return self.down

    def report(self, down: frozenset[int]) -> frozenset[int] | None:
        """HID: the whole key state. Returns the finished combination, if there is one."""
        out = None
        if len(down) > len(self.down):
            self._ignore = False
        elif len(down) < len(self.down):
            out = self._release()
        self.down = frozenset(down)
        return out

    def pressed(self, k: int) -> None:
        self.down = self.down | {k}
        self._ignore = False

    def released(self, k: int) -> frozenset[int] | None:
        out = self._release()
        self.down = self.down - {k}
        return out


class Driver(braille_io.DisplayDriver):
    def __init__(self, found_item, on_gesture, on_lost, blinks: bool = True):
        super().__init__(on_gesture, on_lost, blinks)
        self._hid = found_item.kind == "hid"
        self._keys = Combinations()
        self._init_cells = 0
        self._convert = None   # the reading thread can start before the open returns
        if self._hid and not hid_accepted(found_item):
            raise OSError(f"HID collection with page {found_item.page:#x}: not a HumanWare one")
        if self._hid:
            self._convert = braille_io.HidPort(found_item.where, self._receive_hid, self._lost)
        else:
            self._convert = braille_io.SerialPort(found_item.where, self._receive_serial, self._lost,
                                                  speed=BAUD_RATE, parity=PARITY, wait=TIMEOUT,
                                                  write_wait=TIMEOUT)
        cells = 0
        try:
            time.sleep(WAIT_AFTER_OPEN)
            for attempt in range(TRIES):
                if attempt:
                    time.sleep(WAIT_BETWEEN_TRIES)
                cells = self._try()
                if cells:
                    break
        except Exception:
            self._convert.close()
            raise
        if not cells:
            self._convert.close()
            raise OSError("no response")
        self.cells = cells
        self.name = MODELS.get(found_item.pid) or SERIALS.get(found_item.pid) or found_item.name or NAME
        log.info("Brailliant: %s, %d cells (%s on %s)", self.name, cells, found_item.kind, found_item.where)
        self._start()

    def _try(self) -> int:
        if self._hid:
            try:
                caps = self._convert.read_feature(HR_CAPS[0])
            except OSError as e:
                log.debug("Brailliant: HR_CAPS failed: %s", e)
                return 0
            return cells_from_caps(caps, getattr(self._convert, "write_size", 0))
        self._convert.write(packet(MSG_INIT))
        self._convert.wait_for(TIMEOUT)
        return self._init_cells

    # --- writing ---

    def _send(self, cells: list[int]) -> None:
        if self._hid:
            # HumanWare HIDs want HidD_SetOutputReport: with WriteFile they block or do not receive.
            self._convert.set_output_report(cells_report(cells, self.cells))
        else:
            self._convert.write(cells_packet_out(cells))

    def _turn_off(self) -> None:
        self._convert.close()

    # --- reading ---

    def _receive_serial(self, b: bytes) -> None:
        if b != HEADER:
            log.debug("Brailliant: byte ignored before the start of a packet: %r", b)
            return
        kind = self._convert.read(1)
        length_byte = self._convert.read(1)
        if not kind or not length_byte:
            log.debug("Brailliant: truncated packet")
            return
        data = self._convert.read(length_byte[0]) if length_byte[0] else b""
        self._packet(kind, data)

    def _packet(self, kind: bytes, data: bytes) -> None:
        if kind == MSG_INIT_RESP:
            cells = cells_from_init(data)
            if cells:
                self._init_cells = cells
        elif kind == MSG_KEY_DOWN and data:
            self._keys.pressed(data[0])
        elif kind == MSG_KEY_UP and data:
            self._send_gesture(self._keys.released(data[0]))
        else:
            log.debug("Brailliant: unknown message %r %r", kind, data)

    def _receive_hid(self, report: bytes) -> None:
        rid = report[0:1]
        if rid == HR_KEYS:
            self._send_gesture(self._keys.report(hid_keys(report)))
        elif rid == HR_POWEROFF:
            log.info("Brailliant: the display is turning off")
        else:
            log.debug("Brailliant: unknown report %s", report.hex())

    def _send_gesture(self, codes) -> None:
        if not codes:
            return
        names, cells = decode(codes)
        self._gesture(names, cells)
