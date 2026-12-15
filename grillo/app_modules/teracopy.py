# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The TeraCopy module: it says when a copy ends, stops or stands still, even with another window in front.

TeraCopy draws its progress window itself: nothing in it reaches UI Automation, not even "Paused". Only the
window title says where the copy is: «54,0% done (1,0 GB/s) - TeraCopy». When the copy ends the percentage
leaves the title («TeraCopy 4») and the window shows how it went in a classic label («Copio: completato»,
in the language of TeraCopy), which is what is said; when it is paused, or waits for an answer, the percentage stays still and the
speed drops to «0 B/s». The reader asks `watch` about once a second; the part that reads the titles
(`CopyWatch`) runs without Windows.
"""

import re
from dataclasses import dataclass, field
from typing import Callable

from ..i18n import _
from . import Module

WINDOW_CLASS = "TeraCopy3"
DIALOG_CLASS = "#32770"
PROGRESS = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*%")
STILL = re.compile(r"\(\s*0(?:[.,]0+)?\s*[KMGT]?B/s\s*\)")
STILL_AFTER = 3.0   # seconds standing still before it is said
STATUS = re.compile(r"^[^\d:\\]+: [^\d\\]+$")  # «Copio: completato», not «Free: 53,9 GB» nor a folder


def progress(title: str) -> float | None:
    """The percentage in a TeraCopy title, or None if the title has none (no copy running)."""
    m = PROGRESS.match(title or "")
    return float(m.group(1).replace(",", ".")) if m else None


def say_percent(value: float) -> str:
    return _("{percent} percent").format(percent=int(value))


@dataclass
class _Copy:
    percent: float
    since: float                 # when the percentage last moved
    moved: bool = False          # the copy has really started (a percentage above zero, or speed)
    still_said: bool = False


@dataclass
class CopyWatch:
    """The copies seen, by window: from their titles over time it tells what to say."""

    copies: dict[int, _Copy] = field(default_factory=dict)

    def look(self, titles: dict[int, str], asking: set[int], now: float,
             status: Callable[[int], str] = lambda hwnd: "") -> list[str]:
        """titles: the visible TeraCopy windows and their title; asking: those with a question open (a dialog of
        theirs is up: the copy waits for the answer, and the question is said by the focus); status(hwnd): how the
        copy went, as the window writes it once it is over (empty if it does not)."""
        out = []
        for hwnd, title in titles.items():
            p = progress(title)
            c = self.copies.get(hwnd)
            if p is None:
                if c is not None and c.moved:
                    how = status(hwnd)
                    out.append(_("TeraCopy: {status}").format(status=how) if how else _("Copy over"))
                self.copies.pop(hwnd, None)
                continue
            still = bool(STILL.search(title))
            if c is None:
                self.copies[hwnd] = _Copy(p, now, moved=p > 0 or not still)
                continue
            if p != c.percent or not still:
                if c.still_said:
                    out.append(_("Copy resumed"))
                c.percent, c.since, c.still_said = p, now, False
                c.moved = c.moved or p > 0 or not still
            elif (c.moved and not c.still_said and hwnd not in asking and now - c.since >= STILL_AFTER):
                c.still_said = True
                out.append(_("Copy standing still at {percent}").format(percent=say_percent(p)))
        for hwnd in [h for h in self.copies if h not in titles]:
            c = self.copies.pop(hwnd)
            if c.moved:
                out.append(_("TeraCopy closed"))  # the window closed: at the end of the copy, or stopped
        return out


class TeraCopyModule(Module):
    name = "teracopy"
    programs = frozenset({"teracopy"})

    def __init__(self, reader):
        super().__init__(reader)
        self.copies = CopyWatch()

    def watch(self, now: float) -> list[str]:
        titles, asking = _windows()
        if not titles and not self.copies.copies:
            return []
        return self.copies.look(titles, asking, now, _status)


def _windows() -> tuple[dict[int, str], set[int]]:
    """The visible TeraCopy windows with their titles, and those of them that have a question open."""
    import ctypes
    from ctypes import wintypes

    u = ctypes.windll.user32
    titles: dict[int, str] = {}
    dialogs: set[int] = set()
    buf, cls = ctypes.create_unicode_buffer(512), ctypes.create_unicode_buffer(64)
    h = u.FindWindowExW(None, None, WINDOW_CLASS, None)
    while h:
        if u.IsWindowVisible(h) and u.GetWindowTextW(h, buf, 512):
            titles[int(h)] = buf.value
        h = u.FindWindowExW(None, h, WINDOW_CLASS, None)
    if titles:
        pids = {}
        for hwnd in titles:
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            pids[pid.value] = hwnd
        d = u.FindWindowExW(None, None, DIALOG_CLASS, None)
        while d:
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(d, ctypes.byref(pid))
            if pid.value in pids and u.IsWindowVisible(d) and u.GetClassNameW(d, cls, 64):
                dialogs.add(pids[pid.value])
            d = u.FindWindowExW(None, d, DIALOG_CLASS, None)
    return titles, dialogs


def _status(hwnd: int) -> str:
    """How the copy went, from the window's visible classic labels («Copio: completato»), or ""."""
    import ctypes
    from ctypes import wintypes

    u = ctypes.windll.user32
    found: list[str] = []
    buf, cls = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(32)

    def one(h, _):
        if u.IsWindowVisible(h) and u.GetClassNameW(h, cls, 32) and cls.value == "Static" \
                and u.GetWindowTextW(h, buf, 256):
            text = " ".join(buf.value.split())
            if STATUS.match(text):
                found.append(text)
                return False
        return True

    u.EnumChildWindows(hwnd, ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(one), 0)
    return found[0] if found else ""
