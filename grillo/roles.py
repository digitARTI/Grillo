# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The role of an element read from pixels (review.py): button, field, checkbox, option...

The review finds texts, icons and rectangles, but does not know what they are: "Salva" ("Save") can be a
button or a text, an empty rectangle a field or a drop-down. Here fixed rules decide, based on
the graphic conventions that controls have had since Windows 3, and when no rule is
sure the role stays empty: better nothing than a wrong role said to someone who cannot see.

Measurement (tools/train_roles.py --rules, 246 screens: PC apps with UI
Automation labels and masks in Windows 98, XP, 7, browser and terminal style): when a rule says a
role it is right 91-100 times out of 100 according to the role, and the state of checkboxes and options is right 110
times out of 113. A classifier trained on the same data (in tools/train_roles.py) learned
the style of the screens and on themes never seen it stopped at 62%: that is why it is not used.
"""

import re

import numpy as np

from .i18n import _, pgettext

# The internal keys (they stay in Italian: tools/train_roles.py also saves and reads them).
ROLES = ["pulsante", "campo", "casella", "opzione", "tendina", "scheda", "voce", "testo"]


def spoken_role(role: str) -> str:
    """The role as it is said aloud, in Grillo's language; an unknown key stays as it is."""
    spoken_texts = {"pulsante": _("button"), "campo": _("field"), "casella": pgettext("role found on screen", "check box"),
                    "opzione": pgettext("role found on screen", "radio button"),
                    "tendina": pgettext("role found on screen", "combo box"), "scheda": _("tab"), "voce": _("item"),
                    "testo": _("text")}
    return spoken_texts.get(role, role)


def spoken_state(state: str) -> str:
    """The state of a checkbox or an option as it is said aloud (the keys stay in Italian)."""
    spoken_texts = {"selezionata": _("checked"), "non selezionata": _("not checked"), "scelta": pgettext("option found on screen", "selected"),
             "non scelta": pgettext("option found on screen", "not selected")}
    return spoken_texts.get(state, state)


# --- fixed rules -------------------------------------------------------------------------------
# The classifier learns the style of the screens and on a theme never seen it gets it wrong (62% on themes and
# apps left out of training). The conventions of controls instead are the same since Windows 3:
# the small square next to the text is a checkbox, the circle an option, the arrow at the
# end of the rectangle a drop-down. Here each rule looks only at that, and tools/train_roles.py
# --rules measures how often it is right.

JUMP = 40  # color jump (0-255) that makes an edge
SATURATION = 0.3  # beyond this, the outline is colored: an icon, not a checkbox


