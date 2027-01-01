# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader's charts (Grillo+Shift+G): the one of the window in front, explored with the keys, and the system meter
that keeps its last minute. What a chart says is in chart_mode.py."""

import time

from . import chart_mode, platform
from .app_modules import programs
from .i18n import _
from .keys import SHIFT
from .settings import read

METER_EVERY = 10.0    # seconds between one look and the next at whether the system meter must run (charts)

class ChartKeys:
    """The part of Reader (reader.py) about charts: it uses its voice, its keys and its module."""

    def explore_chart(self) -> None:
        if self._question_waiting():
            return
        window = self._front()
        self._meter_tick()  # the system's monitor in front: the meter starts now, not at the next look
        # The window decides the module: the last element may come from another program that claims by class.
        module = self.app_modules.for_device(None, window)
        found = module.charts_here(self._last_element or {}, window)
        if not found or not found[0]:  # not the tab with the charts, or a page without charts
            self.voice.say(_("I can't find a chart here"))
            return
        charts, long_charts, start = found
        if not chart_mode.has_data(charts) and not self._meter_ready():
            self.voice.say(_("No data yet, try again in a second"))
            return
        # With the meter working and still no data the page is not measurable: the explorer says so.
        explorer = chart_mode.Explorer(charts, start, long_charts)
        self._chart = (explorer, window, module)
        self._find, self._typing_for = "", "grafico"
        self._take_keys()
        self._say_chart(explorer.opening())

    def _meter_ready(self) -> bool:
        """Whether the meter has taken its first real sample: a key with two values (the first reading of the
        rates is only their baseline). Before that "no data" means "not yet", after it "not measurable"."""
        meter = self._meter
        return meter is not None and any(len(meter.history(k)) >= 2 for k in meter.keys())

    def _say_chart(self, phrases: list[str]) -> None:
        for i, text in enumerate(phrases):
            self.voice.say(text, interrupt=i == 0)

    def _exit_chart(self, spoken: str = "") -> None:
        self._leave_keys()
        self._chart = None
        if spoken:
            self.voice.say(spoken)

    def _chart_key(self, vk: int) -> None:
        explorer, window, module = self._chart
        if self._front() != window:
            return self._exit_chart(_("The window has changed: exploration closed"))
        reply = explorer.key(vk, bool(self.keys._down & SHIFT))
        phrases = reply.phrases
        if reply.copy is not None and not self._copy(reply.copy):
            phrases = [_("I can't copy the data")]
        if reply.refresh:
            found = module.charts_here(self._last_element or {}, window)
            if not found or not found[0]:
                return self._exit_chart(_("I can't find a chart here"))
            phrases = explorer.replace(found[0], found[1])
        if reply.leave:
            self._exit_chart()
        self._say_chart(phrases)

    def _meter_turn(self, now: float) -> None:
        """From the reader's loop: the meter is looked at when the foreground window changes and every
        METER_EVERY seconds (MeterControl starts and stops it)."""
        window = self._front()
        if window != self._meter_window or now - self._meter_at >= METER_EVERY:
            self._meter_window, self._meter_at = window, now
            self._meter_tick()

    def _meter_tick(self) -> None:
        from .system_meter import Meter, MeterControl

        if platform.MAC:
            from .app_modules import activity_monitor as monitor
        else:
            from .app_modules import taskmgr as monitor

        always = bool(read("reader.chart_meter_always"))
        foreground = programs.for_window(self._front())
        if self._meter_control is None:
            if not always and foreground != monitor.PROGRAM:
                return  # never needed yet: nothing is made
            self._meter = Meter()
            self._meter_control = MeterControl(self._meter)
            for m in self.app_modules.app_modules:
                if isinstance(m, monitor.MonitorModule):
                    m.meter = self._meter
        self._meter_control.tick(foreground, monitor.alive(), always, time.monotonic())
