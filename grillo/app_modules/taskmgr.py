# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Task Manager module: which charts the Performance tab shows now, and their data.

The charts are found by AutomationId, the same in every language (see the table in `page_charts`); the
titles are the names Task Manager gives them, so they are in the user's language. The data are not read from
the drawing: Grillo measures the same quantities itself (system_meter.py) and `build_charts` fills the
charts from its history. The part that walks the tree works on a small `Node` protocol, so it runs without Windows.
"""

import logging
import re
from dataclasses import dataclass
from typing import Protocol

from ..chart import Chart, Series, resample
from .. import unexpected
from ..i18n import _
from . import Module

log = logging.getLogger("grillo.taskmgr")

PROGRAM = "taskmgr"  # as programs.name gives it
GIB = 1024 ** 3
LOOPBACK_OR_VIRTUAL = ("loopback", "pseudo", "lo", "isatap", "teredo", "vethernet", "vmware", "virtualbox",
                       "vmnet", "bluetooth", "docker", "tailscale", "wsl")
SHORT_SECONDS, LONG_SECONDS = 1, 10   # seconds per point of the 60 seconds and 10 minutes charts


class Node(Protocol):
    aid: str
    name: str
    cls: str
    rect: tuple[int, int, int, int]  # left, top, width, height
    children: list["Node"]
    selected: bool


@dataclass
class ChartRef:
    aid: str
    title: str
    keys: list[tuple[str, str, str]]  # per series: key of the meter, name of the series, unit
    rect: tuple[int, int, int, int] = (0, 0, 0, 0)
    sole_nic: bool = False  # the sidebar has a single network entry: its chart may use the only active card


PAGES = ("performancetab_graphs", "performancetab_tables")
SHALLOW = 3  # the levels of the window read outside the pages: window, main, TmWindow, its children


def _scan(root: Node) -> tuple[dict[str, Node], list[Node]]:
    """One walk: the nodes by AutomationId (the first wins) and the charts of the page in tree order. Outside the
    two pages of the Performance tab only the first levels are read (so a long list of processes, or the
    other tabs, is never walked); inside them everything but the drawn charts."""
    by_aid: dict[str, Node] = {}
    charts: list[Node] = []
    stack = [(root, 0, False, False)]  # node, depth, inside a page, inside the tables page
    while stack:
        node, depth, inside, tables = stack.pop()
        aid = node.aid
        if aid and aid not in by_aid:
            by_aid[aid] = node
        if aid in PAGES:
            inside, tables = True, aid == "performancetab_tables"
        if node.cls == "chart":
            if tables:
                charts.append(node)
            continue
        if not inside and depth >= SHALLOW:
            continue
        stack.extend((c, depth + 1, inside, tables) for c in reversed(node.children))
    return by_aid, charts


def _text(node: Node | None) -> str:
    return " ".join((node.name if node else "").split())


def _title(node: Node, fallback: str = "") -> str:
    return _text(node) or fallback


def _chart_ref(node: Node, keys: list[tuple[str, str, str]], title: str | None = None) -> ChartRef:
    return ChartRef(node.aid, title or _title(node, node.aid), keys, tuple(node.rect))


def page_charts(root: Node, focus: dict | None = None) -> tuple[list[ChartRef], int] | None:
    """The charts of the page open on the Performance tab and the index to start from (the one that holds the
    focus, otherwise 0). None if the Performance tab is not open (another tab, or the compact view).

    Which page is open is told by what the page contains (the selected button of the bar says the same, but
    the page is what is on the screen). The AutomationIds, from the exploration of Windows 10 22H2:

    - `primaryCpuChart`: `cpu`
    - `memoryUsageGraph`: `memory_gb`
    - `disk_time_N`: `disk_time:N`; `disk_util_N`: `disk_read:N` and `disk_write:N`
    - `net_activity_N`: `net_send:NAME` and `net_recv:NAME`, NAME as in `sidebar_net_adapter_name_N`
    - `mul_eng_H_L_K` (engines, as on the screen) with the engine named by the button `sel_eng_H_L_K`:
      `gpu:H_L:ENGINE`; then `shr_mem_I_H_L`: `gpu_shared:H_L` (H and L the two halves of the LUID, in decimal).
    - any other chart of the page: no keys, its UIA name as title (Grillo does not measure it, and says so).
      The small charts of the sidebar are in the other page, so they are never among these.
    """
    by_aid, charts = _scan(root)
    if "performancetab_tables" not in by_aid or "tabctrl" not in by_aid:
        return None
    sole_nic = sum(1 for a in by_aid if a.startswith("net_entry_")) == 1
    refs: list[ChartRef] = []
    for node in charts:
        aid = node.aid
        title = _title(node)
        if aid == "primaryCpuChart":
            refs.append(_chart_ref(node, [("cpu", title or "CPU", "%")], title))
        elif aid == "memoryUsageGraph":
            refs.append(_chart_ref(node, [("memory_gb", title or aid, "GB")], title))
        elif m := re.fullmatch(r"disk_time_(\d+)", aid):
            refs.append(_chart_ref(node, [(f"disk_time:{m[1]}", title or aid, "%")], title))
        elif m := re.fullmatch(r"disk_util_(\d+)", aid):
            refs.append(_chart_ref(node, [(f"disk_read:{m[1]}", _("Reading"), "B/s"),
                                          (f"disk_write:{m[1]}", _("Writing"), "B/s")], title))
        elif m := re.fullmatch(r"net_activity_(\d+)", aid):
            # Not resourceTitle: it is the type of the card ("Ethernet"), which could be the name of another one.
            adapter = _text(by_aid.get(f"sidebar_net_adapter_name_{m[1]}")) or _text(by_aid.get("adapter"))
            ref = _chart_ref(node, [(f"net_send:{adapter}", _("Sending"), "bps"),
                                    (f"net_recv:{adapter}", _("Receiving"), "bps")], title)
            ref.sole_nic = sole_nic
            refs.append(ref)
        elif m := re.fullmatch(r"mul_eng_(\d+_\d+)_(\d+)", aid):
            engine = _text(by_aid.get(f"sel_eng_{m[1]}_{m[2]}"))
            refs.append(_chart_ref(node, [(f"gpu:{m[1]}:{engine}", engine or aid, "%")], engine or aid))
        elif m := re.fullmatch(r"shr_mem_\d+_(\d+_\d+)", aid):
            refs.append(_chart_ref(node, [(f"gpu_shared:{m[1]}", title or aid, "GB")], title))
        else:  # a chart Grillo does not measure (per-core charts...): Tab reaches it, and it says so
            refs.append(_chart_ref(node, [], title))
    refs.sort(key=lambda r: r.aid.startswith("shr_mem_"))  # the engines first, as in the design; stable
    return refs, _start_index(refs, focus)


def _start_index(refs: list[ChartRef], focus: dict | None) -> int:
    if not focus or not refs:
        return 0
    aid = str(focus.get("id_auto") or "")
    for i, r in enumerate(refs):
        if aid and (aid == r.aid or (aid.startswith("sel_eng_") and r.aid == aid.replace("sel_eng_", "mul_eng_", 1))):
            return i
    rect = tuple(focus.get("rect") or ())
    if len(rect) == 4 and rect[2] > 0 and rect[3] > 0:
        x, y = rect[0] + rect[2] // 2, rect[1] + rect[3] // 2
        for i, r in enumerate(refs):
            left, top, width, height = r.rect
            if left <= x < left + width and top <= y < top + height:
                return i
    return 0


# ---- the data -------------------------------------------------------------------------------------

def _luid(text: str) -> tuple[int, int] | None:
    """"0x00000000_0x0000B7FB" (PDH) or "0_47099" (Task Manager, decimal) -> (0, 47099)."""
    parts = text.split("_")
    try:
        if len(parts) == 2 and all(p.lower().startswith("0x") for p in parts):
            return int(parts[0], 16), int(parts[1], 16)
        if len(parts) == 2:
            return int(parts[0]), int(parts[1])
    except ValueError:
        pass
    return None


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text).casefold()


def _is_virtual(name: str) -> bool:
    low = name.casefold()
    return any(low == v or (len(v) > 2 and v in low) for v in LOOPBACK_OR_VIRTUAL)


def _has_traffic(meter, name: str) -> bool:
    return any(v for k in ("net_send:", "net_recv:") for v in meter.history(k + name))


def _resolve_nic(name: str, meter, keys: set[str], sole: bool) -> str | None:
    """The psutil name of the card that Task Manager calls `name`: the same name (any case), or, only when the
    sidebar has a single network entry (`sole`), the only real card with traffic. None when it is uncertain:
    wrong data are worse than none."""
    names = {k.split(":", 1)[1] for k in keys if k.startswith("net_send:")}
    for n in sorted(names):
        if n.casefold() == name.casefold():
            return n
    if not sole:
        return None
    candidates = [n for n in sorted(names) if not _is_virtual(n) and _has_traffic(meter, n)]
    return candidates[0] if len(candidates) == 1 else None


def _resolve_gpu(luid_text: str, meter_keys: set[str]) -> str | None:
    """The LUID of the meter that is the same adapter as Task Manager's; None if there is none (even with a
    single adapter in the meter: it could be another one)."""
    wanted = _luid(luid_text)
    for k in sorted(meter_keys):
        if k.startswith(("gpu:", "gpu_shared:")):
            text = k.split(":")[1]
            if wanted is not None and _luid(text) == wanted:
                return text
    return None


def _resolve(key: str, meter, keys: set[str], cache: dict, sole_nic: bool = False) -> str | None:
    """The key of the meter for a key written the way Task Manager names things; None if there is none."""
    kind, _sep, rest = key.partition(":")
    if kind in ("net_send", "net_recv"):
        if (rest, sole_nic) not in cache:
            cache[rest, sole_nic] = _resolve_nic(rest, meter, keys, sole_nic)
        found = cache[rest, sole_nic]
        return f"{kind}:{found}" if found is not None else None
    if kind == "gpu":
        luid_text, _sep, engine = rest.partition(":")
        luid = _resolve_gpu(luid_text, keys)
        if luid is None:
            return None
        for k in sorted(keys):
            parts = k.split(":", 2)
            if len(parts) == 3 and parts[0] == "gpu" and parts[1] == luid and _squash(parts[2]) == _squash(engine):
                return k
        return None
    if kind == "gpu_shared":
        luid = _resolve_gpu(rest, keys)
        return f"gpu_shared:{luid}" if luid is not None else None
    return key if key in keys else None


def _tail(values: list[float | None], points: int) -> list[float | None]:
    tail = list(values[-points:])
    return [None] * (points - len(tail)) + tail


def _series(meter, key: str | None, name: str, unit: str, points: int, factor: int) -> Series:
    history = meter.history(key) if key else []
    if key and key.startswith("gpu_shared:"):
        history = [None if v is None else v / GIB for v in history]
    scale = 100.0 if unit == "%" else None  # the full scale of the chart; never a value of the data
    if not history:
        return Series(name, unit, [], scale)
    peaks = None
    if factor > 1:
        history, maxima = resample(history, factor)
        peaks = _tail(maxima, points)
    return Series(name, unit, _tail(history, points), scale, peaks)


def build_charts(refs: list[ChartRef], meter, points: int = 60, factor: int = 1) -> list[Chart]:
    """A Chart per reference, with the last `points` values of the meter (None at the start when the history is
    shorter, so the x axis always means "seconds ago"). factor > 1: means of groups of `factor` seconds, and
    the maxima of the groups as `Series.peaks`. A series the meter does not have is empty."""
    keys = meter.keys()
    cache: dict = {}
    seconds = SHORT_SECONDS * factor
    charts = []
    for ref in refs:
        series = [_series(meter, _resolve(key, meter, keys, cache, ref.sole_nic), name, unit, points, factor)
                  for key, name, unit in ref.keys]
        charts.append(Chart(ref.title, "misurato", False, float(seconds), series))
    return charts


# ---- UI Automation ----------------------------------------------------------------------------------

class UiaNode:
    """An element of UI Automation as a Node; the children are asked only when someone walks to them."""

    def __init__(self, element):
        self._el = element
        self._children: list[UiaNode] | None = None

    def _get(self, prop: str, default):
        try:
            return getattr(self._el, prop)
        except Exception:
            unexpected.note()
            return default

    @property
    def aid(self) -> str:
        return str(self._get("CurrentAutomationId", "") or "")

    @property
    def name(self) -> str:
        return str(self._get("CurrentName", "") or "")

    @property
    def cls(self) -> str:
        return str(self._get("CurrentClassName", "") or "")

    @property
    def rect(self) -> tuple[int, int, int, int]:
        r = self._get("CurrentBoundingRectangle", None)
        if r is None:
            return (0, 0, 0, 0)
        return (int(r.left), int(r.top), int(r.right - r.left), int(r.bottom - r.top))

    @property
    def selected(self) -> bool:
        try:
            return bool(self._el.GetCurrentPropertyValue(30079))
        except Exception:
            unexpected.note()
            return False

    @property
    def children(self) -> list["UiaNode"]:
        if self._children is None:
            try:
                from .. import events

                # The raw view: FindAll, even with a true condition, gives the control view, where the two
                # page containers (performancetab_tables, performancetab_graphs) are missing and their
                # children hang from the window: then the Performance tab would never seem open.
                walker = events.uia().RawViewWalker
                children = []
                child = walker.GetFirstChildElement(self._el)
                while child:
                    children.append(UiaNode(child))
                    child = walker.GetNextSiblingElement(child)
                self._children = children
            except Exception as e:
                log.debug("children of %s unreadable: %s", self.aid, e)
                self._children = []
        return self._children


def alive() -> bool:
    """Whether Task Manager is open (a window of its class exists, even minimized or behind others): for
    MeterControl, every 10 seconds. A window lookup, not a walk over all the processes."""
    try:
        import ctypes

        return bool(ctypes.windll.user32.FindWindowW("TaskManagerWindow", None))
    except Exception:
        unexpected.note()
        return False


class TaskManagerModule(Module):
    name = "taskmgr"
    programs = frozenset({PROGRAM})

    def __init__(self, reader, meter=None):
        super().__init__(reader)
        self.meter = meter  # the system meter, given by whoever starts it

    def _root(self, window: int) -> Node | None:
        try:
            from .. import events

            return UiaNode(events.uia().ElementFromHandle(window))
        except Exception as e:
            log.debug("Task Manager window %s unreadable: %s", window, e)
            return None

    def charts_here(self, d: dict, window: int) -> tuple[list[Chart], list[Chart], int] | None:
        """The charts of the Performance tab: the 60 seconds ones, the 10 minutes ones and the index to start
        from. None if the window is not on the Performance tab (or Task Manager is in the compact view)."""
        root = self._root(window)
        if root is None:
            return None
        page = page_charts(root, d)
        if page is None:
            return None
        refs, start = page
        meter = self.meter
        if meter is None:
            from ..system_meter import Meter

            meter = Meter([])
        return build_charts(refs, meter, 60, 1), build_charts(refs, meter, 60, 10), start


MonitorModule = TaskManagerModule  # the module of the system's own monitor: the name reader_chart.py uses
