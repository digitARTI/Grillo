# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""A chart read from a program (Task Manager's performance graphs) and the phrases that describe it.

Pure Python, no Windows imports. A Chart holds one or more Series; point 0 is the oldest, the last
point is "now". Values are in the base unit: bit/s, byte/s, GB or percent.
"""

import math
from dataclasses import dataclass

from grillo.i18n import _, current_language, ngettext

SPIKE_POINTS = 4  # at least this many points (more than 3) above mean + 2 standard deviations make a chart "spiky"
PEAK_THRESHOLD = 0.10  # a peak is said when it exceeds the mean of its point by this share of the series range
TREND_THRESHOLD = 0.10  # share of the series range the last third must move to be rising or falling


@dataclass
class Series:
    name: str
    unit: str | None  # "%", "bps", "B/s", "bytes/s", "/s", "GB" or None (value as a percentage of the height)
    values: list[float | None]
    maximum: float | None = None  # the full scale of the chart (100 for a percentage), not a value of the data
    peaks: list[float | None] | None = None  # per point, the highest value inside it (10 minutes view)


@dataclass
class Chart:
    title: str
    source: str  # "misurato" (measured by Grillo) or "pixel" (read from the drawing)
    approximate: bool
    seconds_per_point: float | None
    series: list[Series]


@dataclass
class Stats:
    minimum: float
    minimum_at: int
    maximum: float
    maximum_at: int
    mean: float
    last: float
    trend: str  # "rising", "falling", "stable" or "spiky"


def trend(values: list[float]) -> str:
    """The shape of the series: the least-squares slope over the last third of the points, times their
    number, against 10% of the range. Many points far above the mean make it "spiky"."""
    n = len(values)
    if n < 2:
        return "stable"
    low, high = min(values), max(values)
    if high - low == 0:
        return "stable"
    mean = sum(values) / n
    deviation = math.sqrt(sum((v - mean) ** 2 for v in values) / n)
    if sum(1 for v in values if v > mean + 2 * deviation) >= SPIKE_POINTS:
        return "spiky"
    tail = values[-max(2, n // 3):]
    m = len(tail)
    mean_x, mean_y = (m - 1) / 2, sum(tail) / m
    slope = (sum((i - mean_x) * (v - mean_y) for i, v in enumerate(tail))
             / sum((i - mean_x) ** 2 for i in range(m)))
    change = slope * m
    if change > TREND_THRESHOLD * (high - low):
        return "rising"
    if change < -TREND_THRESHOLD * (high - low):
        return "falling"
    return "stable"


def stats(values: list[float | None]) -> Stats | None:
    """Minimum, maximum (the most recent point when equal), mean, last value and shape; None without values."""
    present = [(i, v) for i, v in enumerate(values) if v is not None]
    if not present:
        return None
    numbers = [v for _i, v in present]
    low, high = min(numbers), max(numbers)
    return Stats(minimum=low, minimum_at=max(i for i, v in present if v == low),
                 maximum=high, maximum_at=max(i for i, v in present if v == high),
                 mean=sum(numbers) / len(numbers), last=numbers[-1], trend=trend(numbers))


def _round_half_up(x: float) -> int:
    return math.floor(x + 0.5)


def _rounded(x: float) -> float:
    """The number as shown: one decimal below 100, whole from 100 up (halves round up, as Task Manager does)."""
    r = math.floor(x * 10 + 0.5) / 10
    return float(_round_half_up(x)) if r >= 100 else r


def _number(x: float) -> str:
    """One decimal below 100 when not whole, otherwise whole; the decimal mark of the language."""
    r = _rounded(x)
    text = str(int(r)) if r == int(r) else f"{r:.1f}"
    return text.replace(".", ",") if current_language() == "it" else text


def _scaled(value: float, base: int, units: tuple[str, ...]) -> str:
    """The value in the first unit where its rounded number stays below `base` (so 999_999 bps is
    "1 Mbps", not "1000 Kbps"); the last unit takes whatever is left. `units` goes from small to big."""
    for step, name in enumerate(units):
        number = value / base ** step
        if step == len(units) - 1 or _rounded(number) < base:
            return f"{_number(number)} {name}"
    raise AssertionError("unreachable")


def format_value(value: float | None, unit: str | None) -> str:
    """The value with its unit, as Task Manager writes it."""
    if value is None:
        return _("no data")
    if unit == "%":
        return f"{_round_half_up(value)}%"
    if unit == "bps":
        if value < 1000:
            return "0 Kbps"  # like Task Manager: below 1 Kbps it says 0
        return _scaled(value / 1000, 1000, ("Kbps", "Mbps", "Gbps"))
    if unit == "B/s":
        return _scaled(value / 1024, 1024, ("KB/s", "MB/s", "GB/s"))
    if unit == "bytes/s":  # as Activity Monitor: thousands, not 1024
        return _scaled(value / 1000, 1000, ("KB/s", "MB/s", "GB/s"))
    if unit == "/s":
        return _("{n} per second").format(n=_number(value))
    if unit == "GB":
        return f"{_number(value)} GB"
    return _("{n} percent of the height").format(n=_number(value))


def _span(seconds: int) -> str:
    """"13 seconds", "9 minutes and 50 seconds"."""
    minutes, rest = divmod(seconds, 60)
    secs = ngettext("{n} second", "{n} seconds", rest).format(n=rest)
    if not minutes:
        return secs
    mins = ngettext("{n} minute", "{n} minutes", minutes).format(n=minutes)
    return mins if not rest else _("{minutes} and {seconds}").format(minutes=mins, seconds=secs)


def when(index: int, count: int, seconds_per_point: float | None) -> str:
    """Where a point is in time: "now", "minus 13 seconds", or "point 47 of 60" without a time scale."""
    if seconds_per_point is None:
        return _("point {i} of {n}").format(i=index + 1, n=count)
    seconds = round((count - 1 - index) * seconds_per_point)
    if seconds <= 0:
        return _("now")
    return _("minus {span}").format(span=_span(seconds))


def _ago(index: int, count: int, seconds_per_point: float | None) -> str:
    if seconds_per_point is None:
        return when(index, count, None)
    seconds = round((count - 1 - index) * seconds_per_point)
    return _("now") if seconds <= 0 else _("{span} ago").format(span=_span(seconds))


def _flat(s: Series, st: Stats) -> bool:
    """Minimum and maximum are said the same: for whoever listens the line is flat, whatever the decimals
    hidden by the rounding. With peaks (10 minutes view) they must be said the same too: a line of means
    can hide real bursts."""
    said = format_value(st.minimum, s.unit)
    if format_value(st.maximum, s.unit) != said:
        return False
    return all(format_value(p, s.unit) == said for p in (s.peaks or ()) if p is not None)


def point_phrase(chart: Chart, series: int, index: int) -> str:
    """"minus 1 second, 85%, maximum": the time, the value and whether it is the highest or lowest."""
    s = chart.series[series]
    parts = [when(index, len(s.values), chart.seconds_per_point), format_value(s.values[index], s.unit)]
    st = stats(s.values)
    if st and _flat(s, st):
        return ", ".join(parts)
    if st and st.maximum != st.minimum:
        if index == st.maximum_at:
            parts.append(_("maximum"))
        elif index == st.minimum_at:
            parts.append(_("minimum"))
    peak = s.peaks[index] if s.peaks is not None and index < len(s.peaks) else None
    value = s.values[index]
    if st and peak is not None and value is not None and peak > value \
            and peak - value >= PEAK_THRESHOLD * (st.maximum - st.minimum):
        parts.append(_("peak {value}").format(value=format_value(peak, s.unit)))
    return ", ".join(parts)


def _trend_name(name: str) -> str:
    return {"rising": _("rising"), "falling": _("falling"), "stable": _("steady"), "spiky": _("spiky")}[name]


def _duration(chart: Chart, count: int) -> str:
    if chart.seconds_per_point is None:
        return ngettext("last {n} point", "last {n} points", count).format(n=count)
    seconds = round(chart.seconds_per_point * count)
    if seconds >= 120:
        minutes = round(seconds / 60)
        return ngettext("last {n} minute", "last {n} minutes", minutes).format(n=minutes)
    return ngettext("last {n} second", "last {n} seconds", seconds).format(n=seconds)


def summary_phrase(chart: Chart, series: int) -> str:
    """What is said on entering the chart: title, period, where the numbers come from, now, extremes, shape."""
    s = chart.series[series]
    title = chart.title if len(chart.series) == 1 else f"{chart.title}, {s.name}"
    origin = (_("values read from the drawing, approximate") if chart.approximate
              else _("values measured by Grillo"))
    head = _("Chart {title}, {period}, {origin}.").format(title=title, period=_duration(chart, len(s.values)),
                                                         origin=origin)
    st = stats(s.values)
    if st is None:
        return f"{head} {_('no data')}"
    if _flat(s, st):
        return _("{head} Always {value}").format(head=head, value=format_value(st.last, s.unit))
    ago = _ago(st.maximum_at, len(s.values), chart.seconds_per_point)
    return _("{head} Now {now}, minimum {low}, maximum {high}, {ago}, {trend}").format(
        head=head, now=format_value(st.last, s.unit), low=format_value(st.minimum, s.unit),
        high=format_value(st.maximum, s.unit), ago=ago, trend=_trend_name(st.trend))


def stats_phrase(chart: Chart, series: int) -> str:
    """Now, minimum, maximum, mean and shape of the series, each minimum and maximum with its time."""
    s = chart.series[series]
    st = stats(s.values)
    if st is None:
        return _("no data")
    if _flat(s, st):
        return _("Always {value}.").format(value=format_value(st.last, s.unit))
    count = len(s.values)
    return _("Now {now}. Minimum {low}, {low_ago}. Maximum {high}, {high_ago}. Mean {mean}. {trend}.").format(
        now=format_value(st.last, s.unit), low=format_value(st.minimum, s.unit), low_ago=_ago(st.minimum_at, count, chart.seconds_per_point),
        high=format_value(st.maximum, s.unit), high_ago=_ago(st.maximum_at, count, chart.seconds_per_point),
        mean=format_value(st.mean, s.unit), trend=_trend_name(st.trend).capitalize())


def resample(values: list[float | None], factor: int) -> tuple[list[float | None], list[float | None]]:
    """Means and maxima of groups of `factor` values, counted from the end so the last group ends "now".
    An incomplete first group is dropped (unless it is all there is); None does not count in the mean."""
    if factor < 1:
        raise ValueError(f"factor must be at least 1, not {factor}")
    groups = []
    end = len(values)
    while end > 0:
        groups.append(values[max(0, end - factor):end])
        end -= factor
    groups.reverse()
    if len(groups) > 1 and len(groups[0]) < factor:
        groups.pop(0)
    means, maxima = [], []
    for group in groups:
        present = [v for v in group if v is not None]
        means.append(sum(present) / len(present) if present else None)
        maxima.append(max(present) if present else None)
    return means, maxima


def as_text(chart: Chart) -> str:
    """One line per point, tab separated, with a header of the series names (and a peak column for the
    series that have peaks)."""
    heads, count = [], max((len(s.values) for s in chart.series), default=0)
    for s in chart.series:
        heads.append(s.name)
        if s.peaks is not None:
            heads.append(f"{s.name} ({_('peak')})")
    lines = ["\t" + "\t".join(heads)]
    for i in range(count):
        cells = []
        for s in chart.series:
            cells.append(format_value(s.values[i] if i < len(s.values) else None, s.unit))
            if s.peaks is not None:
                cells.append(format_value(s.peaks[i] if i < len(s.peaks) else None, s.unit))
        lines.append("\t".join([when(i, count, chart.seconds_per_point)] + cells))
    return "\n".join(lines)
