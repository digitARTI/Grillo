# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Rilevatore classico degli elementi senza testo (icone, caselle, campi, pulsanti con un
simbolo) per le finestre che si vedono solo come pixel, a complemento dell'OCR.

Segna i pixel di bordo con un gradiente morfologico, toglie le linee lunghe (cornici,
separatori), unisce i tratti vicini con una piccola dilatazione (un'icona è fatta di più
tratti) e prende le componenti connesse di dimensioni plausibili, senza doppioni.
Nessun addestramento: misurato sul campione di GroundCUA (tools/bench_rilevatori.py,
rilevatore "componenti") trova il 91% degli elementi che l'OCR di Windows non vede,
con il 90% di precisione e 0,07 s a schermata.
"""

import cv2
import numpy as np
from PIL import Image

GRAD = 40         # salto di colore (0-255, canale peggiore) che fa bordo
LINE = 40         # linee dritte più lunghe di così (pixel a 1080p) sono cornici, non elementi
GROW = 3          # dilatazione che unisce i tratti di un elemento
MIN_SIDE = 5      # riquadri accettati, in pixel a 1080p
MIN_LONG = 10
MAX_W = 400
MAX_H = 120
MAX_AREA = 400 * 60
SHRINK = 1        # toglie la dilatazione dal riquadro finale
IOU_DUP = 0.6     # sovrapposizione oltre la quale due riquadri sono lo stesso elemento

Box = tuple[int, int, int, int]


def _iou(a: Box, b: Box) -> float:
    ix = min(a[2], b[2]) - max(a[0], b[0])
    iy = min(a[3], b[3]) - max(a[1], b[1])
    if ix <= 0 or iy <= 0:
        return 0.0
    inter = ix * iy
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def propose(img: Image.Image) -> list[Box]:
    """Riquadri (x1, y1, x2, y2) in pixel dell'immagine."""
    a = np.asarray(img.convert("RGB"))
    if min(a.shape[:2]) < 8:
        return []
    s = max(1.0, a.shape[0] / 1080)  # scala rispetto a 1080p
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
    for b in sorted(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1])):  # i più piccoli vincono
        if all(_iou(b, o) < IOU_DUP for o in out):
            out.append(b)
    return out
