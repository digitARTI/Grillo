# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""IAccessible2: l'accessibilità di LibreOffice (e di Firefox e Thunderbird), che UI Automation vede solo a
metà. Qui le poche cose che servono ai moduli: l'oggetto che ha il focus, il testo al cursore, gli
attributi.

- Le interfacce IA2 vengono dalla libreria di tipi che LibreOffice porta con sé (`program\\UAccCOM.dll`):
  senza LibreOffice installato non ci sono, e tutto risponde None (i moduli fanno come prima).
- L'oggetto si prende dall'evento classico di focus, come fa NVDA: da UI Automation non si arriva
  (LibreOffice gli risponde con la finestra intera). Il servizio si chiede con IID_IAccessible: con
  IID_IAccessible2 LibreOffice risponde con un puntatore nullo.
- Gli oggetti si chiedono e si usano solo nel thread del lettore; COM lo prepara menu._msaa.

Progetto: docs/superpowers/specs/2026-12-05-libreoffice-design.md.
"""

import logging
import os

log = logging.getLogger("grillo.ia2")

# Unità di testo del lettore (quelle di UI Automation, vedi eventi: carattere 0, parola 2, riga 3) e i
# confini di IAccessibleText (IA2_TEXT_BOUNDARY_CHAR 0, WORD 1, LINE 4).
CONFINI = {0: 0, 2: 1, 3: 4}

_CARTELLE = [os.path.join(os.environ.get(v, ""), "LibreOffice", "program")
             for v in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)") if os.environ.get(v)]
_tipi: list = []  # [modulo o None] dopo il primo tentativo
_provate: set[str] = set()  # le cartelle dei programmi già provate senza successo


def attributi(testo: str) -> dict[str, str]:
    """Gli attributi IA2 («a:b;c:d;», con \\: \\; e \\\\ per i caratteri stessi) come dizionario."""
    out: dict[str, str] = {}
    chiave: str | None = None
    pezzo: list[str] = []
    i = 0
    while i < len(testo):
        c = testo[i]
        if c == "\\" and i + 1 < len(testo):
            pezzo.append(testo[i + 1])
            i += 2
            continue
        if c == ":" and chiave is None:
            chiave, pezzo = "".join(pezzo), []
        elif c == ";":
            if chiave is not None:
                out[chiave] = "".join(pezzo)
            chiave, pezzo = None, []
        else:
            pezzo.append(c)
        i += 1
    if chiave is not None:
        out[chiave] = "".join(pezzo)
    return out


def tipi(cartella: str | None = None):
    """Le interfacce IA2 (il modulo generato da comtypes), o None se LibreOffice non c'è. cartella: dove sta
    il programma di LibreOffice in primo piano (anche fuori da Programmi): si prova anche lì, una volta."""
    if _tipi and (_tipi[0] is not None or not cartella or cartella in _provate):
        return _tipi[0]
    if cartella:
        _provate.add(cartella)
    _tipi.clear()
    trovato = None
    for cartella in ([cartella] if cartella else []) + _CARTELLE:
        dll = os.path.join(cartella, "UAccCOM.dll")
        if os.path.isfile(dll):
            try:
                import comtypes.client

                trovato = comtypes.client.GetModule(dll)
                break
            except Exception as e:
                log.info("Interfacce IAccessible2 non caricate da %s: %s", dll, e)
    if trovato is None:
        log.info("IAccessible2 non disponibile (LibreOffice non trovato)")
    _tipi.append(trovato)
    return trovato


def da_evento(hwnd: int, oggetto: int, figlio: int):
    """L'oggetto IA2 di un evento classico (finestra, oggetto, figlio), o None."""
    t = tipi()
    if t is None:
        return None
    try:
        import comtypes

        from . import menu

        acc, var = menu._da_evento(hwnd, oggetto, figlio)
        if acc is None:
            return None
        if var.value not in (0, None):  # un figlio dell'oggetto, non l'oggetto stesso
            dentro = acc.accChild(var)
            if not dentro:
                return None
            acc = dentro.QueryInterface(menu._msaa())
        ia2 = acc.QueryInterface(comtypes.IServiceProvider).QueryService(menu._msaa()._iid_, t.IAccessible2)
        return ia2 if ia2 else None
    except Exception as e:
        log.debug("Oggetto IA2 non avuto: %s", e)
        return None


def _testo(oggetto):
    return oggetto.QueryInterface(tipi().IAccessibleText)


def ha_il_cursore(oggetto) -> bool:
    try:
        return _testo(oggetto).caretOffset >= 0
    except Exception:
        return False


def testo_al_cursore(oggetto, unita: int) -> str | None:
    """Il carattere, la parola o la riga al cursore (unità del lettore), o None."""
    try:
        t = _testo(oggetto)
        qui = t.caretOffset
        if qui < 0:
            return None
        try:
            return t.textAtOffset(qui, CONFINI[unita])[2] or ""
        except Exception:
            if qui >= t.nCharacters:
                return ""  # dopo l'ultimo carattere (LibreOffice può sollevare): il lettore dirà «fine»
            raise
    except Exception as e:
        log.debug("Testo IA2 al cursore non letto: %s", e)
        return None


def riga_e_posizione(oggetto) -> tuple[str, int] | None:
    """La riga del cursore e quanti caratteri ci sono prima di lui, o None."""
    try:
        t = _testo(oggetto)
        qui = t.caretOffset
        if qui < 0:
            return None
        inizio, _fine, riga = t.textAtOffset(qui, CONFINI[3])
        return (riga or "").rstrip("\r\n"), qui - inizio
    except Exception as e:
        log.debug("Riga IA2 non letta: %s", e)
        return None


def selezione(oggetto) -> str:
    """Il testo selezionato (la prima selezione), o una stringa vuota."""
    try:
        t = _testo(oggetto)
        if t.nSelections < 1:
            return ""
        a, b = t.selection(0)
        return t.text(min(a, b), max(a, b)) or ""  # selezionando all'indietro gli estremi arrivano invertiti
    except Exception:
        return ""
