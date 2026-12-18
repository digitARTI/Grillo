# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The channel between processes on a Unix socket (macOS): the address, the private folder, the key and the cleanup."""

import os
import queue
import sys
from multiprocessing import AuthenticationError
from multiprocessing.connection import Client

import pytest

from grillo import channel

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="Unix socket: not on Windows")


@pytest.fixture
def hub():
    got: queue.Queue = queue.Queue()
    h = channel.Hub(lambda who, msg, data: got.put((who, msg)))
    h.got = got
    yield h
    h.close()


def test_child_links_and_messages_arrive(hub, monkeypatch):
    received: queue.Queue = queue.Queue()
    for k, v in hub.environment().items():
        monkeypatch.setenv(k, v)
    link = channel.Link("nucleo", lambda msg, data: received.put(msg))
    try:
        assert hub.got.get(timeout=5) == ("nucleo", {"t": "collegato", "pid": os.getpid()})
        assert hub.send("nucleo", {"t": "x"})
        assert received.get(timeout=5) == {"t": "x"}
    finally:
        link.close()


def test_wrong_key_is_refused(hub):
    with pytest.raises(AuthenticationError):
        Client(hub.address, "AF_UNIX", authkey=b"not the key")


def test_folder_is_private(hub):
    assert os.stat(os.path.dirname(hub.address)).st_mode & 0o777 == 0o700


def test_close_removes_socket_and_folder():
    h = channel.Hub(lambda *a: None)
    folder = os.path.dirname(h.address)
    assert os.path.exists(h.address)
    h.close()
    assert not os.path.exists(h.address)
    assert not os.path.exists(folder)
    h.close()  # twice is harmless


def test_long_tmpdir_falls_back_to_tmp(monkeypatch, tmp_path):
    long = tmp_path / ("d" * 120)
    long.mkdir()
    monkeypatch.setenv("TMPDIR", str(long))
    monkeypatch.setattr("tempfile.tempdir", None)
    h = channel.Hub(lambda *a: None)
    try:
        assert h.address.startswith("/tmp/")
        assert len(h.address) < 100
    finally:
        h.close()


def test_family_from_address():
    assert channel.address_family(r"\\.\pipe\Grillo-1") == "AF_PIPE"
    assert channel.address_family("/tmp/x.sock") == "AF_UNIX"


def test_close_ends_the_accepting_thread():
    import threading
    h = channel.Hub(lambda *a: None)
    thread = next(t for t in threading.enumerate() if t.name == "canale-accetta")
    h.close()
    thread.join(timeout=3)
    assert not thread.is_alive()