def _edges(rgb: np.ndarray) -> np.ndarray:
    import cv2

    g = cv2.morphologyEx((rgb * 255).astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    return g.max(axis=2) >= JUMP


def _mark_on_left(edges: np.ndarray, lum: np.ndarray, x0: int, y0: int, x1: int, y1: int, rgb=None):
    """The small square or circle right to the left of a text: (shape, checked, rectangle)
    or None. Shape "quadrato" (square) or "cerchio" (circle); checked if there is a mark inside."""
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
            continue  # it is not centered on the text's line
        if ax0 + x + w < x0 - 1.4 * h - 6:
            continue  # too far from the text
        if not (y <= cy - ay0 <= y + hh):
            continue  # it is not on the same line
        if best is None or x + w > best[0] + best[2]:
            best = (x, y, w, hh, k)
    if best is None:
        return None
    x, y, w, hh, k = best
    chunk = labels[y:y + hh, x:x + w] == k
    if rgb is not None:
        # The border of a checkbox or an option is gray or barely tinted; an icon (the yellow
        # folder next to a list item) is colored.
        px = rgb[ay0 + y:ay0 + y + hh, ax0 + x:ax0 + x + w][chunk]
        sat = (px.max(axis=1) - px.min(axis=1)) / np.maximum(px.max(axis=1), 1e-3)
        if np.median(sat) > SATURATION:
            return None
        m = max(2, min(w, hh) // 4)
        inside = rgb[ay0 + y + m:ay0 + y + hh - m, ax0 + x + m:ax0 + x + w - m].reshape(-1, 3)
        if inside.size and np.median((inside.max(1) - inside.min(1)) / np.maximum(inside.max(1), 1e-3)) > SATURATION:
            return None  # full of color: an icon (the yellow folder), not a checkbox
    # The outline: in a square the corners are full, in a circle empty.
    c = max(1, min(w, hh) // 6)
    corners = [chunk[:c, :c].any(), chunk[:c, -c:].any(), chunk[-c:, :c].any(), chunk[-c:, -c:].any()]
    # It must be a closed outline (a ring), not a solid blob or just any icon.
    ring = chunk[0, :].mean() + chunk[-1, :].mean() + chunk[:, 0].mean() + chunk[:, -1].mean()
    # The outline passes through the center of the four sides (a closed circle, not an arrow or a shield).
    halves = [chunk[:c + 1, w // 2 - c:w // 2 + c + 1].any(), chunk[-c - 1:, w // 2 - c:w // 2 + c + 1].any(),
             chunk[hh // 2 - c:hh // 2 + c + 1, :c + 1].any(), chunk[hh // 2 - c:hh // 2 + c + 1, -c - 1:].any()]
    if sum(corners) >= 3 and ring >= 2.6:
        form = "quadrato"
    elif sum(corners) <= 1 and sum(halves) >= 3:
        form = "cerchio"
    else:
        return None
    # Checked: inside, away from the border, there is a mark (the tick, the x, the dot).
    m = max(2, min(w, hh) // 4)
    inner = lum[ay0 + y + m:ay0 + y + hh - m, ax0 + x + m:ax0 + x + w - m]
    if form == "cerchio" and inner.size:
        # In the circle the inner square touches the ring on the diagonals: only the central
        # disk is looked at, and the rest takes the background color.
        yy, xx = np.mgrid[:inner.shape[0], :inner.shape[1]]
        r2 = ((yy - (inner.shape[0] - 1) / 2) ** 2 + (xx - (inner.shape[1] - 1) / 2) ** 2)
        inner = np.where(r2 <= (0.3 * min(w, hh)) ** 2, inner, np.median(inner))
    ticked = inner.size > 0 and float(inner.max() - inner.min()) > 0.35
    if ticked and form == "quadrato":
        # A tick or an x is a single mark, dark on a uniform background; an icon has more colors and
        # more pieces. The pieces of the mark in the interior are counted.
        import cv2

        inner_background = np.median(inner)
        inner_mark = (np.abs(inner - inner_background) > 0.25).astype(np.uint8)
        chunks = cv2.connectedComponents(inner_mark, connectivity=8)[0] - 1
        if chunks > 2 or inner_mark.mean() > 0.6:
            return None
        # A mark symmetric in both directions is the + or - that opens a tree item.
        if inner_mark.any() and (inner_mark == inner_mark[:, ::-1]).mean() > 0.9 and (inner_mark == inner_mark[::-1, :]).mean() > 0.9:
            return None
    if ticked and form == "cerchio":
        import cv2

        inner_background = np.median(inner)
        inner_mark = (np.abs(inner - inner_background) > 0.25).astype(np.uint8)
        if cv2.connectedComponents(inner_mark, connectivity=8)[0] - 1 > 1:
            return None  # there is only one dot
    return form, ticked, (ax0 + x, ay0 + y, ax0 + x + w, ay0 + y + hh)


def _right_arrow(lum: np.ndarray, c0: int, c1: int, c2: int, c3: int, text_end: int = 0) -> bool:
    """In the right part of the rectangle, or right outside (in Windows XP the little arrow button
    is a piece of its own, attached to the field), there is a downward arrow (▼ or ⌄)."""
    h = c3 - c1
    # Inside: after the end of the text, which must not end up in the zone (the last letters of "Salva").
    if _arrow(lum[c1 + 2:c3 - 2, max(c0, c2 - h - 2, text_end + 2):c2 - 2]):
        return True
    outside = lum[c1:c3, c2:min(lum.shape[1], c2 + h)]
    if outside.size == 0:
        return False
    # Outside only a small button attached to the field counts: its border starts right after the
    # frame. A detached one is another control (the button next to it).
    columns = np.where((np.abs(outside - np.median(outside)) > 0.06).mean(axis=0) > 0.25)[0]
    if not len(columns) or columns[0] > 4:
        return False
    return _arrow(outside[2:-2])


def _arrow(zone: np.ndarray) -> bool:
    """A blob wider than tall, that narrows going down."""
    if zone.size == 0 or zone.shape[0] < 5 or zone.shape[1] < 5:
        return False
    bottom = np.median(zone)
    mark_one = np.abs(zone - bottom) > 0.3
    lines = np.where(mark_one.any(axis=1))[0]
    if len(lines) < 2:
        return False
    # Remove the border of the small arrow button: tall vertical bars and long horizontal lines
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
    """For each element: {"ruolo": ..., "stato": ..., "segno": rectangle of the small square or None, and
    "testo" if the text must be corrected (the symbol read in place of the checkbox removed)}. Empty role
    when no rule is sure."""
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
                # OCR read the checked box as a symbol and attached it to the text
                # ("@ Cliente attivo"): the small square is at the start of the text, not before it.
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
                        # Text on the left, and nothing before it (an icon: it is a button) or at the end (a
                        # symbol: a drop-down or a header that closes again).
                        r["ruolo"] = "campo"  # a colored bar with the text on the left is a title
            elif text.endswith(":") and len(text) >= 3:
                r["ruolo"] = "testo"  # a label: "Nome:"
        out.append(r)
    return out
