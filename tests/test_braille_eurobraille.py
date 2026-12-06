# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del driver Eurobraille (braille_produttori/eurobraille.py): pacchetti, tasti e un collegamento
con una porta finta che risponde come una barra. Girano ovunque: niente Windows, niente porte vere."""

import pytest

from grillo import braille_hid as h
from grillo.braille_vendors import eurobraille as eb


def _system(below: bytes, data: bytes) -> bytes:
    return eb.packet(eb.EB_SYSTEM, below, data)


def _key(group: bytes, data: bytes) -> bytes:
    return eb.packet(eb.EB_KEY, group, data)


def test_the_cell_packet_has_stx_length_type_and_etx():
    assert eb.cells_packet([0x01, 0xFF, 0x00]) == b"\x02\x00\x07BS\x01\xff\x00\x03"
    # con l'ACK del protocollo 3.0 il frame va prima dell'ETX e la lunghezza non cambia
    assert eb.cells_packet([0x01], frame=0x20) == b"\x02\x00\x05BS\x01\x20\x03"
    assert eb.frame_after(0x20) == 0x21 and eb.frame_after(0x7F) == 0x20


def test_on_hid_the_packet_is_split_into_blocks_filled_with_0x55():
    p = eb.cells_packet([1] * 9)    # 15 byte
    blocks = eb.hid_blocks(p, 9)     # 8 byte per blocco
    assert blocks == [b"\x00" + p[:8], b"\x00" + p[8:] + b"\x55"]
    assert all(len(b) == 9 for b in blocks)


def test_a_hid_report_is_read_and_a_half_one_waits_for_the_rest():
    p = _system(eb.EB_SYSTEM_DISPLAY_LENGTH, b"\x28")
    assert eb.hid_report(b"\x00" + p + b"\x55\x55") == (("pacchetto", b"S", b"G", b"\x28"), b"")
    assert eb.hid_report(b"\x00\x06\x21") == (("ack", 0x21), b"")
    what, rest = eb.hid_report(b"\x00" + p[:3])
    assert what is None and rest == p[:3]
    assert eb.hid_report(b"\x00" + p[3:], rest)[0] == ("pacchetto", b"S", b"G", b"\x28")


def test_a_serial_packet_is_read_from_the_first_byte_and_from_the_rest():
    p = _key(eb.EB_KEY_INTERACTIVE, b"\x01\x05")
    rest = bytearray(p[1:])

    def read(n):
        out = bytes(rest[:n])
        del rest[:n]
        return out

    assert eb.serial_body(p[:1], read) == ("pacchetto", b"K", b"I", b"\x01\x05")
    assert rest == eb.ETX   # l'ETX arriva dopo come byte a sé


def test_a_routing_key_is_its_cell():
    s = eb.KeyState()
    photo = s.packet(eb.EB_KEY_INTERACTIVE, b"\x01\x05")
    assert eb.nvda_names(photo, eb.KEYS_ESYS) == (["routing"], [4])
    assert eb.common_names(["routing"]) == set()
    # le ripetizioni dell'instradamento si ignorano, il doppio clic ha un nome
    assert s.packet(eb.EB_KEY_INTERACTIVE, b"\x02\x05") is None
    photo = s.packet(eb.EB_KEY_INTERACTIVE, b"\x03\x05")
    assert eb.nvda_names(photo, eb.KEYS_ESYS) == (["doubleRouting"], [4])


def test_command_keys_make_the_gesture_when_released():
    s = eb.KeyState()
    assert s.packet(eb.EB_KEY_COMMAND, (0x02).to_bytes(4, "big")) is None         # switch1Left giù
    assert s.packet(eb.EB_KEY_COMMAND, (0x03).to_bytes(4, "big")) is None         # + switch1Right
    photo = s.packet(eb.EB_KEY_COMMAND, (0x02).to_bytes(4, "big"))                 # lascia il destro
    assert eb.nvda_names(photo, eb.KEYS_ESYS)[0] == ["switch1Right", "switch1Left"]
    assert s.packet(eb.EB_KEY_COMMAND, bytes(4)) is None                          # lascia l'altro


def test_the_names_of_the_scrolling_and_arrow_keys_are_the_common_ones():
    assert eb.common_names(["switch1Left"]) == {"indietro"}
    assert eb.common_names(["l8"]) == {"avanti"}
    assert eb.common_names(["joystick1Up"]) == {"bilanciere_su"}
    assert eb.common_names(["joystick2Center"]) == {"joystick_centro"}
    assert eb.common_names(["joystick1Left"]) == {"joystick1left"}
    assert eb.common_names(["joystick1Left"], "bnote 2") == {"indietro"}
    assert eb.common_names(["dot1", "dot7", "space", "backSpace"]) == {"punto1", "punto7", "spazio", "backspace"}


# --- collegamento con una porta finta -------------------------------------------------------------

class _Fake:
    """Una porta che registra quello che si scrive e risponde all'identificazione come una barra."""
    kind = "hid"
    answers: list[bytes] = []
    last = None

    def __init__(self, where, receive, lost=None, **options):
        self.where, self._receive, self.options = where, receive, options
        self.written: list[bytes] = []
        self.write_size = 9
        self._buf = bytearray()
        self._arrived = False
        self.is_closed = False
        type(self).last = self

    def write(self, data: bytes) -> None:
        self.written.append(bytes(data))
        if self._question(bytes(data)):
            for p in self.answers:
                self.send(p)

    def _question(self, data: bytes) -> bool:
        question = eb.packet(eb.EB_SYSTEM, eb.EB_SYSTEM_IDENTITY)
        return data == question or data.startswith(b"\x00" + question)

    def send(self, p: bytes) -> None:
        if self.kind == "hid":
            self._receive(b"\x00" + p + b"\x55" * 4)
        else:
            self._buf += p
            while self._buf:
                b = bytes(self._buf[:1])
                del self._buf[:1]
                self._receive(b)
        self._arrived = True

    def read(self, n: int) -> bytes:
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def wait_for(self, seconds: float) -> bool:
        ok, self._arrived = self._arrived, False
        return ok

    def close(self) -> None:
        self.is_closed = True


