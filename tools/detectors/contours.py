# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Proposte di elementi cliccabili da bordi e contorni, senza addestramento.

Gradiente morfologico sulla scala di grigi, soglia e una breve chiusura orizzontale
che unisce le lettere; findContours con la gerarchia dice cosa sta dentro a cosa.
Le "foglie" vicine sulla stessa riga e nella stessa cornice diventano una scritta,
una cornice con dentro un solo oggetto (pulsante, campo) prende il suo posto, i buchi
delle griglie diventano celle. Rettangoli filtrati per dimensione e proporzioni, poi NMS.
"""

import cv2
import numpy as np
from PIL import Image

GRAD_THRESHOLD = 24     # salto di grigio che fa bordo
EDGE = "grad"
CLOSE = (1, 3)          # chiusura (righe, colonne): unisce le lettere di una parola
MAX_WORK_SIDE = 2200    # sopra si dimezza l'immagine (schermi ad alta densità)
MIN_SIDE = 6            # lati ammessi per una proposta (pixel dell'immagine di lavoro)
MIN_SHORT = 3
MAX_SIDE = 400
MAX_ASPECT = 12
LEAF_MIN = 2            # pezzi più piccoli di così non entrano nemmeno nelle scritte
LINE_GAP = 0.45         # parole sulla stessa riga più vicine di tante altezze: una scritta
LINE_MAX_H = 40
WORD_ASPECT = 1.2       # più larga di così è una parola, più stretta di THIN_ASPECT un segno
THIN_ASPECT = 0.8
GRID_MAX = 30          # oltre tante celle vuote un pezzo è una griglia
FRAME_RATIO = 6.0       # cornice con un solo oggetto dentro, al massimo tante volte più grande
RING = 2                # cornice esterna (pixel) in cui si misura la densità di bordi
RING_MAX = 1.0
NMS_IOU = 0.6


def _groups(boxes: np.ndarray, link) -> np.ndarray:
    """Etichetta di gruppo per ogni riquadro: unisce le coppie sulla stessa riga per cui link è vero."""
    n = len(boxes)
    labels = np.arange(n)
    if n < 2:
        return labels
    order = np.argsort(boxes[:, 1], kind="stable")
    y1 = boxes[order, 1]
    h = boxes[order, 3] - boxes[order, 1]
    end = np.searchsorted(y1, y1 + h, side="right")
    counts = np.maximum(end - np.arange(n) - 1, 0)
    if not counts.sum():
        return labels
    i = np.repeat(np.arange(n), counts)
    j = i + 1 + np.arange(counts.sum()) - np.repeat(np.cumsum(counts) - counts, counts)
    i, j = order[i], order[j]
    keep = link(i, j)
    i, j = i[keep], j[keep]
    while len(i):
        m = np.minimum(labels[i], labels[j])
        new = labels.copy()
        np.minimum.at(new, i, m)
        np.minimum.at(new, j, m)
        new = new[new]
        if np.array_equal(new, labels):
            break
        labels = new
    return labels


def _union(boxes: np.ndarray, labels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Riquadro che contiene ogni gruppo, e il gruppo di ogni riquadro."""
    _, inv = np.unique(labels, return_inverse=True)
    k = inv.max() + 1 if len(inv) else 0
    out = np.empty((k, 4), np.float32)
    out[:, :2], out[:, 2:] = np.inf, -np.inf
    for c, f in ((0, np.minimum), (1, np.minimum), (2, np.maximum), (3, np.maximum)):
        col = out[:, c].copy()
        f.at(col, inv, boxes[:, c])
        out[:, c] = col
    return out, inv


def _size_ok(b: np.ndarray) -> np.ndarray:
    w, h = b[:, 2] - b[:, 0], b[:, 3] - b[:, 1]
    return ((np.minimum(w, h) >= MIN_SHORT) & (np.maximum(w, h) >= MIN_SIDE) & (w <= MAX_SIDE) & (h <= MAX_SIDE)
            & (w <= MAX_ASPECT * h) & (h <= MAX_ASPECT * w))


def _area(b: np.ndarray) -> np.ndarray:
    return (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])


