# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Le voci dei menu classici di Windows (la finestra «#32768»: menu a tendina e menu del tasto destro).

Con uno di questi menu aperto, UI Automation continua a dire che il focus è sulla voce della barra
(«File»): la voce su cui si è davvero sta solo nell'evento classico di Windows, che porta la
finestra del menu e il numero della voce. Qui la si legge da lì, con l'accessibilità classica
(MSAA), e la si mette nella stessa forma delle descrizioni di eventi.descrivi.

voce() è logica pura e si prova ovunque; il resto ha bisogno di Windows.
"""

import ctypes
import logging
import threading

log = logging.getLogger("grillo.menu")

VOCE_DI_MENU = 50011
CLASSE = "#32768"
# Stati e ruoli di MSAA che servono qui
NON_DISPONIBILE, SPUNTATA, HA_SOTTOMENU = 0x1, 0x10, 0x40000000
_RUOLO_VOCE, _RUOLO_SEPARATORE = 12, 21
_QUANTE = 80  # oltre, la posizione non si conta: ogni voce è una chiamata verso l'applicazione
_local = threading.local()


def voce(nome, stato, posizione: int = 0, quanti: int = 0, hwnd: int = 0, pid: int = 0) -> dict | None:
    """La descrizione di una voce di menu, o None se non ha un nome (un separatore).

    nome è quello di MSAA: «Nuovo<TAB>Ctrl+N». La scorciatoia, «spuntata» e «sottomenu» vanno in
    di_menu, che il lettore dice dopo il nome (vedi lettore.stati)."""
    testo, _, scorciatoia = str(nome or "").partition("\t")
    testo = " ".join(testo.replace("&&", "\0").replace("&", "").replace("\0", "&").split())
    if not testo:
        return None
    stato = stato if isinstance(stato, int) else 0
    in_piu = [parola for bit, parola in ((SPUNTATA, "spuntata"), (HA_SOTTOMENU, "sottomenu")) if stato & bit]
    if scorciatoia.strip():
        in_piu.append(" ".join(scorciatoia.split()))
    return {"menu": True, "nome": testo, "tipo": VOCE_DI_MENU, "di_menu": in_piu,
            "abilitato": not stato & NON_DISPONIBILE, "posizione": posizione, "quanti": quanti,
            "rect": (), "hwnd": hwnd, "pid": pid}


def e_popup(hwnd) -> bool:
    """Vero se la finestra è un menu classico aperto."""
    b = ctypes.create_unicode_buffer(16)
    return bool(hwnd) and ctypes.windll.user32.GetClassNameW(ctypes.c_void_p(hwnd), b, 16) > 0 and b.value == CLASSE


def aperto() -> bool:
    """Vero se in questo momento c'è un menu classico visibile (Windows ne tiene anche di nascosti)."""
    u = ctypes.windll.user32
    u.FindWindowExW.restype = ctypes.c_void_p
    u.FindWindowExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p]
    h = None
    for _ in range(64):
        h = u.FindWindowExW(None, h, CLASSE, None)
        if not h:
            return False
        if u.IsWindowVisible(ctypes.c_void_p(h)):
            return True
    return False


def _msaa():
    """L'interfaccia IAccessible, con COM pronto su questo thread."""
    if not getattr(_local, "tipo", None):
        import comtypes
        import comtypes.client

        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass  # thread già inizializzato in un altro modo: va bene lo stesso
        comtypes.client.GetModule("oleacc.dll")
        from comtypes.gen.Accessibility import IAccessible

        _local.tipo = IAccessible
    return _local.tipo


def leggi(hwnd, oggetto: int, figlio: int) -> dict | None:
    """La voce di menu di un evento di focus (finestra, oggetto, figlio), o None se non si legge.

    Va chiamata dal thread che riceve l'evento, subito: il menu può chiudersi un attimo dopo."""
    try:
        if not e_popup(hwnd):
            return None
        import comtypes.automation

        acc = ctypes.POINTER(_msaa())()
        var = comtypes.automation.VARIANT()
        esito = ctypes.windll.oleacc.AccessibleObjectFromEvent(ctypes.c_void_p(hwnd), ctypes.c_ulong(oggetto & 0xFFFFFFFF),
                                                               ctypes.c_ulong(figlio & 0xFFFFFFFF), ctypes.byref(acc),
                                                               ctypes.byref(var))
        if esito != 0 or not acc:
            return None
        if acc.accRole(var) != _RUOLO_VOCE:
            return None
        posizione = quanti = 0
        if figlio > 0:  # le voci sono figli «semplici» del menu: si contano saltando i separatori
            try:
                tutte = int(acc.accChildCount)
                if 0 < tutte <= _QUANTE:
                    for i in range(1, tutte + 1):
                        if acc.accRole(i) != _RUOLO_SEPARATORE:
                            quanti += 1
                            if i == figlio:
                                posizione = quanti
            except Exception:
                posizione = quanti = 0
        pid = ctypes.c_ulong()
        ctypes.windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
        return voce(acc.accName(var), acc.accState(var), posizione, quanti if posizione else 0, int(hwnd or 0),
                    pid.value)
    except Exception as e:  # il menu si è chiuso, o l'applicazione non risponde: si torna al modo solito
        log.debug("Voce di menu non letta: %s", e)
        return None
