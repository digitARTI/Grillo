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
