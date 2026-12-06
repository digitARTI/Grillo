# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Classic detector of clickable elements: rectangular structures and small blobs.

First pass: from the edges (morphological gradient) keep the long horizontal and
vertical segments; the zones they enclose are fields, buttons, cells and checkboxes.
Second pass: with the lines removed, nearby edge pixels merge into compact blobs,
which become icons, symbols and short texts. No training: only OpenCV.
"""

import cv2
import numpy as np
from PIL import Image

# With onnxruntime already loaded (OCR) the OpenCV threads fail: work on a single one.
cv2.setNumThreads(1)

# Wider images are reduced to this width (high-resolution screens).
WIDTH = 1920
# Minimum brightness difference between neighboring pixels to count them as an edge.
EDGE_THRESHOLD = 24
# Minimum color jump for straight edges (lower: the length filters out the noise).
LINE_THRESHOLD = 16
# Minimum length of a horizontal or vertical segment.
LINE_MIN = 18
# Sizes (px) of the closed zones kept as rectangles.
RECT_MIN, RECT_MAX_H, RECT_MAX_W = 8, 90, 700
# Sizes (px) of the blobs kept as icons.
BLOB_MIN, BLOB_MAX = 5, 64


def _boxes(mask: np.ndarray, conn: int = 8) -> np.ndarray:
    """Boxes (x, y, w, h, area) of the connected components of a mask."""
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=conn)
    return stats[1:]


def _cmax(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    return cv2.max(cv2.max(a, b), c)


def _candidates(img: Image.Image) -> list[tuple[tuple[int, int, int, int], str]]:
    """Boxes with the type of pass that found them."""
    if img.width < 8 or img.height < 8:
        return []
    rgb = np.asarray(img.convert("RGB"))
    k = min(1.0, WIDTH / img.width)
    if k < 1:
        rgb = cv2.resize(rgb, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    ch = cv2.split(rgb)
    # Edge: maximum of the morphological gradient over the three channels (colors of equal brightness).
    ker = np.ones((3, 3), np.uint8)
    grad = _cmax(*(cv2.morphologyEx(c, cv2.MORPH_GRADIENT, ker) for c in ch))
    _, edge = cv2.threshold(grad, EDGE_THRESHOLD - 1, 255, cv2.THRESH_BINARY)

    # First pass: long lines (color jumps between neighboring rows or columns, which text
    # does not align for that many pixels) and the zones they enclose.
    dy = _cmax(*(cv2.absdiff(c[1:], c[:-1]) for c in ch))
    dx = _cmax(*(cv2.absdiff(c[:, 1:], c[:, :-1]) for c in ch))
    _, dy = cv2.threshold(dy, LINE_THRESHOLD - 1, 255, cv2.THRESH_BINARY)
    _, dx = cv2.threshold(dx, LINE_THRESHOLD - 1, 255, cv2.THRESH_BINARY)
    # At grid crossings the segments are interrupted: a short stroke that touches the
    # lines of the other direction is extended with them and passes the opening.
    horizontal = cv2.morphologyEx(dy, cv2.MORPH_OPEN, np.ones((1, LINE_MIN), np.uint8))
    vert = cv2.morphologyEx(dx, cv2.MORPH_OPEN, np.ones((LINE_MIN, 1), np.uint8))
    lines = np.zeros_like(edge)
    lines[:-1, 1:] = cv2.morphologyEx(dx[:-1] | cv2.dilate(horizontal[:, 1:], np.ones((5, 1), np.uint8)),
                                      cv2.MORPH_OPEN, np.ones((LINE_MIN, 1), np.uint8))
    lines[1:, :-1] |= cv2.morphologyEx(dy[:, :-1] | cv2.dilate(vert[1:], np.ones((1, 5), np.uint8)),
                                       cv2.MORPH_OPEN, np.ones((1, LINE_MIN), np.uint8))
    out = []
    for x, y, w, h, a in _boxes(cv2.bitwise_not(lines), 4):
        if a < 0.5 * w * h or w < RECT_MIN or h < RECT_MIN:
            continue
        big = w > RECT_MAX_W or h > RECT_MAX_H
        out.append(((x, y, x + w, y + h), "rett_g" if big else "rett"))

    # Second pass: compact blobs, without the lines.
    rest = cv2.subtract(edge, cv2.dilate(lines, ker))
    dilated = cv2.dilate(rest, np.ones((3, 5), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(dilated, connectivity=8)
    over = np.zeros(n, np.uint8)
    for i, (x, y, w, h, a) in enumerate(st[1:], 1):
        if BLOB_MIN <= w <= BLOB_MAX and BLOB_MIN <= h <= BLOB_MAX:
            tag = "blob_q" if 0.6 <= w / h <= 1.6 else ("blob_l" if w > h else "blob_a")
            out.append(((x, y, x + w, y + h), tag))
        elif w > BLOB_MAX and h <= 40 and w <= 400:
            out.append(((x, y, x + w, y + h), "testo"))
            over[i] = 128
        elif w > BLOB_MAX or h > BLOB_MAX:
            over[i] = 255
    big = over[lab]
    for val, tag in ((255, "split"), (128, "split_t")):
        sub = cv2.bitwise_and(rest, cv2.compare(big, val, cv2.CMP_EQ))
        sub = cv2.dilate(sub, np.ones((1, 3), np.uint8))
        for x, y, w, h, a in _boxes(sub):
            if 8 <= max(w, h) and w <= BLOB_MAX and h <= BLOB_MAX and min(w, h) >= 4:
                out.append(((x, y, x + w, y + h), tag))

    return [((int(a / k), int(b / k), int(c / k), int(d / k)), t) for (a, b, c, d), t in out]


def propose(img: Image.Image) -> list[tuple[int, int, int, int]]:
    """Boxes (x1, y1, x2, y2) of the probably clickable elements."""
    return [b for b, _ in _candidates(img)]
