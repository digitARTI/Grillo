# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Task Manager module: finds the charts of the Performance tab in a fake UI Automation tree built from
the real ids and names of Task Manager (Windows 10 22H2, Italian) and fills them from a fake meter."""

import sys

import pytest

from grillo import i18n
from grillo.app_modules import Module, Registry
from grillo.app_modules import taskmgr
from grillo.app_modules.taskmgr import ChartRef, TaskManagerModule, build_charts, page_charts
from grillo.chart import Chart


@pytest.fixture(autouse=True)
def _italian():
    i18n.set_language("it")
    yield
    i18n.set_language("it")


class Node:
    def __init__(self, aid="", name="", cls="", rect=(0, 0, 0, 0), *children, selected=False):
        self.aid, self.name, self.cls, self.rect = aid, name, cls, rect
        self.children, self.selected = list(children), selected


def chart(aid, name="", rect=(0, 0, 100, 50)):
    return Node(aid, name, "chart", rect)


def button(aid, name, selected=False, *children):
    return Node(aid, name, "accessiblebutton", (38, 114, 204, 60), *children, selected=selected)


def sidebar(selected):
    """The bar of the resources, as on the Italian PC with one disk, one network card and one GPU."""
    def b(aid, name, *children):
        return button(aid, name, aid == selected, *children)

    return Node("performancetab_graphs", "Grafici", "Page", (35, 107, 218, 463),
                b("dashSidebarCpuButton", "CPU", chart("dashSidebarCpuChart", "CPU")),
                b("dashSidebarMemoryButton", "Memoria", chart("dashSidebarMemoryChart", "Memoria")),
                b("disk_entry_0", "Disco 0 (C:)", chart("disk_graph_0", "Disco")),
                b("net_entry_0", "Ethernet", chart("net_graph_0", "Rete"),
                  Node("sidebar_net_adapter_name_0", "Ethernet", "Element")),
                b("gpu_entry_0_0_47099", "GPU 0", chart("gpu_graph_0_0_47099", "GPU")))


def tables(title, *content):
    return Node("performancetab_tables", "Tabelle", "Page", (253, 107, 445, 463),
                Node("resourceTitle", title, "Element"), *content)


def window(selected, page, compact=False):
    tab = Node("tabctrl", "Controllo scheda", "WdcTab", (34, 79, 664, 28))
    inner = [tab] if compact else [tab, sidebar(selected), page]
    return Node("", "Gestione attività", "TaskManagerWindow", (26, 26, 680, 600),
                Node("", "TaskManagerMain", "NativeHWNDHost", (34, 77, 664, 541),
                     Node("", "", "TmWindow", (34, 77, 664, 541), *inner)))


CPU = window("dashSidebarCpuButton", tables(
    "CPU", Node("chartInfo", "Visualizzazione grafico risorse", "Element", (270, 160, 404, 235),
                chart("primaryCpuChart", "CPU", (272, 176, 402, 204)))))
MEMORY = window("dashSidebarMemoryButton", tables(
    "Memoria", Node("chartInfo", "Visualizzazione grafico risorse", "Element", (270, 160, 404, 235),
                    chart("memoryUsageGraph", "Utilizzo memoria", (272, 176, 402, 114)),
                    Node("memAvailabilityBar", "Grafico di composizione della memoria", "Element"))))


def disk_page(n=0, title="Disco 0 (C:)"):
    return window(f"disk_entry_{n}", tables(
        title, Node("chartInfo", "Visualizzazione grafico risorse", "Element", (270, 160, 404, 286),
                    chart(f"disk_time_{n}", "Tempo di attività", (272, 176, 402, 151)),
                    chart(f"disk_util_{n}", "Velocità di trasferimento disco", (272, 364, 402, 67)))))


def net_page(n=0, adapter="Ethernet"):
    win = window(f"net_entry_{n}", tables(
        adapter, Node("chartInfo", "Visualizzazione grafico risorse", "Element", (270, 160, 404, 286),
                      chart(f"net_activity_{n}", "Velocità effettiva", (272, 176, 402, 255)))))
    bar = win.children[0].children[0].children[1]
    for entry in bar.children:
        for child in entry.children:
            if child.aid == "sidebar_net_adapter_name_0":
                child.aid, child.name = f"sidebar_net_adapter_name_{n}", adapter
        if entry.aid == "net_entry_0":
            entry.aid, entry.name = f"net_entry_{n}", adapter
    return win


GPU = window("gpu_entry_0_0_47099", tables(
    "GPU", Node("chartInfo", "Visualizzazione grafico risorse", "Element", (270, 160, 387, 300),
                Node("gpuMemUsageShared", "Utilizzo memoria GPU condivisa", "Element"),
                chart("shr_mem_0_0_47099", "Utilizzo memoria GPU condivisa", (274, 386, 381, 67)),
                Node("gpu_chart_m_0_0_47099", "Riquadro grafico GPU Più motori", "Element", (272, 160, 385, 203),
                     Node("sel_eng_0_47099_0", "3D", "accessiblebutton", (274, 162, 33, 17)),
                     chart("mul_eng_0_47099_0", "", (276, 184, 184, 73)),
                     Node("sel_eng_0_47099_2", "Copy", "accessiblebutton", (466, 162, 47, 17)),
                     chart("mul_eng_0_47099_2", "", (468, 184, 185, 73)),
                     Node("sel_eng_0_47099_1", "Video Decode", "accessiblebutton", (274, 263, 100, 17)),
                     chart("mul_eng_0_47099_1", "", (276, 285, 184, 74)),
                     Node("sel_eng_0_47099_3", "Video Processing", "accessiblebutton", (466, 263, 118, 17)),
                     chart("mul_eng_0_47099_3", "", (468, 285, 185, 74))))))


class FakeMeter:
    def __init__(self, data):
        self.data = data

    def history(self, key):
        return list(self.data.get(key, []))

    def keys(self):
        return set(self.data)


def test_cpu_page():
    refs, start = page_charts(CPU)
    assert start == 0
    assert [(r.aid, r.title, r.keys) for r in refs] == [
        ("primaryCpuChart", "CPU", [("cpu", "CPU", "%")])]
    assert refs[0].rect == (272, 176, 402, 204)


def test_memory_page():
    refs, _ = page_charts(MEMORY)
    assert [(r.aid, r.title, r.keys) for r in refs] == [
        ("memoryUsageGraph", "Utilizzo memoria", [("memory_gb", "Utilizzo memoria", "GB")])]


def test_disk_page_has_two_charts():
    refs, _ = page_charts(disk_page())
    assert [r.aid for r in refs] == ["disk_time_0", "disk_util_0"]
    assert refs[0].title == "Tempo di attività" and refs[0].keys == [("disk_time:0", "Tempo di attività", "%")]
    assert refs[1].title == "Velocità di trasferimento disco"
    assert refs[1].keys == [("disk_read:0", "Lettura", "B/s"), ("disk_write:0", "Scrittura", "B/s")]


def test_network_page_two_series_named_by_adapter():
    refs, _ = page_charts(net_page())
    assert [r.aid for r in refs] == ["net_activity_0"]
    assert refs[0].title == "Velocità effettiva"
    assert refs[0].keys == [("net_send:Ethernet", "Invio", "bps"), ("net_recv:Ethernet", "Ricezione", "bps")]


def test_gpu_page_engines_in_order_then_shared_memory():
    refs, _ = page_charts(GPU)
    assert [r.aid for r in refs] == ["mul_eng_0_47099_0", "mul_eng_0_47099_2", "mul_eng_0_47099_1",
                                     "mul_eng_0_47099_3", "shr_mem_0_0_47099"]  # the order of the screen
    assert [r.title for r in refs] == ["3D", "Copy", "Video Decode", "Video Processing",
                                       "Utilizzo memoria GPU condivisa"]
    assert refs[2].keys == [("gpu:0_47099:Video Decode", "Video Decode", "%")]
    assert refs[4].keys == [("gpu_shared:0_47099", "Utilizzo memoria GPU condivisa", "GB")]


def test_second_disk_and_second_nic_use_their_index():
    refs, _ = page_charts(disk_page(1, "Disco 1 (D:)"))
    assert [r.aid for r in refs] == ["disk_time_1", "disk_util_1"]
    assert refs[0].keys[0][0] == "disk_time:1"
    assert [k[0] for k in refs[1].keys] == ["disk_read:1", "disk_write:1"]
    refs, _ = page_charts(net_page(1, "Wi-Fi"))
    assert refs[0].aid == "net_activity_1"
    assert [k[0] for k in refs[0].keys] == ["net_send:Wi-Fi", "net_recv:Wi-Fi"]


def test_focus_on_a_chart_starts_there():
    refs, start = page_charts(disk_page(), {"id_auto": "disk_util_0", "rect": (272, 364, 402, 67)})
    assert start == 1
    refs, start = page_charts(disk_page(), {"id_auto": "", "rect": (300, 200, 10, 10)})
    assert start == 0  # the centre falls inside the first chart
    refs, start = page_charts(GPU, {"id_auto": "sel_eng_0_47099_1", "rect": (274, 263, 100, 17)})
    assert start == 2  # the button of an engine leads to its chart
    refs, start = page_charts(GPU, {"id_auto": "dashSidebarCpuButton", "rect": (38, 114, 204, 60)})
    assert start == 0


def test_other_tab_gives_none():
    other = Node("", "Gestione attività", "TaskManagerWindow", (0, 0, 10, 10),
                 Node("tabctrl", "Controllo scheda", "WdcTab"), Node("", "Processi", "Pane"))
    assert page_charts(other) is None
    assert page_charts(window("", None, compact=True)) is None


def test_build_charts_pads_and_takes_the_last_points():
    refs, _ = page_charts(CPU)
    meter = FakeMeter({"cpu": [float(i) for i in range(100)]})
    (c,) = build_charts(refs, meter, points=60)
    assert isinstance(c, Chart) and c.title == "CPU" and c.source == "misurato" and not c.approximate
    assert c.seconds_per_point == 1
    assert c.series[0].values == [float(i) for i in range(40, 100)]
    (c,) = build_charts(refs, FakeMeter({"cpu": [5.0, 6.0]}), points=4)
    assert c.series[0].values == [None, None, 5.0, 6.0]


def test_build_charts_with_missing_key_gives_empty_series():
    refs, _ = page_charts(GPU)
    charts = build_charts(refs, FakeMeter({}), points=60)
    assert len(charts) == 5
    assert all(s.values == [] for c in charts for s in c.series)


def test_build_charts_ten_minutes_uses_means_and_maxima():
    refs, _ = page_charts(CPU)
    meter = FakeMeter({"cpu": [float(i) for i in range(600)]})
    (c,) = build_charts(refs, meter, points=60, factor=10)
    assert c.seconds_per_point == 10
    assert len(c.series[0].values) == 60 and c.series[0].values[-1] == 594.5
    assert c.series[0].maximum == 100.0  # the full scale, as in the 60 seconds view
    assert c.series[0].peaks[-1] == 599.0 and len(c.series[0].peaks) == 60
    assert build_charts(refs, meter, points=60)[0].series[0].maximum == 100.0
    assert build_charts(refs, meter, points=60)[0].series[0].peaks is None


def test_units_are_converted():
    refs, _ = page_charts(GPU)
    gib = 1024 ** 3
    meter = FakeMeter({"gpu_shared:0x00000000_0x0000B7FB": [gib / 2, gib]})
    shared = build_charts(refs, meter, points=2)[4]
    assert shared.series[0].values == [0.5, 1.0] and shared.series[0].unit == "GB"


def test_a_missed_sample_stays_a_gap():
    # the meter gives None for a second it could not measure: it stays "no data" at its place, in GB too
    refs, _ = page_charts(GPU)
    gib = 1024 ** 3
    meter = FakeMeter({"gpu_shared:0x00000000_0x0000B7FB": [gib, None, gib / 2]})
    shared = build_charts(refs, meter, points=3)[4]
    assert shared.series[0].values == [1.0, None, 0.5]
    long = build_charts(refs, meter, points=1, factor=10)[4]
    assert long.series[0].values == [0.75] and long.series[0].peaks == [1.0]


def test_gpu_engines_match_by_luid_and_name_ignoring_case_and_spaces():
    refs, _ = page_charts(GPU)
    meter = FakeMeter({"gpu:0x00000000_0x0000B7FB:VideoDecode": [7.0],
                       "gpu:0x00000000_0x0000B7FB:3D": [3.0],
                       "gpu:0x00000000_0x0000FFFF:Copy": [9.0]})  # another adapter
    charts = build_charts(refs, meter, points=1)
    assert [c.series[0].values for c in charts[:4]] == [[3.0], [], [7.0], []]


def test_gpu_with_another_luid_gives_no_data_even_if_it_is_the_only_one():
    refs, _ = page_charts(GPU)
    meter = FakeMeter({"gpu:0x00000000_0x00001234:3D": [3.0], "gpu_shared:0x00000000_0x00001234": [1.0]})
    assert all(s.values == [] for c in build_charts(refs, meter, points=1) for s in c.series)


def test_unknown_charts_of_the_page_are_reached_and_not_measured():
    # a chart the module does not know (here per-core charts) is still a stop of Tab: it has no data
    page = window("dashSidebarCpuButton", tables(
        "CPU", Node("chartInfo", "Visualizzazione grafico risorse", "Element", (270, 160, 404, 235),
                    chart("primaryCpuChart", "CPU", (272, 176, 402, 204)),
                    chart("logical_0", "Processore logico 0", (272, 176, 100, 50)),
                    chart("logical_1", "", (372, 176, 100, 50)))))
    refs, _ = page_charts(page)
    assert [(r.aid, r.title, r.keys) for r in refs] == [
        ("primaryCpuChart", "CPU", [("cpu", "CPU", "%")]),
        ("logical_0", "Processore logico 0", []), ("logical_1", "logical_1", [])]
    charts = build_charts(refs, FakeMeter({"cpu": [5.0]}), points=1)
    assert charts[1].series == [] and charts[1].title == "Processore logico 0"
    # the small charts of the sidebar are not on the page
    assert not any(r.aid.startswith("dashSidebar") or "_graph_" in r.aid for r in refs)


def test_network_name_never_comes_from_the_page_title():
    # resourceTitle is the type of the card ("Ethernet"), not its name: never a key of the meter
    win = net_page(0, "Ethernet")
    bar = win.children[0].children[0].children[1]
    for entry in bar.children:
        entry.children = [c for c in entry.children if not c.aid.startswith("sidebar_net_adapter_name_")]
    refs, _ = page_charts(win)
    assert [k[0] for k in refs[0].keys] == ["net_send:", "net_recv:"]


def test_network_matches_the_adapter_name_ignoring_case():
    refs, _ = page_charts(net_page())
    meter = FakeMeter({"net_send:ethernet": [1000.0], "net_recv:ethernet": [2000.0],
                       "net_send:Wi-Fi": [5.0], "net_recv:Wi-Fi": [6.0]})
    (c,) = build_charts(refs, meter, points=1)
    assert [s.values for s in c.series] == [[1000.0], [2000.0]]
    assert [s.name for s in c.series] == ["Invio", "Ricezione"]


def test_network_single_card_with_traffic_is_used_never_loopback():
    refs, _ = page_charts(net_page(0, "Ethernet 2"))
    meter = FakeMeter({"net_send:Loopback Pseudo-Interface 1": [50.0], "net_recv:Loopback Pseudo-Interface 1": [50.0],
                       "net_send:lo": [9.0], "net_recv:lo": [9.0],
                       "net_send:Realtek": [100.0, 0.0], "net_recv:Realtek": [200.0, 0.0]})
    (c,) = build_charts(refs, meter, points=2)
    assert [s.values for s in c.series] == [[100.0, 0.0], [200.0, 0.0]]


def test_network_fallback_needs_a_single_sidebar_entry():
    win = net_page(0, "Ethernet 2")
    bar = win.children[0].children[0].children[1]
    bar.children.insert(4, button("net_entry_1", "Wi-Fi", False, Node("sidebar_net_adapter_name_1", "Wi-Fi")))
    refs, _ = page_charts(win)
    assert refs[0].sole_nic is False
    meter = FakeMeter({"net_send:Realtek": [100.0], "net_recv:Realtek": [200.0]})
    assert all(s.values == [] for s in build_charts(refs, meter, points=1)[0].series)
    refs, _ = page_charts(net_page(0, "Ethernet 2"))
    assert refs[0].sole_nic is True
    assert [s.values for s in build_charts(refs, meter, points=1)[0].series] == [[100.0], [200.0]]


def test_network_uncertain_match_gives_no_data():
    refs, _ = page_charts(net_page(0, "Ethernet 2"))
    two = FakeMeter({"net_send:A": [1.0], "net_recv:A": [1.0], "net_send:B": [2.0], "net_recv:B": [2.0]})
    assert all(s.values == [] for s in build_charts(refs, two, points=2)[0].series)
    only_loopback = FakeMeter({"net_send:lo": [1.0], "net_recv:lo": [1.0]})
    assert all(s.values == [] for s in build_charts(refs, only_loopback, points=2)[0].series)


class FakeReader:
    pass


window_other = Node("", "Gestione attività", "TaskManagerWindow", (0, 0, 1, 1), Node("tabctrl"))
window_empty_perf = window("dashSidebarCpuButton", tables("CPU"))


def test_module_charts_here(monkeypatch):
    module = TaskManagerModule(FakeReader())
    module.meter = FakeMeter({"cpu": [1.0, 2.0, 3.0]})
    monkeypatch.setattr(module, "_root", lambda window: CPU)
    short, long, start = module.charts_here({"id_auto": "primaryCpuChart", "rect": (272, 176, 402, 204)}, 5)
    assert start == 0 and short[0].seconds_per_point == 1 and long[0].seconds_per_point == 10
    assert short[0].series[0].values[-3:] == [1.0, 2.0, 3.0]
    monkeypatch.setattr(module, "_root", lambda window: window_other)
    assert module.charts_here({}, 5) is None
    monkeypatch.setattr(module, "_root", lambda window: None)
    assert module.charts_here({}, 5) is None
    monkeypatch.setattr(module, "_root", lambda window: window_empty_perf)
    assert module.charts_here({}, 5) == ([], [], 0)


@pytest.mark.skipif(sys.platform != "win32", reason="the stock modules are built only on Windows")
def test_module_is_registered_and_the_base_module_has_no_charts():
    registry = Registry.stock(FakeReader(), window_name=lambda hwnd: "taskmgr")
    assert isinstance(registry.for_device({}, 1), TaskManagerModule)
    assert taskmgr.TaskManagerModule.programs == frozenset({"taskmgr"})


def test_base_module_has_no_charts():
    assert Module(FakeReader()).charts_here({}, 1) is None


class CountingNode(Node):
    touched = 0

    def __init__(self, *a, **k):
        super().__init__(*a, **k)

    def __getattribute__(self, item):
        if item in ("aid", "name", "cls", "rect", "children", "selected"):
            CountingNode.touched += 1
        return object.__getattribute__(self, item)


def test_walk_does_not_touch_the_list_of_processes():
    """On the Processes tab the long list is never read: the walk stops at the first levels."""
    rows = [CountingNode(f"row{i}", f"Processo {i}", "TmViewItemSelector", (0, 0, 1, 1),
                         CountingNode("TmViewRow", "Dettagli riga", "Element")) for i in range(1000)]
    grid = CountingNode("ScrollViewer", "Elenco elementi", "TmScrollViewer", (0, 0, 1, 1), *rows)
    view = CountingNode("TmSmallView", "Visualizza", "TmView", (0, 0, 1, 1), grid)
    win = CountingNode("", "Gestione attività", "TaskManagerWindow", (0, 0, 1, 1),
                       CountingNode("", "TaskManagerMain", "NativeHWNDHost", (0, 0, 1, 1),
                                    CountingNode("", "", "TmWindow", (0, 0, 1, 1), view)))
    CountingNode.touched = 0
    assert page_charts(win) is None
    assert CountingNode.touched < 40  # the first levels, not the 2000 nodes of the list



class _RawElement:
    """An element of the raw view of UI Automation: FindAll would give the control view, without the page
    containers, so it must not be used."""

    def __init__(self, aid, *children, cls=""):
        self.CurrentAutomationId, self.CurrentName, self.CurrentClassName = aid, "", cls
        self.kids = list(children)
        self.parent = None
        for k in self.kids:
            k.parent = self

    def FindAll(self, *a):
        raise AssertionError("FindAll gives the control view")


class _RawWalker:
    def GetFirstChildElement(self, e):
        return e.kids[0] if e.kids else None

    def GetNextSiblingElement(self, e):
        brothers = e.parent.kids if e.parent else [e]
        i = brothers.index(e)
        return brothers[i + 1] if i + 1 < len(brothers) else None


def test_uia_node_walks_the_raw_view(monkeypatch):
    import types

    fake = types.SimpleNamespace(uia=lambda: types.SimpleNamespace(RawViewWalker=_RawWalker()))
    monkeypatch.setitem(sys.modules, "grillo.events", fake)
    import grillo
    monkeypatch.setattr(grillo, "events", fake, raising=False)
    window = _RawElement("", _RawElement("TaskManagerMain", _RawElement("tabctrl"), _RawElement(
        "performancetab_tables", _RawElement("primaryCpuChart", cls="chart"))))
    root = taskmgr.UiaNode(window)
    assert [c.aid for c in root.children] == ["TaskManagerMain"]
    assert [c.aid for c in root.children[0].children] == ["tabctrl", "performancetab_tables"]
    refs, start = page_charts(root, {})
    assert [r.aid for r in refs] == ["primaryCpuChart"] and start == 0
