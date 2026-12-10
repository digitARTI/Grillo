# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What a key changed: watched fields read before and after, compared, and said.

Pure Python, no Windows: the reader gives each field a Source (a UI Automation reading) and
this module parses the times, finds what changed and waits for the values to settle.
"""

import re
from dataclasses import dataclass
from typing import Callable, Literal, Protocol

from .i18n import _, ngettext

SETTLE_STEP = 0.05  # seconds between two readings while waiting for the values to settle
SETTLE_MAX = 0.6  # seconds after the key: past this, nothing is said
_EPSILON = 1e-9  # float noise in sums of SETTLE_STEP and in seconds * 10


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


def _tenths(seconds: float) -> int:
    """Whole tenths of a second, cut (not rounded): 83.456 is 834."""
    return int(seconds * 10 + _EPSILON)


def _decimal(whole: int | str, tenths: int) -> str:
    # The decimal separator belongs to the language: "," in Italian, "." in English.
    return _("{whole}.{tenths}").format(whole=whole, tenths=tenths)


def say_time(seconds: float) -> str:
    """"1:23,4" (minutes:seconds,tenths); with hours "1:02:03,0"; under a minute "0:02,4"."""
    total, tenths = divmod(_tenths(seconds), 10)
    minutes, secs = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return _decimal(f"{hours}:{minutes:02d}:{secs:02d}", tenths)
    return _decimal(f"{minutes}:{secs:02d}", tenths)


def say_duration(seconds: float) -> str:
    """"2,4 seconds" with one decimal; from a minute up it is said as a time."""
    if seconds >= 60:
        return say_time(seconds)
    whole, tenths = divmod(_tenths(seconds), 10)
    # one second exactly is the only singular: the plural form is also right for 0,5 or 2,4
    n = 1 if (whole, tenths) == (1, 0) else 2
    return ngettext("{n} second", "{n} seconds", n).format(n=_decimal(whole, tenths))


Snapshot = dict[str, Value]


def snapshot(fields: list[Field]) -> Snapshot:
    """The current value of each field; those that cannot be read are left out."""
    result: Snapshot = {}
    for field in fields:
        raw = field.source.read()
        if raw is not None:
            result[field.key] = field.parse(raw)
    return result


def changed(before: Snapshot, after: Snapshot) -> list[str]:
    """Keys whose value differs, in the order of `after`. A field present on one side only counts."""
    keys = [key for key in after if before.get(key) != after[key]]
    return keys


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
        self._started = started
        self._last: Snapshot | None = None

    def step(self, now: Snapshot, t: float) -> Snapshot | None | Literal[False]:
        """The settled snapshot; None to keep reading; False to give up (past SETTLE_MAX)."""
        if now != self._before and now == self._last:
            return now
        self._last = now
        if t - self._started > SETTLE_MAX + _EPSILON:
            return False
        return None
