# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the system meter with fake sources (they run everywhere)."""

from grillo import system_meter
from grillo.system_meter import HISTORY, Meter, MeterControl


def test_history_keeps_600():
    n = iter(range(HISTORY + 5))
    meter = Meter([lambda: {"cpu": float(next(n))}])
    for _ in range(HISTORY + 5):
        meter.sample()
    h = meter.history("cpu")
    assert len(h) == 600
    assert h[-1] == 604.0 and h[0] == 5.0


def test_missing_key_is_empty():
    meter = Meter([lambda: {"cpu": 1.0}])
    meter.sample()
    assert meter.history("gpu:x:3D") == []
    assert meter.keys() == {"cpu"}


def test_a_failing_source_does_not_stop_others(caplog):
    def bad():
        raise RuntimeError("boom")

    meter = Meter([bad, lambda: {"cpu": 3.0}])
    with caplog.at_level("DEBUG"):
        meter.sample()
        meter.sample()
    assert meter.history("cpu") == [3.0, 3.0]
    assert len([r for r in caplog.records if "boom" in r.getMessage()]) == 1


def test_key_appearing_late_starts_there():
    calls = iter(range(5))

    def source():
        i = next(calls)
        out = {"cpu": 1.0}
        if i >= 2:
            out["net_send:Wi-Fi"] = 8.0
        return out

    meter = Meter([source])
    for _ in range(5):
        meter.sample()
    assert len(meter.history("net_send:Wi-Fi")) == 3
    assert None not in meter.history("net_send:Wi-Fi")
    assert len(meter.history("cpu")) == 5


def test_none_value_is_skipped():
    meter = Meter([lambda: {"cpu": None, "memory_gb": 2.0}])
    meter.sample()
    assert meter.history("cpu") == []
    assert meter.history("memory_gb") == [2.0]


class FakeMeter:
    def __init__(self):
        self.running = False
        self.log = []

    def start(self):
        self.running = True
        self.log.append("start")

    def stop(self):
        self.running = False
        self.log.append("stop")


def test_control_starts_on_taskmgr_and_stops_60s_after_close():
    m = FakeMeter()
    c = MeterControl(m)
    c.tick("notepad", False, False, 0.0)
    assert not m.running
    c.tick("taskmgr", True, False, 1.0)
    assert m.running
    c.tick("notepad", True, False, 11.0)  # taskmgr alive but behind: keep going
    assert m.running
    c.tick("notepad", False, False, 21.0)
    c.tick("notepad", False, False, 80.0)
    assert m.running  # 59 s
    c.tick("notepad", False, False, 81.0)
    assert not m.running
    assert m.log == ["start", "stop"]


def test_control_dead_timer_resets_when_taskmgr_returns():
    m = FakeMeter()
    c = MeterControl(m)
    c.tick("taskmgr", True, False, 0.0)
    c.tick("x", False, False, 10.0)
    c.tick("x", True, False, 40.0)
    c.tick("x", False, False, 50.0)
    c.tick("x", False, False, 100.0)
    assert m.running
    c.tick("x", False, False, 110.0)
    assert not m.running


def test_control_always_never_stops():
    m = FakeMeter()
    c = MeterControl(m)
    c.tick("notepad", False, True, 0.0)
    assert m.running
    c.tick("notepad", False, True, 1000.0)
    assert m.running
    assert m.log == ["start"]


def test_meter_thread_starts_and_stops():
    meter = Meter([lambda: {"cpu": 1.0}])
    meter.start()
    assert meter.running
    meter.stop()
    assert not meter.running
    assert meter.history("cpu")  # the first sample is taken at once


def test_parsers():
    inst = "pid_123_luid_0x00000000_0x0000D3A9_phys_0_eng_2_engtype_VideoDecode"
    assert system_meter._parse_gpu_engine(inst) == ("0x00000000_0x0000D3A9", "VideoDecode")
    assert system_meter._parse_gpu_engine("garbage") is None
    assert system_meter._disk_number("0 C:") == "0"
    assert system_meter._disk_number("_Total") is None
