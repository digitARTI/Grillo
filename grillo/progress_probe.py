# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The thread that looks at the progress bars of the programs, so that the reader never waits for them.

One question at a time: while a program takes its time the next question is refused, not queued. What it finds goes to
`done` as the looks that progress.ProgressWatch reads.
"""

import logging
import queue
import threading
import time
from typing import Callable

from . import platform
from .platform import events
from .progress import Look

log = logging.getLogger("grillo.progress")

# TeraCopy has its own module (app_modules/teracopy.py); the bars of a page are not followed.
QUICK = 0.3   # seconds: a program that takes longer for its bar is not asked its texts too
SKIPPED = {"TeraCopy3", "Chrome_WidgetWin_1", "MozillaWindowClass"}


if platform.MAC:
    from .mac.progress import _alive, _class_name, _hidden, _hung, _title
else:
    import ctypes
    from ctypes import wintypes

    def _alive(hwnd: int) -> bool:
        return bool(ctypes.windll.user32.IsWindow(wintypes.HWND(hwnd)))

    def _hung(hwnd: int) -> bool:
        return bool(ctypes.windll.user32.IsHungAppWindow(wintypes.HWND(hwnd)))

    def _hidden(hwnd: int) -> bool:
        """Minimised, or on another virtual desktop: its bars count as out of the screen."""
        cloaked = wintypes.DWORD(0)
        ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(cloaked), 4)  # DWMWA_CLOAKED
        return bool(cloaked.value or ctypes.windll.user32.IsIconic(wintypes.HWND(hwnd)))

    def _class_name(hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(128)
        ctypes.windll.user32.GetClassNameW(wintypes.HWND(hwnd), buf, 128)
        return buf.value

    def _title(hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(256)
        ctypes.windll.user32.GetWindowTextW(wintypes.HWND(hwnd), buf, 256)
        return buf.value.strip()


class Probe:
    def __init__(self, done: Callable[[list[Look], dict | None, float], None]):
        """done(looks, focused element if it was asked, seconds taken), from the probe's own thread."""
        self._done = done
        self._jobs: queue.SimpleQueue = queue.SimpleQueue()
        self._busy = threading.Event()
        self._with_bars: set[int] = set()   # the windows that had a bar at the last look
        self._texts_read: set[int] = set()  # and those whose texts of before the end are known
        threading.Thread(target=self._run, name="grillo-progress-probe", daemon=True).start()

    def ask(self, windows: list[int], front: int, texts: bool, focus: bool) -> bool:
        """Looks at the windows; False, and nothing is queued, if the earlier look has not finished."""
        if self._busy.is_set():
            return False
        self._busy.set()
        self._jobs.put((list(windows), front, texts, focus))
        return True

    def close(self) -> None:
        self._jobs.put(None)

    def _run(self) -> None:
        while True:
            job = self._jobs.get()
            if job is None:
                return
            windows, front, texts, focus = job
            began, looks, focused = time.perf_counter(), [], None
            try:
                for hwnd in windows:
                    one = self._look(hwnd, hwnd == front, texts)
                    if one:
                        looks.append(one)
                if focus:
                    focused = events.focus_probed()
            except Exception:
                log.exception("Progress bars not read")
            self._busy.clear()
            self._done(looks, focused, time.perf_counter() - began)

    def _look(self, hwnd: int, front: bool, texts: bool) -> Look | None:
        had = hwnd in self._with_bars
        self._with_bars.discard(hwnd)
        if not _alive(hwnd):
            self._texts_read.discard(hwnd)
            return Look(hwnd, "", False, False, True)
        if _class_name(hwnd) in SKIPPED:
            return None
        began = time.perf_counter()
        bars = None if _hung(hwnd) else events.progress_bars(hwnd, hidden=_hidden(hwnd))
        quick = time.perf_counter() - began < QUICK
        if bars is None:
            if had:
                self._with_bars.add(hwnd)
            return Look(hwnd, _title(hwnd), front, True, False)
        if bars:
            self._with_bars.add(hwnd)
        # The first time, to know them; and at the end, when the window may say how it went.
        known = hwnd in self._texts_read
        ending = had and not bars or any(b.percent is not None and b.percent >= 100 for b in bars)
        found = ()
        if ending or quick and (texts or bars and not known):
            found = events.window_texts(hwnd)
            if bars:
                self._texts_read.add(hwnd)
            else:
                self._texts_read.discard(hwnd)
        return Look(hwnd, _title(hwnd), front, True, True, tuple(bars), found)
