# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il ruolo di un elemento letto dai pixel (revisione.py): pulsante, campo, casella, opzione...

La revisione trova scritte, icone e rettangoli, ma non sa cosa siano: «Salva» può essere un
pulsante o un testo, un rettangolo vuoto un campo o una tendina. Qui lo decidono regole fisse
sulle convenzioni grafiche che i controlli hanno da Windows 3 in poi, e quando nessuna regola è
sicura il ruolo resta vuoto: meglio niente che un ruolo sbagliato detto a chi non vede.

Misura (tools/addestra_ruoli.py --regole, 246 schermate: app del PC con le etichette di UI
Automation e maschere in stile Windows 98, XP, 7, browser e terminale): quando una regola dice un
ruolo ha ragione 91-100 volte su 100 secondo il ruolo, e lo stato di caselle e opzioni è giusto 110
volte su 113. Un classificatore addestrato sugli stessi dati (in tools/addestra_ruoli.py) imparava
lo stile delle schermate e su temi mai visti si fermava al 62%: per questo non si usa.
"""

import re

import numpy as np

from .i18n import _, pgettext

# Le chiavi interne (restano in italiano: le salva e le legge anche tools/addestra_ruoli.py).
RUOLI = ["pulsante", "campo", "casella", "opzione", "tendina", "scheda", "voce", "testo"]


def ruolo_detto(ruolo: str) -> str:
    """Il ruolo come lo si dice a voce, nella lingua di Grillo; una chiave sconosciuta resta com'è."""
    detti = {"pulsante": _("button"), "campo": _("field"), "casella": pgettext("role found on screen", "check box"), "opzione": _("option"),
             "tendina": _("drop-down"), "scheda": _("tab"), "voce": _("item"), "testo": _("text")}
    return detti.get(ruolo, ruolo)


def stato_detto(stato: str) -> str:
    """Lo stato di una casella o di un'opzione come lo si dice a voce (le chiavi restano in italiano)."""
    detti = {"selezionata": _("checked"), "non selezionata": _("not checked"), "scelta": pgettext("option found on screen", "selected"),
             "non scelta": pgettext("option found on screen", "not selected")}
    return detti.get(stato, stato)


# --- regole fisse -------------------------------------------------------------------------------
# Il classificatore impara lo stile delle schermate e su un tema mai visto sbaglia (62% su temi e
# app esclusi dall'addestramento). Le convenzioni dei controlli invece sono le stesse da Windows 3
# in poi: il quadratino accanto alla scritta è una casella, il cerchio un'opzione, la freccia in
# fondo al rettangolo una tendina. Qui ogni regola guarda solo quello, e tools/addestra_ruoli.py
# --regole misura quanto spesso ha ragione.

SALTO = 40  # salto di colore (0-255) che fa bordo
SATURAZIONE = 0.3  # oltre, il contorno è colorato: un'icona, non una casella


