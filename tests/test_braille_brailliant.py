# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il driver HumanWare Brailliant (braille_produttori/brailliant.py) senza barra vera: i pacchetti, i tasti
e un collegamento intero con porte finte che rispondono come la barra."""

import pytest

from grillo import braille_hid as h
from grillo import braille_io
from grillo.braille_vendors import brailliant as b


# --- funzioni pure -----------------------------------------------------------------------------

def test_serial_cell_packet():
    assert b.cells_packet_out([0x01, 0x03, 0xFF]) == b"\x1b\x02\x03\x01\x03\xff"
    assert b.packet(b.MSG_INIT) == b"\x1b\x00\x00"


def test_hid_report_of_the_cells():
    assert b.cells_report([0x07, 0x00, 0x38], 3) == b"\x05\x01\x00\x03\x07\x00\x38"


def test_cells_from_the_feature_or_from_the_report_length():
    caps = bytearray(32)
    caps[24] = 40
    assert b.cells_from_caps(bytes(caps), 24) == 40
    assert b.cells_from_caps(bytes(32), 24) == 20      # 24 - 4


def test_serial_init_answer():
    assert b.cells_from_init(b"\x00\x00\x28") == 40
    assert b.cells_from_init(b"\x01\x00\x28") is None   # comunicazione non permessa
    assert b.cells_from_init(b"\x00") is None


def test_inches_joystick_and_dots_have_the_common_names():
    assert b.decode({18}) == (frozenset({"indietro"}), ())
    assert b.decode({19}) == (frozenset({"avanti"}), ())
    assert b.decode({17, 20}) == (frozenset({"bilanciere_su", "bilanciere_giu"}), ())
    assert b.decode({21})[0] == {"joystick_su"}
    assert b.decode({25})[0] == {"joystick_centro"}
    assert b.decode({2, 9, 10})[0] == {"punto1", "punto8", "spazio"}
    assert b.decode({11, 1})[0] == {"bilanciere_su", "power"}   # c1: riga precedente, come in NVDA
    assert b.decode({15})[0] == {"avanti"} and b.decode({14})[0] == {"c4"}
    for name in b.decode(set(range(1, 26)))[0]:
        assert name == name.lower()
    common = set(h.NAMES.values())
    assert b.decode({17, 18, 19, 20, 21, 22, 23, 24, 25})[0] <= common


def test_routing_from_zero():
    assert b.decode({80}) == (frozenset(), (0,))
    assert b.decode({119, 85}) == (frozenset(), (5, 39))


def test_hid_report_keys_up_to_the_first_zero():
    assert b.hid_keys(b"\x04\x12\x02\x00\x13\x00") == {0x12, 0x02}


def test_combination_sent_at_first_release():
    c = b.Combinations()
    assert c.report(frozenset({10})) is None
    assert c.report(frozenset({10, 2})) is None
    assert c.report(frozenset({2})) == {10, 2}
    assert c.report(frozenset()) is None
    c.pressed(18)
    assert c.released(18) == {18}


def test_usb_devices():
    assert ("hid", 0x1C71, 0xC111) in b.DEVICES
    assert ("hid", 0x1C71, 0xC006) in b.DEVICES
    assert ("seriale", 0x1C71, 0xC005) in b.DEVICES
    assert ("seriale", 0x1C71, 0xC021) in b.DEVICES
    assert len(b.DEVICES) == 12


# --- con porte finte ---------------------------------------------------------------------------

class FakeHid:
    last = None

    def __init__(self, path, receive, lost=None, write_size=45, cells=40):
        self.receive, self.write_size, self._cells = receive, write_size, cells
        self.written, self.is_closed = [], False
        FakeHid.last = self

    def read_feature(self, number):
        assert number in (1, b"\x01")
        caps = bytearray(32)
        caps[0], caps[24] = 1, self._cells
        return bytes(caps)

    def set_output_report(self, data):
        self.written.append(bytes(data))

    def write(self, data):
        raise AssertionError("le HID HumanWare vogliono HidD_SetOutputReport")

    def wait_for(self, seconds):
        return False

    def close(self):
        self.is_closed = True


class FakeSerial:
    last = None
    respond = True

    def __init__(self, port, receive, lost=None, speed=9600, parity="N", wait=0.2, write_wait=None):
        assert (speed, parity) == (115200, "E")
        self.receive, self.written, self.is_closed, self._buf = receive, [], False, b""
        self._arrived = False
        FakeSerial.last = self

    def send(self, data):
        """La barra manda dei byte: uno a ricevi(), il resto con leggi()."""
        self._buf += data
        while self._buf:
            first, self._buf = self._buf[:1], self._buf[1:]
            self.receive(first)
            self._arrived = True

    def read(self, n):
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def write(self, data):
        self.written.append(bytes(data))
        if bytes(data) == b"\x1b\x00\x00" and self.respond:
            self.send(b"\x1b\x01\x03\x00\x00\x20")   # permesso, 32 celle

    def wait_for(self, seconds):
        ok, self._arrived = self._arrived, False
        return ok

    def close(self):
        self.is_closed = True


@pytest.fixture
def fakes(monkeypatch):
    monkeypatch.setattr(b.braille_io, "HidPort", FakeHid)
    monkeypatch.setattr(b.braille_io, "SerialPort", FakeSerial)
    monkeypatch.setattr(b, "WAIT_AFTER_OPEN", 0)
    monkeypatch.setattr(b, "WAIT_BETWEEN_TRIES", 0)
    monkeypatch.setattr(FakeSerial, "respond", True)
    return []


def _open(found_item, gestures):
    return b.Driver(found_item, gestures.append, lambda d: None, blinks=False)


def test_hid_cells_writing_and_keys(fakes):
    t = braille_io.Found("hid", 0x1C71, 0xC111, r"\\?\hid#mantis", "APH Mantis Q40", page=0x93)
    d = _open(t, fakes)
    try:
        assert d.cells == 40 and d.name == "APH Mantis Q40"
        port = FakeHid.last
        d._send([0x01] * 40)
        assert port.written[-1] == b"\x05\x01\x00\x28" + b"\x01" * 40
        port.receive(b"\x04\x13\x00\x00")          # pollice destro giù
        port.receive(b"\x04\x00\x00\x00")          # e su
        port.receive(b"\x04\x52\x00")              # instradamento sulla terza cella
        port.receive(b"\x04\x00")
        assert fakes == [h.Gesture(frozenset({"avanti"})), h.Gesture(frozenset(), (2,))]
    finally:
        d.close()
    assert port.is_closed


def test_hid_without_cells_in_caps_uses_the_report_length(fakes, monkeypatch):
    monkeypatch.setattr(b.braille_io, "HidPort",
                        lambda p, r, s=None: FakeHid(p, r, s, write_size=24, cells=0))
    d = _open(braille_io.Found("hid", 0x1C71, 0xC121, "x", "BrailleOne"), fakes)
    try:
        assert d.cells == 20
    finally:
        d.close()


def test_hid_standard_rejected(fakes):
    FakeHid.last = None
    with pytest.raises(OSError):
        _open(braille_io.Found("hid", 0x1C71, 0xC111, "x", "Mantis", page=0x41), fakes)
    with pytest.raises(OSError):
        _open(braille_io.Found("hid", 0x1C71, 0xC131, "x", "BI 40X", page=0), fakes)
    with pytest.raises(OSError):
        _open(braille_io.Found("hid", 0x1C71, 0xC006, "x", "BI 40", page=0x41), fakes)
    assert FakeHid.last is None                  # rifiutato prima di aprire


def test_serial_cells_writing_and_keys(fakes):
    d = _open(braille_io.Found("seriale", 0x1C71, 0xC005, "COM3", ""), fakes)
    try:
        port = FakeSerial.last
        assert port.written[0] == b"\x1b\x00\x00"
        assert d.cells == 32 and d.name == "Brailliant BI 32/40/80"
        d._send([0x3F] * 32)
        assert port.written[-1] == b"\x1b\x02\x20" + b"\x3f" * 32
        port.send(b"\xaa")                                    # rumore prima dell'intestazione
        port.send(b"\x1b\x05\x01\x0a\x1b\x05\x01\x02")        # spazio e punto 1 giù
        port.send(b"\x1b\x06\x01\x02\x1b\x06\x01\x0a")        # su tutti e due
        port.send(b"\x1b\x05\x01\x12\x1b\x06\x01\x12")        # pollice sinistro
        assert fakes == [h.Gesture(frozenset({"spazio", "punto1"})), h.Gesture(frozenset({"indietro"}))]
    finally:
        d.close()


def test_serial_mute_no_answer(fakes, monkeypatch):
    monkeypatch.setattr(FakeSerial, "respond", False)
    with pytest.raises(OSError, match="no response"):
        _open(braille_io.Found("seriale", 0x1C71, 0xC021, "COM4", ""), fakes)
    port = FakeSerial.last
    assert port.is_closed
    assert port.written == [b"\x1b\x00\x00"] * b.TRIES


def test_the_module_is_found_among_the_vendors():
    from grillo import braille_vendors

    assert "brailliant" in braille_vendors.MODULES
    t = braille_io.Found("seriale", 0x1C71, 0xC005, "COM3")
    assert braille_vendors.for_device(t, [b]) == [b]
