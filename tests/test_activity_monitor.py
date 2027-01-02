# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The charts of Activity Monitor (macOS): which page is open and its charts, with a fake window (they run everywhere)."""

import sys
from types import SimpleNamespace

import pytest

from grillo import chart_mode
from grillo.app_modules import activity_monitor as am


class Node:
    def __init__(self, role, children=(), subrole="", name="", value=None):
        self.role, self.subrole, self.name, self.value = role, subrole, name, value
        self._children, self.asked = list(children), 0

    @property
    def children(self):
        self.asked += 1
        return self._children


NAMES = ["CPU", "Memoria", "Energia", "Disco", "Rete"]


def main_window(selected, names=NAMES):
    """The window as macOS 15 gives it: the list of the processes first, then the numbers, then the toolbar."""
    processes = Node("AXOutline", [Node("AXRow") for _ in range(900)])
    tabs = [Node("AXRadioButton", subrole="AXSegment", name=n, value=int(i == selected)) for i, n in enumerate(names)]
    window = Node("AXWindow", [
        Node("AXGroup", [Node("AXScrollArea", [processes])]),
        Node("AXGroup", [Node("AXGroup", [Node("AXStaticText", value="8,14%")])]),
        Node("AXToolbar", [Node("AXButton"), Node("AXGroup", [Node("AXRadioGroup", tabs)])])])
    window.processes = processes
    return window


def gpu_window(*names):
    return Node("AXWindow", [Node("AXSplitGroup", [Node("AXStaticText", value=n) for n in names]),
                             Node("AXButton", subrole="AXCloseButton"), Node("AXStaticText", value="Cronologia GPU")],
                subrole="AXFloatingWindow")


class FakeMeter:
    def __init__(self, data):
        self.data = data

    def keys(self):
        return set(self.data)

    def history(self, key):
        return list(self.data.get(key, []))


METER = FakeMeter({"cpu": [10.0, 30.0], "cpu_user": [8.0, 20.0], "cpu_system": [2.0, 10.0], "memory_pressure": [15.0, 16.0],
                   "memory_gb": [20.0, 20.1], "disk_read": [0.0, 90_000.0], "disk_write": [0.0, 9_300_000.0],
                   "disk_reads": [0.0, 15.0], "disk_writes": [0.0, 1184.0], "net_recv": [0.0, 3_300_000.0],
                   "net_send": [0.0, 55_000.0], "net_recv_packets": [0.0, 2265.0], "net_send_packets": [0.0, 774.0],
                   "gpu:AMD Radeon RX 580": [0.0, 42.0]})


def keys(window, meter=METER):
    found = am.page_charts(window, meter.keys())
    return None if found is None else [[k for k, _name, _unit in ref.keys] for ref in found]


@pytest.mark.parametrize("tab, expected", [
    (0, [["cpu", "cpu_user", "cpu_system"]]),
    (1, [["memory_pressure"], ["memory_gb"]]),
    (2, [[]]),  # the energy impact: macOS gives no measure of it
    (3, [["disk_read", "disk_write"], ["disk_reads", "disk_writes"]]),
    (4, [["net_recv", "net_send"], ["net_recv_packets", "net_send_packets"]])])
def test_each_tab_has_its_charts(tab, expected):
    assert keys(main_window(tab)) == expected


def test_the_tab_is_known_by_its_place_in_any_language():
    names = ["CPU", "Memory", "Energy", "Disk", "Network"]
    found = am.page_charts(main_window(4, names), METER.keys())
    assert found[0].title == "Network"  # in the words of Activity Monitor


def test_the_processes_are_never_walked():
    window = main_window(0)
    am.page_charts(window, METER.keys())
    assert window.processes.asked == 0


def test_a_window_without_the_tabs_has_no_charts():
    assert keys(Node("AXWindow", [Node("AXGroup", [Node("AXTextArea", value="x")])])) is None
    assert keys(main_window(None)) is None  # no tab selected: nothing is guessed
    assert keys(main_window(0, NAMES[:4])) is None  # not the five tabs known


def test_gpu_history():
    found = am.page_charts(gpu_window("AMD Radeon RX 580 (Integrata)"), METER.keys())
    assert [(r.title, [k for k, _n, _u in r.keys]) for r in found] == [
        ("AMD Radeon RX 580 (Integrata)", ["gpu:AMD Radeon RX 580"])]


