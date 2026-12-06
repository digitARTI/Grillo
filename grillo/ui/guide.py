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

from .. import settings as I
from ..i18n import _, ngettext
from ..settings import read
from ..keys import GRILLO_KEYS
from .settings_window import fill_devices, name_widget

log = logging.getLogger("grillo.ui")


class _Result(QObject):
    ready_flag = Signal(str)


class _Models(QObject):
    found_ones = Signal(str, list, str)  # servizio, modelli, errore (dal thread della ricerca alla finestra)


class _Page(QWizardPage):
    def __init__(self, guide, title: str, text: str):
        super().__init__()
        self.guide = guide
        self.setTitle(title)
        self.text = text
        self.form = QFormLayout(self)
        explain = QLabel(text)
        explain.setWordWrap(True)
        # Raggiungibile con Tab e letta insieme al titolo della pagina: nelle pagine senza altri
        # controlli (Benvenuto, Fatto) sarebbe l'unico modo per sentire cosa dice la pagina.
        explain.setFocusPolicy(Qt.StrongFocus)
        name_widget(explain, title, text)
        self.form.addRow(explain)

    def initializePage(self) -> None:
        self.guide.ui.say(f"{self.title()}. {self.text}", col_focus=True)  # title and text are already translated


class _AssistantPage(_Page):
    def initializePage(self) -> None:
        super().initializePage()
        self.guide.find_models(by_itself=True, announce=False)  # zitta: sta parlando la pagina

    def validatePage(self) -> bool:
        return self.guide.key_not_needed()


