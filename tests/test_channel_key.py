# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The key of the channel between Grillo's processes does not reach the programs that the assistant starts."""

import os
from types import SimpleNamespace

from conftest import import_or_skip

channel = import_or_skip("grillo.channel")


def test_the_key_leaves_the_environment_once_it_is_used(monkeypatch):
    used = []
    monkeypatch.setattr(channel, "Client", lambda address, kind, authkey: used.append((address, authkey)))
    monkeypatch.setattr(channel, "_Output", lambda *a: SimpleNamespace(send=lambda *a: None))
    monkeypatch.setattr(channel.threading, "Thread", lambda *a, **k: SimpleNamespace(start=lambda: None))
    monkeypatch.setattr(channel, "_started_by_supervisor", False)
    monkeypatch.delenv("GRILLO_CHANNEL", raising=False)
    assert not channel.present()
    monkeypatch.setenv("GRILLO_CHANNEL", "pipe|ab12")
    assert channel.present()
    channel.Link("nucleo", lambda m, d: None)
    assert used == [("pipe", bytes.fromhex("ab12"))]
    assert "GRILLO_CHANNEL" not in os.environ
    assert channel.present()


def test_an_output_drains_before_the_process_ends():
    import time as _time

    sent = []

    class SlowConn:
        def send_bytes(self, packet):
            _time.sleep(0.05)
            sent.append(packet)

        def close(self):
            pass

    out = channel._Output(SlowConn(), "prova")
    for n in range(4):
        out.send(bytes([n]))
    assert out.drain(2.0)
    assert sent == [bytes([n]) for n in range(4)]
