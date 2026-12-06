# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Classic detector of clickable elements by color segmentation and local contrast.

Large flat zones (same color within a tolerance) are the background; everything else
(text, icons, borders, colored buttons, checkboxes) is foreground. Foreground blobs,
merged at a short distance, become proposals. For speed the zones are searched on a
reduced grid (POOL), after the contrast is computed at full resolution.
"""

import cv2
import numpy as np
from PIL import Image

# With PIL.ImageGrab and onnxruntime already loaded (as in Grillo) the parallel scheduler of
# OpenCV on Windows does not start ("Unknown C++ exception"): work on a single thread.
cv2.setNumThreads(1)

# Reduction of the working grid (screen px per cell); larger on high-density screens.
POOL = 2
# Minimum color difference (0-255) between neighboring pixels for there to be an edge.
EDGE_TOL = 10
# Minimum area (screen px) of a flat zone to count as background.
BG_AREA = 1500
# Minimum length (screen px) of a horizontal or vertical line to remove.
LINE_LEN = 40
# Closing (cells, width x height) to join the pieces of a symbol or the letters of a word.
JOIN = (3, 2)
# Accepted sizes for a proposal (screen px).
MIN_SIDE, MIN_LONG = 4, 7
MAX_W, MAX_H = 320, 120

Box = tuple[int, int, int, int]
_K3 = np.ones((3, 3), np.uint8)


def propose(img: Image.Image) -> list[Box]:
    """Boxes (x1, y1, x2, y2) of probable elements, in image pixels."""
    if img.width < 16 or img.height < 16:
        return []
    a = np.asarray(img if img.mode == "RGB" else img.convert("RGB"))
    dpi = img.width / 1920 if img.width > 2400 else 1.0  # high-density screens
    p = round(POOL * dpi)
    edge = _edges(a)
    h, w = edge.shape[0] // p, edge.shape[1] // p
    edge = cv2.resize(edge[:h * p, :w * p], (w, h), interpolation=cv2.INTER_AREA)
    fg = _foreground(edge > 0, p / dpi)
    _, _, st, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
    c = p / dpi  # screen px per cell
    out = []
    for x, y, bw, bh, _ in st[1:]:
        if min(bw, bh) * c < MIN_SIDE or max(bw, bh) * c < MIN_LONG or bw * c > MAX_W or bh * c > MAX_H:
            continue
        out.append((int(x * p), int(y * p), int((x + bw) * p), int((y + bh) * p)))
    return out


def _edges(a: np.ndarray) -> np.ndarray:
    """255 where the color changes compared with the neighbors (morphological gradient, max over the channels)."""
    g = cv2.split(cv2.morphologyEx(a, cv2.MORPH_GRADIENT, _K3))
    g = cv2.max(cv2.max(g[0], g[1]), g[2])
    return cv2.threshold(g, EDGE_TOL - 1, 255, cv2.THRESH_BINARY)[1]


def _foreground(edge: np.ndarray, p: float) -> np.ndarray:
    """Foreground on the reduced grid: everything except the large flat zones, without long lines."""
    flat = (~edge).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(flat, connectivity=4)
    small = st[:, cv2.CC_STAT_AREA] < BG_AREA / (p * p)
    small[0] = True  # label 0: cells with a border
    fg = small.astype(np.uint8)[lab]
    ln = max(3, round(LINE_LEN / p))
    lines = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((1, ln), np.uint8)) | \
        cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((ln, 1), np.uint8))
    fg[lines > 0] = 0
    return cv2.morphologyEx(fg, cv2.MORPH_CLOSE, np.ones((JOIN[1], JOIN[0]), np.uint8))
