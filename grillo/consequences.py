# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What a key changed: watched fields read before and after, compared, and said.

Pure Python, no Windows: the reader gives each field a Source (a UI Automation reading) and
this module parses the times, finds what changed and waits for the values to settle.
"""

import re
from dataclasses import dataclass
from typing import Callable, Collection, Literal, Protocol

from .i18n import _, ngettext

SETTLE_STEP = 0.05  # seconds between two readings while waiting for the values to settle
SETTLE_MAX = 0.6  # seconds after the key: past this, nothing is said
_EPSILON = 1e-9  # float noise in sums of SETTLE_STEP


class Source(Protocol):
    def read(self) -> str | None:
        """The current text of the field, or None if it cannot be found or read."""


@dataclass(frozen=True)
class Value:
    raw: str  # the text without the surrounding spaces
    seconds: float | None  # set when the text is a time we recognise


def text_value(raw: str) -> Value:
    return Value(" ".join(raw.split()), None)


_NUMBER = r"\d+(?:[.,]\d+)?"
_AUDACITY = re.compile(rf"(\d+)\s*h\s*(\d+)\s*m\s*({_NUMBER})\s*s")
_CLOCK = re.compile(rf"(?:(\d+):)?(\d+):({_NUMBER})")


def _float(text: str) -> float:
    return float(text.replace(",", "."))


def hms_value(raw: str) -> Value:
    """A time as "00 h 01 m 23.456 s", "01:23.456" or "1:02:03" (dot or comma decimals), else plain text."""
    value = text_value(raw)
    if match := _AUDACITY.fullmatch(value.raw):
        hours, minutes, seconds = int(match[1]), int(match[2]), _float(match[3])
    elif match := _CLOCK.fullmatch(value.raw):
        hours, minutes, seconds = int(match[1] or 0), int(match[2]), _float(match[3])
    else:
        return value
    return Value(value.raw, hours * 3600 + minutes * 60 + seconds)


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    source: Source
    parse: Callable[[str], Value] = text_value


def _units(seconds: float, digits: int) -> int:
    """Whole units of 10**-digits seconds, cut (not rounded): 83.456 is 834 tenths. Rounded first to a
    millionth, so that float noise (0.021 - 0.011 = 0.00999...) does not lose a unit."""
    return int(round(max(seconds, 0.0) * 10 ** digits, 6))


def _decimal(whole: int | str, fraction: str) -> str:
    # The decimal separator belongs to the language: "," in Italian, "." in English.
    return _("{whole}.{tenths}").format(whole=whole, tenths=fraction)


def say_time(seconds: float, digits: int = 1) -> str:
    """"1:23,4" (minutes:seconds,tenths); with hours "1:02:03,0"; under a minute "0:02,4". digits: the
    decimals (2 hundredths "0:00,01", 3 milliseconds "0:00,011")."""
    total, fraction = divmod(_units(seconds, digits), 10 ** digits)
    minutes, secs = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    decimals = f"{fraction:0{digits}d}"
    if hours:
        return _decimal(f"{hours}:{minutes:02d}:{secs:02d}", decimals)
    return _decimal(f"{minutes}:{secs:02d}", decimals)


def say_duration(seconds: float, digits: int = 1) -> str:
    """"2,4 seconds" with one decimal (or digits); from a minute up it is said as a time."""
    if seconds >= 60:
        return say_time(seconds, digits)
    whole, fraction = divmod(_units(seconds, digits), 10 ** digits)
    # one second exactly is the only singular: the plural form is also right for 0,5 or 2,4
    n = 1 if (whole, fraction) == (1, 0) else 2
    return ngettext("{n} second", "{n} seconds", n).format(n=_decimal(whole, f"{fraction:0{digits}d}"))


def digits_for(new: float, old: float | None = None) -> int:
    """The decimals that make new heard: 1 (tenths), unless in tenths it reads the same as old or a non-zero
    value reads as zero; then 2 (hundredths), and 3 (milliseconds) if hundredths are not enough either.
    An old equal to new is no reason for more decimals."""
    if old == new:
        old = None
    for digits in (1, 2):
        differs = old is None or _units(old, digits) != _units(new, digits)
        if differs and (_units(new, digits) or new <= 0):
            return digits
    return 3


Snapshot = dict[str, Value]


def snapshot(fields: list[Field]) -> Snapshot:
    """The current value of each field; those that cannot be read are left out. A source that has stalled (its
    program does not answer: `stalled` true after the reading) ends the snapshot: the fields after it are not read.
    begin(), if the first source has it, tells that a round of readings begins."""
    result: Snapshot = {}
    begin = getattr(fields[0].source, "begin", None) if fields else None
    if begin:
        begin()
    for field in fields:
        raw = field.source.read()
        if raw is not None:
            result[field.key] = field.parse(raw)
        if getattr(field.source, "stalled", False):
            break
    return result


def changed(before: Snapshot, after: Snapshot) -> list[str]:
    """Keys of `after` whose value differs from `before`, in the order of `after`; a key missing from `before`
    counts as changed. Keys only in `before` are not compared."""
    keys = [key for key in after if before.get(key) != after[key]]
    return keys


def unchanged(a: Snapshot, b: Snapshot, moving: Collection[str] = ()) -> bool:
    """True if the two snapshots are equal, without looking at the fields that move by themselves."""
    return all(a.get(key) == b.get(key) for key in (a.keys() | b.keys()) - set(moving))


def generic_phrase(fields: list[Field], before: Snapshot, after: Snapshot) -> str:
    """"label value" for each changed field, separated by ", "."""
    labels = {field.key: field.label for field in fields}
    parts = []
    for key in changed(before, after):
        value = after[key]
        said = say_time(value.seconds) if value.seconds is not None else value.raw
        parts.append(f"{labels.get(key, key)} {said}")
    return ", ".join(parts)


class Settler:
    """Waits for the fields to stop moving after a key: two equal readings in a row, different from before."""

    def __init__(self, before: Snapshot, started: float):
        self._before = before
        self.started = started  # the time the waits count from
        self._last: Snapshot | None = None

    def again(self, before: Snapshot, started: float) -> None:
        """Waits from here on: the program had not answered yet, or a field is no longer there."""
        self._before, self.started = before, started

    def step(self, now: Snapshot, t: float, moving: Collection[str] = ()) -> Snapshot | None | Literal[False]:
        """The settled snapshot; None to keep reading; False to give up (past SETTLE_MAX). moving: the fields that
        change by themselves (the position during playback), which are not waited for."""
        if not unchanged(now, self._before, moving) and self._last is not None and unchanged(now, self._last, moving):
            return now
        self._last = now
        if t - self.started > SETTLE_MAX + _EPSILON:
            return False
        return None
