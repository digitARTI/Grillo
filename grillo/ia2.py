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
BOUNDARIES = {0: 0, 2: 1, 3: 4}

_FOLDERS = [os.path.join(os.environ.get(v, ""), "LibreOffice", "program")
             for v in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)") if os.environ.get(v)]
_types: list = []  # [modulo o None] dopo il primo tentativo
_tried: set[str] = set()  # le cartelle dei programmi già provate senza successo


def attributes(text: str) -> dict[str, str]:
    """Gli attributi IA2 («a:b;c:d;», con \\: \\; e \\\\ per i caratteri stessi) come dizionario."""
    out: dict[str, str] = {}
    key: str | None = None
    chunk: list[str] = []
    i = 0
    while i < len(text):
        c = text[i]
        if c == "\\" and i + 1 < len(text):
            chunk.append(text[i + 1])
            i += 2
            continue
        if c == ":" and key is None:
            key, chunk = "".join(chunk), []
        elif c == ";":
            if key is not None:
                out[key] = "".join(chunk)
            key, chunk = None, []
        else:
            chunk.append(c)
        i += 1
    if key is not None:
        out[key] = "".join(chunk)
    return out


def types(folder: str | None = None):
    """Le interfacce IA2 (il modulo generato da comtypes), o None se LibreOffice non c'è. cartella: dove sta
    il programma di LibreOffice in primo piano (anche fuori da Programmi): si prova anche lì, una volta."""
    if _types and (_types[0] is not None or not folder or folder in _tried):
        return _types[0]
    if folder:
        _tried.add(folder)
    _types.clear()
    found_item = None
    for folder in ([folder] if folder else []) + _FOLDERS:
        dll = os.path.join(folder, "UAccCOM.dll")
        if os.path.isfile(dll):
            try:
                import comtypes.client

                found_item = comtypes.client.GetModule(dll)
                break
            except Exception as e:
                log.info("IAccessible2 interfaces not loaded from %s: %s", dll, e)
    if found_item is None:
        log.info("IAccessible2 not available (LibreOffice not found)")
    _types.append(found_item)
    return found_item


def from_event(hwnd: int, object: int, child: int):
    """L'oggetto IA2 di un evento classico (finestra, oggetto, figlio), o None."""
    t = types()
    if t is None:
        return None
    try:
        import comtypes

        from . import menu

        acc, var = menu._from_event(hwnd, object, child)
        if acc is None:
            return None
        if var.value not in (0, None):  # un figlio dell'oggetto, non l'oggetto stesso
            inside = acc.accChild(var)
            if not inside:
                return None
            acc = inside.QueryInterface(menu._msaa())
        ia2 = acc.QueryInterface(comtypes.IServiceProvider).QueryService(menu._msaa()._iid_, t.IAccessible2)
        return ia2 if ia2 else None
    except Exception as e:
        log.debug("IA2 object not obtained: %s", e)
        return None


def _text(object):
    return object.QueryInterface(types().IAccessibleText)


def has_caret(object) -> bool:
    try:
        return _text(object).caretOffset >= 0
    except Exception:
        return False


def text_at_cursor(object, unit: int) -> str | None:
    """Il carattere, la parola o la riga al cursore (unità del lettore), o None."""
    try:
        t = _text(object)
        here = t.caretOffset
        if here < 0:
            return None
        try:
            return t.textAtOffset(here, BOUNDARIES[unit])[2] or ""
        except Exception:
            if here >= t.nCharacters:
                return ""  # dopo l'ultimo carattere (LibreOffice può sollevare): il lettore dirà «fine»
            raise
    except Exception as e:
        log.debug("IA2 text at the caret not read: %s", e)
        return None


def line_and_position(object) -> tuple[str, int] | None:
    """La riga del cursore e quanti caratteri ci sono prima di lui, o None."""
    try:
        t = _text(object)
        here = t.caretOffset
        if here < 0:
            return None
        begin, _end, line = t.textAtOffset(here, BOUNDARIES[3])
        return (line or "").rstrip("\r\n"), here - begin
    except Exception as e:
        log.debug("IA2 line not read: %s", e)
        return None


def selection(object) -> str:
    """Il testo selezionato (la prima selezione), o una stringa vuota."""
    try:
        t = _text(object)
        if t.nSelections < 1:
            return ""
        a, b = t.selection(0)
        return t.text(min(a, b), max(a, b)) or ""  # selezionando all'indietro gli estremi arrivano invertiti
    except Exception:
        return ""
