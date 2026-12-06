# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il ruolo di un elemento letto dai pixel (review.py): pulsante, campo, casella, opzione...

La revisione trova scritte, icone e rettangoli, ma non sa cosa siano: «Salva» può essere un
pulsante o un testo, un rettangolo vuoto un campo o una tendina. Qui lo decidono regole fisse
sulle convenzioni grafiche che i controlli hanno da Windows 3 in poi, e quando nessuna regola è
sicura il ruolo resta vuoto: meglio niente che un ruolo sbagliato detto a chi non vede.

Misura (tools/train_roles.py --regole, 246 schermate: app del PC con le etichette di UI
Automation e maschere in stile Windows 98, XP, 7, browser e terminale): quando una regola dice un
ruolo ha ragione 91-100 volte su 100 secondo il ruolo, e lo stato di caselle e opzioni è giusto 110
volte su 113. Un classificatore addestrato sugli stessi dati (in tools/train_roles.py) imparava
lo stile delle schermate e su temi mai visti si fermava al 62%: per questo non si usa.
"""

import re

import numpy as np

from .i18n import _, pgettext

# Le chiavi interne (restano in italiano: le salva e le legge anche tools/addestra_ruoli.py).
ROLES = ["pulsante", "campo", "casella", "opzione", "tendina", "scheda", "voce", "testo"]


def spoken_role(role: str) -> str:
    """Il ruolo come lo si dice a voce, nella lingua di Grillo; una chiave sconosciuta resta com'è."""
    spoken_texts = {"pulsante": _("button"), "campo": _("field"), "casella": pgettext("role found on screen", "check box"), "opzione": _("option"),
             "tendina": _("drop-down"), "scheda": _("tab"), "voce": _("item"), "testo": _("text")}
    return spoken_texts.get(role, role)


def spoken_state(state: str) -> str:
    """Lo stato di una casella o di un'opzione come lo si dice a voce (le chiavi restano in italiano)."""
    spoken_texts = {"selezionata": _("checked"), "non selezionata": _("not checked"), "scelta": pgettext("option found on screen", "selected"),
             "non scelta": pgettext("option found on screen", "not selected")}
    return spoken_texts.get(state, state)


# --- regole fisse -------------------------------------------------------------------------------
# Il classificatore impara lo stile delle schermate e su un tema mai visto sbaglia (62% su temi e
# app esclusi dall'addestramento). Le convenzioni dei controlli invece sono le stesse da Windows 3
# in poi: il quadratino accanto alla scritta è una casella, il cerchio un'opzione, la freccia in
# fondo al rettangolo una tendina. Qui ogni regola guarda solo quello, e tools/addestra_ruoli.py
# --regole misura quanto spesso ha ragione.

JUMP = 40  # salto di colore (0-255) che fa bordo
SATURATION = 0.3  # oltre, il contorno è colorato: un'icona, non una casella


