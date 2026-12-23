# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The pictures of the screen that go to a model, with the password fields covered.

A field that hides what is typed still shows how long the password is, and some show the last character for a moment.
Which fields hold a password is asked to the program (UI Automation, the accessibility of macOS). A window that is
only pixels, like a remote one, has no fields to ask about: there nothing can be covered. If the program does not
answer, or the search did not see everything (page_wait.py), the picture is not taken (CannotTell).

Not on the reader's thread: the questions can take seconds."""

import logging
import sys
import time

from PIL import Image, ImageDraw

from . import ocr, page_wait, unexpected

log = logging.getLogger("grillo.passwords")

Box = tuple[int, int, int, int]
MARGIN = 2  # pixels around the field
_COLOR = (90, 90, 90)


class CannotTell(RuntimeError):
    """Where the passwords are could not be asked: no picture."""


def _system():
    if sys.platform == "darwin":
        from .mac import ax

        return ax
    from . import passwords_windows

    return passwords_windows


def fields(hwnd: int) -> list[Box]:
    """What must be covered in the picture of a window, in screen coordinates: its password fields and those of the
    windows in front of it, because the picture is of the screen. CannotTell if they may not be all."""
    try:
        return [*_system().secure_fields(hwnd), *_system().secure_over(hwnd)]
    except Exception as e:
        log.warning("Cannot ask window %s for its password fields: %s", hwnd, type(e).__name__)
        raise CannotTell("the program did not say where its password fields are") from e


def late(hwnd: int) -> float:
    """For how many seconds after the picture the fields are asked again: the programs say late where one has moved."""
    try:
        return page_wait.LATE_BROWSER if _system().browser_shown(hwnd) else page_wait.LATE
    except Exception:
        unexpected.note()
        return page_wait.LATE_BROWSER


def cover(img: Image.Image, at: tuple[int, int], boxes: list[Box]) -> Image.Image:
    """img, whose top left corner is at the point `at` of the screen, with the boxes painted over."""
    draw = ImageDraw.Draw(img)
    for x0, y0, x1, y1 in boxes:
        if x1 > x0 and y1 > y0:
            draw.rectangle((x0 - at[0] - MARGIN, y0 - at[1] - MARGIN, x1 - at[0] + MARGIN, y1 - at[1] + MARGIN),
                           fill=_COLOR)
    return img


def grab(rect: Box, hwnd: int) -> Image.Image:
    """The picture of an area of the window hwnd, with its password fields covered. They are asked before and after,
    for as long as the program can be late: a page that scrolls meanwhile has them in several places, and all are covered."""
    boxes = set(fields(hwnd))
    img = ocr.grab(rect).convert("RGB")
    end = time.monotonic() + late(hwnd)
    while True:
        now = time.monotonic()
        boxes.update(fields(hwnd))
        if now >= end:
            return cover(img, (rect[0], rect[1]), list(boxes))
        time.sleep(0.02)
