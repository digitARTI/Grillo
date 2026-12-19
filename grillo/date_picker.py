# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The part of a classic date picker (SysDateTimePick32: the DateTimePicker of Windows Forms) the arrows are on.

Left and Right move between the day, the month and the year (or the hours and the minutes) of the picker, and Up and
Down change that part. UI Automation gives the whole date as the name, and nothing of the part: no event, no child,
no property. The control draws the part with the colour of the selection, and nothing else of it is told.

So the part is found as a sighted person finds it. The picker's picture is taken (one copy of its rectangle, from
the screen): the columns with the colour of the selection give where the part is, the columns that are not
background where the text is. The text is measured piece by piece (with the usual font of dialogs, stretched to the
width it has on the screen: the picker's own font belongs to its program), and the piece under the colour is the part. What kind of part it is (the day,
the month...) comes from the picker's date (DTM_GETSYSTEMTIME): the piece "03" is the month if the month is March.

Only on the threads that ask the programs (events._ask): the picker answers in a millisecond or two.
"""

from __future__ import annotations

import ctypes
import datetime
import logging
import re
import struct

from . import control_messages, unexpected
from .i18n import _
from .languages import profile

log = logging.getLogger("grillo.date_picker")

CLASS = "SysDateTimePick32"
DTM_GETSYSTEMTIME, GDT_VALID = 0x1001, 0
COLOR_WINDOW, COLOR_HIGHLIGHT, DEFAULT_GUI_FONT = 5, 13, 17
_SYSTEMTIME = struct.Struct("<8H")
_PIECES = re.compile(r"\w+")
# The kinds of part, in the order in which a number that could be two of them is given one: a date comes before its
# time ("05/03/26 09:05" when the minutes are 5 too: the first 05 is the day, the second the minutes).
DAY, MONTH, YEAR, WEEKDAY, HOUR, MINUTE, SECOND, AM_PM = "day", "month", "year", "weekday", "hour", "minute", \
    "second", "am_pm"
_NUMBERS = (YEAR, DAY, MONTH, HOUR, MINUTE, SECOND)


def is_date_picker(class_name) -> bool:
    """Whether a window's class is a date picker: the classic one, or the copy of Windows Forms."""
    name = str(class_name or "")
    return name == CLASS or f".{CLASS}." in name


def pieces(text: str) -> list[tuple[int, int, str]]:
    """The parts of the shown text, as (start, end, text): the words and the numbers, without what is between them."""
    return [(m.start(), m.end(), m.group()) for m in _PIECES.finditer(text)]


def _names(kind: str) -> dict[str, int]:
    """The names of the months or of the weekdays, full and short, of every language of Grillo: name -> number."""
    from .i18n import LANGUAGES

    out: dict[str, int] = {}
    for code in LANGUAGES:
        w = profile(code).dates
        full, short = (w.months, w.month_abbreviations) if kind == MONTH else (w.weekdays, w.weekday_abbreviations)
        out.update({name.lower(): i + (kind == MONTH) for i, name in enumerate(full)})
        out.update({name.lower(): n for name, n in short.items()})
    return out


def _candidates(piece: str, when: datetime.datetime) -> list[str]:
    """What a piece can be, given the picker's date."""
    if not piece.isdigit():
        word = piece.lower().rstrip(".")
        if _names(MONTH).get(word) == when.month:
            return [MONTH]
        if _names(WEEKDAY).get(word) == when.weekday():
            return [WEEKDAY]
        if word in ("am", "pm", "a", "p") or word.endswith("m") and len(word) <= 4:
            return [AM_PM]
        return []
    n, out = int(piece), []
    if n == when.year or (len(piece) == 2 and n == when.year % 100) or len(piece) == 4:
        out.append(YEAR)
    if n == when.day:
        out.append(DAY)
    if n == when.month:
        out.append(MONTH)
    if n == when.hour or (n == (when.hour % 12 or 12)):
        out.append(HOUR)
    if n == when.minute:
        out.append(MINUTE)
    if n == when.second:
        out.append(SECOND)
    return sorted(out, key=_NUMBERS.index)


_TIME = (HOUR, MINUTE, SECOND)


def kinds(text: str, when: datetime.datetime) -> list[str]:
    """The kind of each piece of the shown text, in order; "" where it is not known. A number next to a colon is a
    part of the time, one next to / . or - a part of the date. A kind already given is given again only if the piece
    can be nothing else."""
    used: set[str] = set()
    out = []
    for start, end, piece in pieces(text):
        possible = _candidates(piece, when)
        around = text[max(start - 1, 0):start] + text[end:end + 1]
        if ":" in around:
            possible = [k for k in possible if k in _TIME] or possible
        elif any(c in around for c in "/.-"):
            possible = [k for k in possible if k not in _TIME] or possible
        kind = next((k for k in possible if k not in used), possible[0] if possible else "")
        used.add(kind)
        out.append(kind)
    return out


