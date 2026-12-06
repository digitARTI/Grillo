# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""La riga dove sta il cursore, quando l'applicazione come «riga» restituisce più righe insieme.

Nelle aree di testo delle pagine web (Chrome, Edge) UI Automation, alla richiesta della riga del
cursore, risponde con tutto il campo: freccia giù e si sentiva ogni volta il testo intero. Qui, dal
testo ricevuto e da quanti caratteri ci sono prima del cursore, si ricava la riga vera.

Logica pura: si prova ovunque. Chi la usa è events.py.
"""


def line_at(text: str, position: int) -> str:
    """La riga di testo in cui cade posizione (i caratteri prima del cursore). Un testo di una riga
    sola resta com'è, con il suo a capo in fondo."""
    body = text.rstrip("\r\n")
    if "\n" not in body and "\r" not in body:
        return text
    position = max(0, min(position, len(text)))
    begin = max(text.rfind("\n", 0, position), text.rfind("\r", 0, position)) + 1
    end = min((i for i in (text.find("\n", position), text.find("\r", position)) if i >= 0), default=len(text))
    return text[begin:end]
