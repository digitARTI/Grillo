# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""La riga dove sta il cursore, quando l'applicazione come «riga» restituisce più righe insieme.

Nelle aree di testo delle pagine web (Chrome, Edge) UI Automation, alla richiesta della riga del
cursore, risponde con tutto il campo: freccia giù e si sentiva ogni volta il testo intero. Qui, dal
testo ricevuto e da quanti caratteri ci sono prima del cursore, si ricava la riga vera.

Logica pura: si prova ovunque. Chi la usa è eventi.py.
"""


def riga_al(testo: str, posizione: int) -> str:
    """La riga di testo in cui cade posizione (i caratteri prima del cursore). Un testo di una riga
    sola resta com'è, con il suo a capo in fondo."""
    corpo = testo.rstrip("\r\n")
    if "\n" not in corpo and "\r" not in corpo:
        return testo
    posizione = max(0, min(posizione, len(testo)))
    inizio = max(testo.rfind("\n", 0, posizione), testo.rfind("\r", 0, posizione)) + 1
    fine = min((i for i in (testo.find("\n", posizione), testo.find("\r", posizione)) if i >= 0), default=len(testo))
    return testo[inizio:fine]
