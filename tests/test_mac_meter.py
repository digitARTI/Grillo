# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The quantities of Activity Monitor measured on macOS (grillo/mac/meter.py)."""

import sys
import time
from types import SimpleNamespace as NS

import pytest

if sys.platform != "darwin":
    pytest.skip("macOS only", allow_module_level=True)

from grillo.mac import meter  # noqa: E402


def _readings(monkeypatch, cpu, disks, nets):
    import psutil

    cpu, disks, nets = iter(cpu), iter(disks), iter(nets)
    monkeypatch.setattr(psutil, "cpu_times", lambda: next(cpu))
    monkeypatch.setattr(psutil, "disk_io_counters", lambda perdisk: next(disks))
    monkeypatch.setattr(psutil, "net_io_counters", lambda pernic: next(nets))
    monkeypatch.setattr(meter, "memory", lambda: {"memory_gb": 20.0})
    monkeypatch.setattr(meter, "gpus", lambda: {"gpu:Apple M1": 85.0})


def _cpu(user, nice, system, idle):
    return NS(user=user, nice=nice, system=system, idle=idle)


def _disk(r, w, rc, wc):
    return NS(read_bytes=r, write_bytes=w, read_count=rc, write_count=wc)


def _net(r, s, pr, ps):
    return NS(bytes_recv=r, bytes_sent=s, packets_recv=pr, packets_sent=ps)


def test_rates_between_two_readings(monkeypatch):
    times = iter([10.0, 12.0])
    _readings(monkeypatch, [_cpu(100, 0, 50, 850), _cpu(120, 10, 60, 1010)],
              [{"disk0": _disk(0, 0, 0, 0), "disk2": _disk(5, 5, 5, 5)},
               {"disk0": _disk(200, 400, 2, 4), "disk2": _disk(205, 5, 7, 5), "disk9": _disk(9e9, 0, 9, 0)}],
              [{"en0": _net(0, 0, 0, 0), "lo0": _net(0, 0, 0, 0), "utun1": _net(0, 0, 0, 0)},
               {"en0": _net(1000, 200, 10, 2), "lo0": _net(7e9, 7e9, 9, 9), "utun1": _net(900, 100, 9, 1)}])
    source = meter.source(lambda: next(times))
    assert source() == {"memory_gb": 20.0, "gpu:Apple M1": 85.0}  # the first reading is only the baseline
    got = source()
    assert got["cpu_user"] == pytest.approx(15) and got["cpu_system"] == pytest.approx(5)
    assert got["cpu"] == pytest.approx(20)
    assert (got["disk_read"], got["disk_write"], got["disk_reads"], got["disk_writes"]) == (200, 200, 2, 2)
    # the loopback is not the network, and what goes through a VPN goes through the card too
    assert (got["net_recv"], got["net_send"], got["net_recv_packets"], got["net_send_packets"]) == (500, 100, 5, 1)


def test_a_counter_that_starts_again_is_not_negative(monkeypatch):
    times = iter([1.0, 2.0])
    _readings(monkeypatch, [_cpu(1, 0, 1, 1)] * 2, [{"disk0": _disk(900, 0, 0, 0)}, {"disk0": _disk(0, 0, 0, 0)}],
              [{"en0": _net(900, 0, 0, 0)}, {"en0": _net(0, 0, 0, 0)}])
    source = meter.source(lambda: next(times))
    source()
    got = source()
    assert got["disk_read"] == 0 and got["net_recv"] == 0
    assert "cpu" not in got  # no time passed for the processor: no value, not a zero


def test_reset_drops_the_baseline(monkeypatch):
    times = iter([1.0, 500.0])
    _readings(monkeypatch, [_cpu(1, 0, 1, 1), _cpu(9, 0, 9, 9)], [{}] * 2, [{}] * 2)
    source = meter.source(lambda: next(times))
    source()
    source.reset()
    assert "cpu" not in source()


def test_one_failed_measure_leaves_the_others(monkeypatch):
    _readings(monkeypatch, [_cpu(1, 0, 1, 1)], [{}], [{}])

    def broken():
        raise OSError("no IOKit")

    monkeypatch.setattr(meter, "gpus", broken)
    assert meter.source()() == {"memory_gb": 20.0}


def test_the_real_memory():
    import psutil

    got = meter.memory()
    total = psutil.virtual_memory().total / 1024 ** 3
    assert 0 < got["memory_gb"] < total
    assert 0 <= got["memory_pressure"] <= 100


def test_the_real_gpus_cost_little():
    start = time.perf_counter()
    for _i in range(5):
        got = meter.gpus()
    assert time.perf_counter() - start < 1
    assert all(k.startswith("gpu:") and 0 <= v <= 100 for k, v in got.items())


def test_the_meter_of_the_mac_uses_it():
    from grillo.system_meter import Meter

    m = Meter()
    m.sample()
    time.sleep(1.0)  # as Meter does: asked more often, macOS can give the same counters of the processor again
    m.sample()
    assert {"cpu", "memory_gb", "memory_pressure", "disk_read", "net_recv"} <= m.keys()
