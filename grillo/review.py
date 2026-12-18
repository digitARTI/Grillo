# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Screen review: the windows that UI Automation cannot see into, made navigable.

An app in a remote session, a Java program without Access Bridge or one drawn by hand for the
reader are only pixels: "Read window" reads their texts in a row, but you cannot stop on
one and click it. Here the texts (OCR) and the elements without text (detect.py: icons, boxes, empty
fields) become a list in reading order, which the reader scrolls with the arrows and clicks with the
mouse with Enter.

All local and without a model: half a second, a second per screen. It is the base on which the next
step of the plan puts the roles and the names given by the vision.
"""

import ctypes
import logging
import sys
import time
from ctypes import wintypes
from dataclasses import dataclass

from . import command_gate
from .i18n import _, pgettext

log = logging.getLogger("grillo.review")

WINDOWS = sys.platform == "win32"

# On macOS these Windows libraries do not exist: the functions that use them are not called there.
user32 = ctypes.WinDLL("user32", use_last_error=True) if WINDOWS else None
if WINDOWS:
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND

ICON_MAX = 64  # an element without text larger than this is a frame (field, area), not an icon
# A drawn rectangle of these sizes (pixels) is a field or a button; larger is a panel.
RECT_MIN_W, RECT_MAX_W, RECT_MIN_H, RECT_MAX_H = 30, 900, 16, 80
RECT_JUMP = 20  # color jump (0-255) that makes an edge for rectangles
# Words on the same line farther apart than this many heights are different elements. OCR uses 1.2: here
# less, because the items of a menu or a bar ("File Edit View") must be reached one
# by one (GroundCUA, development part: 91.5% of the elements found with 1.2, 94.4% with 0.6).
GAP = 0.6
MAX_CROPS = 60  # extra OCR readings, on crops, per screen (each a few hundredths of a second)


@dataclass
class Element:
    text: str                           # empty for icons and frames
    kind: str                            # "scritta" (text), "icona" (icon) or "riquadro" (frame)
    rect: tuple[int, int, int, int]      # on the screen, in real pixels
    role: str = ""                      # button, field, checkbox... (roles.py), empty if uncertain
    state: str = ""                      # for checkboxes and options: selected, not selected...
    frame: tuple | None = None         # the drawn rectangle that contains the text, if there is one

    @property
    def center(self) -> tuple[int, int]:
        return (self.rect[0] + self.rect[2]) // 2, (self.rect[1] + self.rect[3]) // 2


def _inside(rect, boxes) -> bool:
    cx, cy = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
    return any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in boxes)


def zone(rect: tuple[int, int, int, int], window: tuple[int, int, int, int]) -> str:
    """Where an element is in the window, in words: "top left", "center"."""
    x = ((rect[0] + rect[2]) / 2 - window[0]) / max(1, window[2] - window[0])
    y = ((rect[1] + rect[3]) / 2 - window[1]) / max(1, window[3] - window[1])
    row = 0 if y < 0.2 else 2 if y > 0.8 else 1
    column = 0 if x < 0.25 else 2 if x > 0.75 else 1
    # Whole phrases: the words and their order change with the language.
    return ((pgettext("place in the window", "top left"), pgettext("place in the window", "top"),
             pgettext("place in the window", "top right")),
            (pgettext("place in the window", "left"), pgettext("place in the window", "center"),
             pgettext("place in the window", "right")),
            (pgettext("place in the window", "bottom left"), pgettext("place in the window", "bottom"),
             pgettext("place in the window", "bottom right")))[row][column]


def lines(elements: list[Element]) -> list[int]:
    """The row index of each element (elements already in reading order): a new row
    starts when the vertical center departs from the row's by more than half a height."""
    out, line, line_cy, line_h = [], -1, None, 0
    for e in elements:
        cy, h = (e.rect[1] + e.rect[3]) / 2, e.rect[3] - e.rect[1]
        if line_cy is None or abs(cy - line_cy) > max(h, line_h) / 2:
            line, line_cy, line_h = line + 1, cy, h
        out.append(line)
    return out


