# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""I programmi Java (Swing) attraverso il Java Access Bridge.

Di una finestra Swing Windows vede solo la cornice: dentro, per UI Automation e per l'accessibilità
classica, non c'è niente. Java espone i suoi controlli per un'altra strada, il «ponte» (Java Access
Bridge): una libreria che sta dentro ogni Java, `windowsaccessbridge-64.dll`, con cui si chiede alla
macchina virtuale chi ha il focus e com'è fatto. Qui la si usa per descrivere quell'elemento nella
stessa forma di eventi.descrivi, così il lettore lo dice come tutti gli altri.

Il ponte funziona solo se è acceso per l'utente: Pannello di controllo, Accessibilità, «Attiva Java
Access Bridge», oppure `jabswitch -enable` dalla cartella `bin` di Java (scrive
`.accessibility.properties` nella cartella dell'utente). Se è spento, di Java si legge solo il titolo.

descrizione() e dove_cercare() sono logica pura e si provano ovunque; Ponte ha bisogno di Windows.
"""

import ctypes
import logging
import ntpath
import os
import threading
import time
from typing import Callable

from .i18n import _, pgettext

log = logging.getLogger("grillo.java")

LIBRERIA = "windowsaccessbridge-64.dll"
VOCE_D_ELENCO, VOCE_D_ALBERO, VOCE_DI_MENU, SCHEDA, COMBINATA, CASELLA, OPZIONE = 50007, 50024, 50011, 50019, 50003, 50002, 50013
PULSANTE, CAMPO = 50000, 50004
# Il ruolo che Java dà (in inglese, uguale su ogni PC) -> il tipo con cui il lettore sa già dirlo.
TIPI = {"push button": PULSANTE, "toggle button": PULSANTE, "check box": CASELLA, "radio button": OPZIONE,
        "combo box": COMBINATA, "text": CAMPO, "password text": CAMPO, "list": 50008, "menu": VOCE_DI_MENU,
        "menu item": VOCE_DI_MENU, "menu bar": 50010, "popup menu": 50009, "page tab": SCHEDA, "page tab list": 50018,
        "tree": 50023, "table": 50036, "slider": 50015, "spinbox": 50016, "scroll bar": 50014, "progress bar": 50012,
        "label": 50020, "panel": 50033, "frame": 50032, "dialog": 50032, "internal frame": 50032, "window": 50032,
        "tool bar": 50021, "hyperlink": 50005, "tool tip": 50022, "alert": 50032, "option pane": 50033,
        "root pane": 50033, "layered pane": 50033, "glass pane": 50033, "viewport": 50033, "scroll pane": 50033,
        "split pane": 50033, "editor pane": 50030, "file chooser": 50033, "color chooser": 50033, "canvas": 50033,
        "separator": 50038, "icon": 50006, "table header": 50034, "column header": 50035, "row header": 50035}
# Chi tiene il focus mentre dentro si sceglie una voce: di questi si dice la voce scelta, col tipo giusto.
CON_VOCI = {"list": VOCE_D_ELENCO, "tree": VOCE_D_ALBERO, "table": VOCE_D_ELENCO, "page tab list": SCHEDA}


def descrizione(info: dict, hwnd: int = 0, pid: int = 0, tipo: int | None = None, quanti: int = 0) -> dict:
    """Un elemento di Java nella forma di eventi.descrivi (vedi lettore.frase e lettore.stati).

    info sono i campi che il ponte restituisce: name, description, role_en_US, states_en_US,
    indexInParent, x, y, width, height. tipo forza il tipo (la voce scelta in un elenco arriva da Java
    come «etichetta»); quanti è quante voci ha chi la contiene, per dire «2 di 3»."""
    ruolo = str(info.get("role_en_US") or "").strip().lower()
    stati = {s.strip().lower() for s in str(info.get("states_en_US") or "").split(",") if s.strip()}
    voluto = tipo if tipo is not None else TIPI.get(ruolo)
    d = {"java": True, "nome": " ".join(str(info.get("name") or "").split()), "tipo": voluto, "tipo_locale": ruolo,
         "classe": "Java", "hwnd": hwnd, "pid": pid, "abilitato": "enabled" in stati,
         "rect": tuple(int(info.get(k) or 0) for k in ("x", "y", "width", "height")),
         "aiuto": " ".join(str(info.get("description") or "").split()), "password": ruolo == "password text"}
    spuntato = "checked" in stati
    if voluto == VOCE_DI_MENU:
        d["menu_java"] = True
        # (di un menu aperto Java dice anche «checked»: la spunta vale solo per le voci che ce l'hanno)
        d["di_menu"] = [parola for vale, parola in ((spuntato and ruolo in ("check box", "radio button"), pgettext("menu item", "checked")),
                                                   (ruolo == "menu", _("submenu"))) if vale]
    elif ruolo in ("check box", "toggle button"):
        d["ha_spunta"], d["spunta"] = True, int(spuntato)
    elif ruolo == "radio button":
        d["ha_selezione"], d["selezionato"] = True, spuntato
    elif voluto == SCHEDA:
        d["ha_selezione"], d["selezionato"] = True, "selected" in stati
    if voluto != VOCE_DI_MENU and ("expanded" in stati or "collapsed" in stati):
        d["ha_espansione"], d["espansione"] = True, int("expanded" in stati)
    if voluto in (VOCE_D_ELENCO, VOCE_D_ALBERO, VOCE_DI_MENU, SCHEDA) and quanti > 0:
        try:
            d["posizione"], d["quanti"] = int(info.get("indexInParent")) + 1, quanti
        except (TypeError, ValueError):
            pass
    return d


def scelta_adesso(stati) -> bool:
    """Vero se tra gli stati nuovi di un elemento c'è «scelto» o «a fuoco». Delle voci di menu semplici
    Java non manda eventi di focus: si sa che ci si è arrivati solo da questo cambio di stato."""
    presenti = {s.strip().lower() for s in str(stati or "").split(",")}
    return "selected" in presenti or "focused" in presenti


def dove_cercare(eseguibile: str | None, ambiente: dict | None = None) -> list[str]:
    """Dove può stare la libreria del ponte, in ordine: accanto al Java che ha aperto la finestra (ogni
    Java ha la sua), nel Java indicato da JAVA_HOME, tra le librerie di Windows (i Java più vecchi)."""
    ambiente = os.environ if ambiente is None else ambiente
    cartelle = []
    if eseguibile:
        cartelle.append(ntpath.dirname(eseguibile))
    if ambiente.get("JAVA_HOME"):
        cartelle.append(ntpath.join(ambiente["JAVA_HOME"], "bin"))
    cartelle.append(ntpath.join(ambiente.get("SystemRoot") or r"C:\Windows", "System32"))
    return [ntpath.join(c, LIBRERIA) for c in dict.fromkeys(cartelle)]


def finestra_java(d: dict | None) -> bool:
    """Vero se l'elemento che Windows dà a fuoco è la cornice di una finestra Java."""
    return bool(d) and str(d.get("classe") or "").startswith("SunAwt")


class _Info(ctypes.Structure):
    _fields_ = [("name", ctypes.c_wchar * 1024), ("description", ctypes.c_wchar * 1024),
                ("role", ctypes.c_wchar * 256), ("role_en_US", ctypes.c_wchar * 256),
                ("states", ctypes.c_wchar * 256), ("states_en_US", ctypes.c_wchar * 256),
                ("indexInParent", ctypes.c_int), ("childrenCount", ctypes.c_int),
                ("x", ctypes.c_int), ("y", ctypes.c_int), ("width", ctypes.c_int), ("height", ctypes.c_int),
                ("accessibleComponent", ctypes.c_int), ("accessibleAction", ctypes.c_int),
                ("accessibleSelection", ctypes.c_int), ("accessibleText", ctypes.c_int),
                ("accessibleInterfaces", ctypes.c_int)]


class _Testo(ctypes.Structure):
    _fields_ = [("charCount", ctypes.c_int), ("caretIndex", ctypes.c_int), ("indexAtPoint", ctypes.c_int)]


class _Pezzi(ctypes.Structure):
    _fields_ = [("letter", ctypes.c_wchar), ("word", ctypes.c_wchar * 256), ("sentence", ctypes.c_wchar * 1024)]


_OGGETTO = ctypes.c_int64   # un oggetto di Java, visto da fuori
_SU_EVENTO = ctypes.CFUNCTYPE(None, ctypes.c_long, _OGGETTO, _OGGETTO)
_SU_DISCENDENTE = ctypes.CFUNCTYPE(None, ctypes.c_long, _OGGETTO, _OGGETTO, _OGGETTO, _OGGETTO)
_SU_STATO = ctypes.CFUNCTYPE(None, ctypes.c_long, _OGGETTO, _OGGETTO, ctypes.c_wchar_p, ctypes.c_wchar_p)
CARATTERE, PAROLA, RIGA = 0, 2, 3  # le stesse unità di eventi.py


class Ponte:
    """Il collegamento con i programmi Java aperti. Parte da solo la prima volta che serve (focus_ora) e
    resta in piedi: un thread suo smaltisce i messaggi con cui il ponte parla alle macchine virtuali.

    su_focus(istante): Java dice che il focus, o la voce scelta in un elenco, è cambiato: conviene guardare.
    su_menu(descrizione, istante): si è arrivati su una voce di un menu di Java."""

    def __init__(self, su_focus: Callable[[float], None], su_menu: Callable[[dict, float], None]):
        self.su_focus, self.su_menu = su_focus, su_menu
        self._dll = None
        self._parte = threading.Lock()
        self._provate: set[str] = set()   # librerie che non si sono caricate: non si riprovano a ogni tasto
        self._a_fuoco: tuple[int, int] | None = None   # (macchina virtuale, elemento) dell'ultimo focus_ora
        self._voce: tuple[int, int] | None = None      # l'ultima voce di menu annunciata
        self.pronto_da = 0.0

    # --- avvio ---------------------------------------------------------------------------------

    def _avvia(self, hwnd: int) -> bool:
        """Carica la libreria del ponte, cercandola a partire dal Java che ha aperto la finestra."""
        if self._dll is not None:
            return True
        with self._parte:
            if self._dll is not None:
                return True
            eseguibile = None
            try:
                import psutil

                pid = ctypes.c_ulong()
                ctypes.windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
                eseguibile = psutil.Process(pid.value).exe()
            except Exception:
                pass
            for percorso in dove_cercare(eseguibile):
                if percorso.lower() in self._provate or not os.path.exists(percorso):
                    continue
                self._provate.add(percorso.lower())
                pronta = threading.Event()
                threading.Thread(target=self._gira, args=(percorso, pronta), name="java", daemon=True).start()
                pronta.wait(5)
                if self._dll is not None:
                    log.info("Java Access Bridge caricato da %s", percorso)
                    return True
            return False

    def _gira(self, percorso: str, pronta: threading.Event) -> None:
        """Il thread del ponte: lo avvia e smaltisce i suoi messaggi (le risposte di Java arrivano così)."""
        from ctypes import wintypes

        try:
            dll = ctypes.CDLL(percorso)
            dll.Windows_run()
            c_long, P = ctypes.c_long, ctypes.POINTER
            for nome, ritorno, argomenti in (
                    ("isJavaWindow", ctypes.c_int, [ctypes.c_void_p]),
                    ("getAccessibleContextWithFocus", ctypes.c_int, [ctypes.c_void_p, P(c_long), P(_OGGETTO)]),
                    ("getAccessibleContextInfo", ctypes.c_int, [c_long, _OGGETTO, P(_Info)]),
                    ("getAccessibleSelectionFromContext", _OGGETTO, [c_long, _OGGETTO, ctypes.c_int]),
                    ("getAccessibleParentFromContext", _OGGETTO, [c_long, _OGGETTO]),
                    ("releaseJavaObject", None, [c_long, _OGGETTO]),
                    ("getAccessibleTextInfo", ctypes.c_int, [c_long, _OGGETTO, P(_Testo), ctypes.c_int, ctypes.c_int]),
                    ("getAccessibleTextItems", ctypes.c_int, [c_long, _OGGETTO, P(_Pezzi), ctypes.c_int]),
                    ("getAccessibleTextLineBounds", ctypes.c_int,
                     [c_long, _OGGETTO, ctypes.c_int, P(ctypes.c_int), P(ctypes.c_int)]),
                    ("getAccessibleTextRange", ctypes.c_int,
                     [c_long, _OGGETTO, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p, ctypes.c_short])):
                funzione = getattr(dll, nome)
                funzione.restype, funzione.argtypes = ritorno, argomenti
            # Tenuti in vita: il ponte li richiama finché il processo vive.
            self._richiami = (_SU_EVENTO(self._focus), _SU_EVENTO(self._menu), _SU_DISCENDENTE(self._discendente),
                              _SU_STATO(self._stato))
            dll.setFocusGainedFP(self._richiami[0])
            dll.setMenuSelectedFP(self._richiami[1])
            dll.setPropertyActiveDescendentChangeFP(self._richiami[2])
            dll.setPropertyStateChangeFP(self._richiami[3])
            self._dll, self.pronto_da = dll, time.perf_counter()
        except Exception as e:
            log.info("Java Access Bridge non caricato da %s: %s", percorso, e)
            pronta.set()
            return
        pronta.set()
        user32 = ctypes.windll.user32
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    # --- quello che Java dice da solo (thread del ponte: solo cose immediate) --------------------

    def _focus(self, vm: int, evento: int, sorgente: int) -> None:
        self._lascia(vm, evento, sorgente)
        self.su_focus(time.perf_counter())

    def _discendente(self, vm: int, evento: int, sorgente: int, prima: int, dopo: int) -> None:
        self._lascia(vm, evento, sorgente, prima, dopo)
        self.su_focus(time.perf_counter())

    def _menu(self, vm: int, evento: int, sorgente: int) -> None:
        t = time.perf_counter()
        try:
            self._lascia(vm, evento)
            d = self._descrivi(vm, sorgente, tipo=VOCE_DI_MENU)
            vecchia, self._voce = self._voce, (vm, sorgente)
            if vecchia:
                self._lascia(*vecchia)
            if d and d["nome"]:
                self.su_menu(d, t)
        except Exception:
            log.debug("Voce di menu di Java non letta", exc_info=True)

    def _stato(self, vm: int, evento: int, sorgente: int, prima, dopo) -> None:
        """Uno stato è cambiato. Interessa quando una voce di menu diventa «scelta»: è così che Java dice
        che ci si è arrivati sopra con le frecce."""
        try:
            self._lascia(vm, evento)
            if scelta_adesso(dopo) and not scelta_adesso(prima):
                info = self._info(vm, sorgente)
                ruolo = info.role_en_US.strip().lower() if info is not None else ""
                if ruolo in ("menu", "menu item") or (ruolo in ("check box", "radio button")
                                                      and self._in_un_menu(vm, sorgente)):
                    return self._menu(vm, 0, sorgente)
            self._lascia(vm, sorgente)
        except Exception:
            log.debug("Cambio di stato di Java non letto", exc_info=True)

    def _lascia(self, vm: int, *oggetti: int) -> None:
        """Dice a Java che questi oggetti non servono più: finché non lo si dice, non li butta."""
        for o in oggetti:
            if o:
                try:
                    self._dll.releaseJavaObject(vm, o)
                except Exception:
                    pass

    # --- domande ---------------------------------------------------------------------------------

    def _info(self, vm: int, oggetto: int) -> _Info | None:
        info = _Info()
        return info if self._dll.getAccessibleContextInfo(vm, oggetto, ctypes.byref(info)) else None

    def _descrivi(self, vm: int, oggetto: int, hwnd: int = 0, tipo: int | None = None) -> dict | None:
        info = self._info(vm, oggetto)
        if info is None:
            return None
        campi = {k: getattr(info, k) for k, __ in _Info._fields_}
        ruolo = info.role_en_US.strip().lower()
        quanti = 0
        if tipo is not None or ruolo in ("menu", "menu item", "page tab"):
            quanti = self._fratelli(vm, oggetto)
        if tipo is None and ruolo in ("check box", "radio button") and self._in_un_menu(vm, oggetto):
            tipo = VOCE_DI_MENU  # le voci di menu con la spunta: Java le chiama caselle
        d = descrizione(campi, hwnd, 0, tipo, quanti)
        if ruolo == "combo box" and info.accessibleSelection:
            scelta = self._dll.getAccessibleSelectionFromContext(vm, oggetto, 0)
            if scelta:
                dentro = self._info(vm, scelta)
                self._lascia(vm, scelta)
                if dentro is not None:
                    d["ha_valore"], d["valore"] = True, " ".join(dentro.name.split())
        elif d["tipo"] == CAMPO and info.accessibleText:
            d["ha_valore"], d["valore"] = True, "" if d["password"] else self._tutto(vm, oggetto)
        return d

    def _fratelli(self, vm: int, oggetto: int) -> int:
        """Quante voci ha chi contiene questo elemento."""
        padre = self._dll.getAccessibleParentFromContext(vm, oggetto)
        if not padre:
            return 0
        info = self._info(vm, padre)
        self._lascia(vm, padre)
        return int(info.childrenCount) if info is not None else 0

    def _in_un_menu(self, vm: int, oggetto: int) -> bool:
        padre = self._dll.getAccessibleParentFromContext(vm, oggetto)
        if not padre:
            return False
        info = self._info(vm, padre)
        self._lascia(vm, padre)
        return info is not None and info.role_en_US.strip().lower() in ("popup menu", "menu")

    def _tutto(self, vm: int, oggetto: int, limite: int = 200) -> str:
        testo = _Testo()
        if not self._dll.getAccessibleTextInfo(vm, oggetto, ctypes.byref(testo), 0, 0) or testo.charCount <= 0:
            return ""
        fine = min(testo.charCount, limite)
        buffer = ctypes.create_unicode_buffer(fine + 1)
        if not self._dll.getAccessibleTextRange(vm, oggetto, 0, fine - 1, buffer, fine + 1):
            return ""
        return buffer.value

    def focus_ora(self, hwnd: int) -> dict | None:
        """L'elemento di Java che ha il focus nella finestra, o None se il ponte non c'è, è spento o non
        ha ancora risposto. Di un elenco, un albero o un gruppo di schede dice la voce scelta."""
        if not hwnd or not self._avvia(hwnd):
            return None
        try:
            dll = self._dll
            if not dll.isJavaWindow(ctypes.c_void_p(hwnd)):
                return None
            vm, oggetto = ctypes.c_long(), _OGGETTO()
            if not dll.getAccessibleContextWithFocus(ctypes.c_void_p(hwnd), ctypes.byref(vm), ctypes.byref(oggetto)):
                return None
            vm, oggetto = vm.value, oggetto.value
            if not oggetto:
                return None
            vecchio, self._a_fuoco = self._a_fuoco, (vm, oggetto)
            if vecchio and vecchio != (vm, oggetto):
                self._lascia(*vecchio)
            info = self._info(vm, oggetto)
            if info is None:
                return None
            ruolo = info.role_en_US.strip().lower()
            if ruolo in CON_VOCI and info.accessibleSelection:
                scelta = dll.getAccessibleSelectionFromContext(vm, oggetto, 0)
                if scelta:
                    d = self._descrivi(vm, scelta, hwnd, CON_VOCI[ruolo])
                    self._lascia(vm, scelta)
                    if d and d["nome"]:
                        if CON_VOCI[ruolo] == SCHEDA:
                            d["selezionato"] = True
                        return d
            return self._descrivi(vm, oggetto, hwnd)
        except Exception:
            log.debug("Focus di Java non letto", exc_info=True)
            return None

    def menu_aperto(self) -> bool:
        """Vero se l'ultima voce di menu annunciata è ancora quella scelta: con un menu aperto Java
        continua a dire che il focus è dov'era prima, e non va ripetuto."""
        if self._dll is None or not self._voce:
            return False
        try:
            info = self._info(*self._voce)
            stati = info.states_en_US.lower() if info is not None else ""
            return "armed" in stati or "selected" in stati
        except Exception:
            return False

    def testo_al_cursore(self, unita: int) -> str | None:
        """Il carattere, la parola o la riga dove sta il cursore nel campo di Java che ha il focus.
        None se non è un campo di testo."""
        if self._dll is None or not self._a_fuoco:
            return None
        try:
            vm, oggetto = self._a_fuoco
            testo = _Testo()
            if not self._dll.getAccessibleTextInfo(vm, oggetto, ctypes.byref(testo), 0, 0):
                return None
            if testo.caretIndex >= testo.charCount:
                return ""  # in fondo al testo
            if unita == RIGA:
                inizio, fine = ctypes.c_int(), ctypes.c_int()
                if not self._dll.getAccessibleTextLineBounds(vm, oggetto, testo.caretIndex, ctypes.byref(inizio),
                                                             ctypes.byref(fine)):
                    return None
                quanti = min(fine.value - inizio.value + 1, 2000)
                buffer = ctypes.create_unicode_buffer(quanti + 1)
                if quanti <= 0 or not self._dll.getAccessibleTextRange(vm, oggetto, inizio.value,
                                                                       inizio.value + quanti - 1, buffer, quanti + 1):
                    return ""
                return buffer.value
            pezzi = _Pezzi()
            if not self._dll.getAccessibleTextItems(vm, oggetto, ctypes.byref(pezzi), testo.caretIndex):
                return None
            return pezzi.word if unita == PAROLA else pezzi.letter
        except Exception:
            log.debug("Testo di Java non letto", exc_info=True)
            return None
