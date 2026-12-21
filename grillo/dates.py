# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Dates and times said well: "lun 18/12/26 10:30" becomes, in Italian, "lunedì 18 dicembre 26, ore 10 e 30".

Piper does not read numbers as dates: it said "12/03/24" as "dodici barra zero tre barra ventiquattro", "10.30" as
"dieci punto trenta", "1° gennaio" as "uno gradi gennaio", "dic" as a word, and a date and its time one after the
other without a pause. Here they are rewritten before the voice gets them; the Windows and Apple voices get the
same text, so every voice says a date the same way.

What is a date or a time:
- three numbers with the same separator, / . or -, in the order of the language (day first in Italian, month first
  in English), the year of two or four digits; with the dot only 12.03.24, 1.02.24 or 3.12.2024, not 3.12.10 (a
  version); with spaces around or between the numbers (10 / 02 / 2026, 10 02 2026) only with a year of four digits;
- the year first: 2024-03-12, 2024/03/12, and with the time 2024-03-12T15:45:02;
- a day and a month in words, the month full or short (18 dic 2026, 18-dic-2026, 1° gennaio, Dec 18, 2026). A short
  month without the year only with a dot, a weekday or a time ("2 set" can be two sets of tennis);
- two numbers, 15/03 or 1/03, only with a leading zero or a weekday ("10/10" is a mark); 03/2024, month and year;
- a time h:mm or h:mm:ss, 10h30, with AM or PM; 10.30 only after a word that announces a time (ore, alle) or after a
  date, because elsewhere it is a number.
