# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the system meter with fake sources (they run everywhere)."""

import threading
import time

import pytest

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

    def stop(self, wait=True):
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


def test_control_starts_on_activity_monitor_too():
    m = FakeMeter()
    MeterControl(m).tick("activity monitor", True, False, 0.0)
    assert m.running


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
    sampled = threading.Event()

    def source():
        sampled.set()
        return {"cpu": 1.0}

    meter = Meter([source])
    meter.start()
    assert meter.running
    assert sampled.wait(5)  # the first sample is taken at once
    meter.stop()
    assert not meter.running
    assert meter.history("cpu")


class RateSource:
    """Fake source with a baseline: the first call after reset() gives no rate, as the real ones."""

    def __init__(self):
        self.fresh = True
        self.resets = 0
        self.n = 0

    def reset(self):
        self.fresh = True
        self.resets += 1

    def __call__(self):
        self.n += 1
        if self.fresh:
            self.fresh = False
            return {"memory_gb": 4.0}
        return {"memory_gb": 4.0, "cpu": float(self.n)}


def test_restart_clears_history_and_resets_baselines():
    source = RateSource()
    meter = Meter([source])
    meter.sample()
    meter.sample()
    meter.sample()
    assert meter.history("cpu") == [2.0, 3.0]
    calls = source.n
    meter.start()  # the thread takes the first sample at once: baseline only
    deadline = time.monotonic() + 5
    while source.n == calls and time.monotonic() < deadline:
        time.sleep(0.01)
    meter.stop()
    assert source.resets == 1
    assert meter.history("cpu") == []
    assert meter.history("memory_gb") == [4.0]
    meter.sample()  # the first real rate
    assert len(meter.history("cpu")) == 1
    assert 3.0 not in meter.history("cpu")  # nothing glued from before the gap


def test_real_sources_have_reset():
    assert callable(system_meter.pdh_source().reset)
    assert callable(system_meter.psutil_source().reset)
    s = system_meter.psutil_source()
    s()
    s.reset()
    assert not any(k.startswith("net_") for k in s())  # first reading after reset: no rate


def test_stop_without_wait_never_blocks_and_never_doubles_threads():
    release = threading.Event()
    entered = threading.Event()

    def slow():
        entered.set()
        release.wait(10)
        return {"cpu": 1.0}

    meter = Meter([slow])
    meter.start()
    assert entered.wait(5)
    t0 = time.monotonic()
    meter.stop(wait=False)
    assert time.monotonic() - t0 < 1
    assert not meter.running
    first = meter._thread
    assert first is not None and first.is_alive()  # reference kept while alive
    release.set()
    first.join(5)
    meter.start()  # the old thread is gone: a new one starts
    try:
        assert meter.running
        assert not first.is_alive()
    finally:
        meter.stop()


def test_failed_collect_closes_the_query(monkeypatch):
    import sys
    from types import SimpleNamespace

    closed = []
    fake = SimpleNamespace(OpenQuery=lambda: 7, AddEnglishCounter=lambda q, p: 1,
                           CollectQueryData=lambda q: (_ for _ in ()).throw(OSError("x")),
                           CloseQuery=closed.append)
    monkeypatch.setitem(sys.modules, "win32pdh", fake)
    with pytest.raises(OSError):
        system_meter.PdhQuery(["\\a"])
    assert closed == [7]


def test_parsers():
    inst = "pid_123_luid_0x00000000_0x0000D3A9_phys_0_eng_2_engtype_VideoDecode"
    assert system_meter._parse_gpu_engine(inst) == ("0x00000000_0x0000D3A9", "0", "2", "VideoDecode")
    assert system_meter._parse_gpu_engine("garbage") is None
    assert system_meter._parse_gpu_engine("pid_1_luid_0x0_0xAB_phys_0_eng_12_engtype_") is None  # unnamed engine
    assert system_meter._parse_gpu_engine("pid_1_luid_0x0_0xAB_phys_0_eng_1_engtype_GDI Render") == ("0x0_0xAB", "0", "1", "GDI Render")
    assert system_meter._disk_number("0 C:") == "0"
    assert system_meter._disk_number("_Total") is None


