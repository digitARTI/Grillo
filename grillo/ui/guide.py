# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The guided first-run procedure: the few choices needed to get started.

It speaks right away with the reader's voice: each page is said when it appears, together with the focus that arrives
on the page (the reader reads the controls by itself, not the page text; said separately, the focus
would silence it). The choices take effect at the end, with
"Finish"; "Cancel" leaves everything as it was and the procedure opens again at the next start.
"""

import logging
import sys
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QSpinBox, QWizard, QWizardPage)

from .. import settings as I
from .. import voices as V
from ..i18n import _, ngettext
from ..languages import is_voice_language, profile
from ..settings import read
from ..keys import GRILLO_KEYS
from ..mac import app_install
from .settings_window import fill_devices, name_widget

log = logging.getLogger("grillo.ui")

WINDOWS = sys.platform == "win32"
# The setting that holds the voice of each reader engine the wizard offers (the Windows ones are in voices.FAMILIES).
VOICE_SETTINGS = {**V.FAMILIES, "piper": "reader.voice_piper", "apple": "reader.voice_apple"}


class _Result(QObject):
    ready_flag = Signal(str)


class _Models(QObject):
    found_ones = Signal(str, list, str)  # service, models, error (from the search thread to the window)


class _Page(QWizardPage):
    def __init__(self, guide, title: str, text: str):
        super().__init__()
        self.guide = guide
        self.setTitle(title)
        self.text = text
        self.form = QFormLayout(self)
        explain = QLabel(text)
        explain.setWordWrap(True)
        # Reachable with Tab and read together with the page title: on pages with no other
        # controls (Welcome, Done) it would be the only way to hear what the page says.
        explain.setFocusPolicy(Qt.StrongFocus)
        name_widget(explain, title, text)
        self.form.addRow(explain)

    def initializePage(self) -> None:
        self.guide.ui.say(f"{self.title()}. {self.text}", col_focus=True)  # title and text are already translated


class _AssistantPage(_Page):
    def initializePage(self) -> None:
        self.guide.assistant.setText(self.guide.assistant_text())  # the voice chosen before may change the megabytes
        super().initializePage()
        self.guide.find_models(by_itself=True, announce=False)  # silent: the page is speaking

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

        # The voice, if nobody chose it: the installer asks it only at the first install, of the account that installs.
        self.voice, self._voice_shown = None, None
        found = self._found_voices() if I.SETTINGS.origin("reader.engine") == "predefinita" else []
        if found:
            if WINDOWS:
                text = _("Choose the voice Grillo speaks with, among those found in Windows: "
                         "move with the arrows and Grillo reads their names. Other voices, Piper among them, are in "
                         "the settings: Grillo menu, Settings, Reader voice.")
            else:
                text = _("Choose the voice Grillo speaks with: move with the arrows and Grillo reads their names. "
                         "Other voices are in the settings: Grillo menu, Settings, Reader voice.")
            p = _Page(self, _("Grillo's voice"), text)
            self.voice = QListWidget()
            names = [e["nome"] for e in found]
            for e in found:
                twice = names.count(e["nome"]) > 1   # the same name in two engines: the engine says which one
                label = e.get("etichetta") or (f"{e['nome']} ({self._engine_name(e['famiglia'])})" if twice else e["nome"])
                row = QListWidgetItem(label)
                row.setData(Qt.UserRole, (e["famiglia"], e["voice_id"] if "voice_id" in e else e["nome"]))
                self.voice.addItem(row)
            self.voice.setCurrentRow(self._current_voice(found))
            self._voice_shown = self.voice.currentRow()
            if not WINDOWS and self.voice.currentItem().data(Qt.UserRole)[0] != read("reader.engine"):
                self._voice_shown = None   # opened on a row of another engine (no Piper voice on disk): leaving it saves it
            name_widget(self.voice, _("Voice"))
            p.form.addRow(_("&Voice:"), self.voice)
            self.addPage(p)

        # On the Mac only Caps Lock works as the Grillo key: with one choice there is nothing to choose.
        self.key = None
        key_names = {k: name for k, (__, name) in GRILLO_KEYS.items() if k in self._grillo_keys()}
        if len(key_names) > 1:
            p = _Page(self, _("The Grillo key"), _("Held down together with another key, it gives commands to Grillo, "
                        "as in NVDA. For example Grillo plus T reads the window title. If you also use NVDA, JAWS or "
                        "Narrator, choose the Applications key or Scroll Lock: the other readers use Insert and "
                        "Caps Lock."))
            self.key = QComboBox()
            for key, name in key_names.items():
                self.key.addItem(name, key)
            self.key.setCurrentIndex(self.key.findData(read("keyboard.grillo_key")))
            name_widget(self.key, _("Grillo key"))
            p.form.addRow(_("&Grillo key:"), self.key)
            self.addPage(p)

        p = _Page(self, _("Speech rate"), _("From minus 10 to 10. Choose, and press Try to hear it."))
        self.speed = QSpinBox()
        self.speed.setRange(-10, 10)
        self.speed.setValue(read("reader.rate"))
        name_widget(self.speed, _("Speech rate"))
        trial = QPushButton(_("&Try"))
        name_widget(trial, _("Try the rate"))
        trial.clicked.connect(self._try_voice)
        p.form.addRow(_("Speech &rate:"), self.speed)
        p.form.addRow(trial)
        self.addPage(p)

        # Starting at sign-in and the updates: on Windows, and on a Mac with Grillo installed as an app.
        self.avvio = self.aggiorna = None
        if WINDOWS or app_install.is_app():
            if WINDOWS:
                p = _Page(self, _("Start with Windows"), _("Grillo can start by itself when you sign in to Windows."))
                self.avvio = QCheckBox(_("Start Grillo when you &sign in to Windows"))
            else:
                p = _Page(self, _("Start with the Mac"), _("Grillo can start by itself when you log in to the Mac."))
                self.avvio = QCheckBox(_("&Start Grillo when you log in to the Mac"))
            self.avvio.setChecked(read("general.start_with_windows"))
            p.form.addRow(self.avvio)
            self.aggiorna = QCheckBox(_("&Check every day for a new version of Grillo"))
            self.aggiorna.setChecked(read("updates.mode") != "off")
            name_widget(self.aggiorna, _("Check every day for a new version of Grillo"),
                   _("An anonymous request to GitHub, with no data about you. It installs nothing unless you ask."))
            p.form.addRow(self.aggiorna)
            self.addPage(p)

        if WINDOWS:
            about = _(
                "The assistant understands what you ask by voice and does it on the PC: it needs an artificial "
                "intelligence service with your personal key, which whoever gave you Grillo gives you. Write it here "
                "and press Test the connection. The key stays in the Windows credentials of your user. To use the "
                "assistant, check the check box: what it needs and is missing is downloaded in the background after "
                "Finish. Without it Grillo stays a screen reader, without the network.")
        else:
            about = _(
                "The assistant understands what you ask by voice and does it on the Mac: it needs an artificial "
                "intelligence service with your personal key, which whoever gave you Grillo gives you. Write it here "
                "and press Test the connection. The key stays in the credentials of your user. To use the "
                "assistant, check the check box: what it needs and is missing is downloaded in the background after "
                "Finish. Without it Grillo stays a screen reader, without the network.")
        p = _AssistantPage(self, _("The assistant"), about)
        self.assistant = QCheckBox()
        self.assistant.setChecked(read("general.start_assistant"))
        self.assistant.setText(self.assistant_text())
        spec = I.SCHEMA["engines.brain.service"]
        self.service = QComboBox()
        for s, name in zip(spec.choices, spec.choice_texts()):
            self.service.addItem(name, s)
        self.service.setCurrentIndex(spec.choices.index(read("engines.brain.service")))
        name_widget(self.service, _("Assistant service"))
        self.address = QLineEdit()
        name_widget(self.address, _("Service address"), _("The API endpoint, compatible with OpenAI. Empty: the "
                                                      'known one of the service. Needed for "Other service '
                                                      'compatible with OpenAI".'))
        self.service_key = QLineEdit()
        self.service_key.setEchoMode(QLineEdit.Password)
        name_widget(self.service_key, _("Service key"), _("Empty: the current one stays, if there is one"))
        # The model is chosen from the list the service gives (searched by itself when address and
        # key are there), or typed.
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.NoInsert)
        self.model.setEditText(read("engines.brain.model"))
        for w in (self.model, self.model.lineEdit()):  # the field inside the list gets the focus too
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
        fill_devices(self.microphone, "input", str(read("audio.microphone_api") or "auto"),
                     str(read("listening.microphone") or ""))
        name_widget(self.microphone, _("Microphone"))
        p.form.addRow(_("&Microphone:"), self.microphone)
        self.output = QComboBox()
        fill_devices(self.output, "output", str(read("audio.speech_output_api") or "auto"),
                     str(read("audio.speech_output") or ""))
        name_widget(self.output, _("Speech output"))
        p.form.addRow(_("Speech &output:"), self.output)
        self.addPage(p)

        self.addPage(_Page(self, _("Done"), _("Press Finish to save. Grillo plus N opens the Grillo menu, with the "
                                              "settings and this guide; Grillo plus 1 opens the commands.")))
        self.resize(620, 420)

    @staticmethod
    def _found_voices() -> list[dict]:
        """The voices found: on Windows those of voices.listing, those of Grillo's language first, each group by
        engine and name; on the Mac the Piper voices on the disk and the Apple ones."""
        if not WINDOWS:
            return Guide._mac_voices()
        try:
            found = [e for e in V.listing() if e.get("nome") and e.get("famiglia") in V.FAMILIES]
        except Exception:
            log.exception("Windows voices not listed")
            return []
        families = list(V.FAMILIES)
        return sorted(found, key=lambda e: (not is_voice_language(str(e.get("lingua") or "")),
                                            str(e["nome"]).casefold(), families.index(e["famiglia"])))

    @staticmethod
    def _mac_voices() -> list[dict]:
        """The rows of the Mac's voice page: the Piper voices already on the disk, then the Apple ones of Grillo's
        language, as "Name (Piper)" and "Name (Apple)"."""
        from ..config import CONFIG
        from .settings_window import _piper_name

        found = []
        try:
            for name in V.piper_present(CONFIG.models_dir / "piper"):
                found.append({"nome": name, "voice_id": name, "famiglia": "piper",
                              "etichetta": f"{_piper_name(name)} (Piper)"})
        except Exception:
            log.exception("Piper voices not listed")
        try:
            from ..mac import apple_voice

            for v in apple_voice.listing(profile().code):
                found.append({"nome": v["nome"], "voice_id": v["id"], "famiglia": "apple",
                              "etichetta": f"{v['nome']} (Apple)"})
        except Exception:
            log.exception("Apple voices not listed")
        return found

    @staticmethod
    def _grillo_keys() -> tuple:
        """The Grillo keys that work here: all on Windows, Caps Lock only on the Mac."""
        return tuple(GRILLO_KEYS) if WINDOWS else ("capslock",)

    @staticmethod
    def _engine_name(family: str) -> str:
        spec = I.SCHEMA["reader.engine"]
        return spec.choice_texts()[spec.choices.index(family)]

    @staticmethod
    def _current_voice(found: list[dict]) -> int:
        """The row of the voice the reader speaks with now: the chosen one of its engine, otherwise (the default) the
        first of that engine in Grillo's language, as the reader chooses it."""
        family = read("reader.engine")
        rows = [i for i, e in enumerate(found) if e["famiglia"] == family]
        if not rows:
            return 0
        wanted = str(read(VOICE_SETTINGS[family]) or "")
        if family == "piper":   # empty: the reader uses the assistant's voice, or the default of Grillo's language
            wanted = wanted or str(read("assistant.voice_piper") or "") or profile().piper_voice
        position = next((n for n, i in enumerate(rows) if found[i].get("voice_id") == wanted), None) \
            if family in ("piper", "apple") else V.locate([found[i]["nome"] for i in rows], wanted)
        return rows[position or 0]

    def _voice_choice(self) -> dict:
        """The engine and the voice chosen on the voice page; nothing if it is not there or the voice is the one shown
        at first (the reader keeps speaking as it does)."""
        if self.voice is None or self.voice.currentItem() is None or self.voice.currentRow() == self._voice_shown:
            return {}
        family, name = self.voice.currentItem().data(Qt.UserRole)
        return {"reader.engine": family, VOICE_SETTINGS[family]: name}

    def assistant_text(self) -> str:
        """The assistant's box, with the megabytes it downloads if ticking it brings a download (finishing the guide
        with the box ticked is the request: the supervisor asks for what is missing)."""
        text, self._ask_models = _("Use the &assistant too"), False
        # On from the start and never chosen (the Mac): leaving it ticked in the first guide is the choice.
        never_chosen = I.SETTINGS.origin("general.start_assistant") == "predefinita" and not read("general.first_start_done")
        if read("general.start_assistant") and not never_chosen:
            return text   # already on: ticking it asks for nothing
        from .. import model_fetch

        values = {**self._voice_choice(), "general.start_assistant": True}
        try:
            items = model_fetch.missing(model_fetch.brought({"general.start_assistant"},
                                                            lambda k: values[k] if k in values else read(k),
                                                            profile().piper_voice))
            mb = model_fetch.megabytes(items)
        except Exception:
            log.exception("Models of the assistant")
            return text
        # Turned on by the guide, the supervisor asks for them by itself: the setting changes.
        self._ask_models = bool(items) and bool(read("general.start_assistant"))
        return _("Use the &assistant too (it downloads about {mb} megabytes)").format(mb=mb) if items else text

    def _key_placeholder(self) -> None:
        service = self.service.currentData()
        c_e = bool(I.SETTINGS.value(f"services.{service}.key"))
        self.service_key.setPlaceholderText(_("(set: write only to change it)") if c_e else _("(not set)"))
        if I.SERVICES.get(service, {}).get("locale"):
            self.service_key.setPlaceholderText(_("(no key needed on this PC)"))
        known_value = I.SETTINGS.value(f"services.{service}.url") or I.SERVICES.get(service, {}).get("url", "")
        self.address.clear()
        self.address.setPlaceholderText(known_value or _("(to write: the address of the API)"))

    def _service_changed(self) -> None:
        self._key_placeholder()
        self.model.clear()  # the models of another service do not apply
        self.model.setEditText("")
        self.find_models(by_itself=True)

    def find_models(self, by_itself: bool, announce: bool = True) -> None:
        """Ask the service for the list of models, with the address and key typed here or already saved.
        by_itself: started on its own (key or address just typed, service changed): if something is missing
        it stays quiet, instead of saying an error to someone who has not finished typing.
        announce: says how many models it found (not on arriving at the page, which is being read)."""
        self._announce = announce
        service = self.service.currentData()
        address, key = self.address.text().strip(), self.service_key.text().strip()
        info = I.SERVICES.get(service, {})
        ready_flag = (address or I.SETTINGS.value(f"services.{service}.url") or info.get("url")) and \
            (key or I.SETTINGS.value(f"services.{service}.key") or info.get("locale"))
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
            return  # meanwhile another service was chosen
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
        """The assistant is chosen, the service wants a key and none is typed or saved."""
        service = self.service.currentData()
        if not self.assistant.isChecked() or I.SERVICES.get(service, {}).get("locale") or self.service_key.text().strip():
            return False
        return not any(I.SETTINGS.value(k) for k in (f"services.{service}.key", "engines.brain.key"))

    def key_not_needed(self) -> bool:
        """Next without a key: allowed (it is added later), but it must be said that the assistant will not start."""
        if not self.missing_key():
            return True
        name = I.service_name(self.service.currentData())
        r = QMessageBox.question(self, _("The key is missing"),
                                 _("Without your {service} key the assistant cannot start. You can also set it "
                                   "later, from the Grillo menu: Settings, Assistant engines. Continue without a key?").format(service=name),
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return r == QMessageBox.Yes

    def _choices(self) -> dict:
        service = self.service.currentData()
        out = {"reader.rate": self.speed.value(),
               "general.start_assistant": self.assistant.isChecked(),
               "engines.brain.service": service, "listening.microphone": self.microphone.currentData(),
               "audio.speech_output": self.output.currentData()}
        if self.key is not None:
            out["keyboard.grillo_key"] = self.key.currentData()
        if self.avvio is not None:
            out["general.start_with_windows"] = self.avvio.isChecked()
            out["updates.mode"] = "ask" if self.aggiorna.isChecked() else "off"
        return {**out, **self._voice_choice(), **self._engine()}

    def _engine(self) -> dict:
        """Service, address, key and model of the brain as they are written on the page."""
        service = self.service.currentData()
        out = {"engines.brain.service": service, "engines.brain.model": self.model.currentText().strip()}
        if self.address.text().strip():
            out[f"services.{service}.url"] = self.address.text().strip()
        if self.service_key.text().strip():
            out[f"services.{service}.key"] = self.service_key.text().strip()
        return out

    def _save(self, choices: dict) -> list[str]:
        """Saves what changed; the engine chosen on the voice page always: from now on it is the person's own."""
        changed_ones, self.not_saved = [], ""
        for k, v in choices.items():
            if I.SETTINGS.locked(k) or I.SETTINGS.origin(k) == "ambiente":
                continue
            try:
                if I.SCHEMA[k].kind == "segreto" or k == "reader.engine" or v != I.SETTINGS.value(k):
                    I.SETTINGS.set(k, v)
                    changed_ones.append(k)
            except (ValueError, I.Locked) as e:
                log.warning("Setup wizard: %s not saved (%s)", k, e)
            except I.Unreadable as e:
                self.not_saved = str(e)
        if self.not_saved:
            QMessageBox.warning(self, _("Settings not saved"), self.not_saved)
        return changed_ones

    def _try_voice(self) -> None:
        self.ui.settings_changed(self._save({"reader.rate": self.speed.value()}))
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
        changed_ones = self._save({**self._choices(), "general.first_start_done": True})
        if self.not_saved:
            self.ui.settings_changed(changed_ones)   # the keys, which are not in that file
            return
        if self.avvio is not None and not WINDOWS and "general.start_with_windows" not in changed_ones:
            changed_ones.append("general.start_with_windows")  # left as it was, but nobody has applied it yet
        to_restart = self.ui.settings_changed(changed_ones)  # it also turns the assistant on or off
        if self._ask_models and self.assistant.isChecked():
            self.ui.send("supervisore", {"t": "scarica_modelli"})
        for who in to_restart:
            if who == "assistente" and ("general.start_assistant" in changed_ones or not read("general.start_assistant")):
                continue  # just turned on (starts already with the new choices) or off
            self.ui.send("supervisore", {"t": "riavvia", "chi": who})
        self.ui.say(_("Settings saved. Enjoy using Grillo."))
        super().accept()
