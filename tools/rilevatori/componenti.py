# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Proposte di elementi cliccabili da sfondo e componenti connesse, senza addestramento.

Stima lo sfondo locale con una mediana larga (su un'immagine rimpicciolita), segna i pixel
che se ne staccano, raggruppa i tratti vicini con dilatazioni orientate (un'icona è fatta
di più tratti, un pulsante di scritta e bordo) e ne prende le componenti connesse a due
livelli di raggruppamento; poi filtra per dimensione e forma e toglie i doppioni.
"""

import cv2
import numpy as np
from PIL import Image

MODE = "grad"
# Mediana per lo sfondo: lato della finestra (pixel a scala piena) e riduzione per farla in fretta.
BG_WIN = 41
BG_DOWN = 4
# Un pixel è "primo piano" se si stacca dallo sfondo di almeno tanto (0-255, canale peggiore).
DIFF = 28
GRAD = 40
LINE = 40
# Dilatazioni per raggruppare i tratti: (larghezza, altezza) per ogni livello.
LEVELS = [(3, 3)]
# Riquadri accettati (pixel a scala 1080p).
MIN_SIDE = 5
MIN_LONG = 10
MAX_W = 400
MAX_H = 120
MAX_AREA = 400 * 60
FRAMES = False
FRAME_MIN = 10
SHRINK = 1
# Doppioni: sovrapposizione oltre la quale si tiene un riquadro solo.
IOU_DUP = 0.6

Box = tuple[int, int, int, int]


def _cmax(d: np.ndarray) -> np.ndarray:
    return cv2.max(cv2.max(d[:, :, 0], d[:, :, 1]), d[:, :, 2])


def _foreground(a: np.ndarray) -> np.ndarray:
    """Maschera dei pixel che si staccano dallo sfondo locale (mediana larga)."""
    h, w = a.shape[:2]
    if MODE == "grad":
        g = cv2.morphologyEx(a, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
        return (_cmax(g) >= GRAD).astype(np.uint8)
    if MODE == "gradgray":
        g = cv2.morphologyEx(cv2.cvtColor(a, cv2.COLOR_RGB2GRAY), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
        return (g >= GRAD).astype(np.uint8)
    small = cv2.resize(a, (max(1, w // BG_DOWN), max(1, h // BG_DOWN)), interpolation=cv2.INTER_AREA)
    k = max(3, (BG_WIN // BG_DOWN) | 1)
    bg = cv2.resize(cv2.medianBlur(small, k), (w, h), interpolation=cv2.INTER_NEAREST)
    diff = _cmax(cv2.absdiff(a, bg))
    return (diff >= DIFF).astype(np.uint8)


def _iou(a: Box, b: Box) -> float:
    ix = min(a[2], b[2]) - max(a[0], b[0])
    iy = min(a[3], b[3]) - max(a[1], b[1])
    if ix <= 0 or iy <= 0:
        return 0.0
    inter = ix * iy
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def _dedup(boxes: list[Box]) -> list[Box]:
    out: list[Box] = []
    for b in sorted(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1])):
        if all(_iou(b, o) < IOU_DUP for o in out):
            out.append(b)
    return out


def _ok(w, h, s):
    if min(w, h) < MIN_SIDE * s or max(w, h) < MIN_LONG * s:
        return False
    return w <= MAX_W * s and h <= MAX_H * s and w * h <= MAX_AREA * s * s


def propose(img: Image.Image) -> list[Box]:
    a = np.asarray(img.convert("RGB"))
    if a.ndim != 3 or min(a.shape[:2]) < 8:
        return []
    s = max(1.0, a.shape[0] / 1080)  # scala rispetto a 1080p
    mask = _foreground(a)
    boxes: list[Box] = []
    if LINE:
        L = round(LINE * s)
        lines = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((1, L), np.uint8)) | \
            cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((L, 1), np.uint8))
        mask = mask & (1 - lines)
        if FRAMES:
            n, _, stats, _ = cv2.connectedComponentsWithStats(lines, connectivity=8)
            for x, y, w, h, _ in stats[1:]:
                if min(w, h) >= FRAME_MIN * s and _ok(w, h, s):
                    boxes.append((int(x), int(y), int(x + w), int(y + h)))
    for kw, kh in LEVELS:
        kern = cv2.getStructuringElement(cv2.MORPH_RECT, (max(1, round(kw * s)), max(1, round(kh * s))))
        grown = cv2.dilate(mask, kern)
        n, _, stats, _ = cv2.connectedComponentsWithStats(grown, connectivity=8)
        for x, y, w, h, _ in stats[1:]:
            if not _ok(w, h, s):
                continue
            boxes.append((int(x + SHRINK), int(y + SHRINK), int(x + w - SHRINK), int(y + h - SHRINK)))
    return _dedup(boxes)