def _fake_pdh(monkeypatch, arrays):
    """A fake win32pdh whose counters are their paths and whose readings come from `arrays` {path: {instance: value}}."""
    import sys
    from types import SimpleNamespace

    def read(counter, fmt):
        if counter not in arrays:
            raise OSError("no data")
        return dict(arrays[counter])

    fake = SimpleNamespace(OpenQuery=lambda: 1, AddEnglishCounter=lambda q, p: p, CollectQueryData=lambda q: None,
                           CloseQuery=lambda q: None, PDH_FMT_DOUBLE=0, GetFormattedCounterArray=read)
    monkeypatch.setitem(sys.modules, "win32pdh", fake)


def test_disk_active_time_is_100_minus_idle_time(monkeypatch):
    # Task Manager's "active time" is 100 - % Idle Time; % Disk Time (queue based) goes above 100 under load
    _fake_pdh(monkeypatch, {
        system_meter.DISK_IDLE_PATH: {"0 C:": 70.0, "1 D:": 110.0, "2 E:": -3.0, "_Total": 50.0},
        r"\PhysicalDisk(*)\% Disk Time": {"0 C:": 250.0},
    })
    source = system_meter.pdh_source()
    assert source() == {}  # baseline
    out = source()
    assert out["disk_time:0"] == 30.0
    assert out["disk_time:1"] == 0.0  # clamped
    assert out["disk_time:2"] == 100.0
    assert not any("_Total" in k for k in out)
    assert r"\PhysicalDisk(*)\% Disk Time" not in system_meter._DISK_PATHS.values()


def test_gpu_engine_type_is_its_busiest_engine(monkeypatch):
    # Task Manager draws one engine: the processes of one engine add up, the engines of a type do not
    luid = "luid_0x00000000_0x0000B7FB"
    _fake_pdh(monkeypatch, {system_meter.GPU_ENGINE_PATH: {
        f"pid_1_{luid}_phys_0_eng_2_engtype_Copy": 30.0,
        f"pid_2_{luid}_phys_0_eng_2_engtype_Copy": 25.0,   # engine 2: 55
        f"pid_1_{luid}_phys_0_eng_3_engtype_Copy": 40.0,   # engine 3: 40
        f"pid_1_{luid}_phys_1_eng_2_engtype_Copy": 50.0,   # another physical engine 2: 50
        f"pid_1_{luid}_phys_0_eng_0_engtype_3D": 70.0,
        f"pid_2_{luid}_phys_0_eng_0_engtype_3D": 60.0,     # 130: capped
    }})
    source = system_meter.pdh_source()
    source()
    out = source()
    assert out["gpu:0x00000000_0x0000B7FB:Copy"] == 55.0
    assert out["gpu:0x00000000_0x0000B7FB:3D"] == 100.0


def test_a_missed_sample_keeps_the_rings_aligned():
    # one value per second for every key: a key the sample did not give gets None, so "minus N seconds" stays true
    calls = iter(range(4))
    fail = [False]

    def flaky():
        if fail[0]:
            raise RuntimeError("once")
        return {"disk_time:0": 5.0}

    def source():
        i = next(calls)
        return {"cpu": 1.0} if i != 1 else {"cpu": None}

    meter = Meter([source, flaky])
    meter.sample()
    meter.sample()               # cpu says None
    fail[0] = True
    meter.sample()               # the disk source fails
    fail[0] = False
    meter.sample()
    assert meter.history("cpu") == [1.0, None, 1.0, 1.0]
    assert meter.history("disk_time:0") == [5.0, 5.0, None, 5.0]
    assert meter.keys() == {"cpu", "disk_time:0"}


def test_start_never_blocks_on_a_stuck_thread():
    release = threading.Event()
    entered = threading.Event()

    def stuck():
        entered.set()
        release.wait(10)
        return {"cpu": 1.0}

    meter = Meter([stuck])
    meter.start()
    assert entered.wait(5)
    meter.stop(wait=False)
    old = meter._thread
    t0 = time.monotonic()
    meter.start()  # the old thread is still in its source: return at once, the next tick retries
    try:
        assert time.monotonic() - t0 < 0.5
        assert meter._thread is old and not meter.running
    finally:
        release.set()
        old.join(5)
    meter.start()  # the old thread is gone: now it starts
    try:
        assert meter.running and meter._thread is not old
    finally:
        meter.stop()
