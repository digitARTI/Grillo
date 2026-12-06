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

LIBRARY = "windowsaccessbridge-64.dll"
LIST_ENTRY, TREE_ITEM, MENU_ITEM, TAB, COMBO_BOX, CHECKBOX, RADIO = 50007, 50024, 50011, 50019, 50003, 50002, 50013
BUTTON, FIELD = 50000, 50004
# Il ruolo che Java dà (in inglese, uguale su ogni PC) -> il tipo con cui il lettore sa già dirlo.
KINDS = {"push button": BUTTON, "toggle button": BUTTON, "check box": CHECKBOX, "radio button": RADIO,
        "combo box": COMBO_BOX, "text": FIELD, "password text": FIELD, "list": 50008, "menu": MENU_ITEM,
        "menu item": MENU_ITEM, "menu bar": 50010, "popup menu": 50009, "page tab": TAB, "page tab list": 50018,
        "tree": 50023, "table": 50036, "slider": 50015, "spinbox": 50016, "scroll bar": 50014, "progress bar": 50012,
        "label": 50020, "panel": 50033, "frame": 50032, "dialog": 50032, "internal frame": 50032, "window": 50032,
        "tool bar": 50021, "hyperlink": 50005, "tool tip": 50022, "alert": 50032, "option pane": 50033,
        "root pane": 50033, "layered pane": 50033, "glass pane": 50033, "viewport": 50033, "scroll pane": 50033,
        "split pane": 50033, "editor pane": 50030, "file chooser": 50033, "color chooser": 50033, "canvas": 50033,
        "separator": 50038, "icon": 50006, "table header": 50034, "column header": 50035, "row header": 50035}
# Chi tiene il focus mentre dentro si sceglie una voce: di questi si dice la voce scelta, col tipo giusto.
WITH_ITEMS = {"list": LIST_ENTRY, "tree": TREE_ITEM, "table": LIST_ENTRY, "page tab list": TAB}


def description(info: dict, hwnd: int = 0, pid: int = 0, kind: int | None = None, amount: int = 0) -> dict:
    """Un elemento di Java nella forma di eventi.descrivi (vedi lettore.frase e lettore.stati).

    info sono i campi che il ponte restituisce: name, description, role_en_US, states_en_US,
    indexInParent, x, y, width, height. tipo forza il tipo (la voce scelta in un elenco arriva da Java
    come «etichetta»); quanti è quante voci ha chi la contiene, per dire «2 di 3»."""
    role = str(info.get("role_en_US") or "").strip().lower()
    states = {s.strip().lower() for s in str(info.get("states_en_US") or "").split(",") if s.strip()}
    wanted_one = kind if kind is not None else KINDS.get(role)
    d = {"java": True, "nome": " ".join(str(info.get("name") or "").split()), "tipo": wanted_one, "tipo_locale": role,
         "classe": "Java", "hwnd": hwnd, "pid": pid, "abilitato": "enabled" in states,
         "rect": tuple(int(info.get(k) or 0) for k in ("x", "y", "width", "height")),
         "aiuto": " ".join(str(info.get("description") or "").split()), "password": role == "password text"}
    ticked = "checked" in states
    if wanted_one == MENU_ITEM:
        d["menu_java"] = True
        # (di un menu aperto Java dice anche «checked»: la spunta vale solo per le voci che ce l'hanno)
        d["di_menu"] = [word for applies, word in ((ticked and role in ("check box", "radio button"), pgettext("menu item", "checked")),
                                                   (role == "menu", _("submenu"))) if applies]
    elif role in ("check box", "toggle button"):
        d["ha_spunta"], d["spunta"] = True, int(ticked)
    elif role == "radio button":
        d["ha_selezione"], d["selezionato"] = True, ticked
    elif wanted_one == TAB:
        d["ha_selezione"], d["selezionato"] = True, "selected" in states
    if wanted_one != MENU_ITEM and ("expanded" in states or "collapsed" in states):
        d["ha_espansione"], d["espansione"] = True, int("expanded" in states)
    if wanted_one in (LIST_ENTRY, TREE_ITEM, MENU_ITEM, TAB) and amount > 0:
        try:
            d["posizione"], d["quanti"] = int(info.get("indexInParent")) + 1, amount
        except (TypeError, ValueError):
            pass
    return d


def choice_now(states) -> bool:
    """Vero se tra gli stati nuovi di un elemento c'è «scelto» o «a fuoco». Delle voci di menu semplici
    Java non manda eventi di focus: si sa che ci si è arrivati solo da questo cambio di stato."""
    present_ones = {s.strip().lower() for s in str(states or "").split(",")}
    return "selected" in present_ones or "focused" in present_ones