def part_said(kind: str, piece: str, when: datetime.datetime, language: str | None = None) -> str:
    """How the part is said: "giorno 5", "marzo", "anno 2026", "ore 9", "minuti 5"."""
    w = profile(language).dates
    if kind == DAY:
        return _("day {day}").format(day=when.day)
    if kind == MONTH:
        return w.months[when.month - 1]
    if kind == YEAR:
        return _("year {year}").format(year=piece if len(piece) == 2 else when.year)
    if kind == WEEKDAY:
        return w.weekdays[when.weekday()]
    if kind == HOUR:
        return _("hour {hour}").format(hour=int(piece))
    if kind == MINUTE:
        return _("minutes {minute}").format(minute=when.minute)
    if kind == SECOND:
        return _("seconds {second}").format(second=when.second)
    return piece


def under_highlight(highlight: tuple[int, int], spans: list[tuple[float, float]]) -> int | None:
    """Which piece the selection colour covers: the one that overlaps it most. highlight: its first and last column in
    the picture; spans: where each piece is in the picture."""
    first, last = highlight
    best, most = None, 0.0
    for i, (start, end) in enumerate(spans):
        overlap = min(last + 1, end) - max(first, start)
        if overlap > most:
            best, most = i, overlap
    return best


def placed(measured: list[tuple[int, int]], text: tuple[int, int]) -> list[tuple[float, float]]:
    """Where the pieces are in the picture: measured with another font, from the start of the text, and stretched to
    where the text is drawn (its first and last column)."""
    total = measured[-1][1] if measured else 0
    if total <= 0:
        return []
    left, right = text
    scale = (right + 1 - left) / total
    return [(left + start * scale, left + end * scale) for start, end in measured]


HIGHLIGHT, INK = "h", "i"
GAP = 30   # empty columns after which what follows is not the text any more (the button that opens the calendar)
APART = 3  # empty columns that part two pieces drawn apart (the long date: "giovedì   5   marzo   2026")


def columns(pixels: bytes, width: int, height: int, highlight: int, background: int) -> list[str]:
    """What each column of a picture of 32 bits per pixel (blue, green, red, nothing) holds: HIGHLIGHT if a pixel has
    the colour of the selection, INK if one has any other colour than the background, "" if it is all background.
    The colours as Windows gives them (0x00BBGGRR)."""
    def bgr(colour: int) -> bytes:
        return bytes((colour >> 16 & 0xFF, colour >> 8 & 0xFF, colour & 0xFF))

    chosen, empty = bgr(highlight), bgr(background)
    out = []
    for x in range(width):
        seen = {pixels[4 * (y * width + x):4 * (y * width + x) + 3] for y in range(height)}
        out.append(HIGHLIGHT if chosen in seen else INK if seen - {empty} else "")
    return out


def highlight_columns(kinds_of_columns: list[str]) -> tuple[int, int] | None:
    """The first and last column with the colour of the selection; None if there is none."""
    found = [x for x, kind in enumerate(kinds_of_columns) if kind == HIGHLIGHT]
    return (found[0], found[-1]) if found else None


def text_columns(kinds_of_columns: list[str]) -> tuple[int, int] | None:
    """The first and last column of the shown text: from the first that is not empty to the last before GAP empty
    ones."""
    start = next((x for x, kind in enumerate(kinds_of_columns) if kind), None)
    if start is None:
        return None
    end, empty = start, 0
    for x in range(start, len(kinds_of_columns)):
        if kinds_of_columns[x]:
            end, empty = x, 0
        else:
            empty += 1
            if empty >= GAP:
                break
    return start, end


def blocks(kinds_of_columns: list[str], text: tuple[int, int]) -> list[tuple[int, int]]:
    """The groups of columns of the text with at least APART empty columns between them, as (first, last)."""
    out: list[tuple[int, int]] = []
    start, end = text
    empty = 0
    for x in range(start, end + 1):
        if not kinds_of_columns[x]:
            empty += 1
            continue
        if out and empty < APART:
            out[-1] = (out[-1][0], x)
        else:
            out.append((x, x))
        empty = 0
    return out


def where(kinds_of_columns: list[str], text: tuple[int, int], measured: list[tuple[int, int]]) -> list[tuple[float, float]]:
    """Where each piece is in the picture: the groups of columns, when the picker draws its pieces apart, one group
    each; otherwise the measured pieces stretched to the text (placed)."""
    apart = blocks(kinds_of_columns, text)
    if len(apart) == len(measured):
        return [(float(a), float(b + 1)) for a, b in apart]
    return placed(measured, text)


# --- Windows ----------------------------------------------------------------------------------------------------

_gdi_calls = None


