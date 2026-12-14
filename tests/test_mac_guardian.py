# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")

from grillo.mac import guardian  # noqa: E402


def test_guardian_restores_when_the_reader_dies(tmp_path):
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.3)"])
    hb = tmp_path / "hb"
    guardian.beat(hb)
    calls = []
    assert guardian.watch(p.pid, hb, timeout=5, every=0.05, restore=lambda: calls.append(1)) == "dead"
    assert calls == [1]


def test_guardian_restores_when_the_heartbeat_stops(tmp_path):
    hb = tmp_path / "hb"
    guardian.beat(hb)
    calls = []
    assert guardian.watch(os.getpid(), hb, timeout=0.2, every=0.05, restore=lambda: calls.append(1)) == "silent"
    assert calls == [1]


def test_a_clean_exit_restores_nothing_more(tmp_path):
    hb = tmp_path / "hb"
    guardian.bye(hb)
    calls = []
    assert guardian.watch(os.getpid(), hb, timeout=5, every=0.05, restore=lambda: calls.append(1)) == "bye"
    assert calls == []


def test_a_missing_heartbeat_file_counts_as_silent(tmp_path):
    calls = []
    assert guardian.watch(os.getpid(), tmp_path / "none", timeout=0.2, every=0.05, restore=lambda: calls.append(1)) == "silent"
    assert calls == [1]
