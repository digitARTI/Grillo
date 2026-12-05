# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""L'interfaccia di Grillo (fase 5 del piano): python -m grillo --interfaccia, la avvia il supervisore.

Un processo Qt a sé, perché una finestra nel processo che legge lo schermo blocca UI Automation:
- l'icona nell'area di notifica con il menu di Grillo (anche con Grillo+N, dal lettore);
- la finestra delle impostazioni, costruita dallo schema (finestra_impostazioni.py);
- la procedura del primo avvio (guida.py);
- comandi da tastiera, dizionario di pronuncia, cronologia e diagnostica (finestre.py);
- l'overlay di vetro per chi vede (overlay.py), spento all'inizio;
- il disco del rotore per chi vede (disco.py), che compare solo quando il rotore gira.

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

from .. import canale, impostazioni, overlay
from ..i18n import N_, _
from .disco import Disco
from ..impostazioni import leggi

log = logging.getLogger("grillo.interfaccia")

SUGGERIMENTO = N_("Hold down Grillo plus V and speak, or click the microphone")  # _(SUGGERIMENTO) where it is shown

# (chiave, testo nel menu, da tradurre con _() quando si mostra): il menu dell'icona e quello di Grillo+N sono lo stesso elenco.
VOCI_MENU = [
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


def porta_davanti(w) -> None:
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



def annuncia_qt(testo: str) -> None:
    """Un annuncio per i lettori di schermo che ascoltano gli eventi di Qt (NVDA, Narrator, JAWS).
    Prima l'evento di annuncio (Qt 6.8 e successivi), altrimenti la descrizione del widget cambiata."""
    try:
        from PySide6 import QtGui
        from PySide6.QtWidgets import QApplication

        bersaglio = QApplication.focusWidget() or QApplication.activeWindow()
        if bersaglio is None or not testo:
            return
        if hasattr(QtGui, "QAccessibleAnnouncementEvent"):
            QtGui.QAccessible.updateAccessibility(QtGui.QAccessibleAnnouncementEvent(bersaglio, testo))
        else:
            bersaglio.setAccessibleDescription(testo)
            QtGui.QAccessible.updateAccessibility(
                QtGui.QAccessibleEvent(bersaglio, QtGui.QAccessible.Event.DescriptionChanged))
    except Exception:
        log.debug("Annuncio Qt non riuscito", exc_info=True)

class Interfaccia(QObject):
    arrivato = Signal(dict, bytes)  # dal thread del canale a quello di Qt

    def __init__(self):
        super().__init__()
        from .finestre import Cronologia

        self.pid: dict[str, int] = {}
        self.cronologia = Cronologia()
        self._stato = ("avvio", "")
        self._finestre: dict = {}
        self.overlay = None
        self.disco = Disco()  # nascosto finché il rotore non gira
        self.col = canale.Collegamento("interfaccia", lambda m, d: self.arrivato.emit(m, d),
                                       su_chiuso=lambda: self.arrivato.emit({"t": "esci"}, b""))
        self.arrivato.connect(self._messaggio)
        self._vassoio()
        if leggi("aspetto.overlay"):
            self.mostra_overlay(True)
        if not leggi("generale.guida_fatta"):
            QTimer.singleShot(2500, lambda: self.apri("guida"))

    # --- canale --------------------------------------------------------------------------------

    def invia(self, a: str, msg: dict) -> None:
        self.col.invia({**msg, "a": a})

    def dici(self, testo: str, grezzo: bool = False, col_focus: bool = False) -> None:
        """Lo dice il lettore di Grillo (le finestre di Grillo parlano con la sua voce) e, per gli
        altri lettori di schermo, lo annuncia anche come evento di accessibilità.
        grezzo: senza passare dal dizionario di pronuncia.
        col_focus: il testo di una pagina che sta comparendo: il lettore lo dice insieme al focus che
        arriva subito dopo, che altrimenti lo zittirebbe."""
        self.invia("nucleo", {"t": "parla", "canale": "avvisi", "testo": testo, "grezzo": grezzo,
                              "col_focus": col_focus})
        annuncia_qt(testo)

    def _messaggio(self, msg: dict, dati: bytes) -> None:
        t, ov = msg.get("t"), self.overlay
        if t == "stato":
            self._stato = (msg.get("s", "idle"), msg.get("msg", ""))
            if ov:
                ov.state(*self._stato)
        elif t == "testo":
            self.cronologia.aggiungi(msg.get("ruolo", ""), msg.get("msg", ""))
            if ov:
                ov.text(msg.get("ruolo", ""), msg.get("msg", ""))
        elif t == "livello":
            if ov:
                ov.level(msg.get("v", 0))
        elif t == "avviso":
            if ov:
                ov.notice(msg.get("msg", ""))
            self._vassoio_testo(msg.get("msg", ""))
        elif t == "conferma":
            if ov:
                ov.confirm(msg.get("testo", ""), int(msg.get("secondi", 30)))
        elif t == "solo":
            if ov:
                ov.notice(msg.get("msg", ""))
            self._vassoio_testo(msg.get("msg", ""))
        elif t == "scansati":
            if ov:
                ov.step_aside(int(msg.get("x", 0)), int(msg.get("y", 0)))
            self.col.rispondi(msg, ok=True)
        elif t == "rotore":
            self.disco.mostra(msg.get("modi") or [], int(msg.get("scelto", 0)), msg.get("valore", ""))
        elif t == "rotore_via":
            self.disco.nascondi()
        elif t == "touchpad":
            self.disco.touchpad(bool(msg.get("attivo")))
        elif t == "impostazioni_cambiate":
            self.impostazioni_da_fuori(msg.get("chiavi") or [])
        elif t == "apri":
            self.apri(msg.get("cosa", "menu"))
        elif t == "pid":
            self.pid = msg.get("pid") or {}
        elif t == "esci":
            QApplication.quit()

    # --- overlay -------------------------------------------------------------------------------

    def _da_overlay(self, ev: dict) -> None:
        """Clic sull'overlay (dal suo thread): esci chiude tutto Grillo, il resto va all'assistente."""
        if ev.get("t") == "esci":
            self.invia("supervisore", {"t": "esci"})
        else:
            self.invia("assistente", ev)

    def mostra_overlay(self, si: bool) -> None:
        if si and self.overlay is None:
            self.overlay = overlay.Overlay(on_event=self._da_overlay, hint=_(SUGGERIMENTO))
            self.overlay.show()
            self.overlay.state(*self._stato)
        elif not si and self.overlay is not None:
            self.overlay.hide()
            self.overlay.deleteLater()
            self.overlay = None
        if hasattr(self, "_azioni"):
            self._azioni["overlay"].setChecked(si)

    # --- icona e menu --------------------------------------------------------------------------

    def _vassoio(self) -> None:
        icona = QIcon(str(overlay.ICON)) if overlay.ICON.exists() else QApplication.windowIcon()
        self.icona = QSystemTrayIcon(icona, self)
        self.icona.setToolTip("Grillo")
        menu = QMenu()
        self._azioni = {}
        for chiave, testo in VOCI_MENU:
            if chiave == "esci":
                menu.addSeparator()
            a = QAction(_(testo).replace("…", "..."), menu)
            if chiave in ("overlay", "voce"):
                a.setCheckable(True)
            a.triggered.connect(lambda __=False, k=chiave: self.apri(k))
            menu.addAction(a)
            self._azioni[chiave] = a
        self._azioni["overlay"].setChecked(bool(self.overlay))
        self.icona.setContextMenu(menu)
        self.icona.activated.connect(lambda motivo: self.apri("menu")
                                     if motivo == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.icona.show()
        self._menu = menu

    def _vassoio_testo(self, testo: str) -> None:
        self.icona.setToolTip(f"Grillo: {testo[:100]}" if testo else "Grillo")

    def apri(self, cosa: str) -> None:
        from . import finestre, guida
        from .finestra_impostazioni import FinestraImpostazioni

        if cosa == "esci":
            self.invia("supervisore", {"t": "esci"})
            return
        if cosa == "overlay":
            self.mostra_overlay(self.overlay is None)
            try:
                impostazioni.IMPOSTAZIONI.imposta("aspetto.overlay", self.overlay is not None)
            except Exception as e:
                log.warning("Overlay: impostazione non salvata (%s)", e)
            return
        if cosa in ("aggiorna", "indietro"):
            self.invia("supervisore", {"t": "aggiorna" if cosa == "aggiorna" else "torna_indietro"})
            return
        if cosa == "voce":
            self.invia("nucleo", {"t": "comando", "nome": "cambia_voce"})
            return
        fabbriche = {
            "menu": lambda: finestre.MenuGrillo(self),
            "impostazioni": lambda: FinestraImpostazioni(self),
            "comandi": lambda: finestre.FinestraComandi(self),
            "dizionario": lambda: finestre.FinestraDizionario(self),
            "cronologia": lambda: finestre.FinestraCronologia(self),
            "diagnostica": lambda: finestre.FinestraDiagnostica(self),
            "guida": lambda: guida.Guida(self),
        }
        if cosa not in fabbriche:
            log.warning("Finestra sconosciuta: %s", cosa)
            return
        w = self._finestre.get(cosa)
        if w is None or not w.isVisible():
            w = self._finestre[cosa] = fabbriche[cosa]()
        porta_davanti(w)

    # --- impostazioni cambiate -----------------------------------------------------------------

    def impostazioni_da_fuori(self, chiavi: list[str]) -> None:
        """Le ha salvate un altro processo (il lettore, dal rotore o dai suoi tasti): si rilegge il file, e una
        finestra delle impostazioni aperta mostra i valori nuovi, così il suo Applica non rimette i vecchi."""
        impostazioni.IMPOSTAZIONI.ricarica()
        w = self._finestre.get("impostazioni")
        if w is not None and w.isVisible():
            w.aggiorna(chiavi)

    def impostazioni_cambiate(self, chiavi: list[str]) -> list[str]:
        """Le applica qui e le annuncia agli altri. Restituisce i processi da riavviare perché valgano."""
        if not chiavi:
            return []
        self.invia("tutti", {"t": "impostazioni_cambiate", "chiavi": chiavi})
        if "aspetto.overlay" in chiavi:
            self.mostra_overlay(bool(leggi("aspetto.overlay")))
        if "aspetto.tema" in chiavi and self.overlay:
            self.overlay.restyle()
        if "generale.avvio_con_windows" in chiavi:
            from .. import installa

            installa.avvio_automatico(bool(leggi("generale.avvio_con_windows")))
        if "sicurezza.cronologia" in chiavi:
            self.cronologia.salva_su_file(bool(leggi("sicurezza.cronologia")))
        for chiave, chi in (("generale.avvia_assistente", "assistente"), ("generale.avvia_lettore", "nucleo")):
            if chiave in chiavi:  # acceso o spento adesso, non solo al prossimo avvio
                self.invia("supervisore", {"t": "riavvia" if leggi(chiave) else "ferma", "chi": chi})
        da_riavviare = set()
        for k in chiavi:
            imp = impostazioni.SCHEMA.get(k)
            if imp and not imp.subito:
                da_riavviare.add({"lettore": "nucleo", "tutti": "assistente"}.get(imp.processo, imp.processo))
        return sorted(da_riavviare & {"nucleo", "assistente"})


class _SoloImpostazioni:
    """Grillo non è aperto: la finestra delle impostazioni da sola, senza canale."""

    pid: dict = {}

    def invia(self, a: str, msg: dict) -> None:
        pass

    def dici(self, testo: str, grezzo: bool = False, col_focus: bool = False) -> None:
        annuncia_qt(testo)  # senza il lettore di Grillo, l'unica via è un altro lettore di schermo

    def impostazioni_cambiate(self, chiavi: list[str]) -> list[str]:
        if "generale.avvio_con_windows" in chiavi:
            from .. import installa

            installa.avvio_automatico(bool(leggi("generale.avvio_con_windows")))
        return []


def main(solo_impostazioni: bool = False) -> int:
    app = overlay.app()
    app.setQuitOnLastWindowClosed(solo_impostazioni)
    if solo_impostazioni or not canale.presente():
        from .finestra_impostazioni import FinestraImpostazioni

        w = FinestraImpostazioni(_SoloImpostazioni())
        porta_davanti(w)
        return app.exec()
    ui = Interfaccia()
    log.info("Interfaccia pronta")
    threading.current_thread().name = "interfaccia"
    codice = app.exec()
    ui.icona.hide()
    return codice
