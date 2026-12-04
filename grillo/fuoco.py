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

Logica pura: si prova ovunque. Chi la usa sono eventi.py e lettore.py.
"""

PANNELLO, FINESTRA, VOCE_DI_MENU = 50033, 50032, 50011
VOCI = {50007, 50011, 50024}   # voce d'elenco, di menu, d'albero
# casella combinata, pulsante con menu, barra dei menu: aprono un elenco e, per Windows, tengono il focus
APRONO = {50003, 50031, 50010}
SCRIVANIA = "#32769"   # la classe della radice di tutto: la scrivania intera


def vuoto(d: dict | None) -> bool:
    """Un elemento che non dice niente: nessuno, o un pannello senza nome."""
    return not d or (d.get("tipo") == PANNELLO and not d.get("nome"))


def meglio_l_evento(chiesto: dict | None, evento: dict | None, finestra_evento: int, davanti: int) -> bool:
    """Vero se al posto di quello che Windows ha risposto (chiesto) va usato l'elemento dell'ultimo
    evento di focus. finestra_evento è la finestra in primo piano quando l'evento è arrivato."""
    return bool(davanti) and finestra_evento == davanti and vuoto(chiesto) and not vuoto(evento)


def voce_di_un_elenco_aperto(chiesto: dict | None, evento: dict | None) -> bool:
    """Vero se Windows risponde con chi apre un elenco (una casella combinata, un pulsante con menu, la
    barra dei menu) e l'ultimo evento di focus porta una voce con un nome. Succede con le tendine e i
    menu di Qt 5 (VLC) e con i menu delle intestazioni di colonna: la voce su cui si è sta solo nell'evento. Chi usa questa
    risposta deve anche controllare che la voce abbia ancora il focus (vedi eventi._col_focus)."""
    if not chiesto or not evento or not evento.get("nome"):
        return False
    if evento.get("tipo") == VOCE_DI_MENU:
        # Una voce di menu col focus vuol dire un menu aperto, qualunque cosa Windows risponda: nei menu
        # di Chrome risponde con l'elemento della pagina. Se risponde già con una voce di menu, vale quella.
        return chiesto.get("tipo") != VOCE_DI_MENU
    return chiesto.get("tipo") in APRONO and evento.get("tipo") in VOCI


def dentro_la_finestra(chiesto: dict | None, evento: dict | None) -> bool:
    """Vero se Windows risponde con una finestra e l'ultimo evento di focus porta qualcosa di più preciso
    (non un'altra finestra, non un pannello). Succede in LibreOffice: alla domanda risponde spesso con la
    finestra intera, mentre l'evento porta il paragrafo o la cella. Anche qui chi usa la risposta deve
    controllare che l'elemento dell'evento abbia ancora il focus."""
    return (bool(chiesto) and bool(evento) and chiesto.get("tipo") == FINESTRA
            and evento.get("tipo") not in (FINESTRA, PANNELLO, None))


SENZA_TIPO = 50025  # «personalizzato»: quello che UI Automation dice di un elemento che non sa classificare


def vuole_testo_classico(d: dict | None) -> bool:
    """Vero se dell'elemento conviene chiedere il «valore» dell'accessibilità classica: per UI Automation
    non ha tipo, nome né valore. È il caso dei paragrafi di LibreOffice Writer, il cui testo sta solo lì."""
    return bool(d) and d.get("tipo") == SENZA_TIPO and not d.get("nome") and not d.get("ha_valore")


def di_ritorno(ultimo: dict | None, adesso: dict | None) -> bool:
    """Vero se si era su una voce di un elenco aperto e Windows ora risponde con chi lo apre. Capita a ogni
    freccia, per un attimo, prima che arrivi l'evento della voce nuova: come un elemento di passaggio,
    la casella si dice solo se il focus resta lì (l'elenco si è chiuso)."""
    return bool(ultimo and adesso) and bool(ultimo.get("elenco_aperto")) and adesso.get("tipo") in APRONO


def stesso_elemento(a: dict | None, b: dict | None) -> bool:
    """Vero se sono lo stesso elemento per Windows (stesso identificativo, tipo e nome), anche se nel
    frattempo si è spostato sullo schermo: un pannello che si chiude scorrendo non è un elemento nuovo."""
    return (bool(a and b) and bool(a.get("rid")) and a.get("rid") == b.get("rid")
            and a.get("tipo") == b.get("tipo") and a.get("nome") == b.get("nome"))


def di_passaggio(d: dict | None) -> bool:
    """Vero se l'elemento è di quelli su cui il focus di solito non resta: una finestra, un pannello, un
    elemento non disponibile (le voci di menu no: quelle si scorrono anche se non si possono scegliere).
    Il lettore aspetta un momento prima di dirlo, e lo dice solo se il focus è ancora lì."""
    if not d or d.get("menu") or d.get("tipo") == VOCE_DI_MENU:
        return False
    return d.get("tipo") in (FINESTRA, PANNELLO) or d.get("abilitato") is False


def radice(d: dict | None) -> bool:
    """Vero se è la scrivania intera: Windows la dà come «focus» quando non sa rispondere, e non lo ha mai."""
    return bool(d) and d.get("classe") == SCRIVANIA


_RUOLO_VOCE_D_ELENCO, _RUOLO_SCHEDA = 34, 37   # ruoli dell'accessibilità classica (MSAA)
_CAMPI = {50004, 50003}                        # campo di testo, casella combinata


def cosa_e_la_scelta(ruolo, tipo_a_fuoco) -> str | None:
    """Che cosa dire di un evento classico «scelta» arrivato subito dopo un tasto, dato il ruolo di chi è
    stato scelto e il tipo dell'elemento che ha il focus.

    - «voce»: una voce d'elenco scelta mentre il focus resta in un campo. Sono i suggerimenti sotto una
      casella di ricerca (Impostazioni di Windows): il focus non ci va mai, la voce sta solo nell'evento.
    - «scheda»: la scheda di una finestra a schede cambiata con Ctrl+Tab. Il focus va al primo controllo
      della pagina, e senza la scheda non si sa in quale pagina si è finiti.
    - None: non interessa (una voce d'elenco scelta con le frecce la dice già il focus)."""
    if ruolo == _RUOLO_SCHEDA:
        return "scheda"
    if ruolo == _RUOLO_VOCE_D_ELENCO and tipo_a_fuoco in _CAMPI:
        return "voce"
    return None


_SCRIVANIE = {"Progman", "WorkerW"}   # le finestre che fanno da sfondo: icone e immagine della scrivania


def titolo_da_dire(titolo: str, classe: str) -> str:
    """Il titolo di una finestra come lo si dice. La scrivania per Windows si intitola «Program Manager»,
    un nome rimasto da Windows 3: si dice «Desktop», come la chiama Windows in ogni altro posto."""
    return "Desktop" if classe in _SCRIVANIE else titolo
