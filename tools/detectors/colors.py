# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Rilevatore classico di elementi cliccabili per segmentazione di colore e contrasto locale.

Le zone piatte (stesso colore entro una tolleranza) grandi sono lo sfondo; tutto il resto
(scritte, icone, bordi, pulsanti colorati, caselle) è primo piano. Le macchie di primo piano,
unite a piccola distanza, diventano proposte. Per la velocità le zone si cercano su una
griglia ridotta (POOL), dopo aver calcolato il contrasto a piena risoluzione.
"""

import cv2
import numpy as np
from PIL import Image

# Con PIL.ImageGrab e onnxruntime già caricati (come in Grillo) lo scheduler parallelo di
# OpenCV su Windows non parte ("Unknown C++ exception"): si lavora su un solo thread.
cv2.setNumThreads(1)

# Riduzione della griglia di lavoro (px dello schermo per cella); di più sugli schermi ad alta densità.
POOL = 2
# Differenza minima di colore (0-255) tra pixel vicini perché ci sia un bordo.
EDGE_TOL = 10
# Area minima (px dello schermo) di una zona piatta per considerarla sfondo.
BG_AREA = 1500
# Lunghezza minima (px dello schermo) di una riga orizzontale o verticale da togliere.
LINE_LEN = 40
# Chiusura (celle, larghezza x altezza) per unire i pezzi di un simbolo o le lettere di una parola.
JOIN = (3, 2)
# Misure accettate per una proposta (px dello schermo).
MIN_SIDE, MIN_LONG = 4, 7
MAX_W, MAX_H = 320, 120

Box = tuple[int, int, int, int]
_K3 = np.ones((3, 3), np.uint8)


def propose(img: Image.Image) -> list[Box]:
    """Riquadri (x1, y1, x2, y2) di elementi probabili, in pixel dell'immagine."""
    if img.width < 16 or img.height < 16:
        return []
    a = np.asarray(img if img.mode == "RGB" else img.convert("RGB"))
    dpi = img.width / 1920 if img.width > 2400 else 1.0  # schermi ad alta densità
    p = round(POOL * dpi)
    edge = _edges(a)
    h, w = edge.shape[0] // p, edge.shape[1] // p
    edge = cv2.resize(edge[:h * p, :w * p], (w, h), interpolation=cv2.INTER_AREA)
    fg = _foreground(edge > 0, p / dpi)
    _, _, st, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
    c = p / dpi  # px dello schermo per cella
    out = []
    for x, y, bw, bh, _ in st[1:]:
        if min(bw, bh) * c < MIN_SIDE or max(bw, bh) * c < MIN_LONG or bw * c > MAX_W or bh * c > MAX_H:
            continue
        out.append((int(x * p), int(y * p), int((x + bw) * p), int((y + bh) * p)))
    return out


def _edges(a: np.ndarray) -> np.ndarray:
    """255 dove il colore cambia rispetto ai vicini (gradiente morfologico, massimo sui canali)."""
    g = cv2.split(cv2.morphologyEx(a, cv2.MORPH_GRADIENT, _K3))
    g = cv2.max(cv2.max(g[0], g[1]), g[2])
    return cv2.threshold(g, EDGE_TOL - 1, 255, cv2.THRESH_BINARY)[1]


def _foreground(edge: np.ndarray, p: float) -> np.ndarray:
    """Primo piano sulla griglia ridotta: tutto tranne le grandi zone piatte, senza righe lunghe."""
    flat = (~edge).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(flat, connectivity=4)
    small = st[:, cv2.CC_STAT_AREA] < BG_AREA / (p * p)
    small[0] = True  # etichetta 0: celle con un bordo
    fg = small.astype(np.uint8)[lab]
    ln = max(3, round(LINE_LEN / p))
    lines = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((1, ln), np.uint8)) | \
        cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((ln, 1), np.uint8))
    fg[lines > 0] = 0
    return cv2.morphologyEx(fg, cv2.MORPH_CLOSE, np.ones((JOIN[1], JOIN[0]), np.uint8))
