# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""System meter on the real PDH counters. They need Windows; elsewhere they are skipped."""

import sys
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


def test_real_sources_give_cpu_memory_and_net():
    from grillo.system_meter import Meter

    meter = Meter()
    meter.sample()
    time.sleep(1)
    meter.sample()
    cpu = meter.history("cpu")
    assert cpu and 0 <= cpu[-1] <= 100
    assert meter.history("memory_gb")[-1] > 0
    assert any(k.startswith("net_send:") for k in meter.keys())


def test_cpu_close_to_processor_utility():
    from grillo import system_meter as sm

    source = sm.pdh_source()
    source()  # baseline
    check = sm.PdhQuery([sm.CPU_PATH])  # independent reading of the same counter
    try:
        for _ in range(5):
            time.sleep(1)
            check.collect()
            reference = sm.read_cpu_utility(check)
            value = source()["cpu"]
            assert reference is not None
            assert abs(value - reference) <= 5
    finally:
        check.close()


def test_disk_keys_and_no_total():
    from grillo.system_meter import Meter

    meter = Meter()
    meter.sample()
    time.sleep(1)
    meter.sample()
    keys = meter.keys()
    assert any(k.startswith("disk_time:") for k in keys)
    assert any(k.startswith("disk_read:") for k in keys)
    assert not any("_Total" in k for k in keys)


def test_gpu_instances_all_parse():
    from grillo import system_meter as sm
    from grillo.system_meter import Meter

    query = sm.PdhQuery([sm.GPU_ENGINE_PATH, sm.GPU_SHARED_PATH])
    try:
        time.sleep(1)
        query.collect()
        instances = query.read(sm.GPU_ENGINE_PATH)
    finally:
        query.close()
    if not instances:
        pytest.skip("no GPU engine counters on this machine")
    # Engines without a type name (instance ending in "engtype_") are deliberately ignored; every other
    # instance, including "GDI Render" and "LegacyOverlay", must parse.
    assert [i for i in instances if sm._parse_gpu_engine(i) is None and not i.endswith("engtype_")] == []
    meter = Meter()
    meter.sample()
    time.sleep(1)
    meter.sample()
    keys = meter.keys()
    assert any(k.startswith("gpu:") for k in keys)
    assert any(k.startswith("gpu_shared:") for k in keys)
