# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Activity Monitor module (macOS): which charts its window shows now, and their data. What taskmgr.py is
on Windows.

Activity Monitor gives the accessibility nothing of its charts, and no identifier to its tabs: the open one is known
by its place among the five of the toolbar (CPU, memory, energy, disk, network), the same in every language. The data
are Grillo's own measures of the same quantities (grillo/mac/meter.py). Seen on macOS 15.
"""

import logging
import re
import time
from collections.abc import Iterator
from typing import Protocol

from .. import unexpected
from ..chart import Chart
from ..i18n import _
from . import Module
from .taskmgr import LONG_SECONDS, SHORT_SECONDS, ChartRef, _series

log = logging.getLogger("grillo.activity_monitor")

PROGRAM = "activity monitor"  # as programs.name gives it
BUNDLE = "com.apple.ActivityMonitor"
TABS = 5
_CONTENT = {"AXOutline", "AXTable"}  # the list of the processes, hundreds of rows: never walked
PAGE_WAIT = 1.0  # seconds to find out the charts of the window, all the questions together
_DEPTH = 4  # levels of the window looked at: the tabs are at the fourth


class Node(Protocol):
    role: str
    subrole: str
    name: str
    value: object
    children: list["Node"]


def _walk(node: Node, depth: int = 0) -> Iterator[Node]:
    yield node
    if depth < _DEPTH and node.role not in _CONTENT:
        for child in node.children:
            yield from _walk(child, depth + 1)


def _first(window: Node, role: str) -> Node | None:
    return next((n for n in _walk(window) if n.role == role), None)


def _tab_charts(tab: int, name: str) -> list[ChartRef]:
    """The charts of a tab. Disk and network draw the operations or the data, as the menu beside the chart says: here
    there are both, the data first."""
    if tab == 0:
        return [ChartRef("", name, [("cpu", _("Total"), "%"), ("cpu_user", _("User"), "%"),
                                    ("cpu_system", _("System"), "%")])]
    if tab == 1:
        return [ChartRef("", _("Memory pressure"), [("memory_pressure", name, "%")]),
                ChartRef("", _("Memory used"), [("memory_gb", name, "GB")])]
    if tab == 3:
        return [ChartRef("", name, [("disk_read", _("Reading"), "bytes/s"), ("disk_write", _("Writing"), "bytes/s")]),
                ChartRef("", _("{name}, operations").format(name=name),
                         [("disk_reads", _("Reading"), "/s"), ("disk_writes", _("Writing"), "/s")])]
    if tab == 4:
        return [ChartRef("", name, [("net_recv", _("Receiving"), "bytes/s"), ("net_send", _("Sending"), "bytes/s")]),
                ChartRef("", _("{name}, packets").format(name=name),
                         [("net_recv_packets", _("Receiving"), "/s"), ("net_send_packets", _("Sending"), "/s")])]
    return [ChartRef("", name, [])]  # the energy impact: macOS gives no measure of it, and the explorer says so


def _squash(text: str) -> str:
    return re.sub(r"\W+", "", text).casefold()


def _gpu_keys(names: list[str], keys: set[str]) -> list[str | None]:
    """The measure of each graphics card in the window, by name; with one card on both sides, that one. None when it is
    uncertain: wrong data are worse than none."""
    measured = sorted(k for k in keys if k.startswith("gpu:"))
    if len(names) == len(measured) == 1:
        return list(measured)
    return [next((k for k in measured if _squash(k.split(":", 1)[1]) in _squash(n)), None) for n in names]


def page_charts(window: Node, keys: set[str]) -> list[ChartRef] | None:
    """The charts of the window: of its open tab, or of GPU History (Command+4). keys: what the meter has. None if
    the window has no charts. CPU History (Command+3) never takes the keyboard: the main window stays in
    front."""
    group = _first(window, "AXRadioGroup")
    if group is not None:
        tabs = [n for n in group.children if n.role == "AXRadioButton"]
        chosen = next((i for i, n in enumerate(tabs) if n.value), None)
        if len(tabs) != TABS or chosen is None:
            return None
        return _tab_charts(chosen, tabs[chosen].name)
    if window.subrole != "AXFloatingWindow":
        return None
    split = _first(window, "AXSplitGroup")
    if split is None:
        return None
    names = [str(n.value) for n in _walk(split) if n.role == "AXStaticText" and n.value]
    return [ChartRef("", name, [(key, name, "%")] if key else [])
            for name, key in zip(names, _gpu_keys(names, keys))] or None


def build_charts(refs: list[ChartRef], meter, points: int = 60, factor: int = 1) -> list[Chart]:
    return [Chart(ref.title, "misurato", False, float(SHORT_SECONDS * factor),
                  [_series(meter, key, name, unit, points, factor) for key, name, unit in ref.keys]) for ref in refs]


class AxNode:
    """An element of the accessibility as a Node; the children are asked only when someone walks to them. ax.Hung at
    the first question without an answer, and at the time end (monotonic): every other would wait as long."""

    def __init__(self, element, end: float):
        from ..mac import ax

        def given(v):
            return None if ax._is_error(v) else v

        if time.monotonic() >= end:
            raise ax.Hung
        self._element, self._end = element, end
        role, subrole, title, description, value = (
            given(v) for v in ax.attrs(element, ["AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue"],
                                        strict=True))
        self.role, self.subrole = str(role or ""), str(subrole or "")
        self.name, self.value = str(title or description or ""), value

    @property
    def children(self) -> list["AxNode"]:
        from ..mac import ax

        return [AxNode(c, self._end) for c in ax.answer(self._element, "AXChildren") or ()]


def alive() -> bool:
    """Whether Activity Monitor is open, for MeterControl."""
    try:
        import AppKit

        return bool(AppKit.NSRunningApplication.runningApplicationsWithBundleIdentifier_(BUNDLE))
    except Exception:
        unexpected.note()
        return False


class ActivityMonitorModule(Module):
    name = "activity_monitor"
    programs = frozenset({PROGRAM})

    def __init__(self, reader, meter=None):
        super().__init__(reader)
        self.meter = meter  # the system meter, given by whoever starts it (ChartKeys._meter_tick)

    def _page(self, window: int, keys: set[str]) -> list[ChartRef] | None:
        """page_charts of the window, in one question with a limit: the reader waits for it."""
        from ..mac import ax, events

        def asked() -> list[ChartRef] | None:
            try:
                element = ax.element(window)
                return page_charts(AxNode(element, time.monotonic() + PAGE_WAIT), keys) if element is not None else None
            except ax.Hung:
                log.debug("Activity Monitor does not answer")
                return None

        return events._ask(asked, None, PAGE_WAIT)

    def charts_here(self, d: dict, window: int) -> tuple[list[Chart], list[Chart], int] | None:
        meter = self.meter
        if meter is None:
            return None
        refs = self._page(window, meter.keys())
        if not refs:
            return None
        return build_charts(refs, meter), build_charts(refs, meter, factor=LONG_SECONDS), 0


MonitorModule = ActivityMonitorModule  # the module of the system's own monitor: the name reader_chart.py uses
