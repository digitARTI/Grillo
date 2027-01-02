# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the BrlAPI client (braille_brlapi.py) with a fake BRLTTY on the other side of a socket."""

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
    """The server: version 8, authentication as requested, 40 cells, driver "bm". It remembers the packets."""

    def __init__(self, auth=(b.AUTH_NONE,), cells=40, lines=1, deaf=False):
        self.deaf = deaf   # once connected it reads nothing more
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
            self.seen_ones.append(_receive(self.side))                       # the client's version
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
                    if self.deaf:
                        return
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
    assert (b.P_TTY, struct.pack(">I", 0) + b"\x00") in srv.seen_ones     # no terminal, BRLTTY commands
    d.close()


def test_the_cells_are_written_like_brlapi_writedots():
    content = b.typing([0x01, 0xC3])
    flag, begin, measure, long_length = struct.unpack(">IIiI", content[:16])
    assert flag == 0x02 | 0x04 | 0x08 | 0x10 | 0x20 | 0x40
    assert (begin, measure) == (1, -2)
    text = content[16:16 + long_length].decode("utf-8")
    assert text == "⠁⣃"
    rest = content[16 + long_length:]
    assert rest[:2] == b"\0\0" and rest[2:4] == bytes([0x01, 0xC3])   # AND to zero, OR with the dots
    assert rest[4:8] == struct.pack(">I", 0) and rest[8:] == b"\x05utf-8"   # cursor off, characters


def test_the_cells_reach_brltty():
    srv = Brltty(cells=4)
    d = b.Driver(lambda g: None, lambda d: None, connection=srv.client)
    d._send([1, 2, 3, 4])
    assert _wait_for(lambda: any(t == b.P_WRITE for t, _ in srv.seen_ones))
    assert (b.P_WRITE, b.typing([1, 2, 3, 4])) in srv.seen_ones
    d.close()
    assert _wait_for(lambda: any(t == b.P_LEAVE_TTY for t, _ in srv.seen_ones))   # the bar goes back to BRLTTY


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


def _fill(d):
    """Writes to a BRLTTY that reads nothing, until a write stops there. The list gets the error of that write."""
    wrote, failed = [time.monotonic()], []

    def write():
        try:
            while True:
                d._send([0xFF] * 40)
                wrote[0] = time.monotonic()
        except OSError as e:
            failed.append(e)
    threading.Thread(target=write, daemon=True).start()
    assert _wait_for(lambda: time.monotonic() - wrote[0] > 0.3, 20)
    return failed


def test_closing_does_not_wait_for_a_write_that_brltty_does_not_take():
    """Grillo+F5, the settings and the end of Grillo close the display on the reader's thread: it stayed there."""
    srv = Brltty(deaf=True)   # kept: without a name it would be freed, and its side closed
    d = b.Driver(lambda g: None, lambda d: None, connection=srv.client)
    failed = _fill(d)
    began = time.monotonic()
    closing = threading.Thread(target=d.close, daemon=True)
    closing.start()
    closing.join(5)
    assert not closing.is_alive() and time.monotonic() - began < 0.6
    assert _wait_for(lambda: failed)   # the one that was writing is freed too


def test_a_write_that_brltty_does_not_take_ends_by_itself():
    srv = Brltty(deaf=True)   # kept: without a name it would be freed, and its side closed
    d = b.Driver(lambda g: None, lambda d: None, connection=srv.client)
    failed = _fill(d)
    assert _wait_for(lambda: failed, 4)
    d.close()


def test_keys_are_waited_for_longer_than_a_write(monkeypatch):
    monkeypatch.setattr(b, "WRITING", 0.1, raising=False)
    srv, lost, gestures = Brltty(), [], []
    d = b.Driver(gestures.append, lost.append, connection=srv.client)
    time.sleep(0.4)
    srv.send(b.P_KEY, struct.pack(">II", 0, 0xFF52))
    assert _wait_for(lambda: gestures) and not lost
    d.close()


def test_if_brltty_closes_the_bar_is_lost():
    srv = Brltty()
    lost = []
    d = b.Driver(lambda g: None, lost.append, connection=srv.client)
    srv.side.close()
    assert _wait_for(lambda: lost == [d])


def test_the_variants_that_skip_empty_windows_scroll_too():
    assert b.key(0x20000000 | 25) == (frozenset({"indietro"}), ())
    assert b.key(0x20000000 | 26) == (frozenset({"avanti"}), ())
    assert b.key(b.UNICODE | 0xFFFFFF) is None          # outside Unicode: ignored, not an error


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


# --- on the Mac -------------------------------------------------------------------------------------

def test_on_the_mac_the_local_socket_is_tried_before_tcp(monkeypatch):
    import tempfile

    if not hasattr(socket, "AF_UNIX"):
        pytest.skip("no local sockets here")
    with tempfile.TemporaryDirectory(dir="/tmp") as folder:    # a socket's path must be short
        server = socket.socket(socket.AF_UNIX)
        server.bind(f"{folder}/0")
        server.listen(1)
        monkeypatch.setattr(b, "MAC", True)
        monkeypatch.setattr(b, "SOCKETS", (f"{folder}/none", folder))
        c = b.connect()
        side, _ = server.accept()
        c.write(b"ciao")
        assert side.recv(4) == b"ciao"
        for x in (c, side, server):
            x.close()


def test_on_the_mac_the_key_is_in_the_unix_folders(monkeypatch, tmp_path):
    (tmp_path / "brlapi.key").write_bytes(b"segreto")
    monkeypatch.setattr(b, "MAC", True)
    monkeypatch.setattr(b, "KEYS", (str(tmp_path / "none"), str(tmp_path / "brlapi.key")))
    monkeypatch.delenv("BRLAPI_AUTH", raising=False)
    assert b.brlapi_key() == b"segreto"


def test_a_brltty_that_does_not_answer_does_not_hold_the_search(monkeypatch):
    monkeypatch.setattr(b, "GREETING", 0.2)
    side, client = socket.socketpair()
    start = time.monotonic()
    with pytest.raises(OSError):
        b.Driver(lambda g: None, lambda d: None, connection=b._Socket(client))
    assert time.monotonic() - start < 2
    side.close()


def test_after_the_greeting_a_key_is_waited_for_as_long_as_needed(monkeypatch):
    monkeypatch.setattr(b, "GREETING", 0.2)
    srv, gestures, lost = Brltty(), [], []
    d = b.Driver(gestures.append, lost.append, connection=srv.client)
    time.sleep(0.4)
    srv.send(b.P_KEY, struct.pack(">II", 0, 0x20000000 | 24))
    assert _wait_for(lambda: gestures) and not lost
    d.close()
