# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Revisione dello schermo: le finestre che UI Automation non vede dentro, rese navigabili.

Un'app in sessione remota, un programma Java senza Access Bridge o uno disegnato a mano per il
lettore sono solo pixel: «Leggi finestra» ne legge le scritte di fila, ma non ci si può fermare su
una e cliccarla. Qui le scritte (OCR) e gli elementi senza testo (detect.py: icone, caselle, campi
vuoti) diventano un elenco nell'ordine di lettura, che il lettore scorre con le frecce e clicca col
mouse con Invio.

Tutto in locale e senza modello: mezzo secondo, un secondo a schermata. È la base su cui il passo
successivo del piano mette i ruoli e i nomi dati dalla vista.
"""

import ctypes
import logging
import time
from ctypes import wintypes
from dataclasses import dataclass

from .i18n import _

log = logging.getLogger("grillo.review")
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND

ICON_MAX = 64  # un elemento senza testo più grande di così è un riquadro (campo, area), non un'icona
# Un rettangolo disegnato di queste misure (pixel) è un campo o un pulsante; più grande è un pannello.
RECT_MIN_W, RECT_MAX_W, RECT_MIN_H, RECT_MAX_H = 30, 900, 16, 80
RECT_JUMP = 20  # salto di colore (0-255) che fa bordo per i rettangoli
# Parole sulla stessa riga più distanti di tante altezze sono elementi diversi. L'OCR ne usa 1,2: qui
# meno, perché le voci di un menu o di una barra («File Modifica Visualizza») vanno raggiunte una
# per una (GroundCUA, parte sviluppo: 91,5% degli elementi trovati con 1,2, 94,4% con 0,6).
GAP = 0.6
MAX_CROPS = 60  # letture OCR in più, sui ritagli, per schermata (ognuna qualche centesimo di secondo)


@dataclass
class Element:
    text: str                           # vuoto per icone e riquadri
    kind: str                            # «scritta», «icona» o «riquadro»
    rect: tuple[int, int, int, int]      # sullo schermo, in pixel veri
    role: str = ""                      # pulsante, campo, casella... (ruoli.py), vuoto se incerto
    state: str = ""                      # per caselle e opzioni: selezionata, non selezionata...
    frame: tuple | None = None         # il rettangolo disegnato che contiene la scritta, se c'è

    @property
    def center(self) -> tuple[int, int]:
        return (self.rect[0] + self.rect[2]) // 2, (self.rect[1] + self.rect[3]) // 2


def _inside(rect, boxes) -> bool:
    cx, cy = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
    return any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in boxes)


def zone(rect: tuple[int, int, int, int], window: tuple[int, int, int, int]) -> str:
    """Dove sta un elemento nella finestra, a parole: «in alto a sinistra», «al centro»."""
    x = ((rect[0] + rect[2]) / 2 - window[0]) / max(1, window[2] - window[0])
    y = ((rect[1] + rect[3]) / 2 - window[1]) / max(1, window[3] - window[1])
    v = "in alto" if y < 0.2 else "in basso" if y > 0.8 else ""
    o = "a sinistra" if x < 0.25 else "a destra" if x > 0.75 else ""
    return " ".join(p for p in (v, o) if p) or "al centro"


def lines(elements: list[Element]) -> list[int]:
    """L'indice della riga di ogni elemento (elementi già nell'ordine di lettura): una riga nuova
    comincia quando il centro verticale si stacca da quello della riga di più di mezza altezza."""
    out, line, line_cy, line_h = [], -1, None, 0
    for e in elements:
        cy, h = (e.rect[1] + e.rect[3]) / 2, e.rect[3] - e.rect[1]
        if line_cy is None or abs(cy - line_cy) > max(h, line_h) / 2:
            line, line_cy, line_h = line + 1, cy, h
        out.append(line)
    return out


def rectangles(img) -> list[tuple[int, int, int, int]]:
    """I rettangoli disegnati che hanno la misura di un campo o di un pulsante (bordo chiuso, o
    fondo di un altro colore), in pixel dell'immagine. detect.py toglie le linee lunghe e di un campo
    vuoto lascia solo due stanghette: qui il campo si ritrova intero."""
    import cv2
    import numpy as np

    a = np.asarray(img.convert("RGB"))
    g = cv2.morphologyEx(a, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    # Soglia bassa: i campi di Windows 7 e successivi hanno il bordo grigio chiaro su bianco. Il
    # rumore lo fermano le condizioni sotto (bordo chiuso, buco grande quasi quanto il rettangolo).
    edge = (cv2.max(cv2.max(g[:, :, 0], g[:, :, 1]), g[:, :, 2]) >= RECT_JUMP).astype(np.uint8)
    # Un campo o un pulsante è un buco rettangolare nel bordo (l'interno), anche quando fuori il bordo
    # tocca altro (i due punti dell'etichetta accanto). Gli spazi tra le linee di una griglia o di una
    # tabella sono buchi uguali, ma uno attaccato all'altro: quelli no.
    contours, hierarchy = cv2.findContours(edge, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    holes = []
    for i, c in enumerate(contours):
        if hierarchy[0][i][3] == -1:
            continue  # è un contorno esterno
        x, y, w, h = cv2.boundingRect(c)
        x, y, w, h = x - 1, y - 1, w + 2, h + 2  # il buco sta dentro la linea del bordo
        if not (RECT_MIN_W <= w <= RECT_MAX_W and RECT_MIN_H <= h <= RECT_MAX_H) or w < h:
            continue
        if cv2.contourArea(c) < 0.9 * (w - 2) * (h - 2):  # non è un rettangolo
            continue
        holes.append((x, y, x + w, y + h))

    def neighbors(a, b) -> bool:  # attaccati lungo un lato, con una linea sola in mezzo
        above = min(a[2], b[2]) - max(a[0], b[0]) > 0.5 * min(a[2] - a[0], b[2] - b[0])
        flank = min(a[3], b[3]) - max(a[1], b[1]) > 0.5 * min(a[3] - a[1], b[3] - b[1])
        return (above and (abs(a[3] - b[1]) <= 4 or abs(b[3] - a[1]) <= 4)) or                (flank and (abs(a[2] - b[0]) <= 4 or abs(b[2] - a[0]) <= 4))

    out: list[tuple[int, int, int, int]] = []
    for r in holes:
        if any(o is not r and neighbors(r, o) for o in holes):
            continue
        r = (r[0] - 1, r[1] - 1, r[2] + 1, r[3] + 1)  # con la linea del bordo
        if all(_iou(r, o) < 0.8 for o in out):
            out.append(r)
    # Del bordo spesso escono due contorni, quello esterno e quello interno: resta il più grande.
    return [r for r in out if not any(o != r and o[0] <= r[0] and o[1] <= r[1] and o[2] >= r[2] and o[3] >= r[3]
                                      and _iou(r, o) > 0.6 for o in out)]


def _ink(img):
    """Dove l'immagine cambia colore di colpo (bordi e tratti), come maschera di bool."""
    import cv2
    import numpy as np

    a = np.asarray(img.convert("RGB"))
    g = cv2.morphologyEx(a, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    return cv2.max(cv2.max(g[:, :, 0], g[:, :, 1]), g[:, :, 2]) >= 40


def _split(b, ink) -> list:
    """Un riquadro largo e basso fatto di pezzi separati da colonne vuote (i pulsanti Riduci,
    Ingrandisci, Chiudi; icone vicine in una barra) diventa un riquadro per pezzo. Le scritte no:
    tra le lettere le colonne vuote sono di un pixel, qui ne servono almeno 2."""
    col = ink[b[1]:b[3], b[0]:b[2]].any(axis=0)
    chunks, begin, empty_ones = [], None, 0
    for x, full in enumerate(list(col) + [False, False]):
        if full:
            if begin is None:
                begin = x
            empty_ones, end = 0, x
        elif begin is not None:
            empty_ones += 1
            if empty_ones >= 2:
                chunks.append((begin, end + 1))
                begin = None
    if len(chunks) < 2 or any(f - i < 6 for i, f in chunks):
        return [b]
    return [(b[0] + i, b[1], b[0] + f, b[3]) for i, f in chunks]


def _iou(a, b) -> float:
    ix, iy = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if ix <= 0 or iy <= 0:
        return 0.0
    i = ix * iy
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def _ocr_crop(img, r: tuple[int, int, int, int], origin: tuple[int, int]) -> str:
    """Le scritte di un pezzo dell'immagine. L'OCR di Windows, sulla finestra intera, salta spesso il
    testo dentro i pulsanti (misurato: «Salva», «Annulla» su fondo grigio, persi tutti e tre in riga,
    letti uno a uno); sul ritaglio li legge."""
    return _ocr_crop_where(img, r, origin)[0]


def _ocr_crop_where(img, r: tuple[int, int, int, int], origin: tuple[int, int]) -> tuple[str, tuple | None]:
    """Come _ocr_ritaglio, con il riquadro delle scritte sullo schermo (None se non ce ne sono)."""
    from . import ocr

    m = 3
    box = (max(0, r[0] - m), max(0, r[1] - m), min(img.width, r[2] + m), min(img.height, r[3] + m))
    read_back = [(" ".join(t.split()), q) for t, q in ocr.read_image(img.crop(box), (origin[0] + box[0], origin[1] + box[1]))
             if t.strip()]
    if not read_back:
        return "", None
    return " ".join(t for t, _ in read_back), (min(q[0] for _, q in read_back), min(q[1] for _, q in read_back),
                                           max(q[2] for _, q in read_back), max(q[3] for _, q in read_back))


def read(rect: tuple[int, int, int, int], img=None, with_roles: bool = False) -> list[Element]:
    """Gli elementi della zona dello schermo (di solito una finestra), nell'ordine di lettura.
    img: un'immagine già catturata di quella zona (banco di prova). con_ruoli: anche il ruolo di
    ognuno, dalle regole di roles.py."""
    from . import detect, ocr

    t0 = time.perf_counter()
    if img is None:
        img = ocr.grab(rect)
    x0, y0 = rect[0], rect[1]

    def screen(b):
        return x0 + b[0], y0 + b[1], x0 + b[2], y0 + b[3]

    elements = [Element(" ".join(t.split()), "scritta", r)
                for t, r in ocr.read_image(img, (x0, y0), gap=GAP) if t.strip()]
    t_ocr = time.perf_counter() - t0
    crops = 0
    ink = _ink(img)
    rects = rectangles(img)
    edges = [(r[0] - 4, r[1] - 4, r[2] + 4, r[3] + 4) for r in rects]
    inner_rects = [(r[0] + 4, r[1] + 4, r[2] - 4, r[3] - 4) for r in rects]
    proposals = []
    for b in detect.propose(img):
        w, h = b[2] - b[0], b[3] - b[1]
        if min(w, h) < 6 and max(w, h) > 4 * min(w, h) and _inside(b, edges) and not _inside(b, inner_rects):
            continue  # una stanghetta sul bordo di un campo: il pezzo del bordo, non un elemento
        if max(w, h) < 12 and (b[0] <= 2 or b[2] >= img.width - 2) and (b[1] <= 2 or b[3] >= img.height - 2):
            continue  # un puntino nell'angolo: l'angolo arrotondato della finestra
        proposals.extend(_split(b, ink) if w > 2.2 * h else [b])
    # Campi e pulsanti disegnati. Un rettangolo con dentro una scritta già letta è quella scritta (il
    # clic va comunque al centro); uno con dentro altri elementi è un contenitore (una barra degli
    # strumenti): restano loro. Se no si legge il ritaglio, e se è vuoto è un campo.
    # Una scritta che entra in un campo è l'etichetta più il valore («CAP: 20100»): l'OCR le ha unite
    # perché vicine. Si divide sul bordo del campo e si rileggono i due pezzi.
    for b in rects:
        r = screen(b)
        for e in list(elements):
            if e.text and e.rect[0] < r[0] - 2 and r[0] + 4 < e.rect[2] and e.rect[1] < r[3] and r[1] < e.rect[3]:
                chunks = [(e.rect[0], e.rect[1], r[0] - 1, e.rect[3]), (r[0] + 2, e.rect[1], min(e.rect[2], r[2] - 2), e.rect[3])]
                new_ones = []
                for q in chunks:
                    t = _ocr_crop(img, (q[0] - x0, q[1] - y0, q[2] - x0, q[3] - y0), (x0, y0))
                    if t:
                        new_ones.append(Element(t, "scritta", q))
                crops += 2
                if new_ones:
                    elements.remove(e)
                    elements.extend(new_ones)
    fields = []
    for b in rects:
        r = screen(b)
        contained = [e for e in elements if _inside(e.rect, [r])]
        if contained:
            for e in contained:  # la scritta sta in un campo o in un pulsante: serve a capire quale
                if e.frame is None or (r[2] - r[0]) * (r[3] - r[1]) < (e.frame[2] - e.frame[0]) * (e.frame[3] - e.frame[1]):
                    e.frame = r
            continue
        inside = (b[0] + 3, b[1] + 3, b[2] - 3, b[3] - 3)
        if any(_inside(p, [inside]) and (p[2] - p[0]) * (p[3] - p[1]) < 0.5 * (b[2] - b[0]) * (b[3] - b[1])
               for p in proposals):
            continue
        text, where = _ocr_crop_where(img, b, (x0, y0)) if crops < MAX_CROPS else ("", None)
        crops += 1
        # La scritta resta dove sta davvero, con il rettangolo come cornice: dove sta dentro dice
        # se è un pulsante (al centro) o il valore di un campo (a sinistra).
        elements.append(Element(text, "scritta", where, frame=r) if text else Element("", "campo", r))
        fields.append(r)
    written_ones = [e.rect for e in elements if e.text]
    for b in proposals:
        r = screen(b)
        w, h = r[2] - r[0], r[3] - r[1]
        # Le scritte le ha già l'OCR, con il loro testo; i campi sono già presi: qui restano icone,
        # caselle, e le scritte che l'OCR della finestra intera ha saltato.
        # Un riquadro che contiene una scritta ma è molto più grande è un'altra cosa (l'icona e la
        # sua scritta prese insieme, un gruppo): resta.
        area = w * h
        if _inside(r, written_ones) or _inside(r, fields) or any(
                _inside(s, [r]) and area <= 2.5 * (s[2] - s[0]) * (s[3] - s[1]) for s in written_ones):
            continue
        word = w >= 2 * h and w >= 20  # ha la forma di una scritta: vale la pena rileggerla
        text = _ocr_crop(img, b, (x0, y0)) if word and crops < MAX_CROPS else ""
        crops += word
        kind = "scritta" if text else "icona" if max(w, h) <= ICON_MAX else "riquadro"
        elements.append(Element(text, kind, r))
    ordered = ocr._reading_order([(e, e.rect) for e in elements])
    result = [e for e, _ in ordered]
    # Le scritte rilette dal ritaglio di un elemento del rilevatore non sanno ancora se stanno in un
    # rettangolo disegnato: il più piccolo che le contiene è la loro cornice.
    screen_rects = [screen(b) for b in rects]
    for e in result:
        if e.text and e.frame is None:
            outside = [r for r in screen_rects if _inside(e.rect, [r])
                     and (r[2] - r[0]) * (r[3] - r[1]) <= 12 * max(1, (e.rect[2] - e.rect[0]) * (e.rect[3] - e.rect[1]))]
            if outside:
                e.frame = min(outside, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
    if with_roles and result:
        from . import roles

        marks = []
        for e, r in zip(result, roles.rules(img, result, rect)):
            e.role, e.state = r["ruolo"], r["stato"]
            if r.get("testo"):
                e.text = r["testo"]
            if r["segno"]:
                marks.append(r["segno"])
        # Il quadratino della casella o il cerchietto dell'opzione ora fanno parte della scritta:
        # non restano come un'icona a sé prima di lei.
        result = [e for e in result if e.text or not _inside(e.rect, marks)]
    log.info("Revisione: %d elementi (%d scritte) in %.2fs, OCR %.2fs, %d ritagli", len(result),
             sum(1 for e in elements if e.text), time.perf_counter() - t0, t_ocr, crops)
    return result


def click(e: Element, window: int, how_many: int = 1, right: bool = False) -> str:
    """Clic vero del mouse al centro dell'elemento. Prima controlla che in quel punto ci sia
    proprio la finestra rivista: se nel frattempo qualcosa la copre, non clicca. Torna una stringa
    vuota se ha cliccato, altrimenti il motivo."""
    x, y = e.center
    below = user32.WindowFromPoint(wintypes.POINT(x, y))
    root = user32.GetAncestor(below, 2) if below else None  # GA_ROOT
    if not root or int(root) != int(window):
        return _("Another window is now at that point")
    down, up = (0x0008, 0x0010) if right else (0x0002, 0x0004)
    user32.SetCursorPos(x, y)
    for __ in range(how_many):
        user32.mouse_event(down, 0, 0, 0, 0)
        user32.mouse_event(up, 0, 0, 0, 0)
    return ""


def area(window: int) -> tuple[int, int, int, int]:
    """La parte interna della finestra, sullo schermo: senza bordi invisibili, ombra e barra del
    titolo. Il titolo lo dice già Grillo+T, e i pulsanti Riduci e Chiudi tra gli elementi da cliccare
    sarebbero solo una trappola."""
    r = wintypes.RECT()
    user32.GetClientRect(window, ctypes.byref(r))
    p = wintypes.POINT(0, 0)
    user32.ClientToScreen(window, ctypes.byref(p))
    return p.x, p.y, p.x + r.right, p.y + r.bottom
