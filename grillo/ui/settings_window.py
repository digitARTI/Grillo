# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The settings window: categories on the left, settings on the right, as in NVDA.

It is built from the schema (settings.SCHEMA): each setting has its control with the name
said by the reader, the help as description and the hint. Those fixed by IT policies
or by an environment variable are shown but cannot be changed. Keys are never read: the field
only says whether one is there.
"""

import json
import logging
import re
import sys
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton,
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


_MODEL = re.compile(r"(engines|services)\.[a-z]+\.model")  # the model fields, with the model search

def _depends_on(platform: str) -> dict:
    """The fields that apply only with a certain engine: shown only when that engine is chosen. The Apple voice is
    not there on Windows, where it does not exist."""
    return {
        "reader.voice_piper": ("reader.engine", {"piper"}),
        "reader.piper_threads": ("reader.engine", {"piper"}),
        **({} if platform == "win32" else {"reader.voice_apple": ("reader.engine", {"apple"})}),
        **{key: ("reader.engine", {f}) for f, key in voices.FAMILIES.items()},
        "assistant.voice_kokoro": ("assistant.voice_engine", {"kokoro"}),
        "assistant.voice_piper": ("assistant.voice_engine", {"piper"}),
        "decider.local_model": ("decider.engine", {"local"}),
        "decider.timeout": ("decider.engine", {"llm", "jev"}),
        "decider.typesafe_url": ("decider.engine", {"jev"}),
        "decider.typesafe_key": ("decider.engine", {"jev"}),
        "decider.jev_model": ("decider.engine", {"jev"}),
        # The role's service is used only by the decider ("The decider engine").
        **{I.engine_key("decisore", field): ("decider.engine", {"llm"})
           for field in ("service", "model", "url", "key", "reasoning")},
    }


DEPENDS_ON = _depends_on(sys.platform)


def engine_options(spec) -> list[tuple[str, str]]:
    """The choices of a combo with the names the person reads. On the Mac the reader's engines of Windows are not
    offered (they would silently speak with Piper): a stored one reads as the first, Piper."""
    names = spec.choice_texts() or spec.choices
    rows = list(zip(spec.choices, names))
    if spec.key == "reader.engine" and sys.platform != "win32":
        rows = [(s, name) for s, name in rows if s in ("piper", "apple")]
    return rows


def apple_voice_rows(value: str) -> list[tuple[str, str]]:
    """The Apple voices of Grillo's language for the combo: the default (the best one) first, then each voice;
    a chosen voice that is no longer there stays in the list, so saving does not lose it."""
    rows = [("", _("Default: the best one"))]
    try:
        from ..mac import apple_voice

        rows += [(v["id"], f'{v["nome"]} ({v["lingua"]})') for v in apple_voice.listing(profile().code)]
    except Exception:
        log.warning("The Apple voices cannot be listed", exc_info=True)
    if value and value not in [s for s, __ in rows]:
        rows.append((value, value))
    return rows


# The audio devices: (direction, the setting with the API they are listed from). See audio_devices.py.
AUDIO_DEVICES = {"listening.microphone": ("input", "audio.microphone_api"),
                 "audio.speech_output": ("output", "audio.speech_output_api")}


def fill_devices(w, kind: str, api: str, value: str) -> int:
    """Fills the list with "The Windows default" ("The system default" on the Mac) and the API's devices; selects value. A name saved
    earlier (cut by MME, or from another API) selects the row of the same device and keeps the saved
    value, so it does not count as changed; an unplugged device stays, "not connected".
    Returns how many devices are in the list."""
    from .. import audio_devices as A

    try:
        found = A.listing(kind, api)
        index = A.resolve(kind, value, api) if value else None
    except Exception as e:
        log.warning("Audio devices not listed: %s", e)
        found, index = [], None
    w.clear()
    w.addItem(_("The Windows default") if sys.platform == "win32" else _("The system default"), "")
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
    """The name of a Piper voice as it is (the catalog label, or the file name), without "(to download)" or
    "(not installed)": those are added only to the list rows, so there is no translated text to strip."""
    return dict(voices.piper_choices([name], name)).get(name, name)


class _Result(QObject):
    ready_flag = Signal(str)
    models = Signal(str, list, str, bool)  # service, models, error, announce


class SettingsWindow(QDialog):
    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.setWindowTitle(_("Grillo settings"))
        name_widget(self, _("Grillo settings"))
        self.resize(820, 560)
        self.controls: dict[str, QWidget] = {}
        self.delete: set[str] = set()  # keys to delete on Apply
        self._lines: dict[str, tuple[QFormLayout, QWidget]] = {}
        self._result = _Result()
        self._result.ready_flag.connect(self._try_finished)
        self._result.models.connect(self._models_found)
        self.models_result: list[str] = []  # the last phrases said by the model search (for the tests)

        I.SETTINGS.reload()
        self._migrate_voice()
        self._installed: list[dict] | None = None
        self.restarted: list[str] = []  # the processes restarted by the last Apply
        root = QVBoxLayout(self)
        body = QHBoxLayout()
        self.categories = QListWidget()
        name_widget(self.categories, _("Categories"))
        self.categories.setMaximumWidth(240)
        self.pages = QStackedWidget()
        body.addWidget(self.categories)
        body.addWidget(self.pages, 1)
        root.addLayout(body, 1)

        # The pages before the box and the buttons: Qt puts Tab in the order the controls are
        # created, and from the category list Tab must enter the page.
        by_category: dict[str, list[I.Setting]] = {}
        for spec in I.SCHEMA.values():
            if I.offered(spec):   # those of the all-users install only are not there in a per-user install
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
        buttons.button(QDialogButtonBox.Ok).setText("OK")  # same in both languages
        buttons.button(QDialogButtonBox.Cancel).setText(_("Cancel"))
        buttons.button(QDialogButtonBox.Apply).setText(_("A&pply"))
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.Apply).clicked.connect(self.applica)
        root.addWidget(buttons)
        self.categories.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.categories.setCurrentRow(0)
        self._show_advanced(False)
        # When an engine or a service changes, the fields that depend on it appear or disappear at once.
        for engine in {m for m, __ in DEPENDS_ON.values()} | {I.engine_key(r, "service") for r in I.ROLES}:
            w = self.controls.get(engine)
            if isinstance(w, QComboBox):
                w.currentIndexChanged.connect(lambda __=0: self._show_advanced(self.advanced.isChecked()))
        self._connect_model_search()
        for key, (__, api_key) in AUDIO_DEVICES.items():
            w = self.controls.get(api_key)
            if isinstance(w, QComboBox):
                w.currentIndexChanged.connect(lambda __=0, k=key: self._refill_devices(k))
        self.categories.setFocus()

    # --- construction ------------------------------------------------------------------------

    def _add_page(self, name: str, page: QWidget) -> None:
        self.categories.addItem(name)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFocusPolicy(Qt.NoFocus)  # Tab goes straight to the first control, not to the scrolling area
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
            # Not a disabled control: Tab would skip it, and a blind user would know neither the value
            # nor why it cannot be changed. A read-only field can be reached and read.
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
            options = engine_options(spec)
            for s, name in options:
                w.addItem(name, s)
            keys = [s for s, __ in options]
            w.setCurrentIndex(max(0, keys.index(value) if value in keys else 0))
        elif spec.key == "reader.voice_apple":
            w = QComboBox()
            for saved_one, name in apple_voice_rows(str(value or "")):
                w.addItem(name, saved_one)
            w.setCurrentIndex(max(0, w.findData(str(value or ""))))
        elif spec.key in voices.FAMILIES.values():
            # The installed voices of this engine, from a list (see voices.py).
            family = next(f for f, k in voices.FAMILIES.items() if k == spec.key)
            lines = voices.choices(self._installed_voices(), str(value or ""), family)
            w = QComboBox()
            for saved_one, name in lines:
                w.addItem(name, saved_one)
            w.setCurrentIndex(voices.index(lines, str(value or "")))
            # The voices found in Windows: not the row of a chosen voice that is no longer there (see voices.choices).
            installed = {str(e.get("nome")) for e in self._installed_voices()}
            how_many = sum(1 for saved_one, __ in lines[1:] if saved_one in installed)
            help = (help + " " if help else "") + (
                ngettext("{n} voice in the list.", "{n} voices in the list.", how_many).format(n=how_many) if how_many
                else _("No voice installed: Windows OneCore is used."))
        elif spec.key in AUDIO_DEVICES:
            kind, api_key = AUDIO_DEVICES[spec.key]
            w = QComboBox()
            fill_devices(w, kind, str(self._chosen(api_key) or "auto"), str(value or ""))
        elif spec.key == "assistant.voice_kokoro":
            w = QComboBox()
            for_language = voices.kokoro_voices()
            # "": the default of Grillo's language (grillo/languages), which changes with the language.
            w.addItem(_("Default: {voice}").format(voice=for_language[0][1]), "")
            for saved_one, name in for_language:
                w.addItem(name, saved_one)
            if value and value not in [v for v, __ in for_language]:
                # Another voice, chosen in another language or typed by hand before: it is not lost.
                w.addItem(dict(voices.KOKORO_VOICE_CHOICES).get(str(value), str(value)), str(value))
            w.setCurrentIndex(max(0, w.findData(str(value or ""))))
        elif spec.key in ("reader.voice_piper", "assistant.voice_piper"):
            # The Piper voices that are in modelli\\piper, with their name (see voices.py).
            w = QComboBox()
            try:
                from ..config import CONFIG

                present_ones = voices.piper_present(CONFIG.models_dir / "piper")
            except Exception:
                present_ones = []
            # "": for the assistant the default of Grillo's language (grillo/languages).
            default = profile().piper_voice
            empty_one = _("Default: {voice}").format(voice=_piper_name(default))
            if spec.key == "reader.voice_piper":
                # "Same voice as the assistant" must be said with the name: the assistant's Piper voice is on another page,
                # and is seen only if the assistant also uses Piper.
                own = str(I.SETTINGS.value("assistant.voice_piper") or "") or default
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
            w.setDecimals(2 if end else 1)  # a threshold like 0,92 needs hundredths
            w.setSingleStep(0.01 if end else 0.5)
            w.setRange(spec.minimum if spec.minimum is not None else -1e6, spec.maximum if spec.maximum is not None else 1e6)
            w.setValue(float(value))
        elif spec.kind == "segreto":
            w = QLineEdit()
            w.setEchoMode(QLineEdit.Password)
            w.setPlaceholderText(_secret_present() if value else _secret_missing())
            help = (help + " " if help else "") + (_("The key is set.") if value else _("The key is not set."))
        elif _MODEL.fullmatch(spec.key):
            # A list that fills with the service's models (Find the models, or by itself when
            # service, address or key change), but in which one can also type.
            w = QComboBox()
            w.setEditable(True)
            w.setInsertPolicy(QComboBox.NoInsert)
            w.setEditText(str(value))
            help = (help + " " if help else "") + _("Choose from the list of the service models, or type it.")
        else:
            w = QLineEdit(str(value))
        name_widget(w, label, help)
        if isinstance(w, QComboBox) and w.isEditable():
            name_widget(w.lineEdit(), label, help)  # the field inside the list gets the focus: it must be said too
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
        """The earlier choices (engine "Windows", a single voice) into the new engines, if the reader has not already done it."""
        try:
            if voices.OLD in I.SETTINGS.user_keys():
                changed_ones = voices.migrate(I.SETTINGS, voices.listing())
                if changed_ones:
                    log.info("Old voice choices moved to the new engines: %s", ", ".join(changed_ones))
        except Exception:
            log.exception("Cannot move the Windows voice chosen before")

    def _chosen(self, key: str):
        """The value chosen now in the window (the saved one, if the field is fixed)."""
        w = self.controls.get(key)
        if w is None or w.property("fissata"):
            return I.SETTINGS.value(key)
        return self._value(key)

    def _show_advanced(self, yes: bool) -> None:
        roles = [r for r in I.ROLES if r != "decisore" or self._chosen("decider.engine") == "llm"]
        used_services = {self._service_of(r) for r in roles}

        def visible(key: str) -> bool:
            spec = I.SCHEMA[key]
            if key in DEPENDS_ON:
                engine, apply = DEPENDS_ON[key]
                if self._chosen(engine) not in apply:
                    return False  # also with the advanced ones: it applies only with the other engine
            if yes:
                return True
            if key.startswith("services."):
                return not spec.advanced and key.split(".")[1] in used_services
            return not spec.advanced

        for keys in self._page_keys:
            # A page with only advanced settings (Web pages) shows them anyway: empty is no use.
            all_ones = not any(visible(k) for k in keys) and not any(k in DEPENDS_ON for k in keys)
            for k in keys:
                form, w = self._lines[k]
                form.setRowVisible(w, all_ones or visible(k))

    def _refill_devices(self, key: str) -> None:
        """The API changed (advanced settings): the list of its devices, with the earlier choice if present."""
        w = self.controls.get(key)
        if not isinstance(w, QComboBox):
            return  # locked by IT or by a variable: a text field
        kind, api_key = AUDIO_DEVICES[key]
        n = fill_devices(w, kind, str(self._chosen(api_key) or "auto"), str(w.currentData() or ""))
        self.ui.say(ngettext("{n} device in the list.", "{n} devices in the list.", n).format(n=n))

    # --- values ------------------------------------------------------------------------------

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
        """Put back into the controls the saved value of these keys (changed by another process)."""
        for key in keys:
            w, spec = self.controls.get(key), I.SCHEMA.get(key)
            if w is None or spec is None or spec.kind == "segreto" or w.property("fissata"):
                continue
            value = I.SETTINGS.value(key)
            w.blockSignals(True)  # like opening the window: it does not start the model search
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

    def _models_to_download(self) -> set[str]:
        """A change that brings a download (model_fetch.brought, as the supervisor asks for it once the change is
        saved) is confirmed first, with the megabytes, No by default. No puts the saved values of those settings back
        on the screen too, and they are not saved. Yes saves them: Grillo downloads in the background and says when it
        is ready. With Grillo not running (--settings) the request is written for its next start, and the question
        says so. Returns the keys not to save."""
        from .. import model_fetch

        changed = {k for k in model_fetch.KEYS if k in self.controls and not self.controls[k].property("fissata")
                   and self._value(k) != I.SETTINGS.value(k)}
        if not changed:
            return set()
        default = profile().piper_voice
        bringing = {k for k in changed if model_fetch.missing(model_fetch.brought({k}, self._chosen, default))}
        items = model_fetch.missing(model_fetch.brought(bringing, self._chosen, default))
        if not items:
            return set()
        alone = getattr(self.ui, "alone", False)
        # The voice of the other language is an extra: refused, the voice still changes with a voice of the system.
        extra = "reader.voice_by_language" in bringing and \
            set(items) <= set(model_fetch.other_voices(self._chosen, default))
        if extra:
            question = _("The Piper voice of the other language needs about {mb} megabytes, downloaded from the "
                         "internet in the background. Shall I download it? With No Grillo uses a voice of the system "
                         "in that language, if there is one.").format(mb=model_fetch.megabytes(items))
        elif alone:
            question = _("This change needs about {mb} megabytes, downloaded from the internet in the background when "
                         "Grillo starts: it tells you when they are ready. Shall I download them? With No the "
                         "setting stays as it was.").format(mb=model_fetch.megabytes(items))
        else:
            question = _("This change needs about {mb} megabytes, downloaded from the internet in the background: "
                         "Grillo tells you when they are ready. Shall I download them? With No the setting stays as "
                         "it was.").format(mb=model_fetch.megabytes(items))
        r = QMessageBox.question(self, _("Models to download"), question, QMessageBox.Yes | QMessageBox.No,
                                 QMessageBox.No)
        if r == QMessageBox.Yes:
            if alone:
                model_fetch.ask_at_start(items)
            return set()
        if extra and I.SETTINGS.readable():   # if not, whoever saves the rest says it
            I.SETTINGS.set("reader.voice_by_language_download", False)
            bringing = bringing - {"reader.voice_by_language"}
            self.aggiorna(["reader.voice_by_language_download"])
        self.aggiorna(sorted(bringing))
        self._show_advanced(self.advanced.isChecked())   # aggiorna is silent: the fields of the engine follow it
        return bringing

    def applica(self) -> bool:
        changed_ones, errors = [], []
        skip = self._models_to_download()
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
            except I.Unreadable as e:   # of the whole file: said once
                if str(e) not in errors:
                    errors.append(str(e))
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

    # --- service models ----------------------------------------------------------------------

    def _service_of(self, role: str) -> str:
        # _chosen, not _value: a service fixed by IT is a text field with the name that is read
        # ("OpenAI"), not the choice ("openai").
        return self._chosen(I.engine_key(role, "service")) or self._chosen("engines.brain.service") or ""

    def _connect_model_search(self) -> None:
        """The search starts by itself when a service changes or an address or key is finished being typed."""
        for role in I.ROLES:
            w = self.controls.get(I.engine_key(role, "service"))
            if isinstance(w, QComboBox):
                w.currentIndexChanged.connect(lambda _=0, r=role: self.find_models(True, [self._service_of(r)]))
            for field in ("url", "key"):
                w = self.controls.get(I.engine_key(role, field))
                if isinstance(w, QLineEdit) and not w.isReadOnly():
                    w.editingFinished.connect(lambda r=role: self.find_models(True, [self._service_of(r)]))
        for service in I.SERVICES:
            for field in ("url", "key"):
                w = self.controls.get(f"services.{service}.{field}")
                if isinstance(w, QLineEdit) and not w.isReadOnly():
                    w.editingFinished.connect(lambda s=service: self.find_models(True, [s]))

    def _written(self, service: str, field: str) -> str:
        """Address or key just typed (not yet applied) for the service: of the role, then of the service."""
        keys = [I.engine_key(r, field) for r in I.ROLES if self._service_of(r) == service]
        for k in keys + [f"services.{service}.{field}"]:
            w = self.controls.get(k)
            if isinstance(w, QLineEdit) and not w.isReadOnly() and w.text().strip():
                return w.text().strip()
        return ""

    def find_models(self, by_itself: bool = False, services: list[str] | None = None) -> None:
        """Ask the chosen services for the list of models (all those of the roles, if not given) and fill the
        model lists. by_itself: started on its own; if the key is missing or the service does not answer, it stays quiet."""
        services = [s for s in dict.fromkeys(services or [self._service_of(r) for r in I.ROLES]) if s in I.SERVICES]
        if not by_itself:
            self.ui.say(_("Looking for the models"))
            self.models_result = []
        for service in services:
            address, key = self._written(service, "url"), self._written(service, "key")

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

        fields = [I.engine_key(r, "model") for r in I.ROLES if self._service_of(r) == service]
        fields.append(f"services.{service}.model")
        outside = []
        for k in fields:
            w = self.controls.get(k)
            if not isinstance(w, QComboBox) or not w.isEditable():
                continue  # fixed by IT or by a variable: not touched
            current = w.currentText().strip()
            w.clear()
            w.addItems(models)
            if k == "engines.brain.model" and not current and not I.SERVICES[service].get("modello"):
                current = provider.proposed_model(service, models)  # without a default the brain needs one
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
        elif "engines.brain.model" in fields and not self._value("engines.brain.model") \
                and not I.SERVICES[service].get("modello"):
            phrase += " " + _("Choose the brain model.")
        if announce:
            self._say_models(phrase)

    def _say_models(self, phrase: str) -> None:
        self.models_result.append(phrase)
        self.ui.say(phrase)

    # --- tests -------------------------------------------------------------------------------

    def _listen(self) -> None:
        to_restart = {k for k in self.controls if k.startswith("reader.") and not I.SCHEMA[k].immediately
                        and not self.controls[k].property("fissata") and self._value(k) != I.SETTINGS.value(k)}
        if not self.applica():
            return
        if "nucleo" in self.restarted:
            return  # the reader restarts and says it with the new voice: a phrase now would be said by the old one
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

    # --- advanced ------------------------------------------------------------------------------

    def _export(self) -> None:
        name, __ = QFileDialog.getSaveFileName(self, _("Export the settings"), "grillo-settings.json",
                                               _("Settings (*.json)"))
        if not name:
            return
        values = {k: I.SETTINGS.value(k) for k, spec in I.SCHEMA.items()
                  if spec.kind != "segreto" and I.SETTINGS.origin(k) == "utente"}
        with open(name, "w", encoding="utf-8") as f:
            json.dump({"version": I.VERSION, "values": values}, f, ensure_ascii=False, indent=2)
        self.ui.say(_("Settings exported, without the keys"))

    def _import(self) -> None:
        name, __ = QFileDialog.getOpenFileName(self, _("Import the settings"), "", _("Settings (*.json)"))
        if not name:
            return
        try:
            with open(name, encoding="utf-8-sig") as f:
                values = I.import_values(json.load(f))
        except (OSError, ValueError, AttributeError) as e:
            QMessageBox.warning(self, _("Import settings"), _("The file cannot be read: {error}").format(error=e))
            return
        if not self._can_save():
            return
        changed_ones, discarded = [], []
        delicate = {key: f"{label}: {address}" + (" (" + _("not protected: others on the network can read it") + ")"
                                                  if I.in_the_clear(address) else "")
                    for key, label, address in I.new_addresses(values, I.SETTINGS.value)}
        delicate.update((key, f"{label}: " + _("yes")) for key, label in I.loosened(values, I.SETTINGS.value))
        if delicate and not self._accept_delicate(list(delicate.values())):
            for k in delicate:
                del values[k]
                discarded.append(k)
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
        QMessageBox.information(self, _("Import settings"),
                                ngettext("Imported {n} setting", "Imported {n} settings", len(changed_ones)).format(
                                    n=len(changed_ones))
                                + (_("; discarded: {keys}").format(keys=", ".join(discarded)) if discarded else "") + ".")
        if to_restart:
            self._ask_restart(to_restart)
        self.close()

    def _accept_delicate(self, lines: list[str]) -> bool:
        """Asks about the addresses of services and the security switches of an imported file. No by default: the other
        settings come in anyway."""
        question = _("This file changes settings that concern your security. Your requests and the saved keys go to the "
                     "addresses of the services. Do you accept these changes? Only if you trust whoever gave you the "
                     "file.") + "\n\n" + "\n".join(lines)
        return QMessageBox.question(self, _("Import settings"), question, QMessageBox.Yes | QMessageBox.No,
                                    QMessageBox.No) == QMessageBox.Yes

    def _can_save(self) -> bool:
        if I.SETTINGS.readable():
            return True
        QMessageBox.warning(self, _("Settings not saved"), str(I.Unreadable()))
        return False

    def _restore_everything(self) -> None:
        r = QMessageBox.question(self, _("Restore the defaults"), _("Shall I remove all your choices and go back to the "
                                                                   "default values? The keys stay."),
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r != QMessageBox.Yes or not self._can_save():
            return
        changed_ones = [k for k, spec in I.SCHEMA.items() if spec.kind != "segreto" and I.SETTINGS.origin(k) == "utente"
                        and not (sys.platform == "darwin" and k == "general.old_defaults_kept")]   # not a choice: first_run.py
        for k in changed_ones:
            I.SETTINGS.reset(k)
        to_restart = self.ui.settings_changed(changed_ones)
        if to_restart:
            self._ask_restart(to_restart)
        self.close()