def _gdi():
    """user32 and gdi32 with the types of the calls used here: handles are 64 bits wide."""
    global _gdi_calls
    if _gdi_calls is None:
        from ctypes import wintypes

        user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        handle = ctypes.c_void_p
        user32.GetDC.restype, user32.GetDC.argtypes = handle, (wintypes.HWND,)
        user32.ReleaseDC.argtypes = (wintypes.HWND, handle)
        user32.GetClientRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
        user32.ClientToScreen.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.POINT))
        user32.GetSysColor.restype, user32.GetSysColor.argtypes = wintypes.DWORD, (ctypes.c_int,)
        gdi32.CreateCompatibleDC.restype, gdi32.CreateCompatibleDC.argtypes = handle, (handle,)
        gdi32.CreateCompatibleBitmap.restype = handle
        gdi32.CreateCompatibleBitmap.argtypes = (handle, ctypes.c_int, ctypes.c_int)
        gdi32.SelectObject.restype, gdi32.SelectObject.argtypes = handle, (handle, handle)
        gdi32.BitBlt.argtypes = (handle, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, handle, ctypes.c_int,
                                 ctypes.c_int, wintypes.DWORD)
        gdi32.GetDIBits.argtypes = (handle, handle, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p,
                                    wintypes.UINT)
        gdi32.DeleteObject.argtypes = gdi32.DeleteDC.argtypes = (handle,)
        gdi32.GetStockObject.restype, gdi32.GetStockObject.argtypes = handle, (ctypes.c_int,)
        gdi32.GetTextExtentPoint32W.argtypes = (handle, ctypes.c_wchar_p, ctypes.c_int, ctypes.POINTER(wintypes.SIZE))
        _gdi_calls = (user32, gdi32)
    return _gdi_calls


def _picture(hwnd: int) -> tuple[bytes, int, int] | None:
    """The picture of the inside of the window, from the screen, with its width and height. None if it cannot be
    taken."""
    from ctypes import wintypes

    user32, gdi32 = _gdi()
    inside = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(inside)):
        return None
    width, height = inside.right, inside.bottom
    if not (0 < width <= 2000 and 0 < height <= 200):
        return None
    corner = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(corner))
    screen = user32.GetDC(None)
    if not screen:
        return None
    memory = gdi32.CreateCompatibleDC(screen)
    bitmap = gdi32.CreateCompatibleBitmap(screen, width, height)
    try:
        old = gdi32.SelectObject(memory, bitmap)
        gdi32.BitBlt(memory, 0, 0, width, height, screen, corner.x, corner.y, 0x00CC0020)  # SRCCOPY
        gdi32.SelectObject(memory, old)
        header = struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0)  # BITMAPINFOHEADER, top down
        info = ctypes.create_string_buffer(header, 44)
        pixels = ctypes.create_string_buffer(width * height * 4)
        if not gdi32.GetDIBits(memory, bitmap, 0, height, pixels, info, 0):  # DIB_RGB_COLORS
            return None
        return pixels.raw, width, height
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        user32.ReleaseDC(None, screen)


def _measured(text: str, found: list[tuple[int, int, str]]) -> list[tuple[int, int]]:
    """Where each piece is, in pixels from the start of the text, measured with the usual font of dialogs. The picker's
    own font is of its program: another process cannot use it. The widths are stretched afterwards (placed)."""
    from ctypes import wintypes

    _user32, gdi32 = _gdi()
    dc = gdi32.CreateCompatibleDC(None)
    try:
        gdi32.SelectObject(dc, gdi32.GetStockObject(DEFAULT_GUI_FONT))
        size = wintypes.SIZE()

        def width(upto: int) -> int:
            if not upto:
                return 0
            if not gdi32.GetTextExtentPoint32W(dc, text[:upto], upto, ctypes.byref(size)):
                raise OSError("the text cannot be measured")
            return size.cx

        return [(width(start), width(end)) for start, end, _piece in found]
    finally:
        gdi32.DeleteDC(dc)


def _when(control: control_messages.Control) -> datetime.datetime | None:
    answer, raw = control.answer_in_memory(DTM_GETSYSTEMTIME, _SYSTEMTIME.size)
    if answer != GDT_VALID or len(raw) < _SYSTEMTIME.size:
        return None  # no date: the picker's box is not ticked
    year, month, _weekday, day, hour, minute, second, _ms = _SYSTEMTIME.unpack(raw[:_SYSTEMTIME.size])
    try:
        return datetime.datetime(year, month, day, hour, minute, second)
    except ValueError:
        return None


def part(hwnd: int, text: str) -> str:
    """The part of the picker of window hwnd that has the selection colour, as it is said; "" if it cannot be told.
    text: the date as the picker shows it (its name in UI Automation)."""
    found = pieces(text)
    if not found:
        return ""
    try:
        picture = _picture(hwnd)
        if picture is None:
            return ""
        user32 = _gdi()[0]
        seen = columns(*picture, user32.GetSysColor(COLOR_HIGHLIGHT), user32.GetSysColor(COLOR_WINDOW))
        highlight, shown = highlight_columns(seen), text_columns(seen)
        if highlight is None or shown is None:
            return ""  # no part chosen: the picker does not have the focus, or its box is not ticked
        which = under_highlight(highlight, where(seen, shown, _measured(text, found)))
        try:
            when = _when(control_messages.Control(hwnd))
        except OSError as e:  # a program run as administrator cannot be opened: the piece as it is shown
            log.debug("Date picker date not asked: %s", e)
            when = None
    except OSError as e:
        log.debug("Date picker part not found: %s", e)
        return ""
    except Exception:
        unexpected.note()
        return ""
    if which is None:
        return ""
    piece = found[which][2]
    if when is None:
        return piece
    return part_said(kinds(text, when)[which], piece, when)
