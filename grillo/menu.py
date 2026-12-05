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

VOCE_DI_MENU, VOCE_DI_ELENCO = 50011, 50007
CLASSE = "#32768"       # il menu classico
TENDINA = "ComboLBox"   # l'elenco aperto di una casella combinata classica: UI Automation resta sulla casella
# Stati e ruoli di MSAA che servono qui
NON_DISPONIBILE, SPUNTATA, HA_SOTTOMENU = 0x1, 0x10, 0x40000000
_RUOLO_VOCE, _RUOLO_SEPARATORE, _RUOLO_IN_ELENCO, _RUOLO_SCHEDA = 12, 21, 34, 37
_RUOLI = {CLASSE: _RUOLO_VOCE, TENDINA: _RUOLO_IN_ELENCO}
_QUANTE = 80  # oltre, la posizione non si conta: ogni voce è una chiamata verso l'applicazione
_local = threading.local()


def voce(nome, stato, posizione: int = 0, quanti: int = 0, hwnd: int = 0, pid: int = 0,
         tipo: int = VOCE_DI_MENU, classe: str = CLASSE) -> dict | None:
    """La descrizione di una voce di menu o di tendina, o None se non ha un nome (un separatore).

    Di un menu, nome è quello di MSAA: «Nuovo<TAB>Ctrl+N». La scorciatoia, «spuntata» e «sottomenu»
    vanno in di_menu, che il lettore dice dopo il nome (vedi lettore.stati). Di una tendina il nome
    resta com'è. classe_menu è la finestra da cui viene: serve a sapere quando si è chiusa."""
    in_piu = []
    stato = stato if isinstance(stato, int) else 0
    if tipo == VOCE_DI_MENU:
        testo, __, scorciatoia = str(nome or "").partition("\t")
        testo = testo.replace("&&", "\0").replace("&", "").replace("\0", "&")
        in_piu = [parola for bit, parola in ((SPUNTATA, pgettext("menu item", "checked")), (HA_SOTTOMENU, _("submenu"))) if stato & bit]
        if scorciatoia.strip():
            in_piu.append(" ".join(scorciatoia.split()))
    else:
        testo = str(nome or "")
    testo = " ".join(testo.split())
    if not testo:
        return None
    return {"menu": True, "classe_menu": classe, "nome": testo, "tipo": tipo, "di_menu": in_piu,
            "abilitato": not stato & NON_DISPONIBILE, "posizione": posizione, "quanti": quanti,
            "rect": (), "hwnd": hwnd, "pid": pid}


def classe_nota(hwnd) -> str:
    """«#32768» o «ComboLBox» se la finestra è un menu classico o una tendina, altrimenti una stringa vuota."""
    if not hwnd:
        return ""
    b = ctypes.create_unicode_buffer(16)
    if ctypes.windll.user32.GetClassNameW(ctypes.c_void_p(hwnd), b, 16) <= 0:
        return ""
    return b.value if b.value in _RUOLI else ""


def e_popup(hwnd) -> bool:
    """Vero se la finestra è un menu classico aperto."""
    return classe_nota(hwnd) == CLASSE


def aperto(classe: str | None = None) -> bool:
    """Vero se in questo momento c'è un menu classico (o una tendina) visibile: Windows ne tiene anche
    di nascosti."""
    classe = classe or CLASSE
    u = ctypes.windll.user32
    u.FindWindowExW.restype = ctypes.c_void_p
    u.FindWindowExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p]
    h = None
    for __ in range(64):
        h = u.FindWindowExW(None, h, classe, None)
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


def _da_evento(hwnd, oggetto: int, figlio: int):
    """(oggetto accessibile, figlio) di un evento classico di Windows, o (None, None)."""
    import comtypes.automation

    acc = ctypes.POINTER(_msaa())()
    var = comtypes.automation.VARIANT()
    esito = ctypes.windll.oleacc.AccessibleObjectFromEvent(ctypes.c_void_p(hwnd), ctypes.c_ulong(oggetto & 0xFFFFFFFF),
                                                           ctypes.c_ulong(figlio & 0xFFFFFFFF), ctypes.byref(acc),
                                                           ctypes.byref(var))
    return (acc, var) if esito == 0 and acc else (None, None)


def scelta_valida(nome, ruolo) -> tuple[str, int] | None:
    """(nome, ruolo) di una «scelta» che al lettore può interessare: una voce d'elenco o una scheda con
    un nome. Che cosa farne lo decide fuoco.cosa_e_la_scelta."""
    testo = " ".join(str(nome or "").split())
    return (testo, ruolo) if testo and ruolo in (_RUOLO_IN_ELENCO, _RUOLO_SCHEDA) else None


def scelta(hwnd, oggetto: int, figlio: int) -> tuple[str, int] | None:
    """Nome e ruolo di chi è stato scelto in un evento classico «scelta», o None se non interessa o non
    si legge. Come leggi(), va chiamata subito dal thread che riceve l'evento."""
    try:
        acc, var = _da_evento(hwnd, oggetto, figlio)
        if acc is None:
            return None
        return scelta_valida(acc.accName(var), acc.accRole(var))
    except Exception as e:
        log.debug("Scelta non letta: %s", e)
        return None


def leggi(hwnd, oggetto: int, figlio: int) -> dict | None:
    """La voce di menu o di tendina di un evento di focus o di selezione (finestra, oggetto, figlio),
    o None se non si legge.

    Va chiamata dal thread che riceve l'evento, subito: il menu può chiudersi un attimo dopo."""
    try:
        classe = classe_nota(hwnd)
        if not classe:
            return None
        acc, var = _da_evento(hwnd, oggetto, figlio)
        if acc is None:
            return None
        if acc.accRole(var) != _RUOLI[classe]:
            return None
        posizione = quanti = 0
        if figlio > 0:  # le voci sono figli «semplici» della finestra
            try:
                tutte = int(acc.accChildCount)
                if classe == TENDINA:
                    posizione, quanti = (figlio, tutte) if figlio <= tutte else (0, 0)
                elif 0 < tutte <= _QUANTE:  # nei menu si contano saltando i separatori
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
                    pid.value, tipo=VOCE_DI_MENU if classe == CLASSE else VOCE_DI_ELENCO, classe=classe)
    except Exception as e:  # il menu si è chiuso, o l'applicazione non risponde: si torna al modo solito
        log.debug("Voce di menu non letta: %s", e)
        return None
