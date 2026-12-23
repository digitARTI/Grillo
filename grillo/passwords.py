# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The pictures of the screen that go to a model, with the password fields covered.

A field that hides what is typed still shows how long the password is, and some show the last character for a moment.
Which fields hold a password is asked to the program (UI Automation, the accessibility of macOS). A window that is
only pixels, like a remote one, has no fields to ask about: there nothing can be covered. If the program does not
answer, the picture is not taken (CannotTell).

Not on the reader's thread: the questions can take seconds."""

import logging
import sys
import time

from PIL import Image, ImageDraw

from . import ocr

log = logging.getLogger("grillo.passwords")

Box = tuple[int, int, int, int]
MARGIN = 2  # pixels around the field
# Seconds after the picture in which the fields are asked again. On the Mac Chrome says where a field is up to 0.21 s
# after it moved (WebKit 0.01, Firefox 0.03: measured). On Windows this was not measured: one question, as before.
LATE = 0.35 if sys.platform == "darwin" else 0.0
_COLOR = (90, 90, 90)
_PASSWORD, _OFFSCREEN, _RECT = 30019, 30022, 30001


class CannotTell(RuntimeError):
    """Where the passwords are could not be asked: no picture."""


def fields(hwnd: int) -> list[Box]:
    """The visible password fields of a window, in screen coordinates."""
    try:
        return _fields_mac(hwnd) if sys.platform == "darwin" else _fields_windows(hwnd)
    except Exception as e:
        log.warning("Cannot ask window %s for its password fields: %s", hwnd, type(e).__name__)
        raise CannotTell("the program did not say where its password fields are") from e


def _fields_windows(hwnd: int) -> list[Box]:
    from . import events

    uia = events.uia()
    cache = uia.CreateCacheRequest()
    cache.AddProperty(_RECT)
    wanted = uia.CreateAndCondition(uia.CreatePropertyCondition(_PASSWORD, True),
                                    uia.CreatePropertyCondition(_OFFSCREEN, False))
    found = uia.ElementFromHandle(hwnd).FindAllBuildCache(4, wanted, cache)  # 4 = descendants
    boxes = []
    for i in range(found.Length):
        r = found.GetElement(i).CachedBoundingRectangle
        boxes.append((r.left, r.top, r.right, r.bottom))
    return boxes


def _fields_mac(hwnd: int) -> list[Box]:
    from .mac import ax

    # Also those of the windows in front of it: the picture is of the screen, and they are in it.
    return [box for w in (hwnd, *ax.windows_over(hwnd)) for box in ax.secure_fields(w)]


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
    until LATE: a page that scrolls meanwhile has them in several places, and all are covered."""
    boxes = set(fields(hwnd))
    img = ocr.grab(rect).convert("RGB")
    end = time.monotonic() + LATE
    while True:
        now = time.monotonic()
        boxes.update(fields(hwnd))
        if now >= end:
            return cover(img, (rect[0], rect[1]), list(boxes))
        time.sleep(0.02)
