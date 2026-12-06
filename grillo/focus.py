# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Quale focus vale: quello che Windows risponde quando glielo si chiede, o quello dell'ultimo evento.

Di norma il lettore chiede a UI Automation «chi ha il focus?». In un'applicazione che ospita una
pagina web dentro una finestra moderna (WhatsApp: WinUI con dentro WebView2) la risposta è il
pannello che ospita la pagina, senza nome, mentre l'evento di focus di UI Automation porta
l'elemento vero (il pulsante, la chat, il campo). In quel caso vale l'evento.

Qui sta anche che cosa è «di passaggio»: mentre una finestra si apre o si chiude il focus tocca per un
attimo cose che non restano (la finestra stessa, un pannello, l'elemento della finestra di sotto, ormai
bloccata). Dette subito, coprirebbero l'elemento vero che arriva un istante dopo.

Logica pura: si prova ovunque. Chi la usa sono events.py e reader.py.
"""

PANE, WINDOW, MENU_ITEM = 50033, 50032, 50011
VOICES = {50007, 50011, 50024}   # voce d'elenco, di menu, d'albero
# casella combinata, pulsante con menu, barra dei menu: aprono un elenco e, per Windows, tengono il focus
OPENERS = {50003, 50031, 50010}
DESKTOP = "#32769"   # la classe della radice di tutto: la scrivania intera


def empty(d: dict | None) -> bool:
    """Un elemento che non dice niente: nessuno, o un pannello senza nome."""
    return not d or (d.get("tipo") == PANE and not d.get("nome"))


def event_is_better(asked: dict | None, event: dict | None, event_window: int, in_front: int) -> bool:
    """Vero se al posto di quello che Windows ha risposto (chiesto) va usato l'elemento dell'ultimo
    evento di focus. finestra_evento è la finestra in primo piano quando l'evento è arrivato."""
    return bool(in_front) and event_window == in_front and empty(asked) and not empty(event)


def item_of_open_list(asked: dict | None, event: dict | None) -> bool:
    """Vero se Windows risponde con chi apre un elenco (una casella combinata, un pulsante con menu, la
    barra dei menu) e l'ultimo evento di focus porta una voce con un nome. Succede con le tendine e i
    menu di Qt 5 (VLC) e con i menu delle intestazioni di colonna: la voce su cui si è sta solo nell'evento. Chi usa questa
    risposta deve anche controllare che la voce abbia ancora il focus (vedi eventi._col_focus)."""
    if not asked or not event or not event.get("nome"):
        return False
    if event.get("tipo") == MENU_ITEM:
        # Una voce di menu col focus vuol dire un menu aperto, qualunque cosa Windows risponda: nei menu
        # di Chrome risponde con l'elemento della pagina. Se risponde già con una voce di menu, vale quella.
        return asked.get("tipo") != MENU_ITEM
    return asked.get("tipo") in OPENERS and event.get("tipo") in VOICES


def inside_window(asked: dict | None, event: dict | None) -> bool:
    """Vero se Windows risponde con una finestra e l'ultimo evento di focus porta qualcosa di più preciso
    (non un'altra finestra, non un pannello). Succede in LibreOffice: alla domanda risponde spesso con la
    finestra intera, mentre l'evento porta il paragrafo o la cella. Anche qui chi usa la risposta deve
    controllare che l'elemento dell'evento abbia ancora il focus."""
    return (bool(asked) and bool(event) and asked.get("tipo") == WINDOW
            and event.get("tipo") not in (WINDOW, PANE, None))


NO_KIND = 50025  # «personalizzato»: quello che UI Automation dice di un elemento che non sa classificare


def wants_classic_text(d: dict | None) -> bool:
    """Vero se dell'elemento conviene chiedere il «valore» dell'accessibilità classica: per UI Automation
    non ha tipo, nome né valore. È il caso dei paragrafi di LibreOffice Writer, il cui testo sta solo lì."""
    return bool(d) and d.get("tipo") == NO_KIND and not d.get("nome") and not d.get("ha_valore")


def is_returning(last: dict | None, now: dict | None) -> bool:
    """Vero se si era su una voce di un elenco aperto e Windows ora risponde con chi lo apre. Capita a ogni
    freccia, per un attimo, prima che arrivi l'evento della voce nuova: come un elemento di passaggio,
    la casella si dice solo se il focus resta lì (l'elenco si è chiuso)."""
    return bool(last and now) and bool(last.get("elenco_aperto")) and now.get("tipo") in OPENERS


def same_element(a: dict | None, b: dict | None) -> bool:
    """Vero se sono lo stesso elemento per Windows (stesso identificativo, tipo e nome), anche se nel
    frattempo si è spostato sullo schermo: un pannello che si chiude scorrendo non è un elemento nuovo."""
    return (bool(a and b) and bool(a.get("rid")) and a.get("rid") == b.get("rid")
            and a.get("tipo") == b.get("tipo") and a.get("nome") == b.get("nome"))


def is_passing(d: dict | None) -> bool:
    """Vero se l'elemento è di quelli su cui il focus di solito non resta: una finestra, un pannello, un
    elemento non disponibile (le voci di menu no: quelle si scorrono anche se non si possono scegliere).
    Il lettore aspetta un momento prima di dirlo, e lo dice solo se il focus è ancora lì."""
    if not d or d.get("menu") or d.get("tipo") == MENU_ITEM:
        return False
    return d.get("tipo") in (WINDOW, PANE) or d.get("abilitato") is False


def root(d: dict | None) -> bool:
    """Vero se è la scrivania intera: Windows la dà come «focus» quando non sa rispondere, e non lo ha mai."""
    return bool(d) and d.get("classe") == DESKTOP


_ROLE_LIST_ITEM, _ROLE_TAB = 34, 37   # ruoli dell'accessibilità classica (MSAA)
_FIELDS = {50004, 50003}                        # campo di testo, casella combinata


def what_is_the_choice(role, focused_kind) -> str | None:
    """Che cosa dire di un evento classico «scelta» arrivato subito dopo un tasto, dato il ruolo di chi è
    stato scelto e il tipo dell'elemento che ha il focus.

    - «voce»: una voce d'elenco scelta mentre il focus resta in un campo. Sono i suggerimenti sotto una
      casella di ricerca (Impostazioni di Windows): il focus non ci va mai, la voce sta solo nell'evento.
    - «scheda»: la scheda di una finestra a schede cambiata con Ctrl+Tab. Il focus va al primo controllo
      della pagina, e senza la scheda non si sa in quale pagina si è finiti.
    - None: non interessa (una voce d'elenco scelta con le frecce la dice già il focus)."""
    if role == _ROLE_TAB:
        return "scheda"
    if role == _ROLE_LIST_ITEM and focused_kind in _FIELDS:
        return "voce"
    return None


_DESKTOPS = {"Progman", "WorkerW"}   # le finestre che fanno da sfondo: icone e immagine della scrivania


def title_to_say(title: str, class_name: str) -> str:
    """Il titolo di una finestra come lo si dice. La scrivania per Windows si intitola «Program Manager»,
    un nome rimasto da Windows 3: si dice «Desktop», come la chiama Windows in ogni altro posto."""
    return "Desktop" if class_name in _DESKTOPS else title