def test_two_gpus_are_told_by_name_and_an_unknown_one_has_no_data():
    meter = FakeMeter({"gpu:AMD Radeon Pro 5300M": [1.0, 2.0], "gpu:Intel UHD Graphics 630": [3.0, 4.0]})
    window = gpu_window("Intel UHD Graphics 630 (Integrata)", "AMD Radeon Pro 5300M", "Altra scheda")
    assert keys(window, meter) == [["gpu:Intel UHD Graphics 630"], ["gpu:AMD Radeon Pro 5300M"], []]


def test_a_single_gpu_with_another_name_is_the_one_measured():
    assert keys(gpu_window("Scheda grafica"), FakeMeter({"gpu:Apple M1": [1.0]})) == [["gpu:Apple M1"]]


@pytest.fixture
def module():
    m = am.ActivityMonitorModule(SimpleNamespace())
    m.meter = METER
    return m


def test_the_explorer_says_the_charts(module, monkeypatch, language):
    monkeypatch.setattr(module, "_page", lambda window, keys: am.page_charts(main_window(4), keys))
    short, long, start = module.charts_here({}, 7)
    explorer = chart_mode.Explorer(short, start, long)
    said = " ".join(explorer.opening())
    assert ("Grafico Rete, Ricezione" in said and "3,3 MB/s" in said) if language == "it" else "3.3 MB/s" in said
    assert short[0].seconds_per_point == 1.0 and long[0].seconds_per_point == 10.0
    assert len(short[0].series[0].values) == 60


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
@pytest.mark.parametrize("after", [0, 12])
def test_a_monitor_that_hangs_does_not_hold_the_reader(module, monkeypatch, after):
    """Seen in review: each element waited 1.5 seconds for an answer, more than half a minute without keys. Hung from
    the first question, or after giving the twelve children of the window."""
    import time

    from grillo.mac import ax

    asked = []

    def nothing(names):
        asked.append(names)
        time.sleep(0.3)  # what the system waits before giving up, shorter here
        return True

    def attrs(el, names, strict=False):
        if len(asked) or after == 0:
            if nothing(names) and strict:
                raise ax.Hung
            return [None] * len(names)
        return ["AXWindow", "AXStandardWindow", "", "", None]

    def children(el, name, strict=False):
        if el == "window" and after:
            asked.append("children")
            return [f"child {n}" for n in range(after)]
        nothing(name)
        if strict:
            raise ax.Hung
        return None

    monkeypatch.setattr(ax, "element", lambda w: "window")
    monkeypatch.setattr(ax, "attrs", attrs)
    monkeypatch.setattr(ax, "attr", children)
    monkeypatch.setattr(ax, "answer", lambda el, name: children(el, name, strict=True))
    started = time.perf_counter()
    assert module.charts_here({}, 7) is None
    assert time.perf_counter() - started < 1.5
    seen = len(asked)
    time.sleep(0.7)
    assert len(asked) == seen  # nor does the question go on alone


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
def test_a_slow_monitor_has_a_limit_in_all(module, monkeypatch):
    """Every question is answered, each after a while."""
    import time

    from grillo.mac import ax

    def attrs(el, names, strict=False):
        time.sleep(0.2)
        return ["AXGroup", "", "", "", None]

    monkeypatch.setattr(ax, "element", lambda w: 0)
    monkeypatch.setattr(ax, "attrs", attrs)
    for name in ("attr", "answer"):
        monkeypatch.setattr(ax, name, lambda el, name: [el + 1] * 12)
    started = time.perf_counter()
    assert module.charts_here({}, 7) is None
    assert time.perf_counter() - started < 1.5


def test_no_window_no_charts(module, monkeypatch):
    monkeypatch.setattr(module, "_page", lambda window, keys: None)
    assert module.charts_here({}, 7) is None


def test_energy_says_it_is_not_measured(module, monkeypatch):
    from grillo.i18n import _

    monkeypatch.setattr(module, "_page", lambda window, keys: am.page_charts(main_window(2), keys))
    short, long, start = module.charts_here({}, 7)
    assert chart_mode.Explorer(short, start, long).opening()[0] == _("Grillo does not measure this chart")
