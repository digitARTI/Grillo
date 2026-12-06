# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""La procedura guidata del primo avvio: le poche scelte che servono per cominciare.

Parla da subito con la voce del lettore: ogni pagina si dice quando compare, insieme al focus che arriva
sulla pagina (il lettore legge da sé i controlli, non il testo della pagina; detto a parte, il focus lo
zittirebbe). Le scelte valgono alla fine, con
«Fine»; «Annulla» lascia tutto com'era e la procedura si riapre al prossimo avvio.
"""

import logging
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QSpinBox, QWizard, QWizardPage)

from .. import impostazioni as I
from ..i18n import _, ngettext
from ..impostazioni import leggi
from ..tasti import TASTI_GRILLO
from .finestra_impostazioni import nomina

log = logging.getLogger("grillo.interfaccia")


class _Esito(QObject):
    pronto = Signal(str)


class _Modelli(QObject):
    trovati = Signal(str, list, str)  # servizio, modelli, errore (dal thread della ricerca alla finestra)


class _Pagina(QWizardPage):
    def __init__(self, guida, titolo: str, testo: str):
        super().__init__()
        self.guida = guida
        self.setTitle(titolo)
        self.testo = testo
        self.forma = QFormLayout(self)
        spiega = QLabel(testo)
        spiega.setWordWrap(True)
        # Raggiungibile con Tab e letta insieme al titolo della pagina: nelle pagine senza altri
        # controlli (Benvenuto, Fatto) sarebbe l'unico modo per sentire cosa dice la pagina.
        spiega.setFocusPolicy(Qt.StrongFocus)
        nomina(spiega, titolo, testo)
        self.forma.addRow(spiega)

    def initializePage(self) -> None:
        self.guida.ui.dici(f"{self.title()}. {self.testo}", col_focus=True)  # title and text are already translated


class _PaginaAssistente(_Pagina):
    def initializePage(self) -> None:
        super().initializePage()
        self.guida.cerca_modelli(da_solo=True, annuncia=False)  # zitta: sta parlando la pagina

    def validatePage(self) -> bool:
        return self.guida.senza_chiave_va_bene()


class Guida(QWizard):
    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.setWindowTitle(_("Grillo: first start"))
        nomina(self, _("Grillo: first start"))
        self.setWizardStyle(QWizard.ClassicStyle)
        self.setButtonText(QWizard.NextButton, _("&Next"))
        self.setButtonText(QWizard.BackButton, _("&Back"))
        self.setButtonText(QWizard.FinishButton, _("&Finish"))
        self.setButtonText(QWizard.CancelButton, _("Cancel"))
        self._esito = _Esito()
        self._esito.pronto.connect(self._prova_finita)

        p = _Pagina(self, _("Welcome to Grillo"), _("Grillo reads the screen while you move around with the keyboard, "
                    "and an assistant does things for you when you ask by voice. Here you choose the few things "
                    "needed to start: Next to go on, Escape to leave everything as it is."))
        self.addPage(p)

        p = _Pagina(self, _("The Grillo key"), _("Held down together with another key, it gives commands to Grillo, "
                    "as in NVDA. For example Grillo plus T reads the window title. If you also use NVDA, JAWS or "
                    "Narrator, choose the Applications key or Scroll Lock: the other readers use Insert and "
                    "Caps Lock."))
        self.tasto = QComboBox()
        for chiave, (__, nome) in TASTI_GRILLO.items():
            self.tasto.addItem(nome, chiave)
        self.tasto.setCurrentIndex(list(TASTI_GRILLO).index(leggi("tastiera.tasto_grillo")))
        nomina(self.tasto, _("Grillo key"))
        p.forma.addRow(_("&Grillo key:"), self.tasto)
        self.addPage(p)

        p = _Pagina(self, _("Voice speed"), _("From minus 10 to 10. Choose, and press Try to hear it."))
        self.velocita = QSpinBox()
        self.velocita.setRange(-10, 10)
        self.velocita.setValue(leggi("lettore.velocita"))
        nomina(self.velocita, _("Voice speed"))
        prova = QPushButton(_("&Try"))
        nomina(prova, _("Try the speed"))
        prova.clicked.connect(self._prova_voce)
        p.forma.addRow(_("&Speed:"), self.velocita)
        p.forma.addRow(prova)
        self.addPage(p)

        p = _Pagina(self, _("Start with Windows"), _("Grillo can start by itself when you sign in to Windows."))
        self.avvio = QCheckBox(_("Start Grillo when you &sign in to Windows"))
        self.avvio.setChecked(leggi("generale.avvio_con_windows"))
        p.forma.addRow(self.avvio)
        self.aggiorna = QCheckBox(_("&Check every day for a new version of Grillo"))
        self.aggiorna.setChecked(leggi("aggiornamenti.modo") != "spento")
        nomina(self.aggiorna, _("Check every day for a new version of Grillo"),
               _("An anonymous request to GitHub, with no data about you. It installs nothing unless you ask."))
        p.forma.addRow(self.aggiorna)
        self.addPage(p)

        p = _PaginaAssistente(self, _("The assistant"), _(
            "The assistant understands what you ask by voice and does it on the PC: it needs an artificial "
            "intelligence service with your personal key, which whoever gave you Grillo gives you. Write it here "
            "and press Test the connection. The key stays in the Windows credentials of your user. If you do not "
            "need the assistant, uncheck the check box: Grillo stays a screen reader, without the network."))
        self.assistente = QCheckBox(_("Use the &assistant too"))
        self.assistente.setChecked(leggi("generale.avvia_assistente"))
        imp = I.SCHEMA["motori.cervello.servizio"]
        self.servizio = QComboBox()
        for s, nome in zip(imp.scelte, imp.testi_scelte()):
            self.servizio.addItem(nome, s)
        self.servizio.setCurrentIndex(imp.scelte.index(leggi("motori.cervello.servizio")))
        nomina(self.servizio, _("Assistant service"))
        self.indirizzo = QLineEdit()
        nomina(self.indirizzo, _("Service address"), _("The API endpoint, compatible with OpenAI. Empty: the "
                                                      'known one of the service. Needed for "Other service '
                                                      'compatible with OpenAI".'))
        self.service_key = QLineEdit()
        self.service_key.setEchoMode(QLineEdit.Password)
        nomina(self.service_key, _("Service key"), _("Empty: the current one stays, if there is one"))
        # Il modello si sceglie dall'elenco che il servizio dà (cercato da solo quando ci sono indirizzo e
        # chiave), oppure si scrive.
        self.modello = QComboBox()
        self.modello.setEditable(True)
        self.modello.setInsertPolicy(QComboBox.NoInsert)
        self.modello.setEditText(leggi("motori.cervello.modello"))
        for w in (self.modello, self.modello.lineEdit()):  # anche il campo dentro l'elenco prende il focus
            nomina(w, _("Model"), _("It fills itself with the models of the service when there are an address "
                                    "and a key. Empty: the default of the service, if it has one."))
        self._modelli = _Modelli()
        self._modelli.trovati.connect(self._modelli_trovati)
        self._annuncia, self.esito_modelli = True, ""
        self.servizio.currentIndexChanged.connect(self._servizio_cambiato)
        self.service_key.editingFinished.connect(lambda: self.cerca_modelli(da_solo=True))
        self.indirizzo.editingFinished.connect(lambda: self.cerca_modelli(da_solo=True))
        self._segnaposto_chiave()
        cerca = QPushButton(_("Find the &models"))
        nomina(cerca, _("Find the models"), _("Asks the service which models it has and puts them in the Model list"))
        cerca.clicked.connect(lambda: self.cerca_modelli(da_solo=False))
        prova = QPushButton(_("Test the &connection"))
        nomina(prova, _("Test the connection"))
        prova.clicked.connect(self._prova_motore)
        p.forma.addRow(self.assistente)
        p.forma.addRow(_("&Service:"), self.servizio)
        p.forma.addRow(_("A&ddress:"), self.indirizzo)
        p.forma.addRow(_("&Key:"), self.service_key)
        p.forma.addRow(_("M&odel:"), self.modello)
        p.forma.addRow(cerca)
        p.forma.addRow(prova)
        self.addPage(p)

        p = _Pagina(self, _("The microphone"), _("The one you talk to the assistant with, holding down Grillo plus V."))
        self.microfono = QComboBox()
        self.microfono.addItem(_("The Windows default"), "")
        try:
            import sounddevice as sd

            nomi = {d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0}
            for nome in sorted(nomi):
                self.microfono.addItem(nome, nome)
        except Exception as e:
            log.warning("Microfoni non elencati: %s", e)
        attuale = leggi("ascolto.microfono")
        self.microfono.setCurrentIndex(max(0, self.microfono.findData(attuale)))
        nomina(self.microfono, _("Microphone"))
        p.forma.addRow(_("&Microphone:"), self.microfono)
        self.addPage(p)

        self.addPage(_Pagina(self, _("Done"), _("Press Finish to save. Grillo plus N opens the Grillo menu, with the "
                                              "settings and this guide; Grillo plus 1 opens the commands.")))
        self.resize(620, 420)

    def _segnaposto_chiave(self) -> None:
        servizio = self.servizio.currentData()
        c_e = bool(I.IMPOSTAZIONI.valore(f"servizi.{servizio}.chiave"))
        self.service_key.setPlaceholderText(_("(set: write only to change it)") if c_e else _("(not set)"))
        if I.SERVIZI.get(servizio, {}).get("locale"):
            self.service_key.setPlaceholderText(_("(no key needed on this PC)"))
        noto = I.IMPOSTAZIONI.valore(f"servizi.{servizio}.indirizzo") or I.SERVIZI.get(servizio, {}).get("url", "")
        self.indirizzo.clear()
        self.indirizzo.setPlaceholderText(noto or _("(to write: the address of the API)"))

    def _servizio_cambiato(self) -> None:
        self._segnaposto_chiave()
        self.modello.clear()  # i modelli di un altro servizio non valgono
        self.modello.setEditText("")
        self.cerca_modelli(da_solo=True)

    def cerca_modelli(self, da_solo: bool, annuncia: bool = True) -> None:
        """Chiede l'elenco dei modelli al servizio, con indirizzo e chiave scritti qui o già salvati.
        da_solo: partita da sola (chiave o indirizzo appena scritti, servizio cambiato): se manca qualcosa
        tace, invece di dire un errore a chi non ha ancora finito di scrivere.
        annuncia: dice quanti modelli ha trovato (no all'arrivo sulla pagina, che si sta leggendo)."""
        self._annuncia = annuncia
        servizio = self.servizio.currentData()
        indirizzo, chiave = self.indirizzo.text().strip(), self.service_key.text().strip()
        info = I.SERVIZI.get(servizio, {})
        pronto = (indirizzo or I.IMPOSTAZIONI.valore(f"servizi.{servizio}.indirizzo") or info.get("url")) and \
            (chiave or I.IMPOSTAZIONI.valore(f"servizi.{servizio}.chiave") or info.get("locale"))
        if da_solo and not pronto:
            return
        if not da_solo:
            self.ui.dici(_("Searching for the models"))

        def cerca() -> None:
            from .. import provider

            modelli, errore = provider.cerca_modelli(servizio, indirizzo, chiave)
            self._modelli.trovati.emit(servizio, modelli, errore)

        threading.Thread(target=cerca, name="cerca-modelli", daemon=True).start()

    def _modelli_trovati(self, servizio: str, modelli: list, errore: str) -> None:
        if servizio != self.servizio.currentData():
            return  # nel frattempo è stato scelto un altro servizio
        if errore:
            if self._annuncia:
                self.ui.dici(errore)
            return
        from .. import provider

        attuale = self.modello.currentText().strip()
        self.modello.clear()
        self.modello.addItems(modelli)
        scelto = provider.modello_proposto(servizio, modelli, attuale)
        self.modello.setEditText(scelto)
        nome = I.nome_servizio(servizio)
        quanti = ngettext("{service} has {n} model.", "{service} has {n} models.", len(modelli)).format(
            service=nome, n=len(modelli))
        self.esito_modelli = quanti + " " + (_("Selected {model}.").format(model=scelto) if scelto else
                                             _("Choose the model with the arrow keys in the Model field."))
        if self._annuncia:
            self.ui.dici(self.esito_modelli)

    def manca_chiave(self) -> bool:
        """L'assistente è scelto, il servizio vuole una chiave e non ce n'è né scritta né salvata."""
        servizio = self.servizio.currentData()
        if not self.assistente.isChecked() or I.SERVIZI.get(servizio, {}).get("locale") or self.service_key.text().strip():
            return False
        return not any(I.IMPOSTAZIONI.valore(k) for k in (f"servizi.{servizio}.chiave", "motori.cervello.chiave"))

    def senza_chiave_va_bene(self) -> bool:
        """Avanti senza chiave: si può (la si mette dopo), ma va detto che l'assistente non partirà."""
        if not self.manca_chiave():
            return True
        nome = I.nome_servizio(self.servizio.currentData())
        r = QMessageBox.question(self, _("The key is missing"),
                                 _("Without your {service} key the assistant cannot start. You can also set it later, "
                                   "from the Grillo menu: Settings, Assistant engines. Do I go on without a "
                                   "key?").format(service=nome),
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return r == QMessageBox.Yes

    def _scelte(self) -> dict:
        servizio = self.servizio.currentData()
        out = {"tastiera.tasto_grillo": self.tasto.currentData(), "lettore.velocita": self.velocita.value(),
               "generale.avvio_con_windows": self.avvio.isChecked(),
               "aggiornamenti.modo": "chiedi" if self.aggiorna.isChecked() else "spento",
               "generale.avvia_assistente": self.assistente.isChecked(),
               "motori.cervello.servizio": servizio, "ascolto.microfono": self.microfono.currentData()}
        return {**out, **self._motore()}

    def _motore(self) -> dict:
        """Servizio, indirizzo, chiave e modello del cervello come sono scritti nella pagina."""
        servizio = self.servizio.currentData()
        out = {"motori.cervello.servizio": servizio, "motori.cervello.modello": self.modello.currentText().strip()}
        if self.indirizzo.text().strip():
            out[f"servizi.{servizio}.indirizzo"] = self.indirizzo.text().strip()
        if self.service_key.text().strip():
            out[f"servizi.{servizio}.chiave"] = self.service_key.text().strip()
        return out

    def _salva(self, scelte: dict) -> list[str]:
        cambiate = []
        for k, v in scelte.items():
            if I.IMPOSTAZIONI.bloccata(k) or I.IMPOSTAZIONI.origine(k) == "ambiente":
                continue
            try:
                if I.SCHEMA[k].tipo == "segreto" or v != I.IMPOSTAZIONI.valore(k):
                    I.IMPOSTAZIONI.imposta(k, v)
                    cambiate.append(k)
            except (ValueError, I.Bloccata) as e:
                log.warning("Procedura guidata: %s non salvata (%s)", k, e)
        return cambiate

    def _prova_voce(self) -> None:
        self.ui.impostazioni_cambiate(self._salva({"lettore.velocita": self.velocita.value()}))
        self.ui.dici(_("This is the voice of Grillo at this speed."))

    def _prova_motore(self) -> None:
        self._salva(self._motore())
        self.service_key.clear()
        self._segnaposto_chiave()
        self.ui.dici(_("Testing the connection"))

        def prova() -> None:
            from .. import provider

            self._esito.pronto.emit(provider.prova_collegamento())

        threading.Thread(target=prova, name="prova-motore", daemon=True).start()

    def _prova_finita(self, esito: str) -> None:
        self.ui.dici(esito)
        QMessageBox.information(self, _("Connection test"), esito)

    def accept(self) -> None:
        cambiate = self._salva({**self._scelte(), "generale.guida_fatta": True})
        da_riavviare = self.ui.impostazioni_cambiate(cambiate)  # accende o spegne anche l'assistente
        for chi in da_riavviare:
            if chi == "assistente" and ("generale.avvia_assistente" in cambiate or not leggi("generale.avvia_assistente")):
                continue  # appena acceso (parte già con le scelte nuove) o spento
            self.ui.invia("supervisore", {"t": "riavvia", "chi": chi})
        self.ui.dici(_("Settings saved. Enjoy using Grillo."))
        super().accept()
