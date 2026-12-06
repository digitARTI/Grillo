# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""La finestra delle impostazioni: categorie a sinistra, impostazioni a destra, come in NVDA.

Si costruisce dallo schema (impostazioni.SCHEMA): ogni impostazione ha il suo controllo con il nome
detto dal lettore, l'aiuto come descrizione e il suggerimento. Quelle fissate dai criteri dell'IT
o da una variabile d'ambiente si vedono ma non si cambiano. Le chiavi non si leggono mai: il campo
dice solo se c'è.
"""

import json
import logging
import re
import threading

from PySide6.QtCore import QEventLoop, QObject, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QProgressDialog,
                               QPushButton,
                               QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from .. import settings as I
from .. import voices
from ..i18n import _, ngettext
from ..languages import profile

log = logging.getLogger("grillo.ui")



def _secret_present() -> str:
    return _("(set: type here only to change it)")


def _secret_missing() -> str:
    return _("(not set)")


_MODEL = re.compile(r"(motori|servizi)\.[a-z]+\.modello")  # i campi del modello, con la ricerca dei modelli
# I campi che valgono solo con un certo motore: si vedono solo quando quel motore è scelto.
DEPENDS_ON = {
    "lettore.voce_piper": ("lettore.motore", {"piper"}),
    "lettore.fili_piper": ("lettore.motore", {"piper"}),
    **{key: ("lettore.motore", {f}) for f, key in voices.FAMILIES.items()},
    "assistente.voce_kokoro": ("assistente.motore_voce", {"kokoro"}),
    "assistente.voce_piper": ("assistente.motore_voce", {"piper"}),
    "decisore.modello_locale": ("decisore.motore", {"locale"}),
    "decisore.attesa": ("decisore.motore", {"llm", "jev"}),
    "decisore.typesafe_indirizzo": ("decisore.motore", {"jev"}),
    "decisore.typesafe_chiave": ("decisore.motore", {"jev"}),
    "decisore.jev_modello": ("decisore.motore", {"jev"}),
    # Il servizio del ruolo decisore lo usa solo il decisore «Il motore del decisore».
    **{f"motori.decisore.{field}": ("decisore.motore", {"llm"})
       for field in ("servizio", "modello", "indirizzo", "chiave", "ragionamento")},
}

# Le periferiche audio: (verso, l'impostazione con l'API da cui si elencano). Vedi audio_devices.py.
AUDIO_DEVICES = {"ascolto.microfono": ("input", "audio.api_microfono"),
                 "audio.uscita": ("output", "audio.api_uscita")}


def fill_devices(w, kind: str, api: str, value: str) -> int:
    """Riempie l'elenco con «Quella di Windows» e le periferiche dell'API; seleziona value. Un nome
    salvato prima (tagliato da MME, o di un'altra API) seleziona la riga della stessa periferica e
    tiene il valore salvato, così non risulta cambiato; una periferica staccata resta, «non collegata».
    Restituisce quante periferiche ci sono nell'elenco."""
    from .. import audio_devices as A

    try:
        found = A.listing(kind, api)
        index = A.resolve(kind, value, api) if value else None
    except Exception as e:
        log.warning("Audio devices not listed: %s", e)
        found, index = [], None
    w.clear()
    w.addItem(_("The Windows default"), "")
    for d in found:
        w.addItem(d.name, d.name)
    if value and w.findData(value) < 0:
        row = next((i + 1 for i, d in enumerate(found) if d.index == index), -1)
        if row > 0:
            w.setItemData(row, value)
        else:
            w.addItem(_("{device} (not connected)").format(device=value), value)
    w.setCurrentIndex(max(0, w.findData(value or "")))
    return len(found)


def name_widget(w, name: str, description: str = "") -> None:
    w.setAccessibleName(name)
    if description:
        w.setAccessibleDescription(description)
        w.setToolTip(description)


def _piper_name(name: str) -> str:
    """Il nome di una voce Piper com'è (l'etichetta del catalogo, o il nome del file), senza «da scaricare» o
    «non installata»: quelli si aggiungono solo alle righe dell'elenco, e così non c'è un testo tradotto da togliere."""
    return dict(voices.piper_choices([name], name)).get(name, name)


class _Result(QObject):
    ready_flag = Signal(str)
    advance = Signal(int)          # lo scaricamento di una voce, da 0 a 100
    voices_done = Signal(str)     # «» se è andato bene, altrimenti l'errore da dire
    models = Signal(str, list, str, bool)  # servizio, modelli, errore, annuncia


class SettingsWindow(QDialog):
    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.setWindowTitle(_("Grillo settings"))
        name_widget(self, _("Grillo settings"))
        self.resize(820, 560)
        self.controls: dict[str, QWidget] = {}
        self.delete: set[str] = set()  # chiavi da cancellare all'Applica
        self._lines: dict[str, tuple[QFormLayout, QWidget]] = {}
        self._result = _Result()
        self._result.ready_flag.connect(self._try_finished)
        self._result.models.connect(self._models_found)
        self.models_result: list[str] = []  # le ultime frasi dette dalla ricerca dei modelli (per le prove)

        I.SETTINGS.reload()
        self._migrate_voice()
        self._installed: list[dict] | None = None
        self.restarted: list[str] = []  # i processi riavviati dall'ultimo Applica
        root = QVBoxLayout(self)
        body = QHBoxLayout()
        self.categories = QListWidget()
        name_widget(self.categories, _("Categories"))
        self.categories.setMaximumWidth(240)
        self.pages = QStackedWidget()
        body.addWidget(self.categories)
        body.addWidget(self.pages, 1)
        root.addLayout(body, 1)

        # Le pagine prima della casella e dei pulsanti: Qt mette il Tab nell'ordine in cui i controlli
        # nascono, e dall'elenco delle categorie Tab deve entrare nella pagina.
        by_category: dict[str, list[I.Setting]] = {}
        for spec in I.SCHEMA.values():
            by_category.setdefault(spec.category, []).append(spec)
        self._page_keys: list[list[str]] = []
        for cat in I.CATEGORIES:
            name = I.category_name(cat)
            if cat == "avanzate":
                self._add_page(name, self._advanced_page())
                self._page_keys.append([])
            elif by_category.get(cat):
                self._add_page(name, self._page(cat, by_category[cat]))
                self._page_keys.append([spec.key for spec in by_category[cat]])

        self.advanced = QCheckBox(_("Show the &advanced settings too"))
        self.advanced.toggled.connect(self._show_advanced)
        root.addWidget(self.advanced)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Apply)
        buttons.button(QDialogButtonBox.Ok).setText("OK")  # uguale in tutte e due le lingue
        buttons.button(QDialogButtonBox.Cancel).setText(_("Cancel"))
        buttons.button(QDialogButtonBox.Apply).setText(_("A&pply"))
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.Apply).clicked.connect(self.applica)
        root.addWidget(buttons)
        self.categories.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.categories.setCurrentRow(0)
        self._show_advanced(False)
        # Cambiato un motore o un servizio, i campi che dipendono da lui compaiono o spariscono subito.
        for engine in {m for m, __ in DEPENDS_ON.values()} | {f"motori.{r}.servizio" for r in I.ROLES}:
            w = self.controls.get(engine)
            if isinstance(w, QComboBox):
                w.currentIndexChanged.connect(lambda __=0: self._show_advanced(self.advanced.isChecked()))
        self._connect_model_search()
        for key, (__, api_key) in AUDIO_DEVICES.items():
            w = self.controls.get(api_key)
            if isinstance(w, QComboBox):
                w.currentIndexChanged.connect(lambda __=0, k=key: self._refill_devices(k))
        self.categories.setFocus()

    # --- costruzione ---------------------------------------------------------------------------

    def _add_page(self, name: str, page: QWidget) -> None:
        self.categories.addItem(name)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFocusPolicy(Qt.NoFocus)  # Tab va dritto al primo controllo, non all'area che scorre
        scroll.setWidget(page)
        name_widget(scroll, name)
        self.pages.addWidget(scroll)

    def _page(self, cat: str, voices: list) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        for spec in voices:
            w = self._control(spec)
            self.controls[spec.key] = w
            if isinstance(w, QCheckBox):
                form.addRow(w)
            else:
                label = QLabel(spec.label_text() + ":")
                label.setBuddy(w)
                if spec.kind == "segreto" and not w.property("fissata"):
                    line = QWidget()
                    h = QHBoxLayout(line)
                    h.setContentsMargins(0, 0, 0, 0)
                    h.addWidget(w, 1)
                    clear_button = QPushButton(_("Clear"))
                    name_widget(clear_button, _("Clear {setting}").format(setting=spec.label_text().lower()))
                    clear_button.clicked.connect(lambda __=False, k=spec.key: self._clear_key(k))
                    h.addWidget(clear_button)
                    form.addRow(label, line)
                    self._lines[spec.key] = (form, line)
                    continue
                form.addRow(label, w)
            self._lines[spec.key] = (form, w)
        if cat == "voce_lettore":
            trial = QPushButton(_("&Listen to the voice"))
            name_widget(trial, _("Listen to the voice"), _("Applies the voice settings and says a test sentence"))
            trial.clicked.connect(self._listen)
            form.addRow(trial)
        if cat == "motori":
            find = QPushButton(_("Find the &models"))
            name_widget(find, _("Find the models"), _("Asks the chosen services which models they have and puts them in "
                                                  "the model lists. It also starts by itself when the service, the "
                                                  "address or the key changes."))
            find.clicked.connect(lambda: self.find_models(by_itself=False))
            form.addRow(find)
            trial = QPushButton(_("&Test the connection"))
            name_widget(trial, _("Test the connection"), _("Applies and sends a short question to the brain service"))
            trial.clicked.connect(self._try_engine)
            form.addRow(trial)
        return page

    def _control(self, spec) -> QWidget:
        value, origin = I.SETTINGS.value(spec.key), I.SETTINGS.origin(spec.key)
        help, label = spec.help_text(), spec.label_text()
        if origin in ("bloccata", "ambiente"):
            # Non un controllo disattivato: Tab lo salterebbe, e chi non vede non saprebbe né il valore
            # né perché non si cambia. Un campo di sola lettura si raggiunge e si legge.
            why = _("set by the IT policies") if origin == "bloccata" else _("set by an environment variable")
            w = QLineEdit(self._how_it_reads(spec, value))
            w.setReadOnly(True)
            w.setProperty("fissata", True)
            name_widget(w, f"{label} ({why})", (help + " " if help else "") +
                   (_("It cannot be changed from here.") if origin == "bloccata" else
                    _("As long as the variable (or the .env file of development) is there, it wins.")))
            return w
        if spec.kind == "si_no":
            w = QCheckBox(label)
            w.setChecked(bool(value))
        elif spec.choices:
            w = QComboBox()
            for s, name in zip(spec.choices, spec.choice_texts() or spec.choices):
                w.addItem(name, s)
            w.setCurrentIndex(max(0, spec.choices.index(value) if value in spec.choices else 0))
        elif spec.key in voices.FAMILIES.values():
            # Le voci installate di questo motore, da un elenco (vedi voci.py).
            family = next(f for f, k in voices.FAMILIES.items() if k == spec.key)
            lines = voices.choices(self._installed_voices(), str(value or ""), family)
            w = QComboBox()
            for saved_one, name in lines:
                w.addItem(name, saved_one)
            w.setCurrentIndex(voices.index(lines, str(value or "")))
            # Le voci trovate in Windows: non la riga di una voce scelta che non c'è più (vedi voci.scelte).
            installed = {str(e.get("nome")) for e in self._installed_voices()}
            how_many = sum(1 for saved_one, __ in lines[1:] if saved_one in installed)
            help = (help + " " if help else "") + (
                ngettext("{n} voice in the list.", "{n} voices in the list.", how_many).format(n=how_many) if how_many
                else _("No voice installed: Windows OneCore is used."))
        elif spec.key in AUDIO_DEVICES:
            kind, api_key = AUDIO_DEVICES[spec.key]
            w = QComboBox()
            fill_devices(w, kind, str(self._chosen(api_key) or "auto"), str(value or ""))
        elif spec.key == "assistente.voce_kokoro":
            w = QComboBox()
            for_language = voices.kokoro_voices()
            # «»: la predefinita della lingua di Grillo (grillo/languages), che cambia con la lingua.
            w.addItem(_("Default: {voice}").format(voice=for_language[0][1]), "")
            for saved_one, name in for_language:
                w.addItem(name, saved_one)
            if value and value not in [v for v, __ in for_language]:
                # Un'altra voce, scelta in un'altra lingua o scritta a mano prima: non si perde.
                w.addItem(dict(voices.KOKORO_VOICE_CHOICES).get(str(value), str(value)), str(value))
            w.setCurrentIndex(max(0, w.findData(str(value or ""))))
        elif spec.key in ("lettore.voce_piper", "assistente.voce_piper"):
            # Le voci Piper che ci sono in modelli\\piper, con il loro nome (vedi voci.py).
            w = QComboBox()
            try:
                from ..config import CONFIG

                present_ones = voices.piper_present(CONFIG.models_dir / "piper")
            except Exception:
                present_ones = []
            # «»: per l'assistente la predefinita della lingua di Grillo (grillo/languages).
            default = profile().piper_voice
            empty_one = _("Default: {voice}").format(voice=_piper_name(default))
            if spec.key == "lettore.voce_piper":
                # «Come l'assistente» va detta con il nome: la voce Piper dell'assistente è su un'altra pagina,
                # e si vede solo se anche l'assistente usa Piper.
                own = str(I.SETTINGS.value("assistente.voce_piper") or "") or default
                empty_one = (_("Same voice as the assistant ({voice})").format(voice=_piper_name(own)) if own
                         else _("Same voice as the assistant"))
            lines = voices.piper_choices(present_ones, str(value or ""), empty_one=empty_one)
            for saved_one, name in lines:
                w.addItem(name, saved_one)
            w.setCurrentIndex(voices.piper_index(lines, str(value or "")))
        elif spec.kind == "intero":
            w = QSpinBox()
            w.setRange(int(spec.minimum if spec.minimum is not None else -10**6),
                       int(spec.maximum if spec.maximum is not None else 10**6))
            w.setValue(int(value))
        elif spec.kind == "decimale":
            w = QDoubleSpinBox()
            end = spec.minimum is not None and spec.maximum is not None and spec.maximum - spec.minimum <= 1
            w.setDecimals(2 if end else 1)  # una soglia come 0,92 vuole i centesimi
            w.setSingleStep(0.01 if end else 0.5)
            w.setRange(spec.minimum if spec.minimum is not None else -1e6, spec.maximum if spec.maximum is not None else 1e6)
            w.setValue(float(value))
        elif spec.kind == "segreto":
            w = QLineEdit()
            w.setEchoMode(QLineEdit.Password)
            w.setPlaceholderText(_secret_present() if value else _secret_missing())
            help = (help + " " if help else "") + (_("The key is set.") if value else _("The key is not set."))
        elif _MODEL.fullmatch(spec.key):
            # Un elenco che si riempie con i modelli del servizio (Cerca i modelli, o da solo quando
            # cambiano servizio, indirizzo o chiave), ma in cui si può anche scrivere.
            w = QComboBox()
            w.setEditable(True)
            w.setInsertPolicy(QComboBox.NoInsert)
            w.setEditText(str(value))
            help = (help + " " if help else "") + _("Choose from the list of the service models, or type it.")
        else:
            w = QLineEdit(str(value))
        name_widget(w, label, help)
        if isinstance(w, QComboBox) and w.isEditable():
            name_widget(w.lineEdit(), label, help)  # il campo dentro l'elenco prende il focus: va detto anche lui
        return w

    @staticmethod
    def _how_it_reads(spec, value) -> str:
        if spec.kind == "segreto":
            return _("set") if value else _("not set")
        if spec.kind == "si_no":
            return _("yes") if value else _("no")
        if spec.choices and value in spec.choices and spec.choice_names:
            return spec.choice_texts()[spec.choices.index(value)]
        return str(value) if value != "" else _("empty")

    def _advanced_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        for text, action, what in ((_("&Export the settings…"), self._export,
                                 _("Saves a file with the settings, without the keys")),
                                (_("&Import the settings…"), self._import, _("Reads a file exported from another PC")),
                                (_("Restore &all the default settings"), self._restore_everything,
                                 _("Removes all your choices, except the keys"))):
            b = QPushButton(text)
            name_widget(b, text.replace("&", "").rstrip("…"), what)
            b.clicked.connect(action)
            v.addWidget(b)
        file = I.SETTINGS.user_file
        info = QLabel(_("Settings file: {file}").format(file=file or _("none")))
        info.setWordWrap(True)
        info.setTextInteractionFlags(Qt.TextSelectableByKeyboard | Qt.TextSelectableByMouse)
        v.addWidget(info)
        v.addStretch(1)
        return page

    def _installed_voices(self) -> list[dict]:
        if self._installed is None:
            try:
                self._installed = voices.listing()
            except Exception:
                self._installed = []
        return self._installed

    def _migrate_voice(self) -> None:
        """Le scelte di prima (motore «Windows», una voce sola) nei motori nuovi, se il lettore non l'ha già fatto."""
        try:
            if voices.OLD in I.SETTINGS.user_keys():
                changed_ones = voices.migrate(I.SETTINGS, voices.listing())
                if changed_ones:
                    log.info("Old voice choices moved to the new engines: %s", ", ".join(changed_ones))
        except Exception:
            log.exception("Cannot move the Windows voice chosen before")

    def _chosen(self, key: str):
        """Il valore scelto adesso nella finestra (quello salvato, se il campo è fissato)."""
        w = self.controls.get(key)
        if w is None or w.property("fissata"):
            return I.SETTINGS.value(key)
        return self._value(key)

    def _show_advanced(self, yes: bool) -> None:
        roles = [r for r in I.ROLES if r != "decisore" or self._chosen("decisore.motore") == "llm"]
        used_services = {self._service_of(r) for r in roles}

        def visible(key: str) -> bool:
            spec = I.SCHEMA[key]
            if key in DEPENDS_ON:
                engine, apply = DEPENDS_ON[key]
                if self._chosen(engine) not in apply:
                    return False  # anche con le avanzate: vale solo con l'altro motore
            if yes:
                return True
            if key.startswith("servizi."):
                return not spec.advanced and key.split(".")[1] in used_services
            return not spec.advanced

        for keys in self._page_keys:
            # Una pagina con sole impostazioni avanzate (Pagine web) le mostra comunque: vuota non serve.
            all_ones = not any(visible(k) for k in keys) and not any(k in DEPENDS_ON for k in keys)
            for k in keys:
                form, w = self._lines[k]
                form.setRowVisible(w, all_ones or visible(k))

    def _refill_devices(self, key: str) -> None:
        """Cambiata l'API (impostazioni avanzate): l'elenco delle sue periferiche, con la scelta di prima se c'è."""
        w = self.controls.get(key)
        if not isinstance(w, QComboBox):
            return  # fissata dall'IT o da una variabile: un campo di testo
        kind, api_key = AUDIO_DEVICES[key]
        n = fill_devices(w, kind, str(self._chosen(api_key) or "auto"), str(w.currentData() or ""))
        self.ui.say(ngettext("{n} device in the list.", "{n} devices in the list.", n).format(n=n))

    # --- valori --------------------------------------------------------------------------------

    def _value(self, key: str):
        w = self.controls.get(key)
        if isinstance(w, QCheckBox):
            return w.isChecked()
        if isinstance(w, QComboBox):
            return w.currentText().strip() if w.isEditable() else w.currentData()
        if isinstance(w, (QSpinBox, QDoubleSpinBox)):
            return w.value()
        if isinstance(w, QLineEdit):
            return w.text().strip()
        return None

    def aggiorna(self, keys: list[str]) -> None:
        """Rimette nei controlli il valore salvato di queste chiavi (cambiate da un altro processo)."""
        for key in keys:
            w, spec = self.controls.get(key), I.SCHEMA.get(key)
            if w is None or spec is None or spec.kind == "segreto" or w.property("fissata"):
                continue
            value = I.SETTINGS.value(key)
            w.blockSignals(True)  # come aprire la finestra: non fa partire la ricerca dei modelli
            try:
                if isinstance(w, QCheckBox):
                    w.setChecked(bool(value))
                elif isinstance(w, QComboBox):
                    if w.isEditable():
                        w.setEditText(str(value))
                    elif (i := w.findData(value)) >= 0:
                        w.setCurrentIndex(i)
                elif isinstance(w, QSpinBox):
                    w.setValue(int(value))
                elif isinstance(w, QDoubleSpinBox):
                    w.setValue(float(value))
                elif isinstance(w, QLineEdit):
                    w.setText(str(value))
            finally:
                w.blockSignals(False)

    def _clear_key(self, key: str) -> None:
        self.delete.add(key)
        w = self.controls[key]
        w.clear()
        w.setPlaceholderText(_secret_missing() + " " + _("(cleared with Apply)"))
        self.ui.say(_("The key is cleared when you press Apply"))

    _PIPER_VOICE_KEYS = ("lettore.voce_piper", "assistente.voce_piper")

    def _voices_to_download(self) -> set[str]:
        """Le voci Piper scelte che non ci sono ancora sul PC: chiede e le scarica (con l'avanzamento, che si
        può annullare). Restituisce le chiavi da non salvare: rifiutate o non scaricate."""
        from .. import download_voices

        needed: dict[str, dict] = {}
        for k in self._PIPER_VOICE_KEYS:
            w = self.controls.get(k)
            name = self._value(k) if w is not None and not w.property("fissata") else None
            voice = download_voices.from_catalog(name) if name and name != I.SETTINGS.value(k) else None
            if voice and not download_voices.present(voice, download_voices.folder()):
                needed[k] = voice
        if not needed:
            return set()
        voices_ = list({v["nome"]: v for v in needed.values()}.values())
        which, mb = download_voices.names(voices_), download_voices.megabyte(voices_)
        question = ngettext("The voice {names} is not on the PC. Shall I download it now from Hugging Face? It is about "
                           "{mb} megabytes.",
                           "The voices {names} are not on the PC. Shall I download them now from Hugging Face? They "
                           "are about {mb} megabytes.", len(voices_)).format(names=which, mb=mb)
        r = QMessageBox.question(self, _("Voice to download"), question, QMessageBox.Yes | QMessageBox.No,
                                 QMessageBox.Yes)
        error = "no" if r != QMessageBox.Yes else self._download(voices_, which)
        if not error:
            return set()
        for k in needed:  # torna la voce di prima: quella nuova non c'è
            w = self.controls[k]
            w.setCurrentIndex(max(0, w.findData(str(I.SETTINGS.value(k) or ""))))
        if error != "no":
            QMessageBox.warning(self, _("Voice not downloaded"), error)
        return set(needed)

    def _download(self, voices_: list[dict], which: str) -> str:
        """Scarica le voci in un thread, con una finestra di avanzamento. «» se è andata bene, se no l'errore."""
        from .. import download_voices

        wait = QProgressDialog(_("Downloading {names}…").format(names=which), _("Cancel"), 0, 100, self)
        wait.setWindowTitle(_("Downloading the voice"))
        wait.setWindowModality(Qt.WindowModal)
        wait.setMinimumDuration(0)
        name_widget(wait, _("Downloading {names}").format(names=which))
        stopped = threading.Event()
        wait.canceled.connect(stopped.set)
        turn = QEventLoop()
        outcome: list[str] = []

        def finished(e: str) -> None:
            outcome.append(e)
            turn.quit()

        self._result.advance.connect(wait.setValue)
        self._result.voices_done.connect(finished)

        def work() -> None:
            try:
                download_voices.download_all(voices_, progress=lambda x: self._result.advance.emit(int(x * 100)),
                                           stopped=stopped.is_set)
                self._result.voices_done.emit("")
            except download_voices.VoiceError as e:
                self._result.voices_done.emit(str(e))
            except Exception:
                log.exception("Voice download failed")
                self._result.voices_done.emit(_("I cannot download the voice."))

        self.ui.say(_("Downloading {names}").format(names=which))
        threading.Thread(target=work, name="scarica-voci", daemon=True).start()
        if not outcome:
            turn.exec()
        self._result.advance.disconnect(wait.setValue)
        self._result.voices_done.disconnect(finished)
        wait.close()
        if not outcome[0]:
            downloaded = {v["nome"] for v in voices_}
            for k in self._PIPER_VOICE_KEYS:  # non sono più «da scaricare»
                w = self.controls.get(k)
                for i in range(w.count() if isinstance(w, QComboBox) else 0):
                    if w.itemData(i) in downloaded:
                        w.setItemText(i, w.itemText(i).replace(" " + voices.DA_SCARICARE, ""))
            self.ui.say(ngettext("Voice downloaded: {names}", "Voices downloaded: {names}", len(voices_)).format(
                names=which))
        return outcome[0]

    def applica(self) -> bool:
        changed_ones, errors = [], []
        skip = self._voices_to_download()
        for key, w in self.controls.items():
            if w.property("fissata") or key in skip:
                continue
            spec, new = I.SCHEMA[key], self._value(key)
            try:
                if spec.kind == "segreto":
                    if key in self.delete:
                        I.SETTINGS.reset(key)
                        changed_ones.append(key)
                    elif new:
                        I.SETTINGS.set(key, new)
                        w.clear()
                        w.setPlaceholderText(_secret_present())
                        changed_ones.append(key)
                    continue
                if new != I.SETTINGS.value(key):
                    I.SETTINGS.set(key, new)
                    changed_ones.append(key)
            except (ValueError, I.Locked) as e:
                errors.append(f"{spec.label_text()}: {e}")
            except Exception as e:
                errors.append(f"{spec.label_text()}: {type(e).__name__}: {e}")
        self.delete.clear()
        self.restarted = []
        if errors:
            QMessageBox.warning(self, _("Settings not saved"), "\n".join(errors))
        if changed_ones:
            log.info("Settings changed: %s", ", ".join(changed_ones))
            to_restart = self.ui.settings_changed(changed_ones)
            if to_restart:
                self._ask_restart(to_restart)
        return not errors

    def _ask_restart(self, who: list[str]) -> None:
        names = {"nucleo": _("the screen reader"), "assistente": _("the assistant")}
        which = names[who[0]] if len(who) == 1 else _("{first} and {second}").format(first=names[who[0]],
                                                                                    second=names[who[1]])
        r = QMessageBox.question(self, _("Restart needed"),
                                 _("Some changes apply from the next start: shall I restart {what} now?").format(
                                     what=which), QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if r == QMessageBox.Yes:
            for c in who:
                self.ui.send("supervisore", {"t": "riavvia", "chi": c})
            self.restarted = list(who)

    def _ok(self) -> None:
        if self.applica():
            self.accept()

    # --- modelli dei servizi -------------------------------------------------------------------

    def _service_of(self, role: str) -> str:
        # _scelto, non _valore: un servizio fissato dall'IT è un campo di testo con il nome che si legge
        # («OpenAI»), non la scelta («openai»).
        return self._chosen(f"motori.{role}.servizio") or self._chosen("motori.cervello.servizio") or ""

    def _connect_model_search(self) -> None:
        """La ricerca parte da sola quando cambia un servizio o si finisce di scrivere un indirizzo o una chiave."""
        for role in I.ROLES:
            w = self.controls.get(f"motori.{role}.servizio")
            if isinstance(w, QComboBox):
                w.currentIndexChanged.connect(lambda _=0, r=role: self.find_models(True, [self._service_of(r)]))
            for field in ("indirizzo", "chiave"):
                w = self.controls.get(f"motori.{role}.{field}")
                if isinstance(w, QLineEdit) and not w.isReadOnly():
                    w.editingFinished.connect(lambda r=role: self.find_models(True, [self._service_of(r)]))
        for service in I.SERVICES:
            for field in ("indirizzo", "chiave"):
                w = self.controls.get(f"servizi.{service}.{field}")
                if isinstance(w, QLineEdit) and not w.isReadOnly():
                    w.editingFinished.connect(lambda s=service: self.find_models(True, [s]))

    def _written(self, service: str, field: str) -> str:
        """Indirizzo o chiave appena scritti (non ancora applicati) per il servizio: del ruolo, poi del servizio."""
        keys = [f"motori.{r}.{field}" for r in I.ROLES if self._service_of(r) == service]
        for k in keys + [f"servizi.{service}.{field}"]:
            w = self.controls.get(k)
            if isinstance(w, QLineEdit) and not w.isReadOnly() and w.text().strip():
                return w.text().strip()
        return ""

    def find_models(self, by_itself: bool = False, services: list[str] | None = None) -> None:
        """Chiede l'elenco dei modelli ai servizi scelti (tutti quelli dei ruoli, se non detti) e riempie gli
        elenchi dei modelli. da_solo: partita da sola; se manca la chiave o il servizio non risponde, tace."""
        services = [s for s in dict.fromkeys(services or [self._service_of(r) for r in I.ROLES]) if s in I.SERVICES]
        if not by_itself:
            self.ui.say(_("Looking for the models"))
            self.models_result = []
        for service in services:
            address, key = self._written(service, "indirizzo"), self._written(service, "chiave")

            def find(s=service, i=address, c=key) -> None:
                from .. import provider

                models, error = provider.find_models(s, i, c)
                self._result.models.emit(s, models, error, not by_itself or not error)

            threading.Thread(target=find, name="cerca-modelli", daemon=True).start()

    def _models_found(self, service: str, models: list, error: str, announce: bool) -> None:
        name = I.service_name(service)
        if error:
            if announce:
                self._say_models(error)
            return
        from .. import provider

        fields = [f"motori.{r}.modello" for r in I.ROLES if self._service_of(r) == service]
        fields.append(f"servizi.{service}.modello")
        outside = []
        for k in fields:
            w = self.controls.get(k)
            if not isinstance(w, QComboBox) or not w.isEditable():
                continue  # fissato dall'IT o da una variabile: non si tocca
            current = w.currentText().strip()
            w.clear()
            w.addItems(models)
            if k == "motori.cervello.modello" and not current and not I.SERVICES[service].get("modello"):
                current = provider.proposed_model(service, models)  # senza predefinito il cervello ne vuole uno
            w.setEditText(current)
            if current and current not in models:
                outside.append(_("{model}, written in {setting}").format(model=current,
                                                                      setting=I.SCHEMA[k].label_text()))
        if len(models) == 1:
            phrase = _("{service} has one model: {model}.").format(service=name, model=models[0])
        else:
            phrase = _("{service} has {n} models: choose them with the arrows in the model fields.").format(
                service=name, n=len(models))
        if outside:
            phrase += " " + _("Warning, {service} does not have {models}.").format(service=name, models="; ".join(outside))
        elif "motori.cervello.modello" in fields and not self._value("motori.cervello.modello") \
                and not I.SERVICES[service].get("modello"):
            phrase += " " + _("Choose the brain model.")
        if announce:
            self._say_models(phrase)

    def _say_models(self, phrase: str) -> None:
        self.models_result.append(phrase)
        self.ui.say(phrase)

    # --- prove ---------------------------------------------------------------------------------

    def _listen(self) -> None:
        to_restart = {k for k in self.controls if k.startswith("lettore.") and not I.SCHEMA[k].immediately
                        and not self.controls[k].property("fissata") and self._value(k) != I.SETTINGS.value(k)}
        if not self.applica():
            return
        if "nucleo" in self.restarted:
            return  # il lettore riparte e lo dice con la voce nuova: una frase adesso la direbbe la vecchia
        if to_restart:
            self.ui.say(_("This is still the old voice: you will hear the new engine and voice after the screen "
                           "reader restarts."))
            return
        self.ui.say(_("This is the voice of the Grillo screen reader, at the rate you chose."))

    def _try_engine(self) -> None:
        if not self.applica():
            return
        self.ui.say(_("Testing the connection"))

        def trial() -> None:
            from .. import provider

            self._result.ready_flag.emit(provider.try_link())

        threading.Thread(target=trial, name="prova-motore", daemon=True).start()

    def _try_finished(self, outcome: str) -> None:
        self.ui.say(outcome)
        QMessageBox.information(self, _("Connection test"), outcome)

    # --- avanzate ------------------------------------------------------------------------------

    def _export(self) -> None:
        name, __ = QFileDialog.getSaveFileName(self, _("Export the settings"), "impostazioni-grillo.json",
                                               _("Settings (*.json)"))
        if not name:
            return
        values = {k: I.SETTINGS.value(k) for k, spec in I.SCHEMA.items()
                  if spec.kind != "segreto" and I.SETTINGS.origin(k) == "utente"}
        with open(name, "w", encoding="utf-8") as f:
            json.dump({"versione": I.VERSION, "valori": values}, f, ensure_ascii=False, indent=2)
        self.ui.say(_("Settings exported, without the keys"))

    def _import(self) -> None:
        name, __ = QFileDialog.getOpenFileName(self, _("Import the settings"), "", _("Settings (*.json)"))
        if not name:
            return
        try:
            with open(name, encoding="utf-8-sig") as f:
                values = json.load(f).get("valori", {})
        except (OSError, ValueError, AttributeError) as e:
            QMessageBox.warning(self, _("Import of the settings"), _("The file cannot be read: {error}").format(error=e))
            return
        changed_ones, discarded = [], []
        for k, v in values.items():
            spec = I.SCHEMA.get(k)
            if spec is None or spec.kind == "segreto":
                discarded.append(k)
                continue
            try:
                I.SETTINGS.set(k, v)
                changed_ones.append(k)
            except (ValueError, I.Locked):
                discarded.append(k)
        to_restart = self.ui.settings_changed(changed_ones)
        QMessageBox.information(self, _("Import of the settings"),
                                ngettext("Imported {n} setting", "Imported {n} settings", len(changed_ones)).format(
                                    n=len(changed_ones))
                                + (_("; discarded: {keys}").format(keys=", ".join(discarded)) if discarded else "") + ".")
        if to_restart:
            self._ask_restart(to_restart)
        self.close()

    def _restore_everything(self) -> None:
        r = QMessageBox.question(self, _("Restore the defaults"), _("Shall I remove all your choices and go back to the "
                                                                   "default values? The keys stay."),
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        changed_ones = [k for k, spec in I.SCHEMA.items() if spec.kind != "segreto" and I.SETTINGS.origin(k) == "utente"]
        for k in changed_ones:
            I.SETTINGS.reset(k)
        to_restart = self.ui.settings_changed(changed_ones)
        if to_restart:
            self._ask_restart(to_restart)
        self.close()
