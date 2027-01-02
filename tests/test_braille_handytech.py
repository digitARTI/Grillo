# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the Help Tech driver (braille_vendors/handytech.py): packets, keys and the connection
with a fake port that answers like a real bar. They run everywhere."""

import io

import pytest

from grillo import braille_hid as h
from grillo.braille_io import Found, wait_closed
from grillo.braille_vendors import handytech as ht

MODULAR_40 = ht.MODELS[0x89]
ACTIVE_BRAILLE = ht.MODELS[0x54]


def test_the_devices_are_those_of_nvda_without_bluetooth():
    assert ("seriale", 0x0403, 0x6001) in ht.DEVICES and ("seriale", 0x0921, 0x1200) in ht.DEVICES
    assert ("hid", 0x1FE4, 0x0054) in ht.DEVICES and ("hid", 0x1FE4, 0x0044) in ht.DEVICES
    assert len(ht.DEVICES) == len(set(ht.DEVICES)) == 2 + 22 + 3


def test_the_old_bars_send_the_cells_with_0x01_and_the_modular_ones_with_four_status_cells():
    assert ht.cells_packet_out(MODULAR_40, [0x01, 0x03]) == bytes([0x01, 0, 0, 0, 0, 0x01, 0x03])
    assert ht.cells_packet_out(ht.MODELS[0x72], [0xFF]) == bytes([0x01, 0xFF])   # Braillino


def test_the_new_bars_send_the_cells_in_an_extended_packet():
    assert ht.cells_packet_out(ACTIVE_BRAILLE, [0x01, 0x02, 0x03]) == bytes(
        [0x79, 0x54, 0x04, 0x01, 0x01, 0x02, 0x03, 0x16])
    assert ht.extended_packet(0xC1) == bytes([0x79, 0x01, 0xC1, 0x16])   # before knowing the model


def test_on_hid_a_long_packet_is_divided_into_reports():
    packet = bytes(range(10))
    r = ht.hid_reports(packet, 8)   # 5 data bytes per report
    assert r == [bytes([0x02, 5, 0, 1, 2, 3, 4, 0]), bytes([0x02, 5, 5, 6, 7, 8, 9, 0])]
    assert ht.hid_reports(b"\xff", 64) == [bytes([0x02, 1, 0xFF, 0])]


def _read(data: bytes):
    return data[0], io.BytesIO(data[1:]).read


def test_the_bar_packets_are_understood():
    assert ht.read_packet(*_read(b"\xfe\x89"), old_value=False) == [("modello", 0x89, None)]
    assert ht.read_packet(*_read(b"\xfd\x54\x28"), old_value=False) == [("modello", 0x54, 40)]
    assert ht.read_packet(*_read(bytes([0x79, 0x54, 2, 0x04, 0x23, 0x16])), old_value=False) == [
        ("modello", 0x54, None), ("tasto", 0x23)]
    assert ht.read_packet(*_read(bytes([0x79, 0x54, 2, 0x07, 0x7E, 0x16])), old_value=False)[1] == ("ack",)
    assert ht.read_packet(*_read(bytes([0x79, 0x54, 4, 0xC1, 0, 0, 32, 0x16])), old_value=False)[1] == (
        "celle", 32)
    assert ht.read_packet(*_read(b"\xa3"), old_value=True) == [("tasto", 0xA3)]
    assert ht.read_packet(*_read(b"\xa3"), old_value=False) == [("sconosciuto", b"\xa3")]


def test_the_converter_puts_the_serial_stream_pieces_back_together():
    f = ht.ConverterStream()
    assert f.add(bytes([0x01, 1, 0xFE, 0, 0])) == []
    assert f.add(bytes([0x01, 2, 0x74, 0x7E])) == [b"\xfe\x74", b"\x7e"]
    assert f.add(bytes([0x01, 2, 0x79, 0x74])) == []
    assert f.add(bytes([0x01, 2, 2, 0x04])) == []
    assert f.add(bytes([0x01, 2, 0x10, 0x16])) == [bytes([0x79, 0x74, 2, 0x04, 0x10, 0x16])]


def test_the_combination_starts_at_the_first_release():
    c = ht.Combination()
    assert c.key(0x10) is None and c.key(0x0F) is None
    assert c.key(0x8F) == frozenset({0x10, 0x0F})
    assert c.key(0x90) is None   # the rest of the same combination


def test_routing_keys_are_cells_and_scrolling_ones_have_the_common_names():
    assert ht.names(MODULAR_40, frozenset({0x20 + 5})) == (set(), [5])
    assert ht.names(MODULAR_40, frozenset({0x0C})) == ({"indietro"}, [])           # left_tak_top
    assert ht.names(ACTIVE_BRAILLE, frozenset({0x08})) == ({"avanti"}, [])         # right_tak_bottom
    assert ht.names(ACTIVE_BRAILLE, frozenset({ht.KEY_RIGHT_SPACE})) == ({"avanti"}, [])
    assert ht.names(ACTIVE_BRAILLE, frozenset({ht.KEY_B4})) == ({"bilanciere_su"}, [])
    assert ht.names(ACTIVE_BRAILLE, frozenset({0x77})) == ({"joystick_giu"}, [])
    assert ht.names(ht.MODELS[0x44], frozenset({ht.KEY_LEFT})) == ({"indietro"}, [])   # Easy Braille


def test_in_combinations_the_b_keys_are_the_dots():
    keys = frozenset({ht.KEY_LEFT_SPACE, ht.KEY_B4, ht.KEY_B3, ht.KEY_B1})
    assert ht.names(ACTIVE_BRAILLE, keys) == ({"spazio_sinistro", "punto1", "punto2", "punto7"}, [])
    assert ht.names(ht.MODELS[0xA4], frozenset({0x7A, 0x7B})) == ({"escape", "return"}, [])
    assert ht.names(ht.MODELS[0x44], frozenset({ht.KEY_RIGHT, ht.KEY_B8})) == (
        {"spazio_destro", "punto8"}, [])


# --- connection with a fake port -------------------------------------------------------------

class _Port:
    """A port that answers like a Help Tech bar: at reset it says the model, at the protocol
    properties it says the cells, at every line it sends the ACK."""

    answers: dict = {}

    def __init__(self, receive, silent=False):
        self._receive = receive
        self.written: list[bytes] = []
        self.is_closed = False
        self._arrived = False
        self.silent = silent

    def wait_for(self, seconds):
        ok, self._arrived = self._arrived, False
        return ok

    def close(self):
        self.is_closed = True

    def write(self, data):
        self.written.append(bytes(data))
        if not self.silent:
            answer = self.respond(bytes(data))
            if answer:
                self.deliver(answer)


class _Serial(_Port):
    def __init__(self, port, receive, lost=None, **options):
        super().__init__(receive, silent=port == "SILENZIO")
        self.options = options
        self._buf = b""
        _Serial.last = self

    def read(self, n):
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def respond(self, data):
        if data == b"\xff":
            return b"\xfe\x89"              # Modular 40
        if data[:1] == b"\x01":
            return b"\x7e"                  # ACK of the line
        return None

    def deliver(self, data):
        self._buf += data
        while self._buf:
            b, self._buf = self._buf[:1], self._buf[1:]
            self._receive(b)
        self._arrived = True


class _Hid(_Port):
    write_size = 20

    def __init__(self, path, receive, lost=None):
        super().__init__(receive, silent=path == "SILENZIO")
        _Hid.last = self

    def respond(self, data):
        if data == bytes([0x02, 1, 0xFF, 0]):
            return bytes([0x01, 2, 0xFE, 0x54])                                   # Active Braille
        if data[:5] == bytes([0x02, 5, 0x79, 0x54, 0x01]) and data[5] == 0xC1:
            return bytes([0x01, 8, 0x79, 0x54, 4, 0xC1, 0, 0, 32, 0x16])         # 32 cells
        if data[2:5] == bytes([0x79, 0x54, 41]):
            return bytes([0x01, 6, 0x79, 0x54, 2, 0x07, 0x7E, 0x16])             # ACK
        return None

    def deliver(self, data):
        self._receive(data.ljust(20, b"\0"))
        self._arrived = True


@pytest.fixture
def fake_ports(monkeypatch):
    monkeypatch.setattr(ht, "SerialPort", _Serial)
    monkeypatch.setattr(ht, "HidPort", _Hid)
    monkeypatch.setattr(ht, "WAIT", 0.01)


def test_a_modular_on_serial_is_recognized_writes_and_sends_the_keys(fake_ports):
    gestures, lost = [], []
    d = ht.Driver(Found("seriale", 0x0403, 0x6001, "COM3"), gestures.append, lost.append)
    try:
        p = _Serial.last
        assert p.options["speed"] == 19200 and p.options["parity"] == "O"
        assert d.name == "Help Tech Modular 40" and d.cells == 40
        assert p.written == [b"\xff"]   # old bar: no protocol properties
        d._send([0x01] + [0] * 39)
        assert p.written[-1] == bytes([0x01, 0, 0, 0, 0, 0x01] + [0] * 39)
        p.deliver(bytes([0x0C, 0x8C]))           # left_tak_top pressed and released
        p.deliver(bytes([0x23, 0x0F, 0xA3, 0x8F]))  # routing on cell 4 with b4
        assert gestures == [h.Gesture(frozenset({"indietro"})), h.Gesture(frozenset({"punto1"}), (3,))]
        assert not lost
    finally:
        d.close()
    assert wait_closed(2) and _Serial.last.is_closed   # on the Mac it closes in the background


def test_an_active_braille_hid_says_the_real_cells_and_writes_in_reports(fake_ports):
    gestures = []
    d = ht.Driver(Found("hid", 0x1FE4, 0x0054, r"\\?\hid#vid_1fe4"), gestures.append, lambda _: None)
    try:
        p = _Hid.last
        assert d.name == "Help Tech Active Braille" and d.cells == 32
        p.written.clear()
        d._send([0xFF] * 32 + [0] * 8)   # as DisplayDriver does: 40 cells if 40 are needed
        packet = ht.cells_packet_out(ht.MODELS[0x54], [0xFF] * 32 + [0] * 8)
        assert b"".join(r[2:2 + r[1]] for r in p.written) == packet
        assert all(len(r) <= 20 for r in p.written)
        p.deliver(bytes([0x01, 5, 0x79, 0x54, 2, 0x04, 0x17, 0x16]))   # b6 pressed
        p.deliver(bytes([0x01, 5, 0x79, 0x54, 2, 0x04, 0x97, 0x16]))   # b6 released
        assert gestures == [h.Gesture(frozenset({"avanti"}))]
    finally:
        d.close()


def test_a_bar_that_does_not_answer_does_not_connect(fake_ports):
    with pytest.raises(OSError, match="no response"):
        ht.Driver(Found("seriale", 0x0403, 0x6001, "SILENZIO"), lambda _: None, lambda _: None)
    assert _Serial.last.is_closed
    with pytest.raises(OSError, match="no response"):
        ht.Driver(Found("hid", 0x1FE4, 0x0054, "SILENZIO"), lambda _: None, lambda _: None)
    assert _Hid.last.is_closed
