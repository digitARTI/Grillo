# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""L'interfaccia di Grillo (fase 5 del piano): python -m grillo --interfaccia, la avvia il supervisore.

Un processo Qt a sé, perché una finestra nel processo che legge lo schermo blocca UI Automation:
- l'icona nell'area di notifica con il menu di Grillo (anche con Grillo+N, dal lettore);
- la finestra delle impostazioni, costruita dallo schema (settings_window.py);
- la procedura del primo avvio (guide.py);
- comandi da tastiera, dizionario di pronuncia, cronologia e diagnostica (windows.py);
- l'overlay di vetro per chi vede (overlay.py), spento all'inizio;
- il disco del rotore per chi vede (disc.py), che compare solo quando il rotore gira.

Regole per chi non vede (il lettore di Grillo legge queste finestre come le altre app): solo
controlli standard, ognuno con il suo nome; Tab in ordine; Invio conferma, Esc chiude.

python -m grillo --impostazioni apre solo le impostazioni, quando Grillo non è aperto.
"""

import ctypes
import logging
import threading

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .. import channel, settings, overlay
from ..i18n import N_, _
from .disc import Disc
from ..settings import read

log = logging.getLogger("grillo.ui")

HINT = N_("Hold down Grillo plus V and speak, or click the microphone")  # _(SUGGERIMENTO) where it is shown

# (chiave, testo nel menu, da tradurre con _() quando si mostra): il menu dell'icona e quello di Grillo+N sono lo stesso elenco.
MENU_ITEMS = [
    ("impostazioni", N_("&Settings…")),
    ("comandi", N_("&Keyboard commands…")),
    ("dizionario", N_("Pronunciation &dictionary…")),
    ("cronologia", N_("Conversation &history…")),
    ("overlay", N_("Show the &overlay")),
    ("voce", N_("Pause &voice")),
    ("diagnostica", N_("Diagnosti&cs…")),
    ("guida", N_("&Guided setup…")),
    ("aggiorna", N_("&Update Grillo")),
    ("indietro", N_("Go &back to the previous version")),
    ("esci", N_("&Exit Grillo")),
]


def bring_to_front(w) -> None:
    """Porta una finestra di Grillo in primo piano anche se l'ha chiesta un tasto premuto altrove
    (Windows lo permette solo a chi ha ricevuto l'ultimo input: un Alt finto lo sblocca. Il lettore
    ignora i tasti finti, quindi non lo dice)."""
    w.show()
    w.raise_()
    user32 = ctypes.windll.user32
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(int(w.winId()))
    w.activateWindow()



def announce_qt(text: str) -> None:
    """Un annuncio per i lettori di schermo che ascoltano gli eventi di Qt (NVDA, Narrator, JAWS).
    Prima l'evento di annuncio (Qt 6.8 e successivi), altrimenti la descrizione del widget cambiata."""
    try:
        from PySide6 import QtGui
        from PySide6.QtWidgets import QApplication

        target = QApplication.focusWidget() or QApplication.activeWindow()
        if target is None or not text:
            return
        if hasattr(QtGui, "QAccessibleAnnouncementEvent"):
            QtGui.QAccessible.updateAccessibility(QtGui.QAccessibleAnnouncementEvent(target, text))
        else:
            target.setAccessibleDescription(text)
            QtGui.QAccessible.updateAccessibility(
                QtGui.QAccessibleEvent(target, QtGui.QAccessible.Event.DescriptionChanged))
    except Exception:
        log.debug("Annuncio Qt non riuscito", exc_info=True)

