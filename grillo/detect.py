# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Classic detector of elements without text (icons, checkboxes, fields, buttons with a
symbol) for windows that are seen only as pixels, complementing the OCR.

It marks the edge pixels with a morphological gradient, removes the long lines (frames,
separators), joins nearby strokes with a small dilation (an icon is made of several
strokes) and takes the connected components of plausible size, without duplicates.
No training: measured on the GroundCUA sample (tools/bench_detectors.py,
"components" detector) it finds 91% of the elements the Windows OCR does not see,
with 90% precision and 0.07 s per screen.
"""

import cv2
import numpy as np
from PIL import Image

GRAD = 40         # color jump (0-255, worst channel) that makes an edge
LINE = 40         # straight lines longer than this (pixels at 1080p) are frames, not elements
GROW = 3          # dilation that joins the strokes of an element
MIN_SIDE = 5      # boxes accepted, in pixels at 1080p
MIN_LONG = 10
MAX_W = 400
MAX_H = 120
MAX_AREA = 400 * 60
SHRINK = 1        # removes the dilation from the final box
IOU_DUP = 0.6     # overlap beyond which two boxes are the same element

Box = tuple[int, int, int, int]


def _iou(a: Box, b: Box) -> float:
    ix = min(a[2], b[2]) - max(a[0], b[0])
    iy = min(a[3], b[3]) - max(a[1], b[1])
    if ix <= 0 or iy <= 0:
        return 0.0
    inter = ix * iy
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def propose(img: Image.Image) -> list[Box]:
    """Boxes (x1, y1, x2, y2) in image pixels."""
    a = np.asarray(img.convert("RGB"))
    if min(a.shape[:2]) < 8:
        return []
    s = max(1.0, a.shape[0] / 1080)  # scale relative to 1080p
    g = cv2.morphologyEx(a, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    mask = (cv2.max(cv2.max(g[:, :, 0], g[:, :, 1]), g[:, :, 2]) >= GRAD).astype(np.uint8)
    n = round(LINE * s)
    lines = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((1, n), np.uint8)) | \
        cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((n, 1), np.uint8))
    mask &= 1 - lines
    k = max(1, round(GROW * s))
    grown = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    _, _, stats, _ = cv2.connectedComponentsWithStats(grown, connectivity=8)
    boxes = []
    for x, y, w, h, _ in stats[1:]:
        if min(w, h) < MIN_SIDE * s or max(w, h) < MIN_LONG * s:
            continue
        if w > MAX_W * s or h > MAX_H * s or w * h > MAX_AREA * s * s:
            continue
        boxes.append((int(x + SHRINK), int(y + SHRINK), int(x + w - SHRINK), int(y + h - SHRINK)))
    out: list[Box] = []
    for b in sorted(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1])):  # the smallest win
        if all(_iou(b, o) < IOU_DUP for o in out):
            out.append(b)
    return out
