# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The day chosen in a classic month calendar (SysMonthCal32: the MonthCalendar of Windows Forms), asked to the control.

UI Automation gives the control as a pane with no name, no value and nothing inside: the arrows move the chosen day
in silence. The control says it through its messages, MCM_GETCURSEL (one day) and MCM_GETSELRANGE (the calendars where
several days can be chosen, as the MonthCalendar of Windows Forms). Both write the answer into memory that must be in
the program's own process: Windows does not carry it across for these messages, as it does for the texts of an Edit.
So a little memory is lent inside the program (control_messages).
"""

from __future__ import annotations

import datetime
import logging
import struct

from . import control_messages, dates, unexpected

log = logging.getLogger("grillo.month_calendar")

CLASS = "SysMonthCal32"
MCM_FIRST = 0x1000
MCM_GETCURSEL, MCM_GETSELRANGE, MCM_GETCURRENTVIEW = MCM_FIRST + 1, MCM_FIRST + 5, MCM_FIRST + 22
MCS_MULTISELECT = 0x2
MONTH_VIEW = 0          # MCMV_MONTH: the days are shown, and the arrows move the chosen one
_SYSTEMTIME = struct.Struct("<8H")   # year, month, weekday, day, hour, minute, second, milliseconds


def is_month_calendar(class_name) -> bool:
    """Whether a window's class is a month calendar: the classic one, or the copy of Windows Forms
    (WindowsForms10.SysMonthCal32.app.0.…)."""
    name = str(class_name or "")
    return name == CLASS or f".{CLASS}." in name


def day_of(raw: bytes) -> datetime.date | None:
    """The date in a SYSTEMTIME as the control wrote it; None if it is not a date."""
    if len(raw) < _SYSTEMTIME.size:
        return None
    year, month, _weekday, day = _SYSTEMTIME.unpack_from(raw)[:4]
    try:
        return datetime.date(year, month, day)
    except ValueError:
        return None


def chosen_from(raw: bytes, several: bool) -> tuple[datetime.date, datetime.date] | None:
    """The first and the last day chosen, from the control's answer: one SYSTEMTIME, or two for several days."""
    first = day_of(raw)
    if first is None:
        return None
    last = day_of(raw[_SYSTEMTIME.size:]) if several else first
    return (first, last) if last is not None and last >= first else (first, first)


def said(chosen: tuple[datetime.date, datetime.date] | None, language: str | None = None) -> str:
    """The chosen day, or days, as they are said: "giovedì 5 marzo 2026". Empty if there is none."""
    return dates.said_range(*chosen, language=language) if chosen else ""


def chosen(hwnd: int) -> tuple[datetime.date, datetime.date] | None:
    """The first and last day chosen in the calendar of window hwnd, while it shows the days. None if it does not show
    them (the months of a year, the years), if it does not answer in time, or if it cannot be asked."""
    try:
        control = control_messages.Control(hwnd)
        if control.send(MCM_GETCURRENTVIEW) != MONTH_VIEW:
            return None  # the arrows move among months or years there, not the chosen day
        several = bool(control.style() & MCS_MULTISELECT)
        ok, raw = control.answer_in_memory(MCM_GETSELRANGE if several else MCM_GETCURSEL,
                                           _SYSTEMTIME.size * (2 if several else 1))
    except OSError as e:
        log.debug("Month calendar not asked: %s", e)
        return None
    except Exception:
        unexpected.note()
        return None
    return chosen_from(raw, several) if ok and raw else None