class Interface(QObject):
    arrived = Signal(dict, bytes)  # dal thread del canale a quello di Qt

    def __init__(self):
        super().__init__()
        from .windows import History

        self.pid: dict[str, int] = {}
        self.history = History()
        self._state = ("avvio", "")
        self._windows: dict = {}
        self.overlay = None
        self.disc = Disc()  # nascosto finché il rotore non gira
        self.col = channel.Link("interfaccia", lambda m, d: self.arrived.emit(m, d),
                                       on_closed=lambda: self.arrived.emit({"t": "esci"}, b""))
        self.arrived.connect(self._message)
        self._tray()
        if read("appearance.overlay"):
            self.show_overlay(True)
        if not read("general.first_start_done"):
            QTimer.singleShot(2500, lambda: self.open_("guida"))

    # --- canale --------------------------------------------------------------------------------

    def send(self, a: str, msg: dict) -> None:
        self.col.send({**msg, "a": a})

    def say(self, text: str, raw: bool = False, col_focus: bool = False) -> None:
        """Lo dice il lettore di Grillo (le finestre di Grillo parlano con la sua voce) e, per gli
        altri lettori di schermo, lo annuncia anche come evento di accessibilità.
        grezzo: senza passare dal dizionario di pronuncia.
        col_focus: il testo di una pagina che sta comparendo: il lettore lo dice insieme al focus che
        arriva subito dopo, che altrimenti lo zittirebbe."""
        self.send("nucleo", {"t": "parla", "canale": "avvisi", "testo": text, "grezzo": raw,
                              "col_focus": col_focus})
        announce_qt(text)

    def _message(self, msg: dict, data: bytes) -> None:
        t, ov = msg.get("t"), self.overlay
        if t == "stato":
            self._state = (msg.get("s", "idle"), msg.get("msg", ""))
            if ov:
                ov.state(*self._state)
        elif t == "testo":
            self.history.add(msg.get("ruolo", ""), msg.get("msg", ""))
            if ov:
                ov.text(msg.get("ruolo", ""), msg.get("msg", ""))
        elif t == "livello":
            if ov:
                ov.level(msg.get("v", 0))
        elif t == "avviso":
            if ov:
                ov.notice(msg.get("msg", ""))
            self._tray_text(msg.get("msg", ""))
        elif t == "conferma":
            if ov:
                ov.confirm(msg.get("testo", ""), int(msg.get("secondi", 30)))
        elif t == "solo":
            if ov:
                ov.notice(msg.get("msg", ""))
            self._tray_text(msg.get("msg", ""))
        elif t == "scansati":
            if ov:
                ov.step_aside(int(msg.get("x", 0)), int(msg.get("y", 0)))
            self.col.reply(msg, ok=True)
        elif t == "rotore":
            self.disc.display(msg.get("modi") or [], int(msg.get("scelto", 0)), msg.get("valore", ""))
        elif t == "rotore_via":
            self.disc.dismiss()
        elif t == "touchpad":
            self.disc.touchpad(bool(msg.get("attivo")))
        elif t == "impostazioni_cambiate":
            self.settings_from_outside(msg.get("chiavi") or [])
        elif t == "apri":
            self.open_(msg.get("cosa", "menu"))
        elif t == "pid":
            self.pid = msg.get("pid") or {}
        elif t == "esci":
            QApplication.quit()

    # --- overlay -------------------------------------------------------------------------------

    def _from_overlay(self, ev: dict) -> None:
        """Clic sull'overlay (dal suo thread): esci chiude tutto Grillo, il resto va all'assistente."""
        if ev.get("t") == "esci":
            self.send("supervisore", {"t": "esci"})
        else:
            self.send("assistente", ev)

    def show_overlay(self, yes: bool) -> None:
        if yes and self.overlay is None:
            self.overlay = overlay.Overlay(on_event=self._from_overlay, hint=_(HINT))
            self.overlay.show()
            self.overlay.state(*self._state)
        elif not yes and self.overlay is not None:
            self.overlay.hide()
            self.overlay.deleteLater()
            self.overlay = None
        if hasattr(self, "_actions"):
            self._actions["overlay"].setChecked(yes)

    # --- icona e menu --------------------------------------------------------------------------

    def _tray(self) -> None:
        icon = QIcon(str(overlay.ICON)) if overlay.ICON.exists() else QApplication.windowIcon()
        self.icon = QSystemTrayIcon(icon, self)
        self.icon.setToolTip("Grillo")
        menu = QMenu()
        self._actions = {}
        for key, text in MENU_ITEMS:
            if key == "esci":
                menu.addSeparator()
            a = QAction(_(text).replace("…", "..."), menu)
            if key in ("overlay", "voce"):
                a.setCheckable(True)
            a.triggered.connect(lambda __=False, k=key: self.open_(k))
            menu.addAction(a)
            self._actions[key] = a
        self._actions["overlay"].setChecked(bool(self.overlay))
        self.icon.setContextMenu(menu)
        self.icon.activated.connect(lambda reason: self.open_("menu")
                                     if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.icon.show()
        self._menu = menu

    def _tray_text(self, text: str) -> None:
        self.icon.setToolTip(f"Grillo: {text[:100]}" if text else "Grillo")

    def open_(self, what: str) -> None:
        from . import windows, guide
        from .settings_window import SettingsWindow

        if what == "esci":
            self.send("supervisore", {"t": "esci"})
            return
        if what == "overlay":
            self.show_overlay(self.overlay is None)
            try:
                settings.SETTINGS.set("appearance.overlay", self.overlay is not None)
            except Exception as e:
                log.warning("Overlay: impostazione non salvata (%s)", e)
            return
        if what in ("aggiorna", "indietro"):
            self.send("supervisore", {"t": "aggiorna" if what == "aggiorna" else "torna_indietro"})
            return
        if what == "voce":
            self.send("nucleo", {"t": "comando", "nome": "change_voice"})
            return
        factories = {
            "menu": lambda: windows.MenuGrillo(self),
            "impostazioni": lambda: SettingsWindow(self),
            "comandi": lambda: windows.CommandsWindow(self),
            "dizionario": lambda: windows.DictionaryWindow(self),
            "cronologia": lambda: windows.HistoryWindow(self),
            "diagnostica": lambda: windows.DiagnosticsWindow(self),
            "guida": lambda: guide.Guide(self),
        }
        if what not in factories:
            log.warning("Finestra sconosciuta: %s", what)
            return
        w = self._windows.get(what)
        if w is None or not w.isVisible():
            w = self._windows[what] = factories[what]()
        bring_to_front(w)

    # --- impostazioni cambiate -----------------------------------------------------------------

    def settings_from_outside(self, keys: list[str]) -> None:
        """Le ha salvate un altro processo (il lettore, dal rotore o dai suoi tasti): si rilegge il file, e una
        finestra delle impostazioni aperta mostra i valori nuovi, così il suo Applica non rimette i vecchi."""
        settings.SETTINGS.reload()
        w = self._windows.get("impostazioni")
        if w is not None and w.isVisible():
            w.aggiorna(keys)

    def settings_changed(self, keys: list[str]) -> list[str]:
        """Le applica qui e le annuncia agli altri. Restituisce i processi da riavviare perché valgano."""
        if not keys:
            return []
        self.send("tutti", {"t": "impostazioni_cambiate", "chiavi": keys})
        if "appearance.overlay" in keys:
            self.show_overlay(bool(read("appearance.overlay")))
        if "appearance.theme" in keys and self.overlay:
            self.overlay.restyle()
        if "general.start_with_windows" in keys:
            from .. import installa

            installa.autostart(bool(read("general.start_with_windows")))
        if "security.history" in keys:
            self.history.save_to_file(bool(read("security.history")))
        for key, who in (("general.start_assistant", "assistente"), ("general.start_reader", "nucleo")):
            if key in keys:  # acceso o spento adesso, non solo al prossimo avvio
                self.send("supervisore", {"t": "riavvia" if read(key) else "ferma", "chi": who})
        to_restart = set()
        for k in keys:
            spec = settings.SCHEMA.get(k)
            if spec and not spec.immediately:
                to_restart.add({"lettore": "nucleo", "tutti": "assistente"}.get(spec.process, spec.process))
        return sorted(to_restart & {"nucleo", "assistente"})


class _SettingsOnly:
    """Grillo non è aperto: la finestra delle impostazioni da sola, senza canale."""

    pid: dict = {}

    def send(self, a: str, msg: dict) -> None:
        pass

    def say(self, text: str, raw: bool = False, col_focus: bool = False) -> None:
        announce_qt(text)  # senza il lettore di Grillo, l'unica via è un altro lettore di schermo

    def settings_changed(self, keys: list[str]) -> list[str]:
        if "general.start_with_windows" in keys:
            from .. import installa

            installa.autostart(bool(read("general.start_with_windows")))
        return []


def main(settings_only: bool = False) -> int:
    app = overlay.app()
    app.setQuitOnLastWindowClosed(settings_only)
    if settings_only or not channel.present():
        from .settings_window import SettingsWindow

        w = SettingsWindow(_SettingsOnly())
        bring_to_front(w)
        return app.exec()
    ui = Interface()
    log.info("Interfaccia pronta")
    threading.current_thread().name = "interfaccia"
    code = app.exec()
    ui.icon.hide()
    return code