def where_to_look(executable: str | None, environment: dict | None = None) -> list[str]:
    """Dove può stare la libreria del ponte, in ordine: accanto al Java che ha aperto la finestra (ogni
    Java ha la sua), nel Java indicato da JAVA_HOME, tra le librerie di Windows (i Java più vecchi)."""
    environment = os.environ if environment is None else environment
    folders = []
    if executable:
        folders.append(ntpath.dirname(executable))
    if environment.get("JAVA_HOME"):
        folders.append(ntpath.join(environment["JAVA_HOME"], "bin"))
    folders.append(ntpath.join(environment.get("SystemRoot") or r"C:\Windows", "System32"))
    return [ntpath.join(c, LIBRARY) for c in dict.fromkeys(folders)]


def java_window(d: dict | None) -> bool:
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


class _Text(ctypes.Structure):
    _fields_ = [("charCount", ctypes.c_int), ("caretIndex", ctypes.c_int), ("indexAtPoint", ctypes.c_int)]


class _Pieces(ctypes.Structure):
    _fields_ = [("letter", ctypes.c_wchar), ("word", ctypes.c_wchar * 256), ("sentence", ctypes.c_wchar * 1024)]


_OBJECT = ctypes.c_int64   # un oggetto di Java, visto da fuori
_ON_EVENT = ctypes.CFUNCTYPE(None, ctypes.c_long, _OBJECT, _OBJECT)
_ON_DESCENDANT = ctypes.CFUNCTYPE(None, ctypes.c_long, _OBJECT, _OBJECT, _OBJECT, _OBJECT)
_ON_STATE = ctypes.CFUNCTYPE(None, ctypes.c_long, _OBJECT, _OBJECT, ctypes.c_wchar_p, ctypes.c_wchar_p)
CHARACTER, WORD, LINE = 0, 2, 3  # le stesse unità di eventi.py