class Guide(QWizard):
    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.setWindowTitle(_("Grillo: first start"))
        name_widget(self, _("Grillo: first start"))
        self.setWizardStyle(QWizard.ClassicStyle)
        self.setButtonText(QWizard.NextButton, _("&Next"))
        self.setButtonText(QWizard.BackButton, _("&Back"))
        self.setButtonText(QWizard.FinishButton, _("&Finish"))
        self.setButtonText(QWizard.CancelButton, _("Cancel"))
        self._result = _Result()
        self._result.ready_flag.connect(self._try_finished)

        p = _Page(self, _("Welcome to Grillo"), _("Grillo reads the screen while you move around with the keyboard, "
                    "and an assistant does things for you when you ask by voice. Here you choose the few things "
                    "needed to start: Next to go on, Escape to leave everything as it is."))
        self.addPage(p)

        p = _Page(self, _("The Grillo key"), _("Held down together with another key, it gives commands to Grillo, "
                    "as in NVDA. For example Grillo plus T reads the window title. If you also use NVDA, JAWS or "
                    "Narrator, choose the Applications key or Scroll Lock: the other readers use Insert and "
                    "Caps Lock."))
        self.key = QComboBox()
        for key, (__, name) in GRILLO_KEYS.items():
            self.key.addItem(name, key)
        self.key.setCurrentIndex(list(GRILLO_KEYS).index(read("tastiera.tasto_grillo")))
        name_widget(self.key, _("Grillo key"))
        p.form.addRow(_("&Grillo key:"), self.key)
        self.addPage(p)

        p = _Page(self, _("Voice speed"), _("From minus 10 to 10. Choose, and press Try to hear it."))
        self.speed = QSpinBox()
        self.speed.setRange(-10, 10)
        self.speed.setValue(read("lettore.velocita"))
        name_widget(self.speed, _("Voice speed"))
        trial = QPushButton(_("&Try"))
        name_widget(trial, _("Try the speed"))
        trial.clicked.connect(self._try_voice)
        p.form.addRow(_("&Speed:"), self.speed)
        p.form.addRow(trial)
        self.addPage(p)

        p = _Page(self, _("Start with Windows"), _("Grillo can start by itself when you sign in to Windows."))
        self.avvio = QCheckBox(_("Start Grillo when you &sign in to Windows"))
        self.avvio.setChecked(read("generale.avvio_con_windows"))
        p.form.addRow(self.avvio)
        self.aggiorna = QCheckBox(_("&Check every day for a new version of Grillo"))
        self.aggiorna.setChecked(read("aggiornamenti.modo") != "spento")
        name_widget(self.aggiorna, _("Check every day for a new version of Grillo"),
               _("An anonymous request to GitHub, with no data about you. It installs nothing unless you ask."))
        p.form.addRow(self.aggiorna)
        self.addPage(p)

        p = _AssistantPage(self, _("The assistant"), _(
            "The assistant understands what you ask by voice and does it on the PC: it needs an artificial "
            "intelligence service with your personal key, which whoever gave you Grillo gives you. Write it here "
            "and press Test the connection. The key stays in the Windows credentials of your user. If you do not "
            "need the assistant, uncheck the check box: Grillo stays a screen reader, without the network."))
        self.assistant = QCheckBox(_("Use the &assistant too"))
        self.assistant.setChecked(read("generale.avvia_assistente"))
        spec = I.SCHEMA["motori.cervello.servizio"]
        self.service = QComboBox()
        for s, name in zip(spec.choices, spec.choice_texts()):
            self.service.addItem(name, s)
        self.service.setCurrentIndex(spec.choices.index(read("motori.cervello.servizio")))
        name_widget(self.service, _("Assistant service"))
        self.address = QLineEdit()
        name_widget(self.address, _("Service address"), _("The API endpoint, compatible with OpenAI. Empty: the "
                                                      'known one of the service. Needed for "Other service '
                                                      'compatible with OpenAI".'))
        self.service_key = QLineEdit()
        self.service_key.setEchoMode(QLineEdit.Password)
        name_widget(self.service_key, _("Service key"), _("Empty: the current one stays, if there is one"))
        # Il modello si sceglie dall'elenco che il servizio dà (cercato da solo quando ci sono indirizzo e
        # chiave), oppure si scrive.
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.NoInsert)
        self.model.setEditText(read("motori.cervello.modello"))
        for w in (self.model, self.model.lineEdit()):  # anche il campo dentro l'elenco prende il focus
            name_widget(w, _("Model"), _("It fills itself with the models of the service when there are an address "
                                    "and a key. Empty: the default of the service, if it has one."))
        self._models = _Models()
        self._models.found_ones.connect(self._models_found)
        self._announce, self.models_result = True, ""
        self.service.currentIndexChanged.connect(self._service_changed)
        self.service_key.editingFinished.connect(lambda: self.find_models(by_itself=True))
        self.address.editingFinished.connect(lambda: self.find_models(by_itself=True))
        self._key_placeholder()
        find = QPushButton(_("Find the &models"))
        name_widget(find, _("Find the models"), _("Asks the service which models it has and puts them in the Model list"))
        find.clicked.connect(lambda: self.find_models(by_itself=False))
        trial = QPushButton(_("Test the &connection"))
        name_widget(trial, _("Test the connection"))
        trial.clicked.connect(self._try_engine)
        p.form.addRow(self.assistant)
        p.form.addRow(_("&Service:"), self.service)
        p.form.addRow(_("A&ddress:"), self.address)
        p.form.addRow(_("&Key:"), self.service_key)
        p.form.addRow(_("M&odel:"), self.model)
        p.form.addRow(find)
        p.form.addRow(trial)
        self.addPage(p)

        p = _Page(self, _("Microphone and speech"), _("The microphone is the one you talk to the assistant with, "
                                                      "holding down Grillo plus V. The speech output is where Grillo "
                                                      "speaks, for example headphones. The audio system can be chosen "
                                                      "later, in the advanced settings."))
        self.microphone = QComboBox()
        fill_devices(self.microphone, "input", str(read("audio.api_microfono") or "auto"),
                     str(read("ascolto.microfono") or ""))
        name_widget(self.microphone, _("Microphone"))
        p.form.addRow(_("&Microphone:"), self.microphone)
        self.output = QComboBox()
        fill_devices(self.output, "output", str(read("audio.api_uscita") or "auto"), str(read("audio.uscita") or ""))
        name_widget(self.output, _("Speech output"))
        p.form.addRow(_("Speech &output:"), self.output)
        self.addPage(p)

        self.addPage(_Page(self, _("Done"), _("Press Finish to save. Grillo plus N opens the Grillo menu, with the "
                                              "settings and this guide; Grillo plus 1 opens the commands.")))
        self.resize(620, 420)

    def _key_placeholder(self) -> None:
        service = self.service.currentData()
        c_e = bool(I.SETTINGS.value(f"servizi.{service}.chiave"))
        self.service_key.setPlaceholderText(_("(set: write only to change it)") if c_e else _("(not set)"))
        if I.SERVICES.get(service, {}).get("locale"):
            self.service_key.setPlaceholderText(_("(no key needed on this PC)"))
        known_value = I.SETTINGS.value(f"servizi.{service}.indirizzo") or I.SERVICES.get(service, {}).get("url", "")
        self.address.clear()
        self.address.setPlaceholderText(known_value or _("(to write: the address of the API)"))

    def _service_changed(self) -> None:
        self._key_placeholder()
        self.model.clear()  # i modelli di un altro servizio non valgono
        self.model.setEditText("")
        self.find_models(by_itself=True)

    def find_models(self, by_itself: bool, announce: bool = True) -> None:
        """Chiede l'elenco dei modelli al servizio, con indirizzo e chiave scritti qui o già salvati.
        da_solo: partita da sola (chiave o indirizzo appena scritti, servizio cambiato): se manca qualcosa
        tace, invece di dire un errore a chi non ha ancora finito di scrivere.
        annuncia: dice quanti modelli ha trovato (no all'arrivo sulla pagina, che si sta leggendo)."""
        self._announce = announce
        service = self.service.currentData()
        address, key = self.address.text().strip(), self.service_key.text().strip()
        info = I.SERVICES.get(service, {})
        ready_flag = (address or I.SETTINGS.value(f"servizi.{service}.indirizzo") or info.get("url")) and \
            (key or I.SETTINGS.value(f"servizi.{service}.chiave") or info.get("locale"))
        if by_itself and not ready_flag:
            return
        if not by_itself:
            self.ui.say(_("Searching for the models"))

        def find() -> None:
            from .. import provider

            models, error = provider.find_models(service, address, key)
            self._models.found_ones.emit(service, models, error)

        threading.Thread(target=find, name="cerca-modelli", daemon=True).start()

    def _models_found(self, service: str, models: list, error: str) -> None:
        if service != self.service.currentData():
            return  # nel frattempo è stato scelto un altro servizio
        if error:
            if self._announce:
                self.ui.say(error)
            return
        from .. import provider

        current = self.model.currentText().strip()
        self.model.clear()
        self.model.addItems(models)
        chosen = provider.proposed_model(service, models, current)
        self.model.setEditText(chosen)
        name = I.service_name(service)
        amount = ngettext("{service} has {n} model.", "{service} has {n} models.", len(models)).format(
            service=name, n=len(models))
        self.models_result = amount + " " + (_("Selected {model}.").format(model=chosen) if chosen else
                                             _("Choose the model with the arrow keys in the Model field."))
        if self._announce:
            self.ui.say(self.models_result)

    def missing_key(self) -> bool:
        """L'assistente è scelto, il servizio vuole una chiave e non ce n'è né scritta né salvata."""
        service = self.service.currentData()
        if not self.assistant.isChecked() or I.SERVICES.get(service, {}).get("locale") or self.service_key.text().strip():
            return False
        return not any(I.SETTINGS.value(k) for k in (f"servizi.{service}.chiave", "motori.cervello.chiave"))

    def key_not_needed(self) -> bool:
        """Avanti senza chiave: si può (la si mette dopo), ma va detto che l'assistente non partirà."""
        if not self.missing_key():
            return True
        name = I.service_name(self.service.currentData())
        r = QMessageBox.question(self, _("The key is missing"),
                                 _("Without your {service} key the assistant cannot start. You can also set it later, "
                                   "from the Grillo menu: Settings, Assistant engines. Do I go on without a "
                                   "key?").format(service=name),
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return r == QMessageBox.Yes

    def _choices(self) -> dict:
        service = self.service.currentData()
        out = {"tastiera.tasto_grillo": self.key.currentData(), "lettore.velocita": self.speed.value(),
               "generale.avvio_con_windows": self.avvio.isChecked(),
               "aggiornamenti.modo": "chiedi" if self.aggiorna.isChecked() else "spento",
               "generale.avvia_assistente": self.assistant.isChecked(),
               "motori.cervello.servizio": service, "ascolto.microfono": self.microphone.currentData(),
               "audio.uscita": self.output.currentData()}
        return {**out, **self._engine()}

    def _engine(self) -> dict:
        """Servizio, indirizzo, chiave e modello del cervello come sono scritti nella pagina."""
        service = self.service.currentData()
        out = {"motori.cervello.servizio": service, "motori.cervello.modello": self.model.currentText().strip()}
        if self.address.text().strip():
            out[f"servizi.{service}.indirizzo"] = self.address.text().strip()
        if self.service_key.text().strip():
            out[f"servizi.{service}.chiave"] = self.service_key.text().strip()
        return out

    def _save(self, choices: dict) -> list[str]:
        changed_ones = []
        for k, v in choices.items():
            if I.SETTINGS.locked(k) or I.SETTINGS.origin(k) == "ambiente":
                continue
            try:
                if I.SCHEMA[k].kind == "segreto" or v != I.SETTINGS.value(k):
                    I.SETTINGS.set(k, v)
                    changed_ones.append(k)
            except (ValueError, I.Locked) as e:
                log.warning("Procedura guidata: %s non salvata (%s)", k, e)
        return changed_ones

    def _try_voice(self) -> None:
        self.ui.settings_changed(self._save({"lettore.velocita": self.speed.value()}))
        self.ui.say(_("This is the voice of Grillo at this speed."))

    def _try_engine(self) -> None:
        self._save(self._engine())
        self.service_key.clear()
        self._key_placeholder()
        self.ui.say(_("Testing the connection"))

        def trial() -> None:
            from .. import provider

            self._result.ready_flag.emit(provider.try_link())

        threading.Thread(target=trial, name="prova-motore", daemon=True).start()

    def _try_finished(self, outcome: str) -> None:
        self.ui.say(outcome)
        QMessageBox.information(self, _("Connection test"), outcome)

    def accept(self) -> None:
        changed_ones = self._save({**self._choices(), "generale.guida_fatta": True})
        to_restart = self.ui.settings_changed(changed_ones)  # accende o spegne anche l'assistente
        for who in to_restart:
            if who == "assistente" and ("generale.avvia_assistente" in changed_ones or not read("generale.avvia_assistente")):
                continue  # appena acceso (parte già con le scelte nuove) o spento
            self.ui.send("supervisore", {"t": "riavvia", "chi": who})
        self.ui.say(_("Settings saved. Enjoy using Grillo."))
        super().accept()