A weekday in front, even short, is said whole. A date followed by its time gets a pause between them (the
"at" of the language), so that they are heard as two things. Two dates or two times joined by a hyphen are a range.
What does not make a valid date (32/13/24) stays as it is.
"""

import datetime
import re
from functools import lru_cache

from .languages import DateWords, profile


def _names(words) -> str:
    return "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))


# Also the hyphens and slashes of typography: ‐ ‑ – − ⁄ ∕
_SEPARATORS = r"/.\-\u2010\u2011\u2013\u2212\u2044\u2215"


@lru_cache(maxsize=4)
def _pattern(language: str) -> re.Pattern:
    w = profile(language).dates
    weekdays = _names([*w.weekdays, *w.weekday_abbreviations])
    months = _names([*w.months, *w.month_abbreviations])
    time_words = _names(w.time_words)
    am_pm = r"(?:[AaPp]\.?\s?[Mm]\.?)(?!\w)"
    month_first = rf"""
      | (?P<um>(?i:{months}))(?P<udot>\.)?\s+(?P<ud>\d{{1,2}})(?:st|nd|rd|th)?(?!\d)(?:,?\s+(?P<uy>\d{{4}}))?""" \
        if w.order == "mdy" else ""
    return re.compile(rf"""
    (?<![\w./+±])(?<!\d:)(?<![^\W\d_][-−])   # not in 1.2.3, nor an offset: UTC+01:00, GMT-05:00
    (?:
      (?:(?P<wd>(?i:{weekdays}))\.?,?\s+)?
      (?:
          (?P<iy>\d{{4}})(?P<isep>[-/.])(?P<im>\d{{1,2}})(?P=isep)(?P<id>\d{{1,2}})(?!\d)
        | (?P<n1>\d{{1,2}})(?P<nsep>[/.-])(?P<n2>\d{{1,2}})(?P=nsep)(?P<n3>\d{{4}}|\d{{2}})(?!\d)
        | (?<!\d[ ])(?P<s1_>\d{{1,2}})[ ]?(?P<ssep>[{_SEPARATORS}])[ ]?(?P<s2_>\d{{1,2}})[ ]?(?P=ssep)[ ]?(?P<s3_>\d{{4}})(?!\d)
        | (?<!\d[ ])(?P<w1>\d{{2}})[ ](?P<w2>\d{{2}})[ ](?P<w3>(?:19|20)\d{{2}})(?![ ]?\d)
        | (?P<td>\d{{1,2}})(?:°|º)?(?:\s+|-)(?P<tm>(?i:{months}))(?P<tdot>\.)?(?!\w)
            (?:(?:\s+|-)(?P<ty>\d{{4}}|'\d{{2}})(?!\d))?
        {month_first}
        | (?P<my_m>\d{{1,2}})/(?P<my_y>\d{{4}})(?!\d)
        | (?P<p1>\d{{2}}|\d(?=/0))/(?P<p2>\d{{2}})(?!\d)
      )
      (?:
        (?P<join>,?\s+(?:(?i:{time_words})\s+)?|T|\s*[-–]\s*)
        (?P<h1>\d{{1,2}})(?P<s1>[:.h])(?P<m1>\d{{2}})(?:(?P=s1)(?P<sec1>\d{{2}}))?(?!\d)(?:\s?(?P<ap1>{am_pm}))?
      )?
    | (?:(?P<tw>(?i:{time_words}))\s+)?
      (?P<h2>\d{{1,2}})(?P<s2>[:.h])(?P<m2>\d{{2}})(?:(?P=s2)(?P<sec2>\d{{2}}))?(?!\d)(?:\s?(?P<ap2>{am_pm}))?
    )
    (?![\w/])(?![.,:]\d)
    """, re.X)


def _valid(year: int, month: int, day: int) -> bool:
    try:
        datetime.date(year, month, day)
    except ValueError:
        return False
    return True


def _full_year(year: str) -> int:
    year = year.lstrip("'")
    return int(year) if len(year) == 4 else 2000 + int(year)


def _day(day: int, w: DateWords) -> str:
    return w.first_day if day == 1 and w.first_day else str(day)


def _month(name: str, w: DateWords) -> int | None:
    name = name.lower()
    full = [m.lower() for m in w.months]
    return full.index(name) + 1 if name in full else w.month_abbreviations.get(name)


def _date(m: re.Match, w: DateWords) -> str | None:
    """The date of the match in words, without the weekday and the time; None if it is not a date."""
    year = None
    if m["iy"]:
        day, month, year = int(m["id"]), int(m["im"]), m["iy"]
    elif m["n1"]:
        a, b, year = m["n1"], m["n2"], m["n3"]
        if m["nsep"] == "." and len(year) != 4 and (len(a) != 2 or len(b) != 2) and "0" not in (a[0], b[0]):
            return None  # 3.12.10 is a version
        day, month = (int(a), int(b)) if w.order == "dmy" else (int(b), int(a))
    elif m["s1_"] or m["w1"]:
        a, b, year = (m["s1_"], m["s2_"], m["s3_"]) if m["s1_"] else (m["w1"], m["w2"], m["w3"])
        day, month = (int(a), int(b)) if w.order == "dmy" else (int(b), int(a))
    elif m["tm"]:
        day, month, year = int(m["td"]), _month(m["tm"], w), m["ty"]
        if not year and not (m["tdot"] or m["wd"] or m["h1"]) and m["tm"].lower() in w.month_abbreviations:
            return None  # "2 set": two sets of tennis
    elif m.groupdict().get("um"):
        day, month, year = int(m["ud"]), _month(m["um"], w), m["uy"]
        if not year and not (m["udot"] or m["wd"] or m["h1"]) and m["um"].lower() in w.month_abbreviations:
            return None
    elif m["my_m"]:
        month, year = int(m["my_m"]), m["my_y"]
        if not 1 <= month <= 12 or m["wd"]:
            return None
        return w.month_year.format(month=w.months[month - 1], year=int(year))
    else:
        a, b = m["p1"], m["p2"]
        if not (m["wd"] or m["h1"] or a[0] == "0" or b[0] == "0"):
            return None  # 10/10 is a mark
        day, month = (int(a), int(b)) if w.order == "dmy" else (int(b), int(a))
    if not month or not _valid(_full_year(year) if year else 2000, month, day):
        return None
    if year:
        return w.date.format(day=_day(day, w), month=w.months[month - 1], year=year.lstrip("'")
                             if len(year.lstrip("'")) == 2 else int(year))
    return w.date_no_year.format(day=_day(day, w), month=w.months[month - 1])


def _time(hour: str, minute: str, second: str | None, am_pm: str | None, w: DateWords) -> str | None:
    h, m, s = int(hour), int(minute), int(second) if second else None
    if m > 59 or (s is not None and s > 59):
        return None
    if am_pm:
        if not 1 <= h <= 12:
            return None
        pm = am_pm.lower().startswith("p")
        if w.am_pm:
            suffix = " PM" if pm else " AM"
            return f"{h}:{m:02d}" + (f":{s:02d}" if s is not None else "") + suffix
        h = h % 12 + (12 if pm else 0)
    elif h > 24 or (h == 24 and (m or s)):
        return None
    said = w.time_exact.format(hour=h) if m == 0 and s is None else w.time.format(hour=h, minute=m)
    return said + (w.seconds.format(second=s) if s is not None else "")


def _said(m: re.Match, w: DateWords) -> tuple[str, str] | None:
    """The match in words and what it is: "date", "time", "datetime" or "announced" (a time after a word such as
    "alle"); None: it stays as written."""
    if m["h2"]:
        if m["s2"] == "." and not m["tw"]:
            return None  # 10.30 alone is a number
        said = _time(m["h2"], m["m2"], m["sec2"], m["ap2"], w)
        if said is None:
            return None
        if m["tw"]:
            word = w.time_words[0] if m["tw"].lower() == "h" else m["tw"]
            return f"{word} {said}", "announced"
        return said, "time"
    date = _date(m, w)
    if date is None:
        return None
    if m["wd"]:
        name = m["wd"].lower()
        full = [d.lower() for d in w.weekdays]
        day = full.index(name) if name in full else w.weekday_abbreviations[name]
        date = f"{w.weekdays[day]} {date}"
    if m["h1"]:
        time = _time(m["h1"], m["m1"], m["sec1"], m["ap1"], w)
        if time is None:
            return None
        return date + w.at + time, "datetime"
    return date, "date"


# Windows writes its dates with invisible marks of the text direction between the numbers (File Explorer: "\u200e05/
# \u200e03/\u200e2026 \u200f\u200e09:05"): they are not heard, and without them the date is recognized.
_DIRECTION_MARKS = dict.fromkeys(map(ord, "\u200e\u200f\u061c\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"))
_RANGE = re.compile(r"\s*[-–]\s*")


def normalize(text: str, language: str | None = None) -> str:
    """The text with dates and times written in words; the rest does not change. In Grillo's language, or in the
    one given ("it", "en")."""
    if not any(c.isdigit() for c in text):
        return text
    text = text.translate(_DIRECTION_MARKS)
    w = profile(language).dates
    out, at, before = [], 0, ""  # before: what the previous match was, if it ends where the next one could join it
    for m in _pattern(profile(language).code).finditer(text):
        said = _said(m, w)
        if said is None:
            continue
        gap, (words, kind) = text[at:m.start()], said
        joined = before and _RANGE.fullmatch(gap)
        if joined and (before, kind) in (("date", "date"), ("time", "time"), ("date", "datetime")):
            # 10:00-12:00; 05/03-12/03/2026, 10:00 (then a time can still end that range: "-12:30")
            out[-1], kind = w.range.format(start=out[-1], end=words), "datetime" if kind == "datetime" else "range"
        elif joined and before in ("datetime", "announced") and kind == "time":
            out[-1], kind = f"{out[-1]} {w.until} {words}", "range"            # dalle 10:00-12:00
        else:
            out += [gap, words]
        at, before = m.end(), kind
    if not out:
        return text
    return "".join(out) + text[at:]


def said_date(day: datetime.date, language: str | None = None, weekday: bool = True) -> str:
    """A date the program gives as numbers (a calendar's chosen day), in words: "giovedì 5 marzo 2026"."""
    w = profile(language).dates
    said = w.date.format(day=_day(day.day, w), month=w.months[day.month - 1], year=day.year)
    return f"{w.weekdays[day.weekday()]} {said}" if weekday else said


def said_range(start: datetime.date, end: datetime.date, language: str | None = None) -> str:
    """Two dates chosen together (a calendar where several days are chosen): one if they are the same day."""
    if start == end:
        return said_date(start, language)
    return profile(language).dates.range.format(start=said_date(start, language), end=said_date(end, language))
