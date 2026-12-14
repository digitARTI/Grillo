# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The chart explorer: moving through a chart point by point (Grillo+Shift+G).

Pure Python, no Windows imports (grillo.keys cannot be imported off Windows, so the virtual-key codes
are written here). The reader feeds it keys and speaks the phrases it returns.
"""

from dataclasses import dataclass, field

from grillo import chart as charts_model
from grillo.chart import Chart
from grillo.i18n import _

# Virtual-key codes (the same values as grillo.keys.VK).
VK_TAB, VK_ESC = 0x09, 0x1B
VK_PAGE_UP, VK_PAGE_DOWN, VK_END, VK_HOME = 0x21, 0x22, 0x23, 0x24
VK_LEFT, VK_UP, VK_RIGHT, VK_DOWN = 0x25, 0x26, 0x27, 0x28
VK_ADD, VK_SUBTRACT, VK_OEM_PLUS, VK_OEM_MINUS = 0x6B, 0x6D, 0xBB, 0xBD
VK_C, VK_M, VK_R, VK_S = ord("C"), ord("M"), ord("R"), ord("S")
_NOTHING = Chart("", "misurato", False, None, [])  # stands in when there is no chart at all
PAGE = 10  # points moved by PageUp / PageDown


def has_data(charts: list[Chart]) -> bool:
    """Whether at least one series of one chart has a value: otherwise the explorer has nothing to say yet."""
    return any(v is not None for c in charts for s in c.series for v in s.values)


@dataclass
class Reply:
    phrases: list[str] = field(default_factory=list)
    leave: bool = False
    copy: str | None = None
    refresh: bool = False


class Explorer:
    """The position (chart, series, point, 60 seconds or 10 minutes) and what each key says."""

    def __init__(self, charts: list[Chart], start: int = 0, long_charts: list[Chart] | None = None):
        if long_charts is not None and len(long_charts) != len(charts):
            long_charts = None  # not the same charts: no long history
        self.charts, self.long_charts = charts, long_charts
        self.chart = min(max(start, 0), max(len(charts) - 1, 0))
        self.series = 0
        self.long = False
        self.index = self._last()

    # state

    def _current(self) -> Chart:
        shown = self.long_charts if self.long else self.charts
        return shown[self.chart] if shown else _NOTHING

    def _count(self) -> int:
        series = self._current().series
        return len(series[self.series].values) if self.series < len(series) else 0

    def _last(self) -> int:
        return max(self._count() - 1, 0)

    def _has_data(self) -> bool:
        """Whether the current series has points to speak about."""
        return self._count() > 0

    def _point(self) -> str:
        return charts_model.point_phrase(self._current(), self.series, self.index)

    def _summary(self) -> str:
        return charts_model.summary_phrase(self._current(), self.series)

    def _enter(self) -> list[str]:
        """The phrase when a chart or its length changes: the summary, or that nothing is measured."""
        if not self._has_data():
            return [_("Grillo does not measure this chart")]
        return [self._summary()]

    # public

    def opening(self) -> list[str]:
        if not self._has_data():
            return self._enter()
        return [self._summary(), self._point()]

    def replace(self, charts: list[Chart], long_charts: list[Chart] | None) -> list[str]:
        """A new snapshot: same chart, series and length, same distance from "now", clamped."""
        had_data = self._has_data()
        if long_charts is not None and len(long_charts) != len(charts):
            long_charts = None  # not the same charts: no long history
        ago = self._last() - self.index
        self.charts, self.long_charts = charts, long_charts
        self.chart = min(self.chart, max(len(charts) - 1, 0))
        if self.long and long_charts is None:
            self.long, ago = False, 0  # the distance was in 10-second points: back to "now"
        self.series = min(self.series, max(len(self._current().series) - 1, 0))
        self.index = max(self._last() - ago, 0)
        if not self._has_data():
            return self._enter()
        if not had_data:
            self.index = self._last()
            return self.opening()  # data have just arrived: the summary, then "now"
        return [self._point()]

    def key(self, vk: int, shift: bool) -> Reply:
        if vk == VK_ESC:
            return Reply([_("Chart exploration closed")], leave=True)
        if vk == VK_R:
            return Reply(refresh=True)
        if not self._current().series and vk not in (VK_C, VK_TAB, VK_OEM_MINUS, VK_SUBTRACT, VK_OEM_PLUS, VK_ADD):
            return Reply(self._enter())  # nothing to explore: every key repeats it
        if vk == VK_TAB:
            return Reply(self._tab(-1 if shift else 1))
        if vk in (VK_OEM_MINUS, VK_SUBTRACT):
            return Reply(self._length(True))
        if vk in (VK_OEM_PLUS, VK_ADD):
            return Reply(self._length(False))
        if vk == VK_C:
            return Reply([_("Data copied")], copy=charts_model.as_text(self._current()))
        if vk in (VK_UP, VK_DOWN):
            return Reply(self._change_series(-1 if vk == VK_UP else 1))
        if not self._has_data():
            return Reply(self._enter())
        if vk == VK_S:
            return Reply([charts_model.stats_phrase(self._current(), self.series)])
        if vk == VK_M:
            return Reply(self._extreme(shift))
        moves = {VK_LEFT: -1, VK_RIGHT: 1, VK_PAGE_UP: -PAGE, VK_PAGE_DOWN: PAGE,
                 VK_HOME: -self._count(), VK_END: self._count()}
        if vk in moves:
            return Reply(self._move(moves[vk], jump=vk in (VK_HOME, VK_END)))
        return Reply()

    # keys

    def _move(self, step: int, jump: bool) -> list[str]:
        target = min(max(self.index + step, 0), self._last())
        if target == self.index and not jump:
            return [_("Start") if step < 0 else _("Now")]
        self.index = target
        return [self._point()]

    def _extreme(self, lowest: bool) -> list[str]:
        st = charts_model.stats(self._current().series[self.series].values)
        if st is None:
            return [_("Grillo does not measure this chart")]
        self.index = st.minimum_at if lowest else st.maximum_at
        return [self._point()]

    def _change_series(self, step: int) -> list[str]:
        target = self.series + step
        if target < 0:
            return [_("First series")]
        if target >= len(self._current().series):
            return [_("Last series")] if self._current().series else self._enter()
        came_from_nothing = not self._has_data()
        self.series = target
        self.index = self._last() if came_from_nothing else min(self.index, self._last())
        if not self._has_data():
            return self._enter()
        return [f"{self._current().series[target].name}, {self._point()}"]

    def _tab(self, step: int) -> list[str]:
        target = self.chart + step
        if target < 0:
            return [_("First chart")]
        if target >= len(self.charts):
            return [_("Last chart")]
        self.chart, self.series = target, 0
        self.index = self._last()
        return self._enter()

    def _length(self, long: bool) -> list[str]:
        if long and self.long_charts is None:
            return [_("Only 60 seconds for this chart")]
        if long != self.long:
            self.long, self.series = long, min(self.series, max(len(self._current().series) - 1, 0))
            self.index = self._last()
        return self._enter()
