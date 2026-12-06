# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Proposals of elements with a grid of cells (v2, trial)."""

import cv2
import numpy as np
from PIL import Image

# With onnxruntime in the same process the OpenCV thread pool sometimes does not start
# ("Unknown C++ exception" or a hang): a single thread is enough and does not get it wrong.
try:
    cv2.setNumThreads(1)
except cv2.error:
    pass

CELLS = (4,)
EDGE_THRESHOLD = 30
DENSITY = 0.04
DEVIATION = 12
BACKGROUND = 20
SIDE_MIN = 6
SIDE_MAX = (600, 300)
IOU_DUPLICATE = 0.6
LINE = 40
USE = {"densita"}


def _edges(rgb: np.ndarray) -> np.ndarray:
    """0/1 mask of the pixels where the color changes compared with the neighbor to the right or below."""
    h, w = rgb.shape[:2]
    dx = cv2.split(cv2.absdiff(rgb[:, 1:], rgb[:, :-1]))
    dy = cv2.split(cv2.absdiff(rgb[1:, :], rgb[:-1, :]))
    g = np.zeros((h, w), np.uint8)
    g[:, 1:] = cv2.max(cv2.max(dx[0], dx[1]), dx[2])
    g[1:, :] = cv2.max(g[1:, :], cv2.max(cv2.max(dy[0], dy[1]), dy[2]))
    e = (g > EDGE_THRESHOLD).astype(np.uint8)
    if LINE:
        hor = cv2.morphologyEx(e, cv2.MORPH_OPEN, np.ones((1, LINE), np.uint8))
        ver = cv2.morphologyEx(e, cv2.MORPH_OPEN, np.ones((LINE, 1), np.uint8))
        e = e & ~(hor | ver)
    return e


def _cells(a: np.ndarray, c: int) -> np.ndarray:
    """Mean of a over c x c cells (the leftover rows and columns are discarded)."""
    hh, ww = a.shape[0] // c, a.shape[1] // c
    return cv2.resize(a[:hh * c, :ww * c], (ww, hh), interpolation=cv2.INTER_AREA)


def _regions(e: np.ndarray, gray: np.ndarray, c: int) -> list[tuple[int, int, int, int]]:
    hh, ww = e.shape[0] // c, e.shape[1] // c
    if hh < 1 or ww < 1:
        return []
    gf = gray.astype(np.float32)
    dens = _cells(e.astype(np.float32), c)
    mean = _cells(gf, c)
    std = np.sqrt(np.maximum(_cells(gf * gf, c) - mean * mean, 0))
    m8 = np.clip(mean, 0, 255).astype(np.uint8)
    bg = cv2.medianBlur(m8, 9) if min(hh, ww) >= 9 else np.full_like(m8, int(np.median(m8)))
    diff = np.abs(mean - bg.astype(np.float32))
    content = np.zeros(dens.shape, bool)
    if "densita" in USE:
        content |= dens > DENSITY
    if "deviazione" in USE:
        content |= std > DEVIATION
    if "sfondo" in USE:
        content |= diff > BACKGROUND
    content = content.astype(np.uint8)
    n, _, stats, _ = cv2.connectedComponentsWithStats(content, connectivity=4)
    out = []
    for x, y, w, h, _ in stats[1:]:
        x1, y1, x2, y2 = x * c, y * c, (x + w) * c, (y + h) * c
        sub = e[y1:y2, x1:x2]
        cols = np.flatnonzero(sub.any(axis=0))
        rows = np.flatnonzero(sub.any(axis=1))
        if len(cols) and len(rows):
            x1, x2 = x1 + cols[0], x1 + cols[-1] + 1
            y1, y2 = y1 + rows[0], y1 + rows[-1] + 1
        out.append((int(x1), int(y1), int(x2), int(y2)))
    return out


def _iou(a, b) -> float:
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / u if u else 0.0


def propose(img: Image.Image) -> list[tuple[int, int, int, int]]:
    if img.width < 2 or img.height < 2:
        return []
    rgb = np.asarray(img.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    e = _edges(rgb)
    boxes = []
    for c in CELLS:
        for b in _regions(e, gray, c):
            w, h = b[2] - b[0], b[3] - b[1]
            if min(w, h) < SIDE_MIN or w > SIDE_MAX[0] or h > SIDE_MAX[1]:
                continue
            if all(_iou(b, o) < IOU_DUPLICATE for o in boxes):
                boxes.append(b)
    return boxes
