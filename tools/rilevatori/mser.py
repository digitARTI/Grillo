# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Proposte di elementi cliccabili con le regioni stabili MSER, senza addestramento.

MSER trova sulla scala di grigi le zone di colore uniforme che restano uguali al variare
della soglia, chiare su scuro e scure su chiaro: lettere, pezzi di icone, caselle, l'interno
dei campi e dei pulsanti. I pezzi piccoli vicini si uniscono in parole e icone; le zone piene
di misura giusta diventano campi e pulsanti, tranne le celle vuote ripetute delle griglie;
poi si tolgono i doppioni.
"""

import os

import cv2
import numpy as np
from PIL import Image

# Le schermate più grandi si rimpiccioliscono a questo lato (HiDPI): stessa resa, meno tempo.
MAX_SIDE = 2000
# MSER: passo di soglia, variazione massima, diversità minima tra regioni annidate (0: le
# interfacce hanno bordi netti e le regioni annidate quasi uguali vanno tenute tutte).
DELTA = 2
MAX_VARIATION = 1.0
MIN_DIVERSITY = 0.0
MIN_AREA = 6
MAX_AREA = 2500
# Pezzi (lettere, parti di icone): lato massimo e distanza massima per unirli,
# in orizzontale (parole, icone) e in verticale (icone a righe come ≡).
PIECE_MAX = 48
GAP = 4
VGAP = 1
# Elementi uniti: lato lungo minimo, lato minimo a cui si allargano, misure massime.
MIN_LEN = 6
MIN_SIDE = 8
MAX_W = 500
MAX_H = 64
# Zone piene (campi, pulsanti, caselle): misure e quanto devono riempire il loro riquadro.
FILL_MIN = 0.75
BOX_MIN = 10
BOX_MAX_H = 64
BOX_MAX_W = 800
# Celle vuote delle griglie: zone piene uniformi (deviazione sotto EMPTY_STD) larghe almeno
# REPEAT_MIN_W con la stessa misura ripetuta almeno REPEAT volte.
EMPTY_STD = 4.0
REPEAT = 6
REPEAT_MIN_W = 24
# Due proposte con sovrapposizione (IoU) oltre questa soglia sono la stessa.
NMS_IOU = 0.5

_threads_ok = False


def _cv2_threads() -> None:
    """Con l'OCR di Grillo già caricato, la prima funzione parallela di OpenCV a volte fallisce
    ("Unknown C++ exception") mentre sceglie quanti thread usare: glielo si dice esplicitamente."""
    global _threads_ok
    if not _threads_ok:
        try:
            cv2.getNumThreads()
        except cv2.error:
            cv2.setNumThreads(os.cpu_count() or 4)
        _threads_ok = True


def _mser(gray: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Riquadri (x, y, w, h) delle regioni MSER, senza doppioni, e quanto riempiono il riquadro."""
    m = cv2.MSER_create(delta=DELTA, min_area=MIN_AREA, max_area=MAX_AREA,
                        max_variation=MAX_VARIATION, min_diversity=MIN_DIVERSITY)
    regions, boxes = m.detectRegions(gray)
    if len(boxes) == 0:
        return np.zeros((0, 4), int), np.zeros(0)
    boxes = np.asarray(boxes, dtype=int)
    fill = np.fromiter((len(r) for r in regions), float, len(regions)) / np.maximum(boxes[:, 2] * boxes[:, 3], 1)
    order = np.argsort(-fill)  # tra i doppioni resta il più pieno
    boxes, fill = boxes[order], fill[order]
    _, first = np.unique(boxes, axis=0, return_index=True)
    return boxes[first], fill[first]


