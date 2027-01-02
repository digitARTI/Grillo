# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo's interface (phase 5 of the plan): python -m grillo --interface, started by the supervisor.

A separate Qt process, because a window in the process that reads the screen blocks UI Automation:
- the notification-area icon with the Grillo menu (also with Grillo+N, from the reader);
- the settings window, built from the schema (settings_window.py);
- the first-run procedure (guide.py);
- keyboard commands, pronunciation dictionary, history and diagnostics (windows.py);
- the glass overlay for sighted users (overlay.py), off at first;
- the rotor disc for sighted users (disc.py), which appears only while the rotor turns.

Rules for blind users (Grillo's reader reads these windows like any other app): standard
controls only, each with its name; Tab in order; Enter confirms, Esc closes.

python -m grillo --settings opens only the settings, when Grillo is not running.
"""

import ctypes
import logging
import sys
import threading

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from .. import channel, settings, overlay
from ..i18n import N_, _
from ..mac import app_install
from .disc import Disc
from ..settings import read

log = logging.getLogger("grillo.ui")

HINT = N_("Hold down Grillo plus V and speak, or click the microphone")  # _(HINT) where it is shown

REPORT_ITEMS = [("segnala", N_("Report a &problem")), ("registra", N_("Record a problem"))]
# (key, text in the menu, to translate with _() when shown): the icon menu and the Grillo+N one are the same list.
def menu_items() -> list[tuple[str, str]]:
    # The update and the way back: on Windows, and on a Mac installed as an app. From the source, git does both.
    updates = sys.platform == "win32" or app_install.is_app()
    return [
        ("impostazioni", N_("&Settings…")),
        ("comandi", N_("&Keyboard commands…")),
        ("dizionario", N_("Pronunciation &dictionary…")),
        ("cronologia", N_("Conversation &history…")),
        ("overlay", N_("Show the &overlay")),
        ("voce", N_("Pause &voice")),
        *(REPORT_ITEMS if sys.platform in ("win32", "darwin") else []),
        ("diagnostica", N_("Diagnosti&cs…")),
        ("guida", N_("&Guided setup…")),
        ("modelli", N_("Download the &missing models…")),
        *([("aggiorna", N_("&Update Grillo")),
           ("indietro", N_("Go &back to the previous version"))] if updates else []),
        ("esci", N_("&Exit Grillo")),
    ]


MENU_ITEMS = menu_items()


def start_at_login(say) -> None:
    """Applies general.start_with_windows from the next sign-in on."""
    wanted = bool(read("general.start_with_windows"))
    if sys.platform != "darwin":
        from .. import installa

        installa.autostart(wanted)
        return
    from ..mac import login

    try:
        login.autostart(wanted)
    except OSError as e:  # LaunchAgents of another user, a policy of the Mac
        log.warning("Start at login not changed: %s", type(e).__name__)
        say(_("I could not change whether Grillo starts when you log in."))


def bring_to_front(w) -> None:
    """Bring a Grillo window to the foreground even if a key pressed elsewhere asked for it
    (Windows allows that only to the process that got the last input: a fake Alt unlocks it. The reader
    ignores fake keys, so it does not announce it)."""
    w.show()
    w.raise_()
    if sys.platform == "darwin":
        import AppKit

        AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        w.activateWindow()
        return
    user32 = ctypes.windll.user32
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(int(w.winId()))
    w.activateWindow()



def ask(title: str, text: str, question: bool = True) -> bool:
    """A message box in front of the others (it opens from the menu, whose window is gone): with question Yes and No,
    Yes by default (the person chose the item); otherwise only OK. True for Yes."""
    box = QMessageBox(QMessageBox.Question if question else QMessageBox.Information, title, text,
                      QMessageBox.Yes | QMessageBox.No if question else QMessageBox.Ok)
    if question:
        box.setDefaultButton(QMessageBox.Yes)
    bring_to_front(box)
    return box.exec() == QMessageBox.Yes


def announce_qt(text: str) -> None:
    """An announcement for the screen readers that listen to Qt events (NVDA, Narrator, JAWS).
    First the announcement event (Qt 6.8 and later), otherwise the changed widget description.
    On the Mac Grillo's core says it: the reader is Grillo itself."""
    if sys.platform == "darwin":
        return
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
        log.debug("Qt announcement failed", exc_info=True)

class Interface(QObject):
    arrived = Signal(dict, bytes)  # from the channel thread to the Qt one

    def __init__(self):
        super().__init__()
        from .windows import History

        self.pid: dict[str, int] = {}
        self.history = History()
        self._state = ("avvio", "")
        self._windows: dict = {}
        self.overlay = None
        self.disc = Disc()  # hidden until the rotor turns
        self.col = channel.Link("interfaccia", lambda m, d: self.arrived.emit(m, d),
                                       on_closed=lambda: self.arrived.emit({"t": "esci"}, b""))
        self.arrived.connect(self._message)
        self._tray()
        if read("appearance.overlay"):
            self.show_overlay(True)
        if not read("general.first_start_done") and not self._supervisor_opens_guide():
            QTimer.singleShot(2500, lambda: self.open_("guida"))

    @staticmethod
    def _supervisor_opens_guide() -> bool:
        """The Mac app with the reader: the supervisor opens the first-run guide, when the reader has the permissions
        without which it would not read it, and has finished its greeting (Supervisor._open_guide)."""
        from ..mac import app_install

        return app_install.is_app() and bool(read("general.start_reader"))

    # --- channel ------------------------------------------------------------------------------

    def send(self, a: str, msg: dict) -> None:
        self.col.send({**msg, "a": a})

    def say(self, text: str, raw: bool = False, col_focus: bool = False) -> None:
        """Grillo's reader says it (Grillo's windows speak with its voice) and, for the other
        screen readers, it also announces it as an accessibility event.
        raw: without going through the pronunciation dictionary.
        col_focus: the text of a page that is appearing: the reader says it together with the focus that
        arrives right after, which would otherwise silence it."""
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
        """Click on the overlay (from its thread): exit closes all of Grillo, the rest goes to the assistant."""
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

    # --- icon and menu ---------------------------------------------------------------------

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
            except settings.Unreadable as e:
                self.say(str(e))
            except Exception as e:
                log.warning("Overlay: setting not saved (%s)", e)
            return
        if what in ("aggiorna", "indietro"):
            self.send("supervisore", {"t": "aggiorna" if what == "aggiorna" else "torna_indietro"})
            return
        if what in ("segnala", "registra"):  # the reader knows the window used before the menu
            self.send("supervisore", {"t": "segnala", "modo": "foto" if what == "segnala" else "registra"})
            return
        if what == "voce":
            self.send("nucleo", {"t": "comando", "nome": "change_voice"})
            return
        if what == "modelli":
            self._missing_models()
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
            log.warning("Unknown window: %s", what)
            return
        w = self._windows.get(what)
        if w is None or not w.isVisible():
            if what in ("impostazioni", "guida") and not settings.SETTINGS.readable():
                # They would show the defaults, and then save them in place of the person's choices.
                ask(_("Grillo settings"), str(settings.Unreadable()), question=False)
                return
            w = self._windows[what] = factories[what]()
        bring_to_front(w)

    def _missing_models(self) -> None:
        """"Download the missing models": what the settings use and is not on the disk, with its megabytes, asked
        first; the supervisor downloads it in the background. With nothing missing it says so and asks nothing."""
        from .. import model_fetch
        from ..languages import profile

        settings.SETTINGS.reload()   # the reader may have changed the voice
        title = _("Download the missing models")
        items = model_fetch.missing(model_fetch.wanted(read, profile().piper_voice))
        if not items:
            ask(title, _("Nothing is missing: your settings have what they need."), question=False)
            return
        text = _("Your settings need about {mb} megabytes that are not on the PC. Shall I download them now? They "
                 "are downloaded in the background, and Grillo tells you when they are ready.").format(
                     mb=model_fetch.megabytes(items))
        if ask(title, text):
            self.send("supervisore", {"t": "scarica_modelli"})

    # --- settings changed ----------------------------------------------------------------

    def settings_from_outside(self, keys: list[str]) -> None:
        """Another process saved them (the reader, from the rotor or its keys): the file is read again, and an
        open settings window shows the new values, so its Apply does not put the old ones back."""
        settings.SETTINGS.reload()
        w = self._windows.get("impostazioni")
        if w is not None and w.isVisible():
            w.aggiorna(keys)

    def settings_changed(self, keys: list[str]) -> list[str]:
        """Apply them here and announce them to the others. Returns the processes to restart for them to take effect."""
        if not keys:
            return []
        self.send("tutti", {"t": "impostazioni_cambiate", "chiavi": keys})
        if "appearance.overlay" in keys:
            self.show_overlay(bool(read("appearance.overlay")))
        if "appearance.theme" in keys and self.overlay:
            self.overlay.restyle()
        if "general.start_with_windows" in keys:
            start_at_login(self.say)
        if "security.history" in keys:
            self.history.save_to_file(bool(read("security.history")))
        for key, who in (("general.start_assistant", "assistente"), ("general.start_reader", "nucleo")):
            if key in keys:  # on or off now, not only at the next start
                self.send("supervisore", {"t": "riavvia" if read(key) else "ferma", "chi": who})
        to_restart = set()
        for k in keys:
            spec = settings.SCHEMA.get(k)
            if spec and not spec.immediately:
                to_restart.add({"lettore": "nucleo", "tutti": "assistente"}.get(spec.process, spec.process))
        return sorted(to_restart & {"nucleo", "assistente"})


class _SettingsOnly:
    """Grillo is not running: the settings window alone, without a channel."""

    pid: dict = {}
    alone = True   # nobody hears a change now: a download confirmed in the window starts with Grillo

    def send(self, a: str, msg: dict) -> None:
        pass

    def say(self, text: str, raw: bool = False, col_focus: bool = False) -> None:
        announce_qt(text)  # without Grillo's reader, the only way is another screen reader

    def settings_changed(self, keys: list[str]) -> list[str]:
        if "general.start_with_windows" in keys:
            start_at_login(self.say)
        return []


def main(settings_only: bool = False) -> int:
    app = overlay.app()
    app.setQuitOnLastWindowClosed(settings_only)
    if sys.platform == "darwin":
        # No Dock icon, like Windows has no taskbar button: only the icon in the menu bar.
        import AppKit

        AppKit.NSApplication.sharedApplication().setActivationPolicy_(
            AppKit.NSApplicationActivationPolicyAccessory)
    if settings_only or not channel.present():
        from .settings_window import SettingsWindow

        if not settings.SETTINGS.readable():
            ask(_("Grillo settings"), str(settings.Unreadable()), question=False)
            return 1
        w = SettingsWindow(_SettingsOnly())
        bring_to_front(w)
        return app.exec()
    ui = Interface()
    log.info("Interface ready")
    threading.current_thread().name = "interfaccia"
    code = app.exec()
    ui.icon.hide()
    return code