def _ring_density(mask: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Quota di pixel di bordo nella cornice appena fuori da ogni riquadro: alta nelle foto."""
    ii = cv2.integral(mask)
    hh, ww = mask.shape

    def total(d):
        x1 = np.clip(b[:, 0] - d, 0, ww).astype(int)
        y1 = np.clip(b[:, 1] - d, 0, hh).astype(int)
        x2 = np.clip(b[:, 2] + d, 0, ww).astype(int)
        y2 = np.clip(b[:, 3] + d, 0, hh).astype(int)
        return ii[y2, x2] - ii[y1, x2] - ii[y2, x1] + ii[y1, x1], (x2 - x1) * (y2 - y1)

    s1, a1 = total(1)
    s2, a2 = total(1 + RING)
    return (s2 - s1) / np.maximum(a2 - a1, 1)


def propose(img: Image.Image) -> list[tuple[int, int, int, int]]:
    if img.width < 8 or img.height < 8:
        return []
    gray = np.asarray(img.convert("L"))
    scale = 1.0
    if max(gray.shape) > MAX_WORK_SIDE:
        scale = 0.5
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    if EDGE == "grad":
        grad = cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
        mask = (grad > GRAD_THRESHOLD).astype(np.uint8)
    elif EDGE == "canny":
        mask = (cv2.Canny(gray, GRAD_THRESHOLD * 2, GRAD_THRESHOLD * 4) > 0).astype(np.uint8)
    else:
        g = gray.astype(np.int16)
        mask = np.zeros(gray.shape, np.uint8)
        dx = np.abs(g[:, 1:] - g[:, :-1]) > GRAD_THRESHOLD
        dy = np.abs(g[1:] - g[:-1]) > GRAD_THRESHOLD
        mask[:, :-1] |= dx
        mask[:-1] |= dy
    if CLOSE != (1, 1):
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones(CLOSE, np.uint8))
    contours, hier = cv2.findContours(mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return []
    r = np.array([cv2.boundingRect(c) for c in contours], np.float32)
    box = np.column_stack([r[:, 0], r[:, 1], r[:, 0] + r[:, 2], r[:, 1] + r[:, 3]])
    parent = hier[0][:, 3]
    n = len(box)
    # profondità: pari i contorni esterni dei pezzi, dispari i loro buchi
    depth = np.zeros(n, int)
    p = parent.copy()
    while (p >= 0).any():
        depth += p >= 0
        p = np.where(p >= 0, parent[np.maximum(p, 0)], -1)
    outer = depth % 2 == 0
    ok = _size_ok(box)
    hole = np.where(outer, parent, -1)                 # il buco in cui sta un pezzo (-1: sfondo)
    full = np.zeros(n, bool)
    full[hole[outer & (hole >= 0)]] = True             # buchi con qualcosa dentro
    owner = np.where(parent >= 0, parent, 0)           # il pezzo a cui appartiene un buco
    frame = np.zeros(n, bool)
    frame[owner[full]] = True                          # pezzi con qualcosa nei buchi
    leaf = outer & ~frame & (np.maximum(r[:, 2], r[:, 3]) >= LEAF_MIN)
    # foglie dello stesso buco affiancate sulla stessa riga: una scritta
    li = np.nonzero(leaf)[0]
    lb = box[li]
    lh = lb[:, 3] - lb[:, 1]
    lw = lb[:, 2] - lb[:, 0]
    wide = lw > WORD_ASPECT * lh
    thin = lw < THIN_ASPECT * lh
    lhole = hole[li]

    def link(i, j):
        hmin, hmax = np.minimum(lh[i], lh[j]), np.maximum(lh[i], lh[j])
        oy = np.minimum(lb[i, 3], lb[j, 3]) - np.maximum(lb[i, 1], lb[j, 1])
        gap = np.maximum(lb[j, 0] - lb[i, 2], lb[i, 0] - lb[j, 2])
        textlike = (wide[i] | thin[i]) & (wide[j] | thin[j]) & (wide[i] | wide[j] | (thin[i] & thin[j]))
        return ((lhole[i] == lhole[j]) & (oy > 0.6 * hmin) & (hmax < 1.6 * hmin) & (gap > -2)
                & (gap < LINE_GAP * hmax) & textlike & (hmax <= LINE_MAX_H))

    lines, inv = _union(lb, _groups(lb, link))
    line_hole = np.full(len(lines), -1)
    line_hole[inv] = lhole
    line_ok = _size_ok(lines)
    # cornici: pezzi con qualcosa dentro e buchi di pezzi troppo grandi (celle, caselle);
    # delle griglie fitte (fogli di calcolo) solo i buchi non vuoti
    cell = ok & ~outer & ~ok[owner]
    cells = np.bincount(owner[cell], minlength=n)
    cell &= full | (cells[owner] <= GRID_MAX)
    frames = np.nonzero((ok & outer & frame) | cell)[0]
    # una cornice con una sola scritta dentro, non troppo più grande, prende il suo posto
    kids: dict[int, list[int]] = {}
    for k in np.nonzero(line_ok & (line_hole >= 0))[0]:
        kids.setdefault(int(line_hole[k]), []).append(k)
        kids.setdefault(int(owner[line_hole[k]]) + n, []).append(k)  # anche per il pezzo del buco
    lines_area, action = _area(lines), _area(box)
    drop = np.zeros(len(lines), bool)
    for f in frames:
        ks = kids.get(int(f) + n if outer[f] else int(f), [])
        if len(ks) == 1 and action[f] <= FRAME_RATIO * lines_area[ks[0]]:
            drop[ks[0]] = True
    out = np.vstack([lines[line_ok & ~drop], box[frames]])
    if len(out) and RING_MAX < 1:
        out = out[_ring_density(mask, out) <= RING_MAX]
    if len(out) > 1:
        xywh = np.column_stack([out[:, :2], out[:, 2:] - out[:, :2]]).tolist()
        score = (1.0 / (1.0 + _area(out))).tolist()
        keep = np.array(cv2.dnn.NMSBoxes(xywh, score, 0.0, NMS_IOU), int).reshape(-1)
        out = out[keep]
    out = out / scale
    return [tuple(int(round(v)) for v in b) for b in out]
