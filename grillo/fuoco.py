# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Quale focus vale: quello che Windows risponde quando glielo si chiede, o quello dell'ultimo evento.

Di norma il lettore chiede a UI Automation «chi ha il focus?». In un'applicazione che ospita una
pagina web dentro una finestra moderna (WhatsApp: WinUI con dentro WebView2) la risposta è il
pannello che ospita la pagina, senza nome, mentre l'evento di focus di UI Automation porta
l'elemento vero (il pulsante, la chat, il campo). In quel caso vale l'evento.

Logica pura: si prova ovunque. Chi la usa è eventi.py.
"""

PANNELLO = 50033


def vuoto(d: dict | None) -> bool:
    """Un elemento che non dice niente: nessuno, o un pannello senza nome."""
    return not d or (d.get("tipo") == PANNELLO and not d.get("nome"))


def meglio_l_evento(chiesto: dict | None, evento: dict | None, finestra_evento: int, davanti: int) -> bool:
    """Vero se al posto di quello che Windows ha risposto (chiesto) va usato l'elemento dell'ultimo
    evento di focus. finestra_evento è la finestra in primo piano quando l'evento è arrivato."""
    return bool(davanti) and finestra_evento == davanti and vuoto(chiesto) and not vuoto(evento)
