# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The windows with a progress bar on macOS, for progress_probe.py: the same questions as on Windows, asked to ax.py
with the window numbers of events.describe. The bars themselves are found by grillo/mac/events.py."""

import os

from .. import unexpected
from . import ax


def _alive(window: int) -> bool:
    """False only if the window is certainly gone: a program that does not answer is not one that has closed it."""
    try:
        return ax.answer(ax.element(window), "AXRole") is not None
    except ax.Hung:  # also the answer for a program that has ended
        return _running(ax.pid(window))


def _running(pid: int) -> bool:
    try:
        os.kill(pid, 0)  # no signal: it only tells whether the process is there
    except ProcessLookupError:
        return False
    except OSError:
        pass  # of another user: it is there
    return True


def _hung(window: int) -> bool:
    """macOS does not say it: events.progress_bars gives no answer."""
    return False


def _hidden(window: int) -> bool:
    try:
        return bool(ax.minimized(window))
    except Exception:
        unexpected.note()
        return False


def _class_name(window: int) -> str:
    """macOS has no window classes: the pages, whose bars are not followed, are left out in the search."""
    return ""


def _title(window: int) -> str:
    return ax.title(window).strip()