def _replies(kind: int, cells: int, protocol: bytes = b"2.0") -> list[bytes]:
    return [_system(eb.EB_SYSTEM_TYPE, bytes([kind])), _system(eb.EB_SYSTEM_DISPLAY_LENGTH, bytes([cells])),
            _system(eb.EB_SYSTEM_PROTOCOL, protocol), _system(eb.EB_SYSTEM_IDENTITY, b"Esys")]


@pytest.fixture
def port(monkeypatch):
    def use(kind: str, answers: list[bytes]):
        cls = type("Porta", (_Fake,), {"kind": kind, "answers": answers})
        monkeypatch.setattr(eb.io, "HidPort", cls)
        monkeypatch.setattr(eb.io, "SerialPort", cls)
        monkeypatch.setattr(eb.io.DisplayDriver, "_start", lambda self: None)
        monkeypatch.setattr(eb.time, "sleep", lambda s: None)
        return cls
    return use


def _driver(kind, where="X"):
    gestures = []
    d = eb.Driver(eb.io.Found(kind, 0, 0, where), gestures.append, lambda d: None)
    return d, gestures


def test_an_esys_hid_is_recognized_writes_the_cells_and_sends_the_gestures(port):
    cls = port("hid", _replies(0x08, 40))
    d, gestures = _driver("hid")
    assert d.name == "Eurobraille Esys 40" and d.cells == 40
    f = cls.last
    f.written.clear()
    d._send([0x01] * 40)
    expected = eb.hid_blocks(eb.cells_packet([0x01] * 40), 9)
    assert f.written == expected
    # switch1Right premuto e lasciato: avanti
    f.send(_key(eb.EB_KEY_COMMAND, (0x01).to_bytes(4, "big")))
    assert gestures == []
    f.send(_key(eb.EB_KEY_COMMAND, bytes(4)))
    assert gestures == [h.Gesture(frozenset({"avanti"}))]
    # un instradamento sulla terza cella
    f.send(_key(eb.EB_KEY_INTERACTIVE, b"\x01\x03"))
    assert gestures[-1] == h.Gesture(frozenset(), (2,))
    d.close()
    assert f.is_closed


def test_with_protocol_3_hid_numbers_the_packets_and_waits_for_the_ack(port):
    cls = port("hid", _replies(0x10, 32, b"3.00"))
    d, _ = _driver("hid")
    f = cls.last
    f.written.clear()
    d._send([0] * 32)   # nessun ACK: aspetta poco e va avanti
    stream = b"".join(b[1:] for b in f.written)
    frame = stream[3 + 2 + 32]
    assert 0x20 <= frame <= 0x7F
    assert eb.hid_blocks(eb.cells_packet([0] * 32, frame), 9) == f.written


def test_a_serial_bnote_is_recognized_byte_by_byte_and_uses_the_joystick(port):
    cls = port("seriale", _replies(0x13, 40))
    d, gestures = _driver("seriale", "COM7")
    f = cls.last
    assert d.name == "Eurobraille bnote 2" and d.cells == 40
    assert f.options["speed"] == 9600 and f.options["parity"] == "E"
    assert f.written[-1] == eb.packet(eb.EB_SYSTEM, eb.EB_CONNECTION_NAME, b"Grillo/07")
    f.written.clear()
    d._send([0x07] * 40)
    assert f.written == [eb.cells_packet([0x07] * 40)]
    f.send(_key(eb.EB_KEY_COMMAND, (0x80000).to_bytes(4, "big")))   # joystick1Left
    f.send(_key(eb.EB_KEY_COMMAND, bytes(4)))
    assert gestures == [h.Gesture(frozenset({"indietro"}))]
    f.send(_key(eb.EB_KEY_BRAILLE, (0x201).to_bytes(2, "big")))     # punto 1 + spazio
    assert gestures[-1] == h.Gesture(frozenset({"punto1", "spazio"}))
    d.close()
    assert f.written[-1] == eb.packet(eb.EB_SYSTEM, eb.EB_CONNECTION_NAME, b"") and f.is_closed


def test_a_bar_that_does_not_answer_does_not_connect(port):
    cls = port("seriale", [])
    with pytest.raises(OSError, match="no response"):
        _driver("seriale", "COM3")
    assert cls.last.is_closed
    assert len(cls.last.written) == 6   # tre volte l'identificazione e la visualizzazione spenta
