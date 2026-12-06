# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Le voci dei menu classici di Windows (la finestra «#32768»: menu a tendina e menu del tasto destro)
e quelle dell'elenco aperto di una casella combinata classica (la finestra «ComboLBox»).

Con uno di questi menu aperto, UI Automation continua a dire che il focus è sulla voce della barra
(«File»): la voce su cui si è davvero sta solo nell'evento classico di Windows, che porta la
finestra del menu e il numero della voce. Qui la si legge da lì, con l'accessibilità classica
(MSAA), e la si mette nella stessa forma delle descrizioni di eventi.descrivi.

voce() è logica pura e si prova ovunque; il resto ha bisogno di Windows.
"""

import ctypes
import logging
import threading

from .i18n import _, pgettext

log = logging.getLogger("grillo.menu")

MENU_ITEM, LIST_ITEM = 50011, 50007
CLASS = "#32768"       # il menu classico
DROPDOWN = "ComboLBox"   # l'elenco aperto di una casella combinata classica: UI Automation resta sulla casella
# Stati e ruoli di MSAA che servono qui
UNAVAILABLE, CHECKED, HAS_SUBMENU = 0x1, 0x10, 0x40000000
_ROLE_ITEM, _ROLE_SEPARATOR, _ROLE_IN_LIST, _ROLE_TAB = 12, 21, 34, 37
_ROLES = {CLASS: _ROLE_ITEM, DROPDOWN: _ROLE_IN_LIST}
_MAX_COUNT = 80  # oltre, la posizione non si conta: ogni voce è una chiamata verso l'applicazione
_local = threading.local()


def voice(name, state, position: int = 0, amount: int = 0, hwnd: int = 0, pid: int = 0,
         kind: int = MENU_ITEM, class_name: str = CLASS) -> dict | None:
    """La descrizione di una voce di menu o di tendina, o None se non ha un nome (un separatore).

    Di un menu, nome è quello di MSAA: «Nuovo<TAB>Ctrl+N». La scorciatoia, «spuntata» e «sottomenu»
    vanno in di_menu, che il lettore dice dopo il nome (vedi lettore.stati). Di una tendina il nome
    resta com'è. classe_menu è la finestra da cui viene: serve a sapere quando si è chiusa."""
    extras = []
    state = state if isinstance(state, int) else 0
    if kind == MENU_ITEM:
        text, __, shortcut = str(name or "").partition("\t")
        text = text.replace("&&", "\0").replace("&", "").replace("\0", "&")
        extras = [word for bit, word in ((CHECKED, pgettext("menu item", "checked")), (HAS_SUBMENU, _("submenu"))) if state & bit]
        if shortcut.strip():
            extras.append(" ".join(shortcut.split()))
    else:
        text = str(name or "")
    text = " ".join(text.split())
    if not text:
        return None
    return {"menu": True, "classe_menu": class_name, "nome": text, "tipo": kind, "di_menu": extras,
            "abilitato": not state & UNAVAILABLE, "posizione": position, "quanti": amount,
            "rect": (), "hwnd": hwnd, "pid": pid}


def known_class(hwnd) -> str:
    """«#32768» o «ComboLBox» se la finestra è un menu classico o una tendina, altrimenti una stringa vuota."""
    if not hwnd:
        return ""
    b = ctypes.create_unicode_buffer(16)
    if ctypes.windll.user32.GetClassNameW(ctypes.c_void_p(hwnd), b, 16) <= 0:
        return ""
    return b.value if b.value in _ROLES else ""


def is_popup(hwnd) -> bool:
    """Vero se la finestra è un menu classico aperto."""
    return known_class(hwnd) == CLASS


def opened(class_name: str | None = None) -> bool:
    """Vero se in questo momento c'è un menu classico (o una tendina) visibile: Windows ne tiene anche
    di nascosti."""
    class_name = class_name or CLASS
    u = ctypes.windll.user32
    u.FindWindowExW.restype = ctypes.c_void_p
    u.FindWindowExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p]
    h = None
    for __ in range(64):
        h = u.FindWindowExW(None, h, class_name, None)
        if not h:
            return False
        if u.IsWindowVisible(ctypes.c_void_p(h)):
            return True
    return False


def _msaa():
    """L'interfaccia IAccessible, con COM pronto su questo thread."""
    if not getattr(_local, "kind", None):
        import comtypes
        import comtypes.client

        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass  # thread già inizializzato in un altro modo: va bene lo stesso
        comtypes.client.GetModule("oleacc.dll")
        from comtypes.gen.Accessibility import IAccessible

        _local.kind = IAccessible
    return _local.kind


def _from_event(hwnd, object: int, child: int):
    """(oggetto accessibile, figlio) di un evento classico di Windows, o (None, None)."""
    import comtypes.automation

    acc = ctypes.POINTER(_msaa())()
    var = comtypes.automation.VARIANT()
    outcome = ctypes.windll.oleacc.AccessibleObjectFromEvent(ctypes.c_void_p(hwnd), ctypes.c_ulong(object & 0xFFFFFFFF),
                                                           ctypes.c_ulong(child & 0xFFFFFFFF), ctypes.byref(acc),
                                                           ctypes.byref(var))
    return (acc, var) if outcome == 0 and acc else (None, None)


def valid_choice(name, role) -> tuple[str, int] | None:
    """(nome, ruolo) di una «scelta» che al lettore può interessare: una voce d'elenco o una scheda con
    un nome. Che cosa farne lo decide fuoco.cosa_e_la_scelta."""
    text = " ".join(str(name or "").split())
    return (text, role) if text and role in (_ROLE_IN_LIST, _ROLE_TAB) else None


def choice(hwnd, object: int, child: int) -> tuple[str, int] | None:
    """Nome e ruolo di chi è stato scelto in un evento classico «scelta», o None se non interessa o non
    si legge. Come leggi(), va chiamata subito dal thread che riceve l'evento."""
    try:
        acc, var = _from_event(hwnd, object, child)
        if acc is None:
            return None
        return valid_choice(acc.accName(var), acc.accRole(var))
    except Exception as e:
        log.debug("Scelta non letta: %s", e)
        return None


def read(hwnd, object: int, child: int) -> dict | None:
    """La voce di menu o di tendina di un evento di focus o di selezione (finestra, oggetto, figlio),
    o None se non si legge.

    Va chiamata dal thread che riceve l'evento, subito: il menu può chiudersi un attimo dopo."""
    try:
        class_name = known_class(hwnd)
        if not class_name:
            return None
        acc, var = _from_event(hwnd, object, child)
        if acc is None:
            return None
        if acc.accRole(var) != _ROLES[class_name]:
            return None
        position = amount = 0
        if child > 0:  # le voci sono figli «semplici» della finestra
            try:
                all_ones = int(acc.accChildCount)
                if class_name == DROPDOWN:
                    position, amount = (child, all_ones) if child <= all_ones else (0, 0)
                elif 0 < all_ones <= _MAX_COUNT:  # nei menu si contano saltando i separatori
                    for i in range(1, all_ones + 1):
                        if acc.accRole(i) != _ROLE_SEPARATOR:
                            amount += 1
                            if i == child:
                                position = amount
            except Exception:
                position = amount = 0
        pid = ctypes.c_ulong()
        ctypes.windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
        return voice(acc.accName(var), acc.accState(var), position, amount if position else 0, int(hwnd or 0),
                    pid.value, kind=MENU_ITEM if class_name == CLASS else LIST_ITEM, class_name=class_name)
    except Exception as e:  # il menu si è chiuso, o l'applicazione non risponde: si torna al modo solito
        log.debug("Voce di menu non letta: %s", e)
        return None