def rectangles(img) -> list[tuple[int, int, int, int]]:
    """The drawn rectangles that have the size of a field or a button (closed border, or
    background of another color), in image pixels. detect.py removes the long lines and of an empty
    field leaves only two small bars: here the field is found whole again."""
    import cv2
    import numpy as np

    a = np.asarray(img.convert("RGB"))
    g = cv2.morphologyEx(a, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    # Low threshold: the fields of Windows 7 and later have a light gray border on white. The
    # noise is stopped by the conditions below (closed border, hole almost as big as the rectangle).
    edge = (cv2.max(cv2.max(g[:, :, 0], g[:, :, 1]), g[:, :, 2]) >= RECT_JUMP).astype(np.uint8)
    # A field or a button is a rectangular hole in the border (the inside), even when outside the border
    # touches something else (the colon of the label next to it). The spaces between the lines of a grid or of a
    # table are equal holes, but one attached to the other: those are not.
    contours, hierarchy = cv2.findContours(edge, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    holes = []
    for i, c in enumerate(contours):
        if hierarchy[0][i][3] == -1:
            continue  # it is an outer contour
        x, y, w, h = cv2.boundingRect(c)
        x, y, w, h = x - 1, y - 1, w + 2, h + 2  # the hole is inside the border line
        if not (RECT_MIN_W <= w <= RECT_MAX_W and RECT_MIN_H <= h <= RECT_MAX_H) or w < h:
            continue
        if cv2.contourArea(c) < 0.9 * (w - 2) * (h - 2):  # it is not a rectangle
            continue
        holes.append((x, y, x + w, y + h))

    def neighbors(a, b) -> bool:  # attached along a side, with a single line in between
        above = min(a[2], b[2]) - max(a[0], b[0]) > 0.5 * min(a[2] - a[0], b[2] - b[0])
        flank = min(a[3], b[3]) - max(a[1], b[1]) > 0.5 * min(a[3] - a[1], b[3] - b[1])
        return (above and (abs(a[3] - b[1]) <= 4 or abs(b[3] - a[1]) <= 4)) or                (flank and (abs(a[2] - b[0]) <= 4 or abs(b[2] - a[0]) <= 4))

    out: list[tuple[int, int, int, int]] = []
    for r in holes:
        if any(o is not r and neighbors(r, o) for o in holes):
            continue
        r = (r[0] - 1, r[1] - 1, r[2] + 1, r[3] + 1)  # with the border line
        if all(_iou(r, o) < 0.8 for o in out):
            out.append(r)
    # A thick border gives two contours, the outer and the inner one: the larger stays.
    return [r for r in out if not any(o != r and o[0] <= r[0] and o[1] <= r[1] and o[2] >= r[2] and o[3] >= r[3]
                                      and _iou(r, o) > 0.6 for o in out)]


def _ink(img):
    """Where the image suddenly changes color (edges and strokes), as a bool mask."""
    import cv2
    import numpy as np

    a = np.asarray(img.convert("RGB"))
    g = cv2.morphologyEx(a, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    return cv2.max(cv2.max(g[:, :, 0], g[:, :, 1]), g[:, :, 2]) >= 40


def _split(b, ink) -> list:
    """A wide, low frame made of pieces separated by empty columns (the Minimize,
    Maximize, Close buttons; adjacent icons in a bar) becomes one frame per piece. Texts do not:
    between letters the empty columns are one pixel, here at least 2 are needed."""
    col = ink[b[1]:b[3], b[0]:b[2]].any(axis=0)
    chunks, begin, empty_ones = [], None, 0
    for x, full in enumerate(list(col) + [False, False]):
        if full:
            if begin is None:
                begin = x
            empty_ones, end = 0, x
        elif begin is not None:
            empty_ones += 1
            if empty_ones >= 2:
                chunks.append((begin, end + 1))
                begin = None
    if len(chunks) < 2 or any(f - i < 6 for i, f in chunks):
        return [b]
    return [(b[0] + i, b[1], b[0] + f, b[3]) for i, f in chunks]


def _iou(a, b) -> float:
    ix, iy = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if ix <= 0 or iy <= 0:
        return 0.0
    i = ix * iy
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def _ocr_crop(img, r: tuple[int, int, int, int], origin: tuple[int, int]) -> str:
    """The texts of a piece of the image. Windows OCR, on the whole window, often skips the
    text inside buttons (measured: "Salva", "Annulla" on gray background, all three lost in a row,
    read one by one); on the crop it reads them."""
    return _ocr_crop_where(img, r, origin)[0]


def _ocr_crop_where(img, r: tuple[int, int, int, int], origin: tuple[int, int]) -> tuple[str, tuple | None]:
    """Like _ocr_crop, with the frame of the texts on the screen (None if there are none)."""
    from . import ocr

    m = 3
    box = (max(0, r[0] - m), max(0, r[1] - m), min(img.width, r[2] + m), min(img.height, r[3] + m))
    read_back = [(" ".join(t.split()), q) for t, q in ocr.read_image(img.crop(box), (origin[0] + box[0], origin[1] + box[1]))
             if t.strip()]
    if not read_back:
        return "", None
    return " ".join(t for t, _ in read_back), (min(q[0] for _, q in read_back), min(q[1] for _, q in read_back),
                                           max(q[2] for _, q in read_back), max(q[3] for _, q in read_back))


def read(rect: tuple[int, int, int, int], img=None, with_roles: bool = False) -> list[Element]:
    """The elements of the screen area (usually a window), in reading order.
    img: an already captured image of that area (test bench). with_roles: also the role of
    each, from the rules of roles.py."""
    from . import detect, ocr

    t0 = time.perf_counter()
    hires = None
    if img is None:
        img, hires = ocr.grab_hires(rect)
    x0, y0 = rect[0], rect[1]

    def screen(b):
        return x0 + b[0], y0 + b[1], x0 + b[2], y0 + b[3]

    elements = [Element(" ".join(t.split()), "scritta", r)
                for t, r in ocr.read_image(img, (x0, y0), gap=GAP, hires=hires) if t.strip()]
    t_ocr = time.perf_counter() - t0
    crops = 0
    ink = _ink(img)
    rects = rectangles(img)
    edges = [(r[0] - 4, r[1] - 4, r[2] + 4, r[3] + 4) for r in rects]
    inner_rects = [(r[0] + 4, r[1] + 4, r[2] - 4, r[3] - 4) for r in rects]
    proposals = []
    for b in detect.propose(img):
        w, h = b[2] - b[0], b[3] - b[1]
        if min(w, h) < 6 and max(w, h) > 4 * min(w, h) and _inside(b, edges) and not _inside(b, inner_rects):
            continue  # a small bar on the edge of a field: the piece of the border, not an element
        if max(w, h) < 12 and (b[0] <= 2 or b[2] >= img.width - 2) and (b[1] <= 2 or b[3] >= img.height - 2):
            continue  # a dot in the corner: the rounded corner of the window
        proposals.extend(_split(b, ink) if w > 2.2 * h else [b])
    # Drawn fields and buttons. A rectangle with a text already read inside is that text (the
    # click goes to the center anyway); one with other elements inside is a container (a toolbar):
    # they stay. Otherwise the crop is read, and if it is empty it is a field.
    # A text that enters a field is the label plus the value ("ZIP: 20100"): OCR joined them
    # because they were close. It is split at the field's border and the two pieces are reread.
    for b in rects:
        r = screen(b)
        for e in list(elements):
            if e.text and e.rect[0] < r[0] - 2 and r[0] + 4 < e.rect[2] and e.rect[1] < r[3] and r[1] < e.rect[3]:
                chunks = [(e.rect[0], e.rect[1], r[0] - 1, e.rect[3]), (r[0] + 2, e.rect[1], min(e.rect[2], r[2] - 2), e.rect[3])]
                new_ones = []
                for q in chunks:
                    t = _ocr_crop(img, (q[0] - x0, q[1] - y0, q[2] - x0, q[3] - y0), (x0, y0))
                    if t:
                        new_ones.append(Element(t, "scritta", q))
                crops += 2
                if new_ones:
                    elements.remove(e)
                    elements.extend(new_ones)
    fields = []
    for b in rects:
        r = screen(b)
        contained = [e for e in elements if _inside(e.rect, [r])]
        if contained:
            for e in contained:  # the text is in a field or in a button: needed to tell which
                if e.frame is None or (r[2] - r[0]) * (r[3] - r[1]) < (e.frame[2] - e.frame[0]) * (e.frame[3] - e.frame[1]):
                    e.frame = r
            continue
        inside = (b[0] + 3, b[1] + 3, b[2] - 3, b[3] - 3)
        if any(_inside(p, [inside]) and (p[2] - p[0]) * (p[3] - p[1]) < 0.5 * (b[2] - b[0]) * (b[3] - b[1])
               for p in proposals):
            continue
        text, where = _ocr_crop_where(img, b, (x0, y0)) if crops < MAX_CROPS else ("", None)
        crops += 1
        # The text stays where it really is, with the rectangle as a frame: where it sits inside says
        # whether it is a button (center) or the value of a field (left).
        elements.append(Element(text, "scritta", where, frame=r) if text else Element("", "campo", r))
        fields.append(r)
    written_ones = [e.rect for e in elements if e.text]
    for b in proposals:
        r = screen(b)
        w, h = r[2] - r[0], r[3] - r[1]
        # The texts are already given by OCR, with their text; the fields are already taken: here remain icons,
        # boxes, and the texts that the OCR of the whole window skipped.
        # A frame that contains a text but is much bigger is something else (the icon and its
        # text taken together, a group): it stays.
        area = w * h
        if _inside(r, written_ones) or _inside(r, fields) or any(
                _inside(s, [r]) and area <= 2.5 * (s[2] - s[0]) * (s[3] - s[1]) for s in written_ones):
            continue
        word = w >= 2 * h and w >= 20  # it has the shape of a text: worth rereading
        text = _ocr_crop(img, b, (x0, y0)) if word and crops < MAX_CROPS else ""
        crops += word
        kind = "scritta" if text else "icona" if max(w, h) <= ICON_MAX else "riquadro"
        elements.append(Element(text, kind, r))
    ordered = ocr._reading_order([(e, e.rect) for e in elements])
    result = [e for e, _ in ordered]
    # The texts reread from the crop of a detector element do not yet know whether they are in a
    # drawn rectangle: the smallest that contains them is their frame.
    screen_rects = [screen(b) for b in rects]
    for e in result:
        if e.text and e.frame is None:
            outside = [r for r in screen_rects if _inside(e.rect, [r])
                     and (r[2] - r[0]) * (r[3] - r[1]) <= 12 * max(1, (e.rect[2] - e.rect[0]) * (e.rect[3] - e.rect[1]))]
            if outside:
                e.frame = min(outside, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
    if with_roles and result:
        from . import roles

        marks = []
        for e, r in zip(result, roles.rules(img, result, rect)):
            e.role, e.state = r["ruolo"], r["stato"]
            if r.get("testo"):
                e.text = r["testo"]
            if r["segno"]:
                marks.append(r["segno"])
        # The small square of the checkbox or the circle of the option now belong to the text:
        # they do not stay as an icon on their own before it.
        result = [e for e in result if e.text or not _inside(e.rect, marks)]
    log.info("Review: %d elements (%d texts) in %.2fs, OCR %.2fs, %d crops", len(result),
             sum(1 for e in elements if e.text), time.perf_counter() - t0, t_ocr, crops)
    return result


def click(e: Element, window: int, how_many: int = 1, right: bool = False) -> str:
    """A real mouse click at the center of the element. First it checks that at that point there is
    the reviewed window itself: if something covers it in the meantime, it does not click. It returns an empty
    string if it clicked, otherwise the reason."""
    if not command_gate.input_allowed():
        return _("In apps started as administrator, give this command from the keyboard.")
    x, y = e.center
    if not WINDOWS:
        from .mac import ax, keyboard

        el = ax.element(window)
        if el is None or ax.window_at(x, y) != ax.identity(el):
            return _("Another window is now at that point")
        keyboard.click(x, y, count=how_many, right=right)
        return ""
    below = user32.WindowFromPoint(wintypes.POINT(x, y))
    root = user32.GetAncestor(below, 2) if below else None  # GA_ROOT
    if not root or int(root) != int(window):
        return _("Another window is now at that point")
    down, up = (0x0008, 0x0010) if right else (0x0002, 0x0004)
    user32.SetCursorPos(x, y)
    for __ in range(how_many):
        user32.mouse_event(down, 0, 0, 0, 0)
        user32.mouse_event(up, 0, 0, 0, 0)
    return ""


def area(window: int) -> tuple[int, int, int, int]:
    """The inner part of the window, on the screen: without invisible borders, shadow and title
    bar. Grillo+T already says the title, and the Minimize and Close buttons among the elements to click
    would just be a trap."""
    if not WINDOWS:
        from .mac import ax

        left, top, right, bottom = ax.rect(window)
        button = ax.attr(ax.element(window), "AXCloseButton")
        frame = ax.frame(ax.attr(button, "AXPosition"), ax.attr(button, "AXSize")) if button is not None else None
        bar = frame[3] + 6 if frame else top + 28
        return left, min(max(bar, top), bottom), right, bottom
    r = wintypes.RECT()
    user32.GetClientRect(window, ctypes.byref(r))
    p = wintypes.POINT(0, 0)
    user32.ClientToScreen(window, ctypes.byref(p))
    return p.x, p.y, p.x + r.right, p.y + r.bottom
