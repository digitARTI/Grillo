# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del driver Baum (braille_produttori/baum.py): il protocollo puro e un collegamento con una porta
finta che risponde come una barra vera. Girano ovunque."""

import pytest

from grillo import braille_hid as h
from grillo.braille_io import Found
from grillo.braille_vendors import baum

ESC = b"\x1b"


def test_in_serial_the_esc_of_the_arguments_are_doubled():
    assert baum.double_esc(b"\x01\x1b\x02") == b"\x01\x1b\x1b\x02"
    assert baum.packet(baum.BAUM_DISPLAY_DATA, b"\x1b\x00", hid=False) == b"\x1b\x01\x1b\x1b\x00"


def test_the_cells_in_serial_and_in_hid():
    assert baum.packet(baum.BAUM_DISPLAY_DATA, bytes([0x01, 0xC0, 0x00])) == b"\x1b\x01\x01\xc0\x00"
    assert baum.packet(baum.BAUM_DISPLAY_DATA, bytes([0x1B, 0xFF]), hid=True) == b"\x01\x1b\xff"


def test_the_routing_keys_map_gives_the_cells():
    assert baum.key_names(baum.BAUM_ROUTING_KEYS, 0b1000_0101, 40) == ([], [0, 2, 7])
    assert baum.length(baum.BAUM_ROUTING_KEYS, 40) == 5
    assert baum.length(baum.BAUM_ROUTING_KEYS, 80) == 10


def test_the_display_keys_have_the_common_names_where_they_do_the_same_thing():
    assert baum.key_names(baum.BAUM_DISPLAY_KEYS, 0b10010)[0] == ["indietro", "avanti"]
    assert baum.key_names(baum.BAUM_DISPLAY_KEYS, 0b1000)[0] == ["d4"]
    assert baum.key_names(baum.BAUM_JOYSTICK_KEYS, 0b10000)[0] == ["joystick_centro"]
    # tastiera braille: secondo byte i punti, primo byte le barre spaziatrici
    assert baum.key_names(baum.BAUM_BRAILLE_KEYS, 0x0501) == (["spazio", "punto1", "punto3"], [])


def test_the_gesture_starts_at_the_first_release_with_the_whole_combination():
    t = baum.Keys()
    assert t.packet(baum.BAUM_DISPLAY_KEYS, b"\x02") is None            # d2 giù
    assert t.packet(baum.BAUM_ROUTING_KEYS, b"\x00\x01\x00\x00\x00", 40) is None  # cella 9 giù
    assert t.packet(baum.BAUM_DISPLAY_KEYS, b"\x00", 40) == (["indietro"], [8])
    assert t.packet(baum.BAUM_ROUTING_KEYS, b"\x00" * 5, 40) is None     # resto della combinazione
    assert t.down == {}


def test_the_single_routing_key_accumulates():
    t = baum.Keys()
    assert t.packet(baum.BAUM_ROUTING_KEY, b"\x03", 20) is None
    assert t.packet(baum.BAUM_ROUTING_KEY, b"\x00", 20) == ([], [2])


# --- collegamento con una porta finta -------------------------------------------------------------

class _Fake:
    """Una barra Baum finta: registra le scritture e risponde all'accensione del protocollo."""
    written_ones: list
    respond = True
    identity = b"SuperVario 40\0\0\0"
    cells = 40

    def __init__(self, where, receive, lost=None, **kw):
        self.where, self._receive, self.kw = where, receive, kw
        self.written_ones, self._queue, self.is_closed = [], bytearray(), False
        _Fake.last = self

    def _replies(self) -> bytes:
        return (bytes([0x84]) + self.identity, bytes([0x8A]) + b"12345678", bytes([0x01, self.cells]))

    def write(self, data):
        self.written_ones.append(bytes(data))

    def wait_for(self, seconds):
        return self.deliver()

    def close(self):
        self.is_closed = True


class _FakeSerial(_Fake):
    def write(self, data):
        super().write(data)
        if self.respond and bytes(data) == b"\x1b\x15\x01":
            for r in self._replies():
                self._queue += ESC + baum.double_esc(r)

    def read(self, n):
        out, self._queue[:n] = bytes(self._queue[:n]), b""
        return out

    def deliver(self) -> bool:
        arrived = bool(self._queue)
        while self._queue:  # un byte alla volta, come il thread di lettura; il resto lo prende leggi()
            b = bytes(self._queue[:1])
            del self._queue[:1]
            self._receive(b)
        return arrived


class _FakeHid(_Fake):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._queue = []

    def write(self, data):
        super().write(data)
        if self.respond and bytes(data)[:1] == b"\x02":  # BAUM_REQUEST_INFO
            self._queue = list(self._replies())

    def deliver(self) -> bool:
        reports, self._queue = list(self._queue), []
        for r in reports:
            self._receive(r)
        return bool(reports)


@pytest.fixture
def ports(monkeypatch):
    monkeypatch.setattr(baum, "SerialPort", _FakeSerial)
    monkeypatch.setattr(baum, "HidPort", _FakeHid)
    monkeypatch.setattr(_Fake, "respond", True)


def test_a_serial_bar_introduces_itself_writes_the_cells_and_sends_the_gestures(ports):
    gestures = []
    d = baum.Driver(Found("seriale", 0x0403, 0xFE72, "COM5", "FT232R"), gestures.append, lambda b: None)
    try:
        p = _Fake.last
        assert p.kw["speed"] == 19200
        assert p.written_ones == [b"\x1b\x15\x00", b"\x1b\x15\x01", b"\x1b\x15\x01"]
        assert d.name == "SuperVario 40" and d.cells == 40
        d._send([0x01, 0x1B] + [0] * 38)
        assert p.written_ones[-1] == b"\x1b\x01\x01\x1b\x1b" + bytes(38)
        # d5 giù e su: «avanti»; poi un tasto di instradamento con un ESC raddoppiato nella mappa
        p._queue += b"\x1b\x24\x10\x1b\x24\x00"
        p._queue += b"\x1b\x22\x1b\x1b\x00\x00\x00\x00" + b"\x1b\x22\x00\x00\x00\x00\x00"
        p.deliver()
        assert gestures == [h.Gesture(frozenset({"avanti"})), h.Gesture(frozenset(), (0, 1, 3, 4))]
    finally:
        d.close()
    assert p.is_closed and p.written_ones[-1] == b"\x1b\x15\x00"


def test_a_hid_bar_introduces_itself_and_writes_the_cells_in_the_report(ports):
    gestures = []
    d = baum.Driver(Found("hid", 0x0483, 0xA1D3, r"\\?\hid#orbit", "Orbit"), gestures.append, lambda b: None)
    try:
        p = _Fake.last
        assert p.written_ones[:2] == [b"\x15\x01", b"\x02\x00"]
        assert d.name == "SuperVario 40" and d.cells == 40
        d._send([0x07] * 40)
        assert p.written_ones[-1] == b"\x01" + b"\x07" * 40
        p._queue = [b"\x34\x01", b"\x34\x00"]
        p.deliver()
        assert gestures == [h.Gesture(frozenset({"joystick_su"}))]
    finally:
        d.close()


def test_a_bar_that_is_silent_does_not_connect(ports, monkeypatch):
    monkeypatch.setattr(_Fake, "respond", False)
    with pytest.raises(OSError, match="no response"):
        baum.Driver(Found("seriale", 0x0904, 0x2001, "COM7"), lambda g: None, lambda b: None)
    assert _Fake.last.is_closed