def _bordi(rgb: np.ndarray) -> np.ndarray:
    import cv2

    g = cv2.morphologyEx((rgb * 255).astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    return g.max(axis=2) >= SALTO


def _segno_a_sinistra(bordi: np.ndarray, lum: np.ndarray, x0: int, y0: int, x1: int, y1: int, rgb=None):
    """Il quadratino o il cerchietto subito a sinistra di una scritta: (forma, spuntato, rettangolo)
    oppure None. Forma «quadrato» o «cerchio»; spuntato se dentro c'è un segno."""
    import cv2

    H, W = bordi.shape
    h = y1 - y0
    cy = (y0 + y1) // 2
    ax0, ax1 = max(0, x0 - int(2.6 * h) - 4), max(0, x0 - 1)
    ay0, ay1 = max(0, cy - h - 2), min(H, cy + h + 3)
    if ax1 - ax0 < 6 or ay1 - ay0 < 6:
        return None
    zona = bordi[ay0:ay1, ax0:ax1].astype(np.uint8)
    n, etichette, stats, __ = cv2.connectedComponentsWithStats(zona, connectivity=8)
    migliore = None
    for k in range(1, n):
        x, y, w, hh, area = stats[k]
        lato = max(w, hh)
        if not (0.55 * h <= lato <= 1.5 * h + 3 and lato >= 8) or not 0.8 <= w / hh <= 1.25:
            continue
        if abs(ay0 + y + hh / 2 - (y0 + y1) / 2) > 0.3 * h + 1:
            continue  # non è centrato sulla riga della scritta
        if ax0 + x + w < x0 - 1.4 * h - 6:
            continue  # troppo lontano dalla scritta
        if not (y <= cy - ay0 <= y + hh):
            continue  # non sta sulla stessa riga
        if migliore is None or x + w > migliore[0] + migliore[2]:
            migliore = (x, y, w, hh, k)
    if migliore is None:
        return None
    x, y, w, hh, k = migliore
    pezzo = etichette[y:y + hh, x:x + w] == k
    if rgb is not None:
        # Il bordo di una casella o di un'opzione è grigio o appena tinto; un'icona (la cartella
        # gialla accanto a una voce di elenco) è colorata.
        px = rgb[ay0 + y:ay0 + y + hh, ax0 + x:ax0 + x + w][pezzo]
        sat = (px.max(axis=1) - px.min(axis=1)) / np.maximum(px.max(axis=1), 1e-3)
        if np.median(sat) > SATURAZIONE:
            return None
        m = max(2, min(w, hh) // 4)
        dentro = rgb[ay0 + y + m:ay0 + y + hh - m, ax0 + x + m:ax0 + x + w - m].reshape(-1, 3)
        if dentro.size and np.median((dentro.max(1) - dentro.min(1)) / np.maximum(dentro.max(1), 1e-3)) > SATURAZIONE:
            return None  # pieno di colore: un'icona (la cartella gialla), non una casella
    # Il contorno: in un quadrato gli angoli sono pieni, in un cerchio vuoti.
    c = max(1, min(w, hh) // 6)
    angoli = [pezzo[:c, :c].any(), pezzo[:c, -c:].any(), pezzo[-c:, :c].any(), pezzo[-c:, -c:].any()]
    # Deve essere un contorno chiuso (un anello), non una macchia piena o un'icona qualsiasi.
    anello = pezzo[0, :].mean() + pezzo[-1, :].mean() + pezzo[:, 0].mean() + pezzo[:, -1].mean()
    # Il contorno passa per il centro dei quattro lati (un cerchio chiuso, non una freccia o uno scudo).
    mezzi = [pezzo[:c + 1, w // 2 - c:w // 2 + c + 1].any(), pezzo[-c - 1:, w // 2 - c:w // 2 + c + 1].any(),
             pezzo[hh // 2 - c:hh // 2 + c + 1, :c + 1].any(), pezzo[hh // 2 - c:hh // 2 + c + 1, -c - 1:].any()]
    if sum(angoli) >= 3 and anello >= 2.6:
        forma = "quadrato"
    elif sum(angoli) <= 1 and sum(mezzi) >= 3:
        forma = "cerchio"
    else:
        return None
    # Spuntato: dentro, lontano dal bordo, c'è un segno (la spunta, la x, il pallino).
    m = max(2, min(w, hh) // 4)
    interno = lum[ay0 + y + m:ay0 + y + hh - m, ax0 + x + m:ax0 + x + w - m]
    if forma == "cerchio" and interno.size:
        # Nel cerchio il quadrato interno tocca l'anello sulle diagonali: si guarda solo il disco
        # centrale, e il resto prende il colore di fondo.
        yy, xx = np.mgrid[:interno.shape[0], :interno.shape[1]]
        r2 = ((yy - (interno.shape[0] - 1) / 2) ** 2 + (xx - (interno.shape[1] - 1) / 2) ** 2)
        interno = np.where(r2 <= (0.3 * min(w, hh)) ** 2, interno, np.median(interno))
    spuntato = interno.size > 0 and float(interno.max() - interno.min()) > 0.35
    if spuntato and forma == "quadrato":
        # Una spunta o una x è un segno solo, scuro su un fondo uniforme; un'icona ha più colori e
        # più pezzi. Si contano i pezzi del segno nell'interno.
        import cv2

        fondo_i = np.median(interno)
        segno_i = (np.abs(interno - fondo_i) > 0.25).astype(np.uint8)
        pezzi = cv2.connectedComponents(segno_i, connectivity=8)[0] - 1
        if pezzi > 2 or segno_i.mean() > 0.6:
            return None
        # Un segno simmetrico in tutti e due i versi è il + o il − che apre una voce d'albero.
        if segno_i.any() and (segno_i == segno_i[:, ::-1]).mean() > 0.9 and (segno_i == segno_i[::-1, :]).mean() > 0.9:
            return None
    if spuntato and forma == "cerchio":
        import cv2

        fondo_i = np.median(interno)
        segno_i = (np.abs(interno - fondo_i) > 0.25).astype(np.uint8)
        if cv2.connectedComponents(segno_i, connectivity=8)[0] - 1 > 1:
            return None  # il pallino è uno solo
    return forma, spuntato, (ax0 + x, ay0 + y, ax0 + x + w, ay0 + y + hh)


def _freccia_a_destra(lum: np.ndarray, c0: int, c1: int, c2: int, c3: int, fine_testo: int = 0) -> bool:
    """Nella parte destra del rettangolo, o subito fuori (in Windows XP il pulsantino della freccia
    è un pezzo a sé, attaccato al campo), c'è una freccia verso il basso (▼ o ⌄)."""
    h = c3 - c1
    # Dentro: dopo la fine del testo, che non deve finire nella zona (le ultime lettere di «Salva»).
    if _freccia(lum[c1 + 2:c3 - 2, max(c0, c2 - h - 2, fine_testo + 2):c2 - 2]):
        return True
    fuori = lum[c1:c3, c2:min(lum.shape[1], c2 + h)]
    if fuori.size == 0:
        return False
    # Fuori conta solo un pulsantino attaccato al campo: il suo bordo comincia subito dopo la
    # cornice. Uno staccato è un altro controllo (il pulsante accanto).
    colonne = np.where((np.abs(fuori - np.median(fuori)) > 0.06).mean(axis=0) > 0.25)[0]
    if not len(colonne) or colonne[0] > 4:
        return False
    return _freccia(fuori[2:-2])


def _freccia(zona: np.ndarray) -> bool:
    """Una macchia più larga che alta, che si stringe andando giù."""
    if zona.size == 0 or zona.shape[0] < 5 or zona.shape[1] < 5:
        return False
    fondo = np.median(zona)
    segno = np.abs(zona - fondo) > 0.3
    righe = np.where(segno.any(axis=1))[0]
    if len(righe) < 2:
        return False
    # Togli il bordo del pulsantino della freccia: stanghette verticali alte e righe orizzontali lunghe
    colonne_piene = segno.sum(axis=0) > 0.7 * zona.shape[0]
    segno[:, colonne_piene] = False
    righe_piene = segno.sum(axis=1) > 0.7 * zona.shape[1]
    segno[righe_piene, :] = False
    righe = np.where(segno.any(axis=1))[0]
    if len(righe) < 2:
        return False
    larghezze = []
    for r in range(righe[0], righe[-1] + 1):
        xs = np.where(segno[r])[0]
        larghezze.append(xs[-1] - xs[0] + 1 if len(xs) else 0)
    alto, largo = len(larghezze), max(larghezze)
    if not (3 <= largo <= 0.8 * zona.shape[1] and alto <= 0.7 * zona.shape[0] and largo >= alto):
        return False
    return larghezze[0] >= larghezze[-1] + 2 or larghezze[0] > 1.5 * max(1, larghezze[-1])


def regole(img, elementi, finestra=None) -> list[dict]:
    """Per ogni elemento: {"ruolo": ..., "stato": ..., "segno": rettangolo del quadratino o None, e
    "testo" se la scritta va corretta (il simbolo letto al posto della casella tolto)}. Ruolo vuoto
    quando nessuna regola è sicura."""
    rgb = np.asarray(img.convert("RGB"), dtype=np.float32) / 255
    lum = rgb.mean(axis=2)
    bordi = _bordi(rgb)
    H, W = lum.shape
    ox, oy = (finestra[0], finestra[1]) if finestra else (0, 0)
    out = []
    for e in elementi:
        x0, y0, x1, y1 = e.rect[0] - ox, e.rect[1] - oy, e.rect[2] - ox, e.rect[3] - oy
        h = max(2, y1 - y0)
        testo = (getattr(e, "testo", "") or "").strip()
        r = {"ruolo": "", "stato": "", "segno": None}
        c = getattr(e, "cornice", None)
        if testo and c is None and 6 <= h <= 40:
            segno = _segno_a_sinistra(bordi, lum, x0, y0, x1, y1, rgb)
            parole = testo.split(maxsplit=1)
            if not segno and len(parole) == 2 and (re.fullmatch(r"[^\w\s]{1,2}", parole[0])
                                                   or parole[0] in ("O", "o", "0", "D", "Q", "Ø", "ø")):
                # L'OCR ha letto la casella spuntata come un simbolo e l'ha attaccata alla scritta
                # («@ Cliente attivo»): il quadratino sta all'inizio della scritta, non prima.
                segno = _segno_a_sinistra(bordi, lum, x0 + int(1.8 * h) + 2, y0, x1, y1, rgb)
                if segno and segno[2][0] <= x0 + 2:
                    r["testo"] = parole[1]
                else:
                    segno = None
            if segno:
                forma, spuntato, sr = segno
                r.update({"ruolo": "casella" if forma == "quadrato" else "opzione",
                          "stato": ("selezionata" if forma == "quadrato" else "scelta") if spuntato else
                                   ("non selezionata" if forma == "quadrato" else "non scelta"),
                          "segno": (sr[0] + ox, sr[1] + oy, sr[2] + ox, sr[3] + oy)})
        if not r["ruolo"]:
            cornice = c or (e.rect if getattr(e, "tipo", "") == "campo" else None)
            if cornice:
                c0, c1, c2, c3 = cornice[0] - ox, cornice[1] - oy, cornice[2] - ox, cornice[3] - oy
                cw = max(2, c2 - c0)
                pezzo = rgb[c1 + 2:c3 - 2, c0 + 2:c2 - 2].reshape(-1, 3)
                colorato = pezzo.size > 0 and np.median(
                    (pezzo.max(1) - pezzo.min(1)) / np.maximum(pezzo.max(1), 1e-3)) > SATURAZIONE
                if _freccia_a_destra(lum, c0, c1, c2, c3, x1 if testo else 0) and (not testo or x1 < c2 - 0.6 * (c3 - c1)):
                    r["ruolo"] = "tendina"
                elif not testo and not colorato:
                    r["ruolo"] = "campo"
                elif (c3 - c1) <= 3.2 * h:
                    centro = abs((x0 + x1) / 2 - (c0 + c2) / 2) / cw
                    if centro <= 0.1 and (x1 - x0) <= 0.85 * cw:
                        r["ruolo"] = "pulsante"
                    elif (x0 - c0) <= 0.2 * cw and (x1 - x0) <= 0.75 * cw and not colorato                             and not bordi[c1 + 3:c3 - 3, c0 + 3:max(c0 + 3, x0 - 2)].any()                             and not bordi[c1 + 3:c3 - 3, max(x1 + 2, c2 - (c3 - c1)):c2 - 3].any():
                        # Scritta a sinistra, e niente prima (un'icona: è un pulsante) né in fondo (un
                        # simbolo: una tendina o un'intestazione che si richiude).
                        r["ruolo"] = "campo"  # una barra colorata con la scritta a sinistra è un titolo
            elif testo.endswith(":") and len(testo) >= 3:
                r["ruolo"] = "testo"  # un'etichetta: «Nome:»
        out.append(r)
    return out
