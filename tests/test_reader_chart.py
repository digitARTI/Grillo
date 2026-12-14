# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo+Shift+G in the reader: the chart explorer with a fake module that gives two charts (Reader.for_tests)."""

import sys
from types import SimpleNamespace

import pytest

from grillo.chart import Chart, Series

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

VK_ESC, VK_LEFT, VK_TAB, VK_C, VK_R = 0x1B, 0x25, 0x09, ord("C"), ord("R")


def _charts(values=(10.0, 20.0, 30.0)):
    cpu = Chart("CPU", "misurato", False, 1.0, [Series("CPU", "%", list(values), 100.0)])
    memory = Chart("Memoria", "misurato", False, 1.0, [Series("Memoria", "%", [50.0, 50.0, 50.0], 100.0)])
    return [cpu, memory]


class FakeModule:
    def __init__(self, found):
        self.found = found
        self.asked = []

    def charts_here(self, d, window):
        self.asked.append((d, window))
        return self.found


@pytest.fixture
def reader():
    return pytest.importorskip("grillo.reader")


@pytest.fixture
def chart_reader(fake_reader, reader, monkeypatch):
    """The reader with Task Manager (window 7) in front, a module that gives two charts, no meter."""
    l = fake_reader
    window = [7]
    monkeypatch.setattr(reader.user32, "GetForegroundWindow", lambda: window[0])
    l.keys = SimpleNamespace(capture=None, _down=set())
    module = FakeModule((_charts(), _charts(), 0))
    l.app_modules.for_device = lambda d, w: module
    l._meter_tick = lambda: None
    copied = []
    monkeypatch.setattr(reader, "_to_clipboard", lambda text: copied.append(text) or True)
    return SimpleNamespace(l=l, window=window, module=module, copied=copied)


def _press(l, vk, ch=""):
    l.voice.spoken.clear()
    l._capture(vk, ch, 0.0)
    return l.voice.spoken


def test_no_chart_here(chart_reader, language):
    from grillo.i18n import _

    c = chart_reader
    c.module.found = None
    c.l.explore_chart()
    assert c.l.voice.spoken == [_("I can't find a chart here")]
    assert c.l.keys.capture is None
    if language == "it":
        assert c.l.voice.spoken == ["Non trovo un grafico qui"]


def test_no_data_yet(chart_reader, language):
    from grillo.i18n import _

    c = chart_reader
    empty = [Chart("CPU", "misurato", False, 1.0, [Series("CPU", "%", [None, None], 100.0)]),
             Chart("Memoria", "misurato", False, 1.0, [Series("Memoria", "%", [], 100.0)])]
    c.module.found = (empty, empty, 0)
    c.l.explore_chart()
    assert c.l.voice.spoken == [_("No data yet, try again in a second")]
    assert c.l.keys.capture is None
    if language == "it":
        assert c.l.voice.spoken == ["Nessun dato ancora, riprova tra un secondo"]


def test_enter_says_summary_and_now(chart_reader):
    from grillo import chart

    c = chart_reader
    c.l._last_element = {"nome": "CPU"}
    c.l.explore_chart()
    charts = _charts()
    assert c.l.voice.spoken == [chart.summary_phrase(charts[0], 0), chart.point_phrase(charts[0], 0, 2)]
    assert c.l.keys.capture is not None and c.l._typing_for == "grafico"
    assert c.module.asked == [({"nome": "CPU"}, 7)]


def test_one_chart_with_data_is_enough(chart_reader):
    c = chart_reader
    empty = Chart("GPU", "misurato", False, 1.0, [Series("GPU", "%", [], 100.0)])
    c.module.found = ([empty, _charts()[0]], [empty, _charts()[0]], 0)
    c.l.explore_chart()
    assert c.l.keys.capture is not None and c.l._typing_for == "grafico"


def test_keys_go_to_explorer(chart_reader):
    from grillo import chart

    c = chart_reader
    c.l.explore_chart()
    charts = _charts()
    assert _press(c.l, VK_LEFT) == [chart.point_phrase(charts[0], 0, 1)]
    assert _press(c.l, VK_TAB) == [chart.summary_phrase(charts[1], 0)]
    c.l.keys._down = {0xA0}  # left Shift held: Shift+Tab goes back
    assert _press(c.l, VK_TAB) == [chart.summary_phrase(charts[0], 0)]


def test_refresh_asks_the_module_again(chart_reader):
    from grillo import chart

    c = chart_reader
    c.l.explore_chart()
    fresh = _charts((10.0, 20.0, 30.0, 40.0))
    c.module.found = (fresh, fresh, 0)
    assert _press(c.l, VK_R) == [chart.point_phrase(fresh[0], 0, 3)]
    assert len(c.module.asked) == 2


def test_window_change_closes(chart_reader, language):
    from grillo.i18n import _

    c = chart_reader
    c.l.explore_chart()
    c.window[0] = 8
    assert _press(c.l, VK_LEFT) == [_("The window has changed: exploration closed")]
    assert c.l.keys.capture is None and c.l._chart is None
    if language == "it":
        assert c.l.voice.spoken == ["La finestra è cambiata: esplorazione chiusa"]


def test_escape_releases_capture(chart_reader):
    from grillo.i18n import _

    c = chart_reader
    c.l.explore_chart()
    assert _press(c.l, VK_ESC) == [_("Chart exploration closed")]
    assert c.l.keys.capture is None and c.l._chart is None


def test_copy_goes_to_clipboard(chart_reader):
    from grillo import chart
    from grillo.i18n import _

    c = chart_reader
    c.l.explore_chart()
    assert _press(c.l, VK_C, "c") == [_("Data copied")]
    assert c.copied == [chart.as_text(_charts()[0])]


def test_phrases_go_on_the_braille_bar(chart_reader):
    c = chart_reader
    c.l.explore_chart()
    shown = []
    c.l.braille.message = lambda text, *a, **k: shown.append(text)
    c.l.braille.reading = lambda text, *a, **k: shown.append(text)
    say = c.l.voice.say

    def say_with_echo(text, *a, **k):  # as Reader.__init__ wraps the voice (for_tests does not)
        say(text, *a, **k)
        if c.l._eco is not None:
            c.l._eco.append(str(text))

    c.l.voice.say = say_with_echo
    spoken = _press(c.l, VK_LEFT)
    assert shown == spoken


def test_the_meter_follows_the_foreground(fake_reader, reader, monkeypatch):
    l = fake_reader
    window = [7]
    monkeypatch.setattr(reader.user32, "GetForegroundWindow", lambda: window[0])
    monkeypatch.setattr(reader.programs, "for_window", lambda hwnd: "taskmgr" if hwnd == 7 else "notepad")
    from grillo.app_modules import taskmgr

    monkeypatch.setattr(taskmgr, "alive", lambda: True)
    ticks = []
    l._meter_control = SimpleNamespace(tick=lambda *a: ticks.append(a))
    l._meter_turn(100.0)
    assert [t[:3] for t in ticks] == [("taskmgr", True, False)]
    l._meter_turn(101.0)  # same window, before 10 seconds: nothing
    assert len(ticks) == 1
    window[0] = 9
    l._meter_turn(102.0)  # another window in front
    assert ticks[-1][:3] == ("notepad", True, False)
    l._meter_turn(112.5)  # every 10 seconds
    assert len(ticks) == 3