def _groups(boxes: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    """Unisce i pezzi vicini: si disegnano pieni, si allargano di GAP in orizzontale e VGAP
    in verticale e ogni macchia connessa diventa un elemento (x1, y1, x2, y2)."""
    h, w = shape
    # Disegno vettoriale dei rettangoli: +1/-1 ai quattro angoli e immagine integrale.
    diff = np.zeros((h + 1, w + 1), np.float32)
    x1, y1 = boxes[:, 0], boxes[:, 1]
    x2, y2 = x1 + boxes[:, 2], y1 + boxes[:, 3]
    np.add.at(diff, (y1, x1), 1)
    np.add.at(diff, (y1, x2), -1)
    np.add.at(diff, (y2, x1), -1)
    np.add.at(diff, (y2, x2), 1)
    mask = (cv2.integral(diff, sdepth=cv2.CV_32F)[1:h + 1, 1:w + 1] > 0.5).astype(np.uint8)
    mask = cv2.dilate(mask, np.ones((2 * VGAP + 1, 2 * GAP + 1), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=4)
    s = stats[1:, :4].astype(int)
    return np.stack([s[:, 0] + GAP, s[:, 1] + VGAP, s[:, 0] + s[:, 2] - GAP, s[:, 1] + s[:, 3] - VGAP], 1)


def _solid(boxes: np.ndarray, fill: np.ndarray, gray: np.ndarray) -> np.ndarray:
    """Zone piene della misura di campi e pulsanti, senza le celle vuote ripetute (griglie)."""
    w, h = boxes[:, 2], boxes[:, 3]
    b = boxes[(fill >= FILL_MIN) & (h >= BOX_MIN) & (h <= BOX_MAX_H) & (w >= BOX_MIN) & (w <= BOX_MAX_W)]
    if len(b) == 0:
        return np.zeros((0, 4), int)
    # Deviazione del grigio dentro la zona, con le immagini integrali.
    s, sq = cv2.integral2(gray, sdepth=cv2.CV_64F)
    x1, y1, x2, y2 = b[:, 0] + 1, b[:, 1] + 1, b[:, 0] + b[:, 2] - 1, b[:, 1] + b[:, 3] - 1
    n = np.maximum((x2 - x1) * (y2 - y1), 1)
    tot = s[y2, x2] - s[y1, x2] - s[y2, x1] + s[y1, x1]
    tot2 = sq[y2, x2] - sq[y1, x2] - sq[y2, x1] + sq[y1, x1]
    std = np.sqrt(np.maximum(tot2 / n - (tot / n) ** 2, 0))
    empty = std < EMPTY_STD
    _, inv, counts = np.unique(b[:, 2:4], axis=0, return_inverse=True, return_counts=True)
    grid = empty & (b[:, 2] >= REPEAT_MIN_W) & (counts[inv.ravel()] >= REPEAT)
    b = b[~grid]
    return np.stack([b[:, 0], b[:, 1], b[:, 0] + b[:, 2], b[:, 1] + b[:, 3]], 1)


def _nms(boxes: np.ndarray) -> np.ndarray:
    """Tiene la prima proposta di ogni gruppo di proposte sovrapposte."""
    b = boxes.astype(float)
    area = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    alive = np.ones(len(b), bool)
    keep = []
    for i in range(len(b)):
        if not alive[i]:
            continue
        keep.append(i)
        ix = np.clip(np.minimum(b[i, 2], b[:, 2]) - np.maximum(b[i, 0], b[:, 0]), 0, None)
        iy = np.clip(np.minimum(b[i, 3], b[:, 3]) - np.maximum(b[i, 1], b[:, 1]), 0, None)
        inter = ix * iy
        alive &= inter <= NMS_IOU * np.maximum(area[i] + area - inter, 1)
    return boxes[keep]


def propose(img: Image.Image) -> list[tuple[int, int, int, int]]:
    """Riquadri (x1, y1, x2, y2) in pixel dell'immagine degli elementi probabili."""
    if img.width < 8 or img.height < 8:
        return []
    _cv2_threads()
    scale = min(1.0, MAX_SIDE / max(img.size))
    if scale < 1:
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.BILINEAR)
    gray = np.asarray(img.convert("L"))
    boxes, fill = _mser(gray)
    if len(boxes) == 0:
        return []
    pieces = boxes[(boxes[:, 2] <= PIECE_MAX) & (boxes[:, 3] <= PIECE_MAX)]
    g = _groups(pieces, gray.shape) if len(pieces) else np.zeros((0, 4), int)
    gw, gh = g[:, 2] - g[:, 0], g[:, 3] - g[:, 1]
    g = g[(np.maximum(gw, gh) >= MIN_LEN) & (gw <= MAX_W) & (gh <= MAX_H)]
    # I pezzi sottili (trattini, linee di un'icona) si allargano attorno al centro.
    cx, cy = (g[:, 0] + g[:, 2]) // 2, (g[:, 1] + g[:, 3]) // 2
    half = MIN_SIDE // 2
    g = np.stack([np.minimum(g[:, 0], cx - half), np.minimum(g[:, 1], cy - half),
                  np.maximum(g[:, 2], cx + half), np.maximum(g[:, 3], cy + half)], 1)
    out = _nms(np.concatenate([g, _solid(boxes, fill, gray)]))
    return [(round(x1 / scale), round(y1 / scale), round(x2 / scale), round(y2 / scale))
            for x1, y1, x2, y2 in out.tolist()]