def _edges(rgb: np.ndarray) -> np.ndarray:
    import cv2

    g = cv2.morphologyEx((rgb * 255).astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    return g.max(axis=2) >= JUMP


def _mark_on_left(edges: np.ndarray, lum: np.ndarray, x0: int, y0: int, x1: int, y1: int, rgb=None):
    """Il quadratino o il cerchietto subito a sinistra di una scritta: (forma, spuntato, rettangolo)
    oppure None. Forma «quadrato» o «cerchio»; spuntato se dentro c'è un segno."""
    import cv2

    H, W = edges.shape
    h = y1 - y0
    cy = (y0 + y1) // 2
    ax0, ax1 = max(0, x0 - int(2.6 * h) - 4), max(0, x0 - 1)
    ay0, ay1 = max(0, cy - h - 2), min(H, cy + h + 3)
    if ax1 - ax0 < 6 or ay1 - ay0 < 6:
        return None
    zone = edges[ay0:ay1, ax0:ax1].astype(np.uint8)
    n, labels, stats, __ = cv2.connectedComponentsWithStats(zone, connectivity=8)
    best = None
    for k in range(1, n):
        x, y, w, hh, area = stats[k]
        side = max(w, hh)
        if not (0.55 * h <= side <= 1.5 * h + 3 and side >= 8) or not 0.8 <= w / hh <= 1.25:
            continue
        if abs(ay0 + y + hh / 2 - (y0 + y1) / 2) > 0.3 * h + 1:
            continue  # non è centrato sulla riga della scritta
        if ax0 + x + w < x0 - 1.4 * h - 6:
            continue  # troppo lontano dalla scritta
        if not (y <= cy - ay0 <= y + hh):
            continue  # non sta sulla stessa riga
        if best is None or x + w > best[0] + best[2]:
            best = (x, y, w, hh, k)
    if best is None:
        return None
    x, y, w, hh, k = best
    chunk = labels[y:y + hh, x:x + w] == k
    if rgb is not None:
        # Il bordo di una casella o di un'opzione è grigio o appena tinto; un'icona (la cartella
        # gialla accanto a una voce di elenco) è colorata.
        px = rgb[ay0 + y:ay0 + y + hh, ax0 + x:ax0 + x + w][chunk]
        sat = (px.max(axis=1) - px.min(axis=1)) / np.maximum(px.max(axis=1), 1e-3)
        if np.median(sat) > SATURATION:
            return None
        m = max(2, min(w, hh) // 4)
        inside = rgb[ay0 + y + m:ay0 + y + hh - m, ax0 + x + m:ax0 + x + w - m].reshape(-1, 3)
        if inside.size and np.median((inside.max(1) - inside.min(1)) / np.maximum(inside.max(1), 1e-3)) > SATURATION:
            return None  # pieno di colore: un'icona (la cartella gialla), non una casella
    # Il contorno: in un quadrato gli angoli sono pieni, in un cerchio vuoti.
    c = max(1, min(w, hh) // 6)
    corners = [chunk[:c, :c].any(), chunk[:c, -c:].any(), chunk[-c:, :c].any(), chunk[-c:, -c:].any()]
    # Deve essere un contorno chiuso (un anello), non una macchia piena o un'icona qualsiasi.
    ring = chunk[0, :].mean() + chunk[-1, :].mean() + chunk[:, 0].mean() + chunk[:, -1].mean()
    # Il contorno passa per il centro dei quattro lati (un cerchio chiuso, non una freccia o uno scudo).
    halves = [chunk[:c + 1, w // 2 - c:w // 2 + c + 1].any(), chunk[-c - 1:, w // 2 - c:w // 2 + c + 1].any(),
             chunk[hh // 2 - c:hh // 2 + c + 1, :c + 1].any(), chunk[hh // 2 - c:hh // 2 + c + 1, -c - 1:].any()]
    if sum(corners) >= 3 and ring >= 2.6:
        form = "quadrato"
    elif sum(corners) <= 1 and sum(halves) >= 3:
        form = "cerchio"
    else:
        return None
    # Spuntato: dentro, lontano dal bordo, c'è un segno (la spunta, la x, il pallino).
    m = max(2, min(w, hh) // 4)
    inner = lum[ay0 + y + m:ay0 + y + hh - m, ax0 + x + m:ax0 + x + w - m]
    if form == "cerchio" and inner.size:
        # Nel cerchio il quadrato interno tocca l'anello sulle diagonali: si guarda solo il disco
        # centrale, e il resto prende il colore di fondo.
        yy, xx = np.mgrid[:inner.shape[0], :inner.shape[1]]
        r2 = ((yy - (inner.shape[0] - 1) / 2) ** 2 + (xx - (inner.shape[1] - 1) / 2) ** 2)
        inner = np.where(r2 <= (0.3 * min(w, hh)) ** 2, inner, np.median(inner))
    ticked = inner.size > 0 and float(inner.max() - inner.min()) > 0.35
    if ticked and form == "quadrato":
        # Una spunta o una x è un segno solo, scuro su un fondo uniforme; un'icona ha più colori e
        # più pezzi. Si contano i pezzi del segno nell'interno.
        import cv2

        inner_background = np.median(inner)
        inner_mark = (np.abs(inner - inner_background) > 0.25).astype(np.uint8)
        chunks = cv2.connectedComponents(inner_mark, connectivity=8)[0] - 1
        if chunks > 2 or inner_mark.mean() > 0.6:
            return None
        # Un segno simmetrico in tutti e due i versi è il + o il − che apre una voce d'albero.
        if inner_mark.any() and (inner_mark == inner_mark[:, ::-1]).mean() > 0.9 and (inner_mark == inner_mark[::-1, :]).mean() > 0.9:
            return None
    if ticked and form == "cerchio":
        import cv2

        inner_background = np.median(inner)
        inner_mark = (np.abs(inner - inner_background) > 0.25).astype(np.uint8)
        if cv2.connectedComponents(inner_mark, connectivity=8)[0] - 1 > 1:
            return None  # il pallino è uno solo
    return form, ticked, (ax0 + x, ay0 + y, ax0 + x + w, ay0 + y + hh)


def _right_arrow(lum: np.ndarray, c0: int, c1: int, c2: int, c3: int, text_end: int = 0) -> bool:
    """Nella parte destra del rettangolo, o subito fuori (in Windows XP il pulsantino della freccia
    è un pezzo a sé, attaccato al campo), c'è una freccia verso il basso (▼ o ⌄)."""
    h = c3 - c1
    # Dentro: dopo la fine del testo, che non deve finire nella zona (le ultime lettere di «Salva»).
    if _arrow(lum[c1 + 2:c3 - 2, max(c0, c2 - h - 2, text_end + 2):c2 - 2]):
        return True
    outside = lum[c1:c3, c2:min(lum.shape[1], c2 + h)]
    if outside.size == 0:
        return False
    # Fuori conta solo un pulsantino attaccato al campo: il suo bordo comincia subito dopo la
    # cornice. Uno staccato è un altro controllo (il pulsante accanto).
    columns = np.where((np.abs(outside - np.median(outside)) > 0.06).mean(axis=0) > 0.25)[0]
    if not len(columns) or columns[0] > 4:
        return False
    return _arrow(outside[2:-2])


def _arrow(zone: np.ndarray) -> bool:
    """Una macchia più larga che alta, che si stringe andando giù."""
    if zone.size == 0 or zone.shape[0] < 5 or zone.shape[1] < 5:
        return False
    bottom = np.median(zone)
    mark_one = np.abs(zone - bottom) > 0.3
    lines = np.where(mark_one.any(axis=1))[0]
    if len(lines) < 2:
        return False
    # Togli il bordo del pulsantino della freccia: stanghette verticali alte e righe orizzontali lunghe
    full_columns = mark_one.sum(axis=0) > 0.7 * zone.shape[0]
    mark_one[:, full_columns] = False
    full_lines = mark_one.sum(axis=1) > 0.7 * zone.shape[1]
    mark_one[full_lines, :] = False
    lines = np.where(mark_one.any(axis=1))[0]
    if len(lines) < 2:
        return False
    widths = []
    for r in range(lines[0], lines[-1] + 1):
        xs = np.where(mark_one[r])[0]
        widths.append(xs[-1] - xs[0] + 1 if len(xs) else 0)
    top, wide = len(widths), max(widths)
    if not (3 <= wide <= 0.8 * zone.shape[1] and top <= 0.7 * zone.shape[0] and wide >= top):
        return False
    return widths[0] >= widths[-1] + 2 or widths[0] > 1.5 * max(1, widths[-1])


def rules(img, elements, window=None) -> list[dict]:
    """Per ogni elemento: {"ruolo": ..., "stato": ..., "segno": rettangolo del quadratino o None, e
    "testo" se la scritta va corretta (il simbolo letto al posto della casella tolto)}. Ruolo vuoto
    quando nessuna regola è sicura."""
    rgb = np.asarray(img.convert("RGB"), dtype=np.float32) / 255
    lum = rgb.mean(axis=2)
    edges = _edges(rgb)
    H, W = lum.shape
    ox, oy = (window[0], window[1]) if window else (0, 0)
    out = []
    for e in elements:
        x0, y0, x1, y1 = e.rect[0] - ox, e.rect[1] - oy, e.rect[2] - ox, e.rect[3] - oy
        h = max(2, y1 - y0)
        text = (getattr(e, "text", "") or "").strip()
        r = {"ruolo": "", "stato": "", "segno": None}
        c = getattr(e, "frame", None)
        if text and c is None and 6 <= h <= 40:
            mark_one = _mark_on_left(edges, lum, x0, y0, x1, y1, rgb)
            words = text.split(maxsplit=1)
            if not mark_one and len(words) == 2 and (re.fullmatch(r"[^\w\s]{1,2}", words[0])
                                                   or words[0] in ("O", "o", "0", "D", "Q", "Ø", "ø")):
                # L'OCR ha letto la casella spuntata come un simbolo e l'ha attaccata alla scritta
                # («@ Cliente attivo»): il quadratino sta all'inizio della scritta, non prima.
                mark_one = _mark_on_left(edges, lum, x0 + int(1.8 * h) + 2, y0, x1, y1, rgb)
                if mark_one and mark_one[2][0] <= x0 + 2:
                    r["testo"] = words[1]
                else:
                    mark_one = None
            if mark_one:
                form, ticked, sr = mark_one
                r.update({"ruolo": "casella" if form == "quadrato" else "opzione",
                          "stato": ("selezionata" if form == "quadrato" else "scelta") if ticked else
                                   ("non selezionata" if form == "quadrato" else "non scelta"),
                          "segno": (sr[0] + ox, sr[1] + oy, sr[2] + ox, sr[3] + oy)})
        if not r["ruolo"]:
            frame = c or (e.rect if getattr(e, "kind", "") == "campo" else None)
            if frame:
                c0, c1, c2, c3 = frame[0] - ox, frame[1] - oy, frame[2] - ox, frame[3] - oy
                cw = max(2, c2 - c0)
                chunk = rgb[c1 + 2:c3 - 2, c0 + 2:c2 - 2].reshape(-1, 3)
                colored = chunk.size > 0 and np.median(
                    (chunk.max(1) - chunk.min(1)) / np.maximum(chunk.max(1), 1e-3)) > SATURATION
                if _right_arrow(lum, c0, c1, c2, c3, x1 if text else 0) and (not text or x1 < c2 - 0.6 * (c3 - c1)):
                    r["ruolo"] = "tendina"
                elif not text and not colored:
                    r["ruolo"] = "campo"
                elif (c3 - c1) <= 3.2 * h:
                    center = abs((x0 + x1) / 2 - (c0 + c2) / 2) / cw
                    if center <= 0.1 and (x1 - x0) <= 0.85 * cw:
                        r["ruolo"] = "pulsante"
                    elif (x0 - c0) <= 0.2 * cw and (x1 - x0) <= 0.75 * cw and not colored                             and not edges[c1 + 3:c3 - 3, c0 + 3:max(c0 + 3, x0 - 2)].any()                             and not edges[c1 + 3:c3 - 3, max(x1 + 2, c2 - (c3 - c1)):c2 - 3].any():
                        # Scritta a sinistra, e niente prima (un'icona: è un pulsante) né in fondo (un
                        # simbolo: una tendina o un'intestazione che si richiude).
                        r["ruolo"] = "campo"  # una barra colorata con la scritta a sinistra è un titolo
            elif text.endswith(":") and len(text) >= 3:
                r["ruolo"] = "testo"  # un'etichetta: «Nome:»
        out.append(r)
    return out
