# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del client BrlAPI (braille_brlapi.py) con un BRLTTY finto dall'altra parte di un socket."""

import socket
import struct
import threading
import time

import pytest

from grillo import braille_brlapi as b


def _read(s, n):
    data = b""
    while len(data) < n:
        chunk = s.recv(n - len(data))
        if not chunk:
            raise ConnectionError
        data += chunk
    return data


def _receive(s):
    long_length, kind = struct.unpack(">II", _read(s, 8))
    return kind, _read(s, long_length) if long_length else b""


class Brltty:
    """Il server: versione 8, autenticazione come si chiede, 40 celle, driver «bm». Ricorda i pacchetti."""

    def __init__(self, auth=(b.AUTH_NONE,), cells=40, lines=1):
        self.side, client = socket.socketpair()
        self.client = b._Socket(client)
        self.seen_ones, self.auth, self.cells, self.lines = [], auth, cells, lines
        self.ready_flag = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def send(self, kind, data=b""):
        self.side.sendall(b.packet(kind, data))

    def _run(self):
        try:
            self.send(b.P_VERSION, struct.pack(">I", 8))
            self.seen_ones.append(_receive(self.side))                       # la versione del client
            self.send(b.P_AUTH, b"".join(struct.pack(">I", a) for a in self.auth))
            if self.auth == (b.AUTH_KEY,):
                self.seen_ones.append(_receive(self.side))
                self.send(b.P_ACK)
            while True:
                kind, data = _receive(self.side)
                self.seen_ones.append((kind, data))
                if kind == b.P_SIZE:
                    self.send(b.P_SIZE, struct.pack(">II", self.cells, self.lines))
                elif kind == b.P_NAME:
                    self.send(b.P_NAME, b"bm\0")
                elif kind == b.P_TTY:
                    self.send(b.P_ACK)
                    self.ready_flag.set()
        except (ConnectionError, OSError):
            pass


def _wait_for(cond, seconds=2.0):
    end = time.monotonic() + seconds
    while not cond() and time.monotonic() < end:
        time.sleep(0.01)
    return cond()


def test_connection_size_and_tty_mode():
    srv = Brltty()
    d = b.Driver(lambda g: None, lambda d: None, connection=srv.client)
    assert d.cells == 40 and d.lines == 1 and d.name == "BRLTTY (bm)"
    assert srv.seen_ones[0] == (b.P_VERSION, struct.pack(">I", 8))
    assert (b.P_TTY, struct.pack(">I", 0) + b"\x00") in srv.seen_ones     # niente terminale, comandi di BRLTTY
    d.close()


def test_the_cells_are_written_like_brlapi_writedots():
    content = b.typing([0x01, 0xC3])
    flag, begin, measure, long_length = struct.unpack(">IIiI", content[:16])
    assert flag == 0x02 | 0x04 | 0x08 | 0x10 | 0x20 | 0x40
    assert (begin, measure) == (1, -2)
    text = content[16:16 + long_length].decode("utf-8")
    assert text == "⠁⣃"
    rest = content[16 + long_length:]
    assert rest[:2] == b"\0\0" and rest[2:4] == bytes([0x01, 0xC3])   # AND a zero, OR con i punti
    assert rest[4:8] == struct.pack(">I", 0) and rest[8:] == b"\x05utf-8"   # cursore spento, caratteri


def test_the_cells_reach_brltty():
    srv = Brltty(cells=4)
    d = b.Driver(lambda g: None, lambda d: None, connection=srv.client)
    d._send([1, 2, 3, 4])
    assert _wait_for(lambda: any(t == b.P_WRITE for t, _ in srv.seen_ones))
    assert (b.P_WRITE, b.typing([1, 2, 3, 4])) in srv.seen_ones
    d.close()
    assert _wait_for(lambda: any(t == b.P_LEAVE_TTY for t, _ in srv.seen_ones))   # la barra torna a BRLTTY


def test_brltty_keys_become_grillo_gestures():
    srv = Brltty()
    gestures = []
    d = b.Driver(gestures.append, lambda d: None, connection=srv.client)
    for code in (0x20000000 | 24, 0x20000000 | (1 << 16) | 7, 0x20000000 | (0x22 << 16) | 0x103, 0xFF52, 0x61):
        srv.send(b.P_KEY, struct.pack(">II", 0, code))
    assert _wait_for(lambda: len(gestures) == 5)
    assert [(sorted(g.keys), g.cells) for g in gestures] == [
        (["avanti"], ()), ([], (7,)), (["punto1", "punto2", "spazio"], ()), (["joystick_su"], ()),
        (["carattere:a"], ())]
    d.close()


def test_a_command_grillo_does_not_use_does_nothing():
    assert b.key(0x20000000 | 99) is None
    assert b.key(0x20000000 | (0x20 << 16) | 2) == (frozenset({"tasto_backspace"}), ())
    assert b.key(b.UNICODE | 0xE8) == (frozenset({"carattere:è"}), ())


def test_with_the_brltty_key(monkeypatch):
    monkeypatch.setattr(b, "brlapi_key", lambda: b"segreto")
    srv = Brltty(auth=(b.AUTH_KEY,))
    d = b.Driver(lambda g: None, lambda d: None, connection=srv.client)
    assert (b.P_AUTH, struct.pack(">I", b.AUTH_KEY) + b"segreto") in srv.seen_ones
    d.close()


def test_without_the_key_brltty_wants_it_does_not_connect(monkeypatch):
    monkeypatch.setattr(b, "brlapi_key", lambda: None)
    srv = Brltty(auth=(b.AUTH_KEY,))
    with pytest.raises(OSError, match="key"):
        b.Driver(lambda g: None, lambda d: None, connection=srv.client)


def test_brltty_without_a_bar_is_not_a_bar():
    srv = Brltty(cells=0)
    with pytest.raises(OSError, match="no display"):
        b.Driver(lambda g: None, lambda d: None, connection=srv.client)


def test_if_brltty_closes_the_bar_is_lost():
    srv = Brltty()
    lost = []
    d = b.Driver(lambda g: None, lost.append, connection=srv.client)
    srv.side.close()
    assert _wait_for(lambda: lost == [d])


def test_the_variants_that_skip_empty_windows_scroll_too():
    assert b.key(0x20000000 | 25) == (frozenset({"indietro"}), ())
    assert b.key(0x20000000 | 26) == (frozenset({"avanti"}), ())
    assert b.key(b.UNICODE | 0xFFFFFF) is None          # fuori da Unicode: ignorato, non un errore


def test_the_tcp_connection_does_not_expire_while_waiting_for_keys(monkeypatch):
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    monkeypatch.setattr(b, "PORT", server.getsockname()[1])
    monkeypatch.setattr(b, "_Pipe", lambda name: (_ for _ in ()).throw(OSError("niente pipe")))
    c = b.connect()
    try:
        assert c._s.gettimeout() is None
    finally:
        c.close()
        server.close()
