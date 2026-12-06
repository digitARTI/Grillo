# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Rilevatore classico di elementi cliccabili: strutture rettangolari e piccoli blob.

Prima passata: dai bordi (gradiente morfologico) si tengono i segmenti orizzontali e
verticali lunghi; le zone che racchiudono sono campi, pulsanti, celle e caselle.
Seconda passata: tolte le linee, i pixel di bordo vicini si uniscono in blob compatti,
che diventano icone, simboli e scritte corte. Niente addestramento: solo OpenCV.
"""

import cv2
import numpy as np
from PIL import Image

# Con onnxruntime già caricato (OCR) i thread di OpenCV falliscono: si lavora su uno solo.
cv2.setNumThreads(1)

# Le immagini più larghe si riducono a questa larghezza (schermi ad alta risoluzione).
WIDTH = 1920
# Differenza minima di luminosità tra pixel vicini per considerarli un bordo.
EDGE_THRESHOLD = 24
# Salto minimo di colore per i bordi rettilinei (più basso: la lunghezza filtra il rumore).
LINE_THRESHOLD = 16
# Lunghezza minima di un segmento orizzontale o verticale.
LINE_MIN = 18
# Dimensioni (px) delle zone chiuse tenute come rettangoli.
RECT_MIN, RECT_MAX_H, RECT_MAX_W = 8, 90, 700
# Dimensioni (px) dei blob tenuti come icone.
BLOB_MIN, BLOB_MAX = 5, 64


def _boxes(mask: np.ndarray, conn: int = 8) -> np.ndarray:
    """Riquadri (x, y, w, h, area) delle componenti connesse di una maschera."""
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=conn)
    return stats[1:]


def _cmax(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    return cv2.max(cv2.max(a, b), c)


def _candidates(img: Image.Image) -> list[tuple[tuple[int, int, int, int], str]]:
    """Riquadri con il tipo di passata che li ha trovati."""
    if img.width < 8 or img.height < 8:
        return []
    rgb = np.asarray(img.convert("RGB"))
    k = min(1.0, WIDTH / img.width)
    if k < 1:
        rgb = cv2.resize(rgb, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    ch = cv2.split(rgb)
    # Bordo: massimo del gradiente morfologico sui tre canali (colori a pari luminosità).
    ker = np.ones((3, 3), np.uint8)
    grad = _cmax(*(cv2.morphologyEx(c, cv2.MORPH_GRADIENT, ker) for c in ch))
    _, edge = cv2.threshold(grad, EDGE_THRESHOLD - 1, 255, cv2.THRESH_BINARY)

    # Prima passata: linee lunghe (salti di colore tra righe o colonne vicine, che il
    # testo non allinea per tanti pixel) e zone che racchiudono.
    dy = _cmax(*(cv2.absdiff(c[1:], c[:-1]) for c in ch))
    dx = _cmax(*(cv2.absdiff(c[:, 1:], c[:, :-1]) for c in ch))
    _, dy = cv2.threshold(dy, LINE_THRESHOLD - 1, 255, cv2.THRESH_BINARY)
    _, dx = cv2.threshold(dx, LINE_THRESHOLD - 1, 255, cv2.THRESH_BINARY)
    # Agli incroci delle griglie i segmenti si interrompono: un tratto corto che tocca
    # le linee dell'altra direzione si allunga con loro e passa l'apertura.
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

    # Seconda passata: blob compatti, senza le linee.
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
    """Riquadri (x1, y1, x2, y2) degli elementi probabilmente cliccabili."""
    return [b for b, _ in _candidates(img)]
