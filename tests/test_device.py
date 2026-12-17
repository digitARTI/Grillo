# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The serial messages to the display (grillo/device.py), with a fake port."""

import json
import threading
import time
from types import SimpleNamespace

import pytest

from grillo import device, i18n


class _Stop(Exception):
    """Raised by the fake sleep: one ping is enough."""


class _Port:
    def __init__(self):
        self.sent = b""

    def write(self, data):
        self.sent += data


@pytest.mark.parametrize("language", ["en", "it"])
def test_the_ping_tells_the_display_grillos_language(monkeypatch, language):
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) > 1:
            raise _Stop

    # Only device.py's clock: the other threads of the tests go on sleeping.
    monkeypatch.setattr(device, "time", SimpleNamespace(sleep=sleep, strftime=time.strftime))
    monkeypatch.setattr(i18n, "current_language", lambda: language)
    board = device.Device.__new__(device.Device)  # without __init__: it starts the threads
    board._ser, board._lock = _Port(), threading.Lock()
    with pytest.raises(_Stop):
        board._heartbeat()
    (line,) = board._ser.sent.decode().splitlines()
    ping = json.loads(line)
    assert ping["t"] == "ping" and ping["lang"] == language
    assert set(ping) == {"t", "time", "cpu", "ram", "lang"}