class Bridge:
    """Il collegamento con i programmi Java aperti. Parte da solo la prima volta che serve (focus_ora) e
    resta in piedi: un thread suo smaltisce i messaggi con cui il ponte parla alle macchine virtuali.

    su_focus(istante): Java dice che il focus, o la voce scelta in un elenco, è cambiato: conviene guardare.
    su_menu(descrizione, istante): si è arrivati su una voce di un menu di Java."""

    def __init__(self, on_focus: Callable[[float], None], on_menu: Callable[[dict, float], None]):
        self.on_focus, self.on_menu = on_focus, on_menu
        self._dll = None
        self._start_lock = threading.Lock()
        self._tried: set[str] = set()   # librerie che non si sono caricate: non si riprovano a ogni tasto
        self._focused: tuple[int, int] | None = None   # (macchina virtuale, elemento) dell'ultimo focus_ora
        self._voice: tuple[int, int] | None = None      # l'ultima voce di menu annunciata
        self.ready_since = 0.0

    # --- avvio ---------------------------------------------------------------------------------

    def _start(self, hwnd: int) -> bool:
        """Carica la libreria del ponte, cercandola a partire dal Java che ha aperto la finestra."""
        if self._dll is not None:
            return True
        with self._start_lock:
            if self._dll is not None:
                return True
            executable = None
            try:
                import psutil

                pid = ctypes.c_ulong()
                ctypes.windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
                executable = psutil.Process(pid.value).exe()
            except Exception:
                pass
            for path in where_to_look(executable):
                if path.lower() in self._tried or not os.path.exists(path):
                    continue
                self._tried.add(path.lower())
                ready = threading.Event()
                threading.Thread(target=self._run, args=(path, ready), name="java", daemon=True).start()
                ready.wait(5)
                if self._dll is not None:
                    log.info("Java Access Bridge caricato da %s", path)
                    return True
            return False

    def _run(self, path: str, ready: threading.Event) -> None:
        """Il thread del ponte: lo avvia e smaltisce i suoi messaggi (le risposte di Java arrivano così)."""
        from ctypes import wintypes

        try:
            dll = ctypes.CDLL(path)
            dll.Windows_run()
            c_long, P = ctypes.c_long, ctypes.POINTER
            for name, return_type, arguments in (
                    ("isJavaWindow", ctypes.c_int, [ctypes.c_void_p]),
                    ("getAccessibleContextWithFocus", ctypes.c_int, [ctypes.c_void_p, P(c_long), P(_OBJECT)]),
                    ("getAccessibleContextInfo", ctypes.c_int, [c_long, _OBJECT, P(_Info)]),
                    ("getAccessibleSelectionFromContext", _OBJECT, [c_long, _OBJECT, ctypes.c_int]),
                    ("getAccessibleParentFromContext", _OBJECT, [c_long, _OBJECT]),
                    ("releaseJavaObject", None, [c_long, _OBJECT]),
                    ("getAccessibleTextInfo", ctypes.c_int, [c_long, _OBJECT, P(_Text), ctypes.c_int, ctypes.c_int]),
                    ("getAccessibleTextItems", ctypes.c_int, [c_long, _OBJECT, P(_Pieces), ctypes.c_int]),
                    ("getAccessibleTextLineBounds", ctypes.c_int,
                     [c_long, _OBJECT, ctypes.c_int, P(ctypes.c_int), P(ctypes.c_int)]),
                    ("getAccessibleTextRange", ctypes.c_int,
                     [c_long, _OBJECT, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p, ctypes.c_short])):
                function = getattr(dll, name)
                function.restype, function.argtypes = return_type, arguments
            # Tenuti in vita: il ponte li richiama finché il processo vive.
            self._callbacks = (_ON_EVENT(self._focus), _ON_EVENT(self._menu), _ON_DESCENDANT(self._descendant),
                              _ON_STATE(self._state))
            dll.setFocusGainedFP(self._callbacks[0])
            dll.setMenuSelectedFP(self._callbacks[1])
            dll.setPropertyActiveDescendentChangeFP(self._callbacks[2])
            dll.setPropertyStateChangeFP(self._callbacks[3])
            self._dll, self.ready_since = dll, time.perf_counter()
        except Exception as e:
            log.info("Java Access Bridge non caricato da %s: %s", path, e)
            ready.set()
            return
        ready.set()
        user32 = ctypes.windll.user32
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    # --- quello che Java dice da solo (thread del ponte: solo cose immediate) --------------------

    def _focus(self, vm: int, event: int, event_source: int) -> None:
        self._leave(vm, event, event_source)
        self.on_focus(time.perf_counter())

    def _descendant(self, vm: int, event: int, event_source: int, before: int, after: int) -> None:
        self._leave(vm, event, event_source, before, after)
        self.on_focus(time.perf_counter())

    def _menu(self, vm: int, event: int, event_source: int) -> None:
        t = time.perf_counter()
        try:
            self._leave(vm, event)
            d = self._describe(vm, event_source, kind=MENU_ITEM)
            old, self._voice = self._voice, (vm, event_source)
            if old:
                self._leave(*old)
            if d and d["nome"]:
                self.on_menu(d, t)
        except Exception:
            log.debug("Voce di menu di Java non letta", exc_info=True)

    def _state(self, vm: int, event: int, event_source: int, before, after) -> None:
        """Uno stato è cambiato. Interessa quando una voce di menu diventa «scelta»: è così che Java dice
        che ci si è arrivati sopra con le frecce."""
        try:
            self._leave(vm, event)
            if choice_now(after) and not choice_now(before):
                info = self._info(vm, event_source)
                role = info.role_en_US.strip().lower() if info is not None else ""
                if role in ("menu", "menu item") or (role in ("check box", "radio button")
                                                      and self._in_a_menu(vm, event_source)):
                    return self._menu(vm, 0, event_source)
            self._leave(vm, event_source)
        except Exception:
            log.debug("Cambio di stato di Java non letto", exc_info=True)

    def _leave(self, vm: int, *objects: int) -> None:
        """Dice a Java che questi oggetti non servono più: finché non lo si dice, non li butta."""
        for o in objects:
            if o:
                try:
                    self._dll.releaseJavaObject(vm, o)
                except Exception:
                    pass

    # --- domande ---------------------------------------------------------------------------------

    def _info(self, vm: int, object: int) -> _Info | None:
        info = _Info()
        return info if self._dll.getAccessibleContextInfo(vm, object, ctypes.byref(info)) else None

    def _describe(self, vm: int, object: int, hwnd: int = 0, kind: int | None = None) -> dict | None:
        info = self._info(vm, object)
        if info is None:
            return None
        fields = {k: getattr(info, k) for k, __ in _Info._fields_}
        role = info.role_en_US.strip().lower()
        amount = 0
        if kind is not None or role in ("menu", "menu item", "page tab"):
            amount = self._siblings(vm, object)
        if kind is None and role in ("check box", "radio button") and self._in_a_menu(vm, object):
            kind = MENU_ITEM  # le voci di menu con la spunta: Java le chiama caselle
        d = description(fields, hwnd, 0, kind, amount)
        if role == "combo box" and info.accessibleSelection:
            choice = self._dll.getAccessibleSelectionFromContext(vm, object, 0)
            if choice:
                inside = self._info(vm, choice)
                self._leave(vm, choice)
                if inside is not None:
                    d["ha_valore"], d["valore"] = True, " ".join(inside.name.split())
        elif d["tipo"] == FIELD and info.accessibleText:
            d["ha_valore"], d["valore"] = True, "" if d["password"] else self._all_text(vm, object)
        return d

    def _siblings(self, vm: int, object: int) -> int:
        """Quante voci ha chi contiene questo elemento."""
        parent = self._dll.getAccessibleParentFromContext(vm, object)
        if not parent:
            return 0
        info = self._info(vm, parent)
        self._leave(vm, parent)
        return int(info.childrenCount) if info is not None else 0

    def _in_a_menu(self, vm: int, object: int) -> bool:
        parent = self._dll.getAccessibleParentFromContext(vm, object)
        if not parent:
            return False
        info = self._info(vm, parent)
        self._leave(vm, parent)
        return info is not None and info.role_en_US.strip().lower() in ("popup menu", "menu")

    def _all_text(self, vm: int, object: int, limit: int = 200) -> str:
        text = _Text()
        if not self._dll.getAccessibleTextInfo(vm, object, ctypes.byref(text), 0, 0) or text.charCount <= 0:
            return ""
        end = min(text.charCount, limit)
        buffer = ctypes.create_unicode_buffer(end + 1)
        if not self._dll.getAccessibleTextRange(vm, object, 0, end - 1, buffer, end + 1):
            return ""
        return buffer.value

    def focus_now(self, hwnd: int) -> dict | None:
        """L'elemento di Java che ha il focus nella finestra, o None se il ponte non c'è, è spento o non
        ha ancora risposto. Di un elenco, un albero o un gruppo di schede dice la voce scelta."""
        if not hwnd or not self._start(hwnd):
            return None
        try:
            dll = self._dll
            if not dll.isJavaWindow(ctypes.c_void_p(hwnd)):
                return None
            vm, object = ctypes.c_long(), _OBJECT()
            if not dll.getAccessibleContextWithFocus(ctypes.c_void_p(hwnd), ctypes.byref(vm), ctypes.byref(object)):
                return None
            vm, object = vm.value, object.value
            if not object:
                return None
            old_value, self._focused = self._focused, (vm, object)
            if old_value and old_value != (vm, object):
                self._leave(*old_value)
            info = self._info(vm, object)
            if info is None:
                return None
            role = info.role_en_US.strip().lower()
            if role in WITH_ITEMS and info.accessibleSelection:
                choice = dll.getAccessibleSelectionFromContext(vm, object, 0)
                if choice:
                    d = self._describe(vm, choice, hwnd, WITH_ITEMS[role])
                    self._leave(vm, choice)
                    if d and d["nome"]:
                        if WITH_ITEMS[role] == TAB:
                            d["selezionato"] = True
                        return d
            return self._describe(vm, object, hwnd)
        except Exception:
            log.debug("Focus di Java non letto", exc_info=True)
            return None

    def menu_open(self) -> bool:
        """Vero se l'ultima voce di menu annunciata è ancora quella scelta: con un menu aperto Java
        continua a dire che il focus è dov'era prima, e non va ripetuto."""
        if self._dll is None or not self._voice:
            return False
        try:
            info = self._info(*self._voice)
            states = info.states_en_US.lower() if info is not None else ""
            return "armed" in states or "selected" in states
        except Exception:
            return False

    def text_at_cursor(self, unit: int) -> str | None:
        """Il carattere, la parola o la riga dove sta il cursore nel campo di Java che ha il focus.
        None se non è un campo di testo."""
        if self._dll is None or not self._focused:
            return None
        try:
            vm, object = self._focused
            text = _Text()
            if not self._dll.getAccessibleTextInfo(vm, object, ctypes.byref(text), 0, 0):
                return None
            if text.caretIndex >= text.charCount:
                return ""  # in fondo al testo
            if unit == LINE:
                begin, end = ctypes.c_int(), ctypes.c_int()
                if not self._dll.getAccessibleTextLineBounds(vm, object, text.caretIndex, ctypes.byref(begin),
                                                             ctypes.byref(end)):
                    return None
                amount = min(end.value - begin.value + 1, 2000)
                buffer = ctypes.create_unicode_buffer(amount + 1)
                if amount <= 0 or not self._dll.getAccessibleTextRange(vm, object, begin.value,
                                                                       begin.value + amount - 1, buffer, amount + 1):
                    return ""
                return buffer.value
            chunks = _Pieces()
            if not self._dll.getAccessibleTextItems(vm, object, ctypes.byref(chunks), text.caretIndex):
                return None
            return chunks.word if unit == WORD else chunks.letter
        except Exception:
            log.debug("Testo di Java non letto", exc_info=True)
            return None
