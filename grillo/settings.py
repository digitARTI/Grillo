# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo's settings, for the reader and for the assistant (phase 1 of PIANO_APPLICAZIONE_UNICA.md).

A single schema (SCHEMA) says for each setting its type, default, limits, label and help in
English (translated when read), which process uses it and whether it can be applied without restarting. It is used by the check of
values, the import of the .env, the list for the documentation (python -m grillo.settings
--schema) and, with phase 5, the settings window.

Where a value comes from, strongest to weakest:

1. the IT locked policies ("locked" in policies.json);
2. the environment variables, for development and test benches (in development also the .env);
3. the user's file, %APPDATA%\\Grillo\\settings.json;
4. the default policies ("defaults" in policies.json);
5. the schema default.

The policies are in two files: policies.json next to the program (the package's) and
%PROGRAMDATA%\\Grillo\\policies.json (the machine's, which win); at the same level criteri.json also counts,
the 0.1.x name, and where the two disagree criteri.json wins. A value that is not acceptable
(wrong type, a choice that does not exist) is skipped and the level below applies; a number outside the limits
is brought to the limit. In both cases it stays written in `problems`.

The service keys ("segreto" kind, secret) never go in files: they are in Windows Credential
Manager, under the entry "Grillo:<0.1.x key>" (for example "Grillo:servizi.openai.chiave", see CREDENTIAL_TARGETS). The environment
variables count for them too.

In development (there is a .git next to the code) the .env is loaded into the environment variables as before, and
wins over the user's file. Installed, the package's .env is imported at the first start (and again
if it changes): the values into the user's file, the keys into the credentials. After that it is not read any more.

Light on purpose: the reader imports it at startup. No Qt or openai; win32cred only when
a key is needed.

The Italian names of 0.1.x (files, keys, values, variables) still count: see migrate.py.

For tests: GRILLO_SETTINGS and GRILLO_POLICIES (or GRILLO_IMPOSTAZIONI and GRILLO_CRITERI of 0.1.x)
point to another file (or "none").
"""

import json
import logging
import os
import re
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from . import migrate, secure_mode
from .i18n import N_, _
from .languages import all_profiles

log = logging.getLogger("grillo.settings")

ROOT = Path(__file__).resolve().parent.parent
DEVELOPMENT = (ROOT / ".git").exists()
VERSION = 2  # 1: impostazioni.json of Grillo 0.1.x, with Italian names (see migrate.py)

# The engine services. All of them speak OpenAI's "chat completions" API (see provider.py).
# url: the API address; modello (model): the default one, if only one makes sense;
# locale (local): runs on the PC and wants no key. nome (name): how the user reads it (with service_name()).
SERVICES: dict[str, dict] = {
    "openai": {"url": "https://api.openai.com/v1", "nome": "OpenAI"},
    "openrouter": {"url": "https://openrouter.ai/api/v1", "nome": "OpenRouter"},
    "deepseek": {"url": "https://api.deepseek.com", "nome": "DeepSeek"},
    "groq": {"url": "https://api.groq.com/openai/v1", "nome": "Groq"},
    "mistral": {"url": "https://api.mistral.ai/v1", "nome": "Mistral"},
    "gemini": {"url": "https://generativelanguage.googleapis.com/v1beta/openai/", "nome": "Gemini"},
    "ollama": {"url": "http://127.0.0.1:11434/v1", "locale": True, "nome": N_("Ollama, on the PC")},
    "lmstudio": {"url": "http://127.0.0.1:1234/v1", "locale": True, "nome": N_("LM Studio, on the PC")},
    "compatible": {"nome": N_("Other service compatible with OpenAI")},  # the address is needed
}
ROLES = {"cervello": "LLM", "decisore": "DECIDER", "vista": "VISION"}  # role -> prefix of the variables
# Internal role id -> its name in the setting keys (engines.brain.service...).
ROLE_KEYS = {"cervello": "brain", "decisore": "decider", "vista": "vision"}


def engine_key(role: str, field: str) -> str:
    """The setting key of a field (service, model, url, key, reasoning) for an internal role id."""
    return f"engines.{ROLE_KEYS[role]}.{field}"


# The window's categories, as the user reads them: with category_name().
CATEGORIES = {
    "generale": N_("General"),
    "voce_lettore": N_("Reader voice"),
    "voce_assistente": N_("Assistant voice"),
    "audio": N_("Audio"),
    "tastiera": N_("Keyboard"),
    "presentazione": N_("Object presentation"),
    "web": N_("Web pages"),
    "braille": N_("Braille"),
    "motori": N_("Assistant engines"),
    "decisore": N_("Decider"),
    "ascolto": N_("Listening"),
    "intelligenti": N_("Smart features"),
    "sicurezza": N_("Security and privacy"),
    "aggiornamenti": N_("Updates"),
    "aspetto": N_("Appearance"),
    "scheda": N_("Board"),
    "avanzate": N_("Advanced"),
}
ORIGINS = ("bloccata", "ambiente", "utente", "criteri", "predefinita", "credenziali", "manca")

# Yes and no as written in the file: 1 and 0, and the words of all languages (grillo/languages), because a file
# written in one language must still count after Grillo's language has been changed.
_YES = {"1"}.union(*(p.yes_words for p in all_profiles()))
_NO = {"0"}.union(*(p.no_words for p in all_profiles()))
_YES_NO_EMPTY = {**{s: "yes" for s in _YES}, **{s: "no" for s in _NO}}


def service_name(service: str) -> str:
    """The name of a service as the user reads it, in Grillo's language."""
    name = SERVICES[service]["nome"]  # already marked with N_(): here only translated
    return _(name)


def category_name(category: str) -> str:
    """The name of a category as the user reads it, in Grillo's language."""
    return _(CATEGORIES[category])


class Locked(Exception):
    """The setting is fixed by the IT policies: the user cannot change it."""


@dataclass(frozen=True, eq=False)
class Setting:
    """etichetta (label), aiuto (help) and nomi_scelte (choice names) are the English texts marked with N_(): they are read translated with
    label_text(), help_text() and choice_texts(), when needed (at import the language may not
    be decided yet). campi (fields): the {placeholders} of label and help, translated too."""
    key: str
    kind: str                    # testo | intero | decimale | si_no | segreto (text | integer | decimal | yes_no | secret)
    default: Any
    label: str
    category: str
    help: str = ""
    process: str = "assistente"  # lettore | assistente | interfaccia | supervisore | tutti (reader | assistant | interface | supervisor | all)
    immediately: bool = False         # applies without restarting: the process rereads it when it changes
    env: tuple[str, ...] = ()    # the earlier environment variables, which still count
    choices: tuple[str, ...] = ()
    choice_names: tuple[str, ...] = ()  # how the interface reads the choices, in the same order
    alias: Mapping[str, str] = field(default_factory=dict)  # other ways of writing a choice
    minimum: float | None = None
    maximum: float | None = None
    data_format: str = ""            # regular expression for a free text
    normalize: Callable[[str], str] | None = None
    advanced: bool = False       # in the interface it goes under "Advanced" of its category
    all_users_only: bool = False  # the interface offers it only with the all-users install (offered())
    fields: Mapping[str, str] = field(default_factory=dict)

    def _translate(self, text: str) -> str:
        if not text:
            return text  # _("") would give the catalog header
        t = _(text)
        if self.fields:
            t = t.format(**{k: _(v) if v else v for k, v in self.fields.items()})
        return t

    def label_text(self) -> str:
        """The label as the user reads it, in Grillo's language."""
        return self._translate(self.label)

    def help_text(self) -> str:
        """The help as the user reads it, in Grillo's language ("" if there is none)."""
        return self._translate(self.help)

    def choice_texts(self) -> tuple[str, ...]:
        """The choice names as the user reads them, in Grillo's language."""
        return tuple(_(n) if n else n for n in self.choice_names)

    def convert(self, raw: Any) -> tuple[Any, str]:
        """(value in the right type, warning). ValueError if the value cannot be used; a number
        outside the limits is brought to the limit, with the warning."""
        if self.kind in ("testo", "segreto"):
            v = "" if raw is None else str(raw).strip()
            if self.choices or self.alias:
                v = v.lower()
                v = self.alias.get(v, v)
                if self.choices and v not in self.choices:
                    possible = ", ".join(s or _("(empty)") for s in self.choices)
                    raise ValueError(_('"{value}" is not one of the possible choices ({choices})').format(
                        value=raw, choices=possible))
            if self.normalize and v:
                v = self.normalize(v)
            if self.data_format and v and not re.fullmatch(self.data_format, v):
                raise ValueError(_('"{value}" does not have the right form').format(value=raw))
            return v, ""
        if self.kind == "si_no":
            if isinstance(raw, bool):
                return raw, ""
            s = str(raw).strip().lower()
            if s in _YES:
                return True, ""
            if s in _NO:
                return False, ""
            raise ValueError(_('"{value}" is neither yes nor no').format(value=raw))
        if self.kind in ("intero", "decimale"):
            if isinstance(raw, bool):
                raise ValueError(_('"{value}" is not a number').format(value=raw))
            try:
                n = float(str(raw).strip().replace(",", "."))
            except ValueError:
                raise ValueError(_('"{value}" is not a number').format(value=raw)) from None
            if n != n or n in (float("inf"), float("-inf")):
                raise ValueError(_('"{value}" is not a number').format(value=raw))
            if self.kind == "intero":
                if n != int(n):
                    raise ValueError(_('"{value}" is not a whole number').format(value=raw))
                n = int(n)
            notice = ""
            if self.minimum is not None and n < self.minimum:
                n, notice = type(n)(self.minimum), _("{value} is below the minimum: using {minimum}").format(
                    value=raw, minimum=f"{self.minimum:g}")
            if self.maximum is not None and n > self.maximum:
                n, notice = type(n)(self.maximum), _("{value} is above the maximum: using {maximum}").format(
                    value=raw, maximum=f"{self.maximum:g}")
            return n, notice
        raise ValueError(f"unknown type: {self.kind}")  # a program error, never said


def _convert(v: str) -> str:
    return v.lower() if v.lower() in ("auto", "off") else v.upper()


def _schema(platform: str = sys.platform) -> dict[str, Setting]:
    """Labels, helps and choice names only marked with N_(): here the language may not be decided yet
    (see grillo/i18n.py). They are translated when read (Setting.label_text() ...). platform: whose defaults (the
    tests ask for those of Windows on a Mac too)."""
    s: list[Setting] = []
    # On Windows the reader and the assistant speak with the Windows voices and the assistant waits for a request
    # (nothing is downloaded unless asked; first_run.py keeps the old defaults for whoever has the models). On the
    # Mac the defaults stay those of before.
    windows = platform == "win32"

    def add(key, *args, **kw) -> None:
        # The values written by Grillo 0.1.x (migrate.VALUE_ALIASES) stay valid, in policies and .env too.
        if key in migrate.VALUE_ALIASES:
            kw["alias"] = {**migrate.VALUE_ALIASES[key], **kw.get("alias", {})}
        s.append(Setting(key, *args, **kw))

    # --- General -------------------------------------------------------------------------------
    add("updates.mode", "testo", "ask", N_("Grillo updates"), "aggiornamenti",
        N_("Every day Grillo checks whether GitHub has a new version (an anonymous request, with no data about "
           "you). Ask: it tells you and waits for you to press Grillo key plus U. Notify only: it tells you and "
           "that is all. Off: it does not check."),
        process="supervisore", choices=("ask", "notify", "off"),
        choice_names=(N_("Ask"), N_("Notify only"), N_("Off")))
    # "English" and "Italiano": the names of the languages, each in its own language, are not translated.
    add("general.language", "testo", "auto", N_("Grillo language"), "generale",
        N_("The language Grillo speaks and writes. Automatic: Italian if the system is in Italian, otherwise "
           "English. The change applies the next time Grillo starts."), process="supervisore",
        choices=("auto", "en", "it"), choice_names=(N_("Automatic (system language)"), "English", "Italiano"))
    add("general.warn_other_readers", "si_no", True, N_("Warn if another screen reader is running"),
        "generale", N_("When it starts, Grillo tells you if NVDA, JAWS or Narrator are running too: the two voices "
                       "would overlap."), process="lettore")
    add("reader.receive_nvda", "si_no", True, N_("Receive the messages meant for NVDA"), "generale",
        N_("Some applications do not describe to Windows what happens: they tell NVDA directly. When on, "
           "Grillo receives those messages and reads them. If NVDA is open, Grillo steps aside."),
        process="lettore")
    add("reader.receive_jaws", "si_no", True, N_("Receive the messages meant for JAWS"), "generale",
        N_("Some applications do not describe to Windows what happens: they tell JAWS directly. When on, Grillo says "
           "those messages. If JAWS is installed or running, Grillo steps aside."), process="lettore")
    add("reader.chart_meter_always", "si_no", False, N_("Measure the system charts always"), "generale",
        N_("Grillo measures CPU, memory, disk, network and GPU only while Task Manager is open. "
           "On: it measures always, so the history is there before you open it."), process="lettore",
        immediately=True)
    add("general.start_reader", "si_no", True, N_("Start the screen reader"), "generale",
        N_("When off, Grillo is only the assistant: it does not read the screen while you move with the "
           "keyboard."),
        process="supervisore")
    add("general.start_assistant", "si_no", not windows, N_("Start the assistant"), "generale",
        N_("When off, Grillo is only the screen reader: no model, no microphone, no network."),
        process="supervisore")
    add("reader.secure_desktop", "si_no", True, N_("Read Windows prompts (User Account Control)"), "generale",
        N_("Only with Grillo installed for all the users. When a Windows prompt asks for permission, a reduced "
           "Grillo reads it with your voice and your braille display."),
        process="supervisore", immediately=True, all_users_only=True)
    add("general.start_with_windows", "si_no", True, N_("Start Grillo when you sign in to Windows"), "generale",
        process="interfaccia", immediately=True)
    add("general.sounds", "si_no", True, N_("Grillo sounds"), "generale",
        N_("A short sound when the assistant listens, thinks or fails, instead of words."),
        process="lettore", immediately=True)
    add("general.first_start_done", "si_no", False, N_("First start wizard already done"), "generale",
        process="interfaccia", advanced=True)
    add("general.old_defaults_kept", "si_no", False, N_("Voices and assistant of the previous version kept"),
        "generale", process="supervisore", advanced=True)

    # --- Reader voice ---------------------------------------------------------------------------
    add("reader.engine", "testo", "onecore" if windows else "piper", N_("Voice engine"), "voce_lettore",
        N_("Piper: neural voice on the PC, the most natural. Windows OneCore: the modern Windows voices, the "
           'most responsive. Windows SAPI5: the Microsoft "Desktop" voices. Custom SAPI5: those installed by '
           "other programs, like Eloquence or Vocalizer. If the chosen engine has no voices, or Piper is "
           "missing, Windows OneCore is used."), process="lettore", env=("READER_ENGINE", "LETTORE_MOTORE"),
        choices=("piper", "onecore", "sapi5", "sapi5_other"),
        choice_names=("Piper", "Windows OneCore", "Windows SAPI5", N_("Custom SAPI5")),
        alias={"windows": "onecore", "sapi": "sapi5", "sapi5_custom": "sapi5_other", "personalizzate": "sapi5_other"})
    add("reader.voice_piper", "testo", "", N_("Piper voice"), "voce_lettore",
        N_("Choose from the Piper voices already on the PC, or one to download."),
        process="lettore", env=("READER_PIPER_VOICE", "LETTORE_PIPER"))
    add("reader.voice_onecore", "testo", "", N_("Windows OneCore voice"), "voce_lettore",
        N_("Choose from the modern voices installed in Windows. Default: the first voice in your language."),
        process="lettore", env=("READER_VOICE", "LETTORE_VOCE"))
    add("reader.voice_sapi5", "testo", "", N_("Windows SAPI5 voice"), "voce_lettore",
        N_("Choose from the Microsoft SAPI5 voices installed. Default: the first voice in your language."),
        process="lettore")
    add("reader.voice_sapi5_other", "testo", "", N_("Custom SAPI5 voice"), "voce_lettore",
        N_("Choose from the 64-bit SAPI5 voices installed by other programs. Default: the first voice in "
           "your language."), process="lettore")
    add("reader.english_words", "si_no", True, N_("Pronounce common English words correctly"), "voce_lettore",
        N_("Grillo knows the English words most used in programs, like download and browser, and has your "
           "voice say them well. It also applies to the assistant voice. The words in your "
           "pronunciation dictionary always win."), process="tutti", immediately=True)
    add("reader.rate", "intero", 3, N_("Rate"), "voce_lettore", N_("From -10 to 10."), process="lettore",
        immediately=True, env=("READER_RATE", "LETTORE_VELOCITA"), minimum=-10, maximum=10)
    add("reader.volume", "intero", 100, N_("Volume"), "voce_lettore", N_("From 10 to 100."), process="lettore",
        immediately=True, env=("READER_VOLUME", "LETTORE_VOLUME"), minimum=10, maximum=100)  # with silence there is no going back by voice
    add("reader.piper_threads", "intero", 0, N_("Piper threads"), "voce_lettore",
        N_("Used by the Piper engine: how many processor cores it speaks with; 0 means all. On an idle PC all of "
           'them is faster (measured on 2026-11-18: 70 ms against 95 with 2 for "Send, button"); with only a few, '
           "the rest of the processor is left to the app being read."), process="lettore", minimum=0, maximum=16,
        advanced=True)
    add("reader.spelling_alphabet", "testo", "traditional", N_("Phonetic alphabet"), "voce_lettore",
        N_("The words used to spell phonetically, when a reading command is pressed three times."),
        process="lettore", immediately=True,
        choices=("traditional", "singers", "footballers", "politicians"),
        choice_names=(N_("Traditional"), N_("Singers"), N_("Footballers"), N_("Politicians of the First Republic")))
    add("reader.spelling_rate", "intero", -2, N_("Spelling rate"), "voce_lettore",
        N_("From -5 to 0: how much slower than the voice the letters are said when spelling."),
        process="lettore", immediately=True, minimum=-5, maximum=0)
    add("reader.spelling_pause", "intero", 250, N_("Pause between spelled letters (milliseconds)"),
        "voce_lettore", N_("From 0 to 1000."), process="lettore", immediately=True, minimum=0, maximum=1000)
    add("reader.capital_beep", "si_no", False, N_("Beep before capital letters when spelling"), "voce_lettore",
        N_("A short beep before a capital letter, besides the word that says it is a capital."),
        process="lettore", immediately=True)

    # --- Assistant voice ------------------------------------------------------------------------
    # Voice and transcription on the PC only (decision of 20/11/2026): no audio to network services.
    add("assistant.voice_engine", "testo", "reader" if windows else "kokoro", N_("Voice engine"), "voce_assistente",
        N_('All on the PC: Kokoro is the most natural, Piper starts sooner, "the reader voice" answers with '
           "the engine and voice chosen for the reader (Windows OneCore or SAPI5 too), and starts at once."),
        env=("TTS_BACKEND",), choices=("kokoro", "piper", "reader"),
        choice_names=("Kokoro", "Piper", N_("The reader voice")),
        alias={"windows": "reader"})  # the assistant's Windows voice was said by the reader anyway
    # Voices and braille table: "" is the default of Grillo's language (grillo/languages), decided when
    # it is used and not here: when this module is imported the language may not be decided yet.
    add("assistant.voice_kokoro", "testo", "", N_("Kokoro voice"), "voce_assistente",
        N_("The Kokoro voices of your language. Default: the first one."), env=("KOKORO_VOICE",))
    add("assistant.voice_piper", "testo", "", N_("Piper voice"), "voce_assistente",
        N_("Choose from the voices in modelli\\piper. It is also needed when Kokoro does not start, and by "
           'the reader when its Piper voice is "same as the assistant".'), env=("PIPER_VOICE",))

    # --- Keyboard -------------------------------------------------------------------------------
    add("keyboard.grillo_key", "testo", "capslock" if platform == "darwin" else "both", N_("Grillo key"),
        "tastiera",
        N_("The key to hold down for the screen reader commands, like in NVDA."), process="lettore",
        immediately=True, choices=("both", "insert", "capslock", "applications", "scrolllock"),
        choice_names=(N_("Insert and Caps Lock"), N_("Insert"), N_("Caps Lock"), N_("The Applications key"),
                     N_("Scroll Lock")))
    add("keyboard.echo_characters", "si_no", True, N_("Character echo"), "tastiera",
        N_("Says each character you type. You can also change it with Grillo+2."), process="lettore",
        immediately=True)
    add("keyboard.echo_words", "si_no", True, N_("Word echo"), "tastiera",
        N_("Says each word you finish. You can also change it with Grillo+3."), process="lettore", immediately=True)
    add("keyboard.repeat_time", "intero", 500, N_("Time to press a command again (milliseconds)"), "tastiera",
        N_("Pressing a reading command again within this time spells what it read: twice spells, three times "
           "spells phonetically. From 200 to 5000."), process="lettore", immediately=True, minimum=200,
        maximum=5000)
    add("keyboard.spell_first_press", "si_no", False, N_("Spell at the first press"), "tastiera",
        N_("The reading commands spell at once: once spells, twice spells phonetically."),
        process="lettore", immediately=True)
    add("keyboard.phonetic_second_press", "si_no", False, N_("Phonetic spelling at the second press"),
        "tastiera", N_("Pressing a reading command twice spells phonetically, without the plain spelling."),
        process="lettore", immediately=True)

    # --- Web pages ------------------------------------------------------------------------------
    add("web.reread_after", "decimale", 5.0, N_("Read the page again after (seconds)"), "web",
        N_("At a key press, if the reading of the page is older than this, it is done again in the background."),
        process="lettore", immediately=True, minimum=1, maximum=60, advanced=True)

    # --- Braille --------------------------------------------------------------------------------
    add("braille.enabled", "si_no", True, N_("Use a braille display"), "braille",
        N_("When on, Grillo looks for an HID braille display (Orbit Reader, Mantis Q40, Focus 40, Brailliant in "
           "OpenBraille mode and the others of the standard) and connects it by itself, even if you plug it in "
           "later. It tells you when the display connects and when it disconnects."),
        process="lettore", immediately=True)
    add("braille.manufacturer_drivers", "si_no", True, N_("Manufacturer drivers (experimental)"), "braille",
        N_("When on, Grillo also recognizes by itself the displays with the manufacturer protocol, over USB and "
           "over Bluetooth (if they are paired in Windows): Help Tech (Handy Tech), Eurobraille, Baum and Orbit, "
           "HumanWare Brailliant. It only tries the devices it recognizes by make and model. They are ported "
           "from NVDA but not yet tested with a real display: if your display is one of these and something "
           "goes wrong, send the log from Diagnostics."),
        process="lettore", immediately=True)
    add("braille.driver", "testo", "auto", N_("Display type"), "braille",
        N_("Automatic: Grillo looks for it by itself among the HID displays and, with the experimental drivers "
           "on, among the manufacturer ones. Choose the family for a display it does not find by itself, for "
           "example one connected over Bluetooth: then you also need the port below."),
        process="lettore", immediately=True,
        choices=("auto", "hid", "handytech", "eurobraille", "baum", "brailliant", "brltty"),
        choice_names=(N_("Automatic"), N_("Standard HID"), "Help Tech (Handy Tech)", "Eurobraille",
                     N_("Baum and Orbit"), "HumanWare Brailliant", N_("Through BRLTTY")))
    add("braille.brltty", "si_no", True, N_("Use BRLTTY if it is there"), "braille",
        N_("If BRLTTY runs on the PC (the free program that knows almost every display) and Grillo does not "
           "find the display by itself, it uses it through BRLTTY: this way displays that Grillo cannot use "
           "directly work too. Experimental."), process="lettore", immediately=True)
    add("braille.port", "testo", "auto", N_("Display port"), "braille",
        N_("For a Help Tech, Eurobraille, Baum or Brailliant display connected over Bluetooth or with a serial "
           "cable: the COM port that Windows gives it (in Windows Settings, Bluetooth & devices, More Bluetooth "
           "settings, COM Ports). auto: Grillo looks for it by itself among the USB ones."),
        process="lettore", immediately=True, data_format=r"auto|COM\d{1,3}", normalize=_convert)
    add("braille.table", "testo", "", N_("Braille table"), "braille",
        N_("How text is written in braille. The liblouis tables are the ones of NVDA; the fallback one is used "
           "if liblouis is missing, and it does one character per cell."), process="lettore", immediately=True,
        choices=("", "it-it-comp6", "it-it-comp8", "en-ueb-g1", "en-us-comp8", "grillo8"),
        choice_names=(N_("Language default"), N_("Italian 6 dot"), N_("Italian 8 dot computer braille"),
                     N_("English UEB grade 1"), N_("English (U.S.) 8 dot computer braille"),
                     N_("Italian 8 dot, fallback")))
    add("braille.message_timeout", "decimale", 4.0, N_("Message timeout (seconds)"), "braille",
        N_("How long a message stays on the display before what was there comes back. A routing key closes it "
           "sooner."), process="lettore", immediately=True, minimum=1, maximum=30)
    add("braille.formatting", "si_no", False, N_("Formatting on dots 7 and 8"), "braille",
        N_("When on, in documents bold, italic or underlined text has dots 7 and 8, like the selection (like the "
           "attributes of JAWS). It costs one more question to the application at each line."),
        process="lettore", immediately=True)
    add("braille.cursor_blink", "si_no", True, N_("Blink cursor"), "braille",
        N_("The cursor is dots 7 and 8 of its cell. When on it blinks, when off it stays still."),
        process="lettore", immediately=True)

    # --- Assistant engines: one service per role... ---------------------------------------------
    service_names = tuple(v["nome"] for v in SERVICES.values())
    # The label of each role's service, a whole sentence; the role in the others ("Model (brain)").
    role_service = {"cervello": N_("Brain service"), "decisore": N_("Decider service"),
                    "vista": N_("Vision service")}
    role_name = {"cervello": N_("brain"), "decisore": N_("decider"), "vista": N_("vision")}
    for role, pre in ROLES.items():
        first = role == "cervello"
        add(engine_key(role, "service"), "testo", "openai" if first else "", role_service[role],
            "motori", N_("Who answers.") if first else N_("Empty: the same as the brain."),
            env=(f"{pre}_PROVIDER",), choices=(() if first else ("",)) + tuple(SERVICES),
            choice_names=(() if first else (N_("Same as the brain"),)) + service_names)
        fields = {"role": role_name[role]}
        add(engine_key(role, "model"), "testo", "", N_("Model ({role})"), "motori",
            N_("Empty: the model of the service."), env=(f"{pre}_MODEL",), fields=fields)
        add(engine_key(role, "url"), "testo", "", N_("Address ({role})"), "motori",
            N_('Empty: the known address of the service. Needed for "compatible".'), env=(f"{pre}_BASE_URL",),
            advanced=True, fields=fields)
        add(engine_key(role, "key"), "segreto", "", N_("Key ({role})"), "motori",
            N_("Empty: the key of the service."), env=(f"{pre}_API_KEY",), advanced=True, fields=fields)
        add(engine_key(role, "reasoning"), "testo", "", N_("Reasoning ({role})"), "motori",
            N_("Empty: like the service; no for the models that do not accept it."), env=(f"{pre}_REASONING",),
            choices=("", "yes", "no"), choice_names=(N_("Same as the service"), N_("Yes"), N_("No")),
            alias=_YES_NO_EMPTY, advanced=True, fields=fields)
    # ...and a key (plus address and model, if needed) per service, shared by the roles.
    for name, info in SERVICES.items():
        def env_names(suffix: str, name: str = name) -> tuple[str, ...]:
            # COMPATIBILE_* is the name of Grillo 0.1.x, still accepted (docs/compat-contracts.md, 6.10).
            return (f"{name.upper()}_{suffix}",) + ((f"COMPATIBILE_{suffix}",) if name == "compatible" else ())

        fields = {"service": info["nome"], "url": info.get("url", ""), "model": info.get("modello", "")}
        add(f"services.{name}.key", "segreto", "", N_("{service}: key"), "motori",
            env=env_names("API_KEY"), fields=fields)
        add(f"services.{name}.url", "testo", "", N_("{service}: address"), "motori",
            N_("Empty: {url}.") if info.get("url") else "", env=env_names("BASE_URL"), advanced=True,
            fields=fields)
        add(f"services.{name}.model", "testo", "", N_("{service}: model"), "motori",
            N_("Empty: {model}.") if info.get("modello") else "", env=env_names("MODEL"),
            advanced=True, fields=fields)
        add(f"services.{name}.reasoning", "testo", "", N_("{service}: reasoning"), "motori",
            env=env_names("REASONING"), choices=("", "yes", "no"),
            choice_names=(N_("Default"), N_("Yes"), N_("No")), alias=_YES_NO_EMPTY, advanced=True, fields=fields)

    # --- Decider -------------------------------------------------------------------------------
    # The decider chooses which control to click. On the PC by default (decision of 20/11/2026): the screen
    # text does not leave, and when it is not sure the brain decides.
    add("decider.engine", "testo", "local", N_("Decider engine"), "decisore",
        N_("On the PC: a local model, no network (when it is not sure, the brain chooses). The decider engine: "
           "the service of the decider role. JEV: TypeSafe over the network."), env=("DECIDER",),
        choices=("local", "llm", "jev"),
        choice_names=(N_("On the PC"), N_("The decider engine"), N_("JEV by TypeSafe")))
    add("decider.local_model", "testo", "mmarco-mMiniLMv2-L12", N_("Decider model on the PC"), "decisore",
        N_("In modelli\\decisore. Chosen with tools/bench_local_decider.py on 2026-11-20."),
        env=("DECIDER_LOCAL_MODEL",), advanced=True)
    add("decider.timeout", "decimale", 30.0, N_("Maximum wait (seconds)"), "decisore",
        N_("For the network engines."), env=("DECIDER_TIMEOUT",), minimum=1, maximum=300)
    add("decider.typesafe_url", "testo", "https://api.typesafe.ai", N_("TypeSafe address"),
        "decisore", env=("TYPESAFE_URL",), advanced=True)
    add("decider.typesafe_key", "segreto", "", N_("TypeSafe key"), "decisore", env=("TYPESAFE_API_KEY",))
    add("decider.jev_model", "testo", "jev-latest", N_("JEV model"), "decisore", env=("JEV_MODEL",),
        advanced=True)

    # --- Listening ------------------------------------------------------------------------------
    # Transcription is always on the PC, with Whisper (decision of 20/11/2026).
    add("listening.whisper", "testo", "small", N_("Whisper model"), "ascolto",
        N_("Transcription is always on the PC. base is fast, small is the compromise, medium is more accurate "
           "and slower."), env=("WHISPER_MODEL",))

    # --- Audio ----------------------------------------------------------------------------------
    # The devices are listed and opened by audio_devices.py. The microphone key stays the earlier one.
    add("listening.microphone", "testo", "", N_("Microphone"), "audio",
        N_("The one you talk to the assistant with, holding down Grillo plus V. Default: the Windows one. "
           "If it is unplugged, the Windows default one is used."), env=("MIC_DEVICE",))
    add("audio.speech_output", "testo", "", N_("Speech output"), "audio",
        N_("Where the reader and the assistant speak: for example headphones, while the other sounds stay on "
           "the speakers. Default: the Windows one. If it is unplugged, the Windows default one is used."),
        process="lettore")
    api_names = (N_("Automatic (recommended)"), "Windows WASAPI", "Windows MME", "Windows DirectSound",
                 "Windows WDM-KS")
    add("audio.microphone_api", "testo", "auto", N_("Audio system of the microphone"), "audio",
        N_("Automatic shows each microphone once, without the inputs that record the speakers. Choosing a "
           "system shows everything it has: useful if a microphone works only with one of them."),
        choices=("auto", "wasapi", "mme", "directsound", "wdmks"), choice_names=api_names, advanced=True)
    add("audio.speech_output_api", "testo", "auto", N_("Audio system of the speech output"), "audio",
        N_("Automatic is WASAPI, the most responsive. Choosing a system shows everything it has."),
        process="lettore", choices=("auto", "wasapi", "mme", "directsound", "wdmks"), choice_names=api_names,
        advanced=True)

    # --- Smart features ------------------------------------------------------------------------
    add("smart.ocr", "testo", "windows", N_("OCR engine"), "intelligenti",
        N_("Windows is fast; RapidOCR reads small text better but is slower."), process="tutti",
        env=("OCR_ENGINE",), choices=("windows", "rapidocr"), choice_names=("Windows", "RapidOCR"))

    add("smart.classifier", "si_no", True, N_("Understand screen reader commands said in your own words"),
        "intelligenti", N_('"Which window am I in?" becomes Grillo+T without going through the model. When '
                           "in doubt the sentence goes to the assistant. When off, only the exact sentences "
                           'work ("read the title").'))
    add("smart.local_choice", "si_no", True, N_("Choose the control to click locally, on the PC"), "intelligenti",
        N_("When the assistant describes a control in words and only one has those words, Grillo chooses it at "
           "once, without asking the model. When in doubt the model decides."), env=("GRILLO_LOCAL_CHOICE", "GRILLO_SCELTA_LOCALE"))
    add("smart.reader_context", "si_no", False, N_("Share the screen reader's context with the assistant"),
        "intelligenti", N_("The reader_context tool: window, focus and page headings taken from the screen "
                           "reader. Off by default: on the test suite the model used it in 4 tasks out of 30 "
                           "without saving screen readings, and it costs 115 tokens for each question "
                           "(tools/bench_unified.py, 2026-11-18)."), advanced=True)
    # 0.85 like route.THRESHOLD, the value measured with tools/bench_route.py (45 paraphrases out of 55, 0 false).
    add("smart.command_threshold", "decimale", 0.85, N_("Spoken command threshold"), "intelligenti",
        N_("How much a sentence must resemble a screen reader command to become one: the higher, the more "
           "sentences go to the assistant."), minimum=0.80, maximum=0.99, advanced=True)

    # --- Security and privacy -------------------------------------------------------------------
    add("security.confirm_timeout", "intero", 30, N_("Confirmation wait (seconds)"), "sicurezza",
        N_("How long Grillo waits for your yes before cancelling a risky action. Confirmations cannot be "
           "turned off."), minimum=10, maximum=120)
    add("security.powershell", "si_no", True, N_("Allow PowerShell commands"), "sicurezza",
        N_("When off, the assistant cannot run PowerShell commands, not even with a confirmation."))
    add("security.app_memory", "si_no", True, N_("Remember app layouts"), "sicurezza",
        N_("The assistant notes the screens and the actions that worked in memoria\\ to be faster the next "
           "time."))
    add("security.history", "si_no", False, N_("Save the conversation history"), "sicurezza",
        N_("When on, questions and answers stay even after Grillo closes, in the settings folder. When off, "
           "the history is there only while Grillo is open."), process="interfaccia", immediately=True)

    add("security.log_texts", "si_no", False, N_("Write the texts in the logs"), "sicurezza",
        N_("When off, the logs say how long a text is, not what it says. Turn it on only to look for a fault: the "
           "logs then keep what you say and type, what Grillo reads to you and the answers. The Grillo report "
           "includes the logs."), advanced=True)

    # --- Appearance -----------------------------------------------------------------------------
    add("appearance.overlay", "si_no", False, N_("Show the glass overlay"), "aspetto",
        N_("The panel at the bottom right with the state of the assistant, the microphone and the "
           "confirmations. It is for those who see the screen; it also opens from the Grillo menu."),
        process="interfaccia", immediately=True)
    add("appearance.theme", "testo", "system", N_("Overlay theme"), "aspetto", process="interfaccia",
        env=("GRILLO_OVERLAY_THEME", "GRILLO_OVERLAY_TEMA"), choices=("system", "light", "dark"),
        choice_names=(N_("Same as Windows"), N_("Light"), N_("Dark")))

    # --- Tab -----------------------------------------------------------------------------------
    add("board.port", "testo", "auto", N_("Board port"), "scheda",
        N_("auto finds it by itself, off turns it off, or a port like COM7."), env=("SERIAL_PORT",),
        data_format=r"auto|off|COM\d{1,3}", normalize=_convert)

    return {i.key: i for i in s}


SCHEMA = _schema()
_BY_VARIABLE = {name: i for i in SCHEMA.values() for name in i.env}


# --- Windows Credential Manager ------------------------------------------------------------

# The keys of Grillo 0.1.x keep their credential target forever, «Grillo:<old setting key>» (for example
# «Grillo:servizi.openai.chiave»): a rollback finds them, and clearing a key in this version clears the
# only copy (docs/compat-contracts.md, decision 2). Secrets added later get their English key as target.
CREDENTIAL_TARGETS = {new: old for old, new in migrate.SETTING_ALIASES.items()
                      if new.endswith(".key") or new == "decider.typesafe_key"}


class Credentials:
    """The keys as Windows "generic credentials", one per setting, for this user only
    on this PC (they do not follow the network profile). On macOS the same names in the login Keychain
    (MacCredentials); elsewhere there is nowhere to keep them: only the environment and the .env give keys."""

    def __new__(cls, *args, **kwargs):
        if cls is Credentials and sys.platform == "darwin":
            return super().__new__(MacCredentials)
        return super().__new__(cls)

    def __init__(self, prefix: str = "Grillo:"):
        self.prefix = prefix

    def _name(self, key: str) -> str:
        return self.prefix + CREDENTIAL_TARGETS.get(key, key)

    def read(self, key: str) -> str:
        if sys.platform != "win32":
            return ""
        import pywintypes
        import win32cred

        try:
            c = win32cred.CredRead(self._name(key), win32cred.CRED_TYPE_GENERIC, 0)
        except pywintypes.error as e:
            if e.winerror != 1168:  # ERROR_NOT_FOUND
                log.warning("Cannot read %s from the credentials: %s", self._name(key), e.strerror)
            return ""
        blob = c.get("CredentialBlob") or b""
        return blob.decode("utf-16-le") if isinstance(blob, bytes) else str(blob)

    def write(self, key: str, value: str) -> None:
        import win32cred

        if not value:
            self.delete(key)
            return
        label = SCHEMA[key].label_text() if key in SCHEMA else key
        win32cred.CredWrite({"Type": win32cred.CRED_TYPE_GENERIC, "TargetName": self._name(key),
                             "UserName": "Grillo", "CredentialBlob": value, "Comment": f"Grillo: {label}",
                             "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE}, 0)

    def delete(self, key: str) -> None:
        import pywintypes
        import win32cred

        try:
            win32cred.CredDelete(self._name(key), win32cred.CRED_TYPE_GENERIC, 0)
        except pywintypes.error as e:
            if e.winerror != 1168:
                raise


class MacCredentials(Credentials):
    """The keys in the user's login Keychain, as generic passwords: the service is the same name as on Windows
    («Grillo:services.openai.key»), the account "Grillo". Keychain Access shows them; only this user reads them."""

    _ACCOUNT = "Grillo"

    def _query(self, key: str) -> dict:
        import Security as S

        return {S.kSecClass: S.kSecClassGenericPassword, S.kSecAttrService: self._name(key),
                S.kSecAttrAccount: self._ACCOUNT}

    def read(self, key: str) -> str:
        import Security as S

        query = {**self._query(key), S.kSecReturnData: True, S.kSecMatchLimit: S.kSecMatchLimitOne}
        status, data = S.SecItemCopyMatching(query, None)
        if status == S.errSecItemNotFound:
            return ""
        if status != 0 or data is None:
            log.warning("Cannot read %s from the Keychain: error %s", self._name(key), status)
            return ""
        return bytes(data).decode("utf-8")

    def write(self, key: str, value: str) -> None:
        import Security as S

        if not value:
            self.delete(key)
            return
        data = value.encode("utf-8")
        status = S.SecItemUpdate(self._query(key), {S.kSecValueData: data})
        if status == S.errSecItemNotFound:
            label = SCHEMA[key].label_text() if key in SCHEMA else key
            status, __ = S.SecItemAdd({**self._query(key), S.kSecValueData: data,
                                       S.kSecAttrLabel: f"Grillo: {label}"}, None)
        if status != 0:
            raise OSError(_("the Keychain did not save {name} (error {status})").format(name=self._name(key), status=status))

    def delete(self, key: str) -> None:
        import Security as S

        status = S.SecItemDelete(self._query(key))
        if status not in (0, S.errSecItemNotFound):
            raise OSError(_("the Keychain did not delete {name} (error {status})").format(name=self._name(key), status=status))


# --- The settings -------------------------------------------------------------------------

class Settings:
    def __init__(self, user_file: Path | None, policy_files: list[Path],
                 environment: Mapping[str, str] | None = None, credentials: Credentials | None = None,
                 machine: tuple[Path, ...] | list[Path] = (), fixed: Mapping[str, Any] | None = None):
        """policies_files: from weakest to strongest (the package, then the machine). machine: those of them that
        are read by handle, only if an administrator put them there (read_machine_policies). fixed: the values
        in place of the user's file (the copy on the secure desktop), which then is not there: nothing is saved."""
        self.fixed = None if fixed is None else dict(fixed)
        self.user_file = None if fixed is not None else user_file
        self.policy_files = list(policy_files)
        self.machine_files = set(machine)
        self.environment = os.environ if environment is None else environment
        self.credentials = credentials or Credentials()
        self.problems: dict[str, str] = {}   # key (or "_file", "_criteri") -> what is wrong
        self.note: list[str] = []            # things to write in the journal when there is one (in English, like the journal)
        self._lock = threading.RLock()
        self._user: dict[str, Any] = {}    # as they are in the file: checked at every read
        self._other: dict[str, Any] = {}     # the rest of the file (the import), not to be lost
        self._defaults: dict[str, Any] = {}
        self._locked: dict[str, Any] = {}
        self._spoken_texts: set = set()
        self.reload()

    # --- reading ------------------------------------------------------------------------------

    def value(self, key: str) -> Any:
        return self._resolve(key)[0]

    def origin(self, key: str) -> str:
        """Where the value comes from: one of ORIGINS."""
        return self._resolve(key)[1]

    def locked(self, key: str) -> bool:
        return key in self._locked and SCHEMA[key].kind != "segreto"

    def raw_user(self, key: str) -> Any:
        """The value as written in the user's file, also for a key that is no longer in the schema."""
        with self._lock:
            return self._user.get(key)

    def user_keys(self) -> list[str]:
        with self._lock:
            return list(self._user)

    def forget(self, key: str) -> None:
        """Removes a key from the user's file, also one that is no longer in the schema (migrations)."""
        with self._lock:
            if self._user.pop(key, None) is not None:
                self._save()
        self.problems.pop(key, None)

    def all_ones(self) -> dict[str, Any]:
        return {k: self.value(k) for k in SCHEMA}

    def _resolve(self, key: str) -> tuple[Any, str]:
        spec = SCHEMA[key]
        if spec.kind == "segreto":
            for name in spec.env:
                if (v := str(self.environment.get(name) or "").strip()):
                    return v, "ambiente"
            v = self.credentials.read(key)
            return (v, "credenziali") if v else ("", "manca")
        with self._lock:
            levels = [("bloccata", self._locked.get(key))]
            levels += [("ambiente", self.environment.get(name)) for name in spec.env]
            levels += [("utente", self._user.get(key)), ("criteri", self._defaults.get(key))]
        for origin, raw in levels:
            # An empty variable (KEY= in the .env) counts as not set.
            if raw is None or (isinstance(raw, str) and not raw.strip() and origin == "ambiente"):
                continue
            try:
                v, notice = spec.convert(raw)
            except ValueError as e:
                self._problem(key, origin, str(e))
                continue
            if notice:
                self._problem(key, origin, notice)
            if key in _NAMES_ONLY and not _plain_name(v) and _has_ui_access():
                # With uiAccess the core must not load a model from a folder chosen by the user.
                self._problem(key, origin, _("a name is needed, not a path: ignored in this mode"))
                continue
            return v, origin
        return spec.default, "predefinita"

    def _problem(self, key: str, origin: str, text: str) -> None:
        where = {"bloccata": _("in the locked policies"),
                "ambiente": _("in the environment variables (or in the .env)"),
                "utente": _("in the user's file"), "criteri": _("in the default policies")}[origin]
        self.problems[key] = _("{label} ({key}) {where}: {problem}").format(
            label=SCHEMA[key].label_text(), key=key, where=where, problem=text)
        if (key, origin, text) not in self._spoken_texts:
            self._spoken_texts.add((key, origin, text))
            log.warning("Setting %s (from %s): %s", key, origin, text)

    # --- writing (the interface, the import) ----------------------------------------------------

    def set(self, key: str, value: Any) -> Any:
        """Writes to the user's file (the keys to the credentials) and returns the value as it was
        saved. ValueError if it is not acceptable, Locked if the policies fix it."""
        spec = SCHEMA[key]
        if spec.kind == "segreto":
            self.credentials.write(key, str(value or "").strip())
            return ""
        if self.locked(key):
            raise Locked(_("{label}: set by the IT policies").format(label=spec.label_text()))
        v, __ = spec.convert(value)
        with self._lock:
            self._reread_user()
            self._user[key] = v
            self._save()
        self.problems.pop(key, None)
        return v

    def reset(self, key: str) -> None:
        """Goes back to the default (of the policies or the schema)."""
        if SCHEMA[key].kind == "segreto":
            self.credentials.delete(key)
            return
        with self._lock:
            self._reread_user()
            if self._user.pop(key, None) is not None:
                self._save()
        self.problems.pop(key, None)

    def _reread_user(self) -> None:
        """Before saving: the file as it is now. The other process (the reader or the interface) may have
        changed it, and what it wrote must not be rewritten with the old value."""
        if self.user_file is None:
            return
        try:
            with open(self.user_file, "rb"):
                pass
        except FileNotFoundError:
            pass
        except OSError as e:
            # It does not open now (is the other process replacing it?): better what is known than an empty file.
            log.warning("Settings file not read again before saving (%s)", e)
            return
        self._user, self._other = self._read_user()

    def _save(self) -> None:
        if self.user_file is None:
            raise RuntimeError("No user file: the settings cannot be saved")  # never said
        data = {"version": VERSION, **self._other, "values": dict(sorted(self._user.items()))}
        self.user_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.user_file.with_name(self.user_file.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.user_file)  # whoever reads finds the old file or the new one, never half

    # --- file ---------------------------------------------------------------------------------

    def reload(self) -> None:
        with self._lock:
            self.problems.clear()
            self._spoken_texts.clear()
            self._user, self._other = self._read_user()
            self._defaults, self._locked = {}, {}
            # The last one wins. At the same level (the same folder) there can be policies.json and criteri.json
            # together: both count, and where they say different things criteri.json wins, which comes later (the file
            # the administrator already had). So a new policies.json, even an empty one, never removes a lock.
            level: dict[tuple[Path, str, str], tuple[Path, Any]] = {}
            for f in self.policy_files:
                defaults, locked_ones = self._read_policies(f)
                for part, values in (("defaults", defaults), ("locked", locked_ones)):
                    for k, v in values.items():
                        before = level.get((f.parent, part, k))
                        if before is not None and before[0] != f and before[1] != v:
                            self.problems["_criteri"] = _("{file} and {other} set {key} differently: {file} "
                                                          "counts").format(file=f, other=before[0], key=k)
                            log.warning("Policies: %s and %s set %s differently: %s counts", f, before[0], k, f)
                        level[(f.parent, part, k)] = (f, v)
                self._defaults.update(defaults)
                self._locked.update(locked_ones)

    def _read_json(self, f: Path, what: str) -> dict | None:
        try:
            if what == "criteri" and f in self.machine_files:
                content, now = machine_policies(f)
                if content is None:
                    _write_copy(f.name, None)  # not there: no policies, and no copy of them any more
                    return None
                data = json.loads(content.decode("utf-8-sig"))
                if now and isinstance(data, dict):
                    _write_copy(f.name, content)  # only a valid one becomes the last good copy
            else:
                data = json.loads(f.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return None
        except Untrusted as e:
            self.problems["_criteri"] = _("{file} ignored: {reason}").format(file=f, reason=e.text())
            if str(e) not in _untrusted_logged:
                _untrusted_logged.add(str(e))
                log.warning("Machine policies %s ignored: %s", f, e)
            return None
        except (OSError, ValueError) as e:
            self.problems["_" + what] = _("{file} cannot be read ({kind}: {error})").format(
                file=f, kind=type(e).__name__, error=e)
            log.warning("%s cannot be read (%s: %s)", f, type(e).__name__, e)
            if isinstance(e, ValueError) and what == "file":
                # Damaged: it is set aside (not lost) and we start again from the defaults.
                broken = f.with_name(f"{f.name}.damaged-{time.strftime('%Y%m%d-%H%M%S')}")
                try:
                    os.replace(f, broken)
                    self.note.append(f"The settings file was damaged: moved to {broken}")
                except OSError:
                    pass
            return None
        if not isinstance(data, dict):
            self.problems["_" + what] = _("{file}: not a JSON object").format(file=f)
            return None
        return data

    def _read_user(self) -> tuple[dict, dict]:
        if self.fixed is not None:
            return dict(self.fixed), {}
        if self.user_file is None:
            return {}, {}
        # Either format: the new one, or impostazioni.json of 0.1.x named by GRILLO_SETTINGS (old keys and
        # values are read with the new names, and the next save writes the new format).
        data = migrate.translate_settings_file(self._read_json(self.user_file, "file") or {})
        values = data.pop("values", None)
        data.pop("version", None)
        if values is None:
            values = {}
        if not isinstance(values, dict):
            self.problems["_file"] = _('{file}: "{part}" is not an object').format(file=self.user_file, part="values")
            values = {}
        for k in list(values):
            if k in SCHEMA and SCHEMA[k].kind == "segreto":
                self.problems[k] = _("{key}: keys do not go in the file, I ignored it (use the credentials)").format(
                    key=k)
                del values[k]
            elif k not in SCHEMA:
                log.info("Unknown setting in the user's file, left as it is: %s", k)
        return values, data

    def _read_policies(self, f: Path) -> tuple[dict, dict]:
        # Italian and English sections and keys, forever: one policies file may serve PCs with Grillo 0.1.x,
        # which reads only the Italian names (docs/compat-contracts.md, section 8).
        data = self._read_json(f, "criteri") or {}
        parts = []
        for part, values in zip(("defaults", "locked"), migrate.policy_sections(data)):
            if not isinstance(values, dict):
                self.problems["_criteri"] = _('{file}: "{part}" is not an object').format(file=f, part=part)
                values = {}
            good = {}
            for k, v in values.items():
                if k not in SCHEMA:
                    self.problems["_criteri"] = _('{file}: unknown setting "{key}"').format(file=f, key=k)
                elif SCHEMA[k].kind == "segreto":
                    self.problems["_criteri"] = _('{file}: keys do not go in the policies ("{key}")').format(
                        file=f, key=k)
                else:
                    good[k] = v
            parts.append(good)
        return parts[0], parts[1]

    # --- importing the .env ---------------------------------------------------------------------

    def to_import(self, env: Path) -> bool:
        """The .env has never been imported, or has changed since the last time."""
        done = self._other.get("imported") or {}
        return done.get("fingerprint") not in _fingerprints(env)

    def import_env(self, env: Path, overwrite: bool = False) -> dict[str, list[str]]:
        """The .env values into the user's file, the keys into the credentials (reread to
        check). The variables that Grillo no longer uses (for example RIZZO_URL) are ignored.
        Only what the user has not set: a setting already in the user's file, or a key already in the
        credentials, stays as it is (the package .env of an update must not undo the user's choices);
        overwrite=True (--import-env, asked by hand) replaces them. An empty variable is not imported."""
        from dotenv import dotenv_values

        outcome: dict[str, list[str]] = {"importate": [], "chiavi": [], "ignorate": [], "scartate": [],
                                         "tenute": []}
        # What the user has, as it was before the import: a setting the import writes can still take the
        # value of another name of the same setting further on (READER_VOICE and LETTORE_VOCE), as before.
        with self._lock:
            users = set(self._user)
        written: set[str] = set()
        for name, raw in dotenv_values(env).items():
            if raw is None or not raw.strip():
                continue
            spec = _BY_VARIABLE.get(name)
            if spec is None:
                outcome["ignorate"].append(name)
            elif not overwrite and spec.key not in written and (
                    spec.key in users or (spec.kind == "segreto" and self.credentials.read(spec.key))):
                outcome["tenute"].append(name)
            elif spec.kind == "segreto":
                self.credentials.write(spec.key, raw.strip())
                if self.credentials.read(spec.key) != raw.strip():
                    raise RuntimeError(f"The key {name} cannot be read back from the credentials")
                written.add(spec.key)
                outcome["chiavi"].append(name)
            else:
                try:
                    v, __ = spec.convert(raw)
                except ValueError as e:
                    outcome["scartate"].append(f"{name}: {e}")
                    continue
                with self._lock:
                    self._user[spec.key] = v
                written.add(spec.key)
                outcome["importate"].append(name)
        with self._lock:
            self._other["imported"] = {"from": str(env), "fingerprint": _fingerprint(env),
                                       "when": time.strftime("%Y-%m-%d %H:%M:%S"),
                                       "ignored": outcome["ignorate"]}
            self._save()
        return outcome


def import_values(data: Any) -> dict:
    """The values of an exported settings file, written by this version («values») or by 0.1.x («valori»,
    Italian keys and values): always with the new names. ValueError if it is not a settings file."""
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    values = migrate.translate_settings_file(data)["values"]
    if values is None:
        return {}
    if not isinstance(values, dict):
        raise ValueError('"values" is not an object')
    return values


def new_addresses(values: dict, current: Callable[[str], Any]) -> list[tuple[str, str, str]]:
    """(key, label, address) of the addresses of services that values would change: what is said to the assistant goes
    there, and the saved keys too."""
    found = []
    for key, value in values.items():
        spec, address = SCHEMA.get(key), str(value or "").strip()
        if spec and key.endswith((".url", "_url")) and address and address != str(current(key) or "").strip():
            found.append((key, spec.label_text(), address))
    return found


def loosened(values: dict, current: Callable[[str], Any]) -> list[tuple[str, str]]:
    """(key, label) of the security switches that values would turn on."""
    found = []
    for key, value in values.items():
        spec = SCHEMA.get(key)
        if spec and spec.category == "sicurezza" and spec.kind == "si_no" and not current(key):
            try:
                on = spec.convert(value)[0]
            except ValueError:
                continue
            if on:
                found.append((key, spec.label_text()))
    return found


def in_the_clear(address: str) -> bool:
    """An http:// address that is not on this PC: whoever is on the network can read what goes there."""
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(address.strip())
        return parts.scheme.lower() != "https" and parts.hostname not in ("localhost", "127.0.0.1", "::1")
    except ValueError:
        return True


def _fingerprint(f: Path) -> str:
    import hashlib  # loads OpenSSL (10 ms): only when needed

    try:
        return hashlib.sha256(f.read_bytes()).hexdigest()
    except OSError:
        return ""


def _fingerprints(f: Path) -> set[str]:
    """The recorded fingerprint of a .env still matches if only its line endings changed (git or an unzip
    tool may turn LF into CRLF): the raw one (what 0.1.15 stored) and the LF and CRLF forms of the same text."""
    import hashlib

    try:
        raw = f.read_bytes()
    except OSError:
        return {""}
    lf = raw.replace(b"\r\n", b"\n")
    return {hashlib.sha256(b).hexdigest() for b in (raw, lf, lf.replace(b"\n", b"\r\n"))}


def _file(variables: tuple[str, ...], normal: Path) -> Path | None:
    """The file named by the first variable that is set (the English name, then the one of 0.1.x);
    «none» or «nessuno»: no file."""
    for variable in variables:
        v = os.environ.get(variable, "").strip()
        if v:
            return None if v.lower() in ("none", "nessuno") else Path(v)
    return normal


def policies_files(folder: Path) -> list[Path]:
    """The policies files of one level: policies.json and criteri.json of 0.1.x, both when both are there,
    criteri.json last so that it wins where they disagree (docs/compat-contracts.md, 8.1). A standard user can
    create a file in %PROGRAMDATA%\\Grillo: a new policies.json must never hide the admin's criteri.json.
    With neither, policies.json (missing: no policies)."""
    files = [f for f in (folder / migrate.POLICIES_FILE, folder / migrate.OLD_POLICIES_FILE) if f.exists()]
    return files or [folder / migrate.POLICIES_FILE]


# The machine policies are trusted only if an administrator put them there (the same rule as the installer,
# installatore/sistema.ps1 LeggiCriteri). On Windows, by handle, from the check to the read: the folder
# %PROGRAMDATA%\Grillo is opened (never through a reparse point) and kept open, so nobody can rename or replace it,
# and checked: owned by SYSTEM or the Administrators, nobody else may replace what is in it. Then the file is opened
# in it (read sharing only: nobody writes it meanwhile) and checked on the same handle: plain, one name, owned by
# them, nobody else may change it, at most 1 MB; and its content is read from that handle. A standard user can make
# that folder when it is not there (ProgramData lets him), with a policies file of his own: it does not count.
# A file that is not there means no machine policies, and that comes only from the open itself.
_WINDOWS = sys.platform == "win32"
_ADMIN_OWNERS = ("S-1-5-18", "S-1-5-32-544")
_REPARSE, _DIRECTORY = 0x400, 0x10
# The rights of sistema.ps1: $Scrittura (change the file) and $Sostituzione (replace an entry of the folder).
_FILE_RIGHTS = 0x000D0156 | 0x10000000 | 0x40000000
_FOLDER_RIGHTS = 0x000D0040 | 0x10000000
_MAX_POLICIES = 1 << 20
_untrusted_logged: set[str] = set()


class Untrusted(Exception):
    """The machine policies file is there but an administrator did not (only) put it there: the reason, as an N_()
    message with its values. str() gives it in English, for the log; text() in Grillo's language."""

    def __init__(self, message: str, **values):
        super().__init__(message.format(**values))
        self.message, self.values = message, values

    def text(self) -> str:
        return _(self.message).format(**{k: v.text() if isinstance(v, Untrusted) else v
                                         for k, v in self.values.items()})


class Busy(Untrusted):
    """The folder or the file is held open by someone who lets nobody else read it (a sharing violation)."""


# How long a sharing violation is waited out; then the user's last good copy of the machine policies counts.
_BUSY_SECONDS = 3.0


def _win_open(path: Path, directory: bool):
    """A handle of path itself (a reparse point is opened, never followed), or None if it is not there."""
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                wintypes.DWORD, wintypes.HANDLE]
    READ_CONTROL, FILE_READ_ATTRIBUTES, GENERIC_READ = 0x00020000, 0x80, 0x80000000
    FILE_SHARE_READ, FILE_SHARE_WRITE, OPEN_EXISTING = 0x1, 0x2, 3
    OPEN_REPARSE_POINT, BACKUP_SEMANTICS = 0x00200000, 0x02000000
    SQOS_IDENTIFICATION = 0x00100000 | 0x00010000
    if directory:  # no FILE_SHARE_DELETE: while it is open, nobody renames or deletes the folder
        handle = k32.CreateFileW(str(path), READ_CONTROL | FILE_READ_ATTRIBUTES, FILE_SHARE_READ | FILE_SHARE_WRITE,
                                 None, OPEN_EXISTING, OPEN_REPARSE_POINT | BACKUP_SEMANTICS, None)
    else:
        handle = k32.CreateFileW(str(path), GENERIC_READ | READ_CONTROL, FILE_SHARE_READ, None, OPEN_EXISTING,
                                 OPEN_REPARSE_POINT | SQOS_IDENTIFICATION, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        error = ctypes.get_last_error()
        if error in (2, 3):  # ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND
            return None
        if error in (32, 33):  # ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION
            raise Busy(N_("{path} is held open by another program"), path=path)
        raise Untrusted(N_("{path} cannot be opened (Windows error {error})"), path=path, error=error)
    return handle


def _win_info(handle) -> tuple[int, int, int]:
    """(attributes, number of names, size) of the open handle."""
    import ctypes
    from ctypes import wintypes

    class Info(ctypes.Structure):
        _fields_ = [("attributes", wintypes.DWORD), ("created", wintypes.FILETIME), ("accessed", wintypes.FILETIME),
                    ("written", wintypes.FILETIME), ("volume", wintypes.DWORD), ("size_high", wintypes.DWORD),
                    ("size_low", wintypes.DWORD), ("links", wintypes.DWORD), ("index_high", wintypes.DWORD),
                    ("index_low", wintypes.DWORD)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.POINTER(Info)]
    info = Info()
    if not k32.GetFileInformationByHandle(handle, ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    return info.attributes, info.links, (info.size_high << 32) | info.size_low


def _win_security(handle) -> tuple[str, list[tuple[int, int, int, str]] | None]:
    """(owner SID, [(ACE type, flags, mask, SID)] of the DACL, None for no DACL) of the open handle."""
    import win32security

    sd = win32security.GetSecurityInfo(int(handle), win32security.SE_FILE_OBJECT,
                                       win32security.OWNER_SECURITY_INFORMATION
                                       | win32security.DACL_SECURITY_INFORMATION)
    owner = win32security.ConvertSidToStringSid(sd.GetSecurityDescriptorOwner())
    dacl = sd.GetSecurityDescriptorDacl()
    if dacl is None:
        return owner, None
    aces = []
    for i in range(dacl.GetAceCount()):
        ace = dacl.GetAce(i)
        (kind, flags), mask = ace[0], ace[1]
        sid = ace[-1]
        aces.append((kind, flags, mask, win32security.ConvertSidToStringSid(sid) if kind in (0, 1) else ""))
    return owner, aces


def _win_read(handle, size: int) -> bytes:
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.ReadFile.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                             wintypes.LPVOID]
    buffer = ctypes.create_string_buffer(size + 1)
    data = b""
    while len(data) <= size:
        read = wintypes.DWORD()
        if not k32.ReadFile(handle, ctypes.byref(buffer), size + 1 - len(data), ctypes.byref(read), None):
            error = ctypes.get_last_error()
            if error in (32, 33):  # a byte range locked by someone else (LockFileEx): busy, as an exclusive open
                raise Busy(N_("the content of the file is locked by another program (Windows error {error})"),
                           error=error)
            raise ctypes.WinError(error)
        if not read.value:
            break
        data += buffer.raw[:read.value]
    return data


def _win_close(handle) -> None:
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32")
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle(handle)


def _check(handle, path: Path, directory: bool) -> None:
    """Untrusted if the open entry is not what an administrator alone put there."""
    attributes, links, size = _win_info(handle)
    if attributes & _REPARSE:
        raise Untrusted(N_("{path} is a link"), path=path)
    if bool(attributes & _DIRECTORY) != directory:
        raise Untrusted(N_("{path} is not a folder") if directory else N_("{path} is not a file"), path=path)
    if not directory and links != 1:
        raise Untrusted(N_("{path} has more than one name"), path=path)
    if not directory and size > _MAX_POLICIES:
        raise Untrusted(N_("{path} is too big"), path=path)
    owner, aces = _win_security(handle)
    if owner not in _ADMIN_OWNERS:
        raise Untrusted(N_("{path} belongs to {owner}, not to SYSTEM or the Administrators"), path=path, owner=owner)
    if aces is None:
        raise Untrusted(N_("{path} has no access list: anyone can change it"), path=path)
    rights = _FOLDER_RIGHTS if directory else _FILE_RIGHTS
    for kind, flags, mask, sid in aces:
        if kind == 1 or flags & 0x08:  # a deny ACE, or one only inherited by what is inside
            continue
        if kind != 0:
            raise Untrusted(N_("{path} has an access rule that cannot be checked (type {kind})"), path=path, kind=kind)
        if mask & rights and sid not in _ADMIN_OWNERS:
            raise Untrusted(N_("{sid} can replace what is in {path}") if directory else N_("{sid} can change {path}"),
                            sid=sid, path=path)


# After a Busy, the other reads of this process (the other name, the next opening of the settings) try only once,
# without waiting, for this long: a user holding the file makes Grillo wait 3 seconds once, not at every reload.
_BUSY_MEMORY = 10.0
_busy_until = 0.0
_busy_file: Path | None = None  # the one that was busy: it ends the memory when it reads again
# The reader left behind on a file that did not answer: while it is still stuck, no other one is started (each would
# hold the folder open), and the file is Busy at once.
_stuck: dict[Path, threading.Thread] = {}


def read_machine_policies(file: Path) -> bytes | None:
    """The content of a machine policies file (Windows), None if it is not there; Untrusted if it does not count,
    Busy if it is still held by someone else after _BUSY_SECONDS (or at once, after a recent Busy). The open and the
    read run in a thread of their own: an open that does not answer (an opportunistic lock of someone else) is Busy
    when the time is up, and the thread is left behind; it closes its handles when the call returns."""
    global _busy_until, _busy_file
    left = _stuck.get(file)
    if left is not None and left.is_alive():
        _busy_until, _busy_file = time.monotonic() + _BUSY_MEMORY, file
        raise Busy(N_("{path} does not answer (held by another program)"), path=file)
    _stuck.pop(file, None)
    seconds = 0.0 if time.monotonic() < _busy_until else _BUSY_SECONDS
    result: dict[str, Any] = {}

    def work() -> None:
        end = time.monotonic() + seconds
        while True:
            try:
                result["value"] = _read_machine_policies_once(file)
                return
            except Busy as e:
                if time.monotonic() >= end:
                    result["error"] = e
                    return
                time.sleep(0.1)
            except BaseException as e:
                result["error"] = e
                return

    thread = threading.Thread(target=work, name="grillo-machine-policies", daemon=True)
    thread.start()
    thread.join(max(seconds + 0.5, 1.5))  # without the wait for a lock, a file that is not held still gets 1.5 s
    if thread.is_alive():
        _stuck[file] = thread
        _busy_until, _busy_file = time.monotonic() + _BUSY_MEMORY, file
        raise Busy(N_("{path} does not answer (held by another program)"), path=file)
    error = result.get("error")
    if isinstance(error, Busy):
        _busy_until, _busy_file = time.monotonic() + _BUSY_MEMORY, file
    if error is not None:
        raise error
    if file == _busy_file:
        _busy_until, _busy_file = 0.0, None
    return result.get("value")


def _read_machine_policies_once(file: Path) -> bytes | None:
    folder = _win_open(file.parent, directory=True)
    if folder is None:
        return None
    try:
        _check(folder, file.parent, directory=True)
        handle = _win_open(file, directory=False)  # the folder stays open: its content cannot be replaced
        if handle is None:
            return None
        try:
            _check(handle, file, directory=False)
            return _win_read(handle, _MAX_POLICIES)
        finally:
            _win_close(handle)
    except Untrusted:
        raise
    except Exception as e:
        raise Untrusted(N_("{path} cannot be checked ({error})"), path=file,
                        error=f"{type(e).__name__}: {e}") from None
    finally:
        _win_close(folder)


# The last machine policies read by handle, in the user's own profile: a standard user who holds the IT's file open
# (sharing 0) does not make the other users' Grillo lose them. Another user cannot write in this profile; the user
# himself can, but the policies are not a boundary against him (docs/installer.md). Used only when the file is held
# open: a file that is not there means no machine policies, so policies the IT removes are gone.
def _machine_copy() -> Path:
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local) / "Grillo" / "criteri-macchina.json"


def _read_copy() -> dict[str, str]:
    try:
        data = json.loads(_machine_copy().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}


def _write_copy(name: str, content: bytes | None) -> None:
    """The copy of one machine policies file brought up to date (None: the file is not there, its copy goes)."""
    copies = _read_copy()
    try:
        text = None if content is None else content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = None
    if copies.get(name) == text:
        return
    if text is None:
        copies.pop(name, None)
    else:
        copies[name] = text
    target = _machine_copy()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f"{target.name}.tmp-{uuid.uuid4().hex}")
        try:
            temporary.write_text(json.dumps(copies, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
    except OSError as e:
        log.info("The copy of the machine policies cannot be written (%s: %s)", type(e).__name__, e)


def machine_policies(file: Path) -> tuple[bytes | None, bool]:
    """read_machine_policies, with the user's last good copy when the file is held by someone else: (content,
    whether it was read now). The caller saves the copy (_write_copy) once the content is valid JSON."""
    try:
        content = read_machine_policies(file)
    except Busy as e:
        copy = _read_copy().get(file.name)
        if copy is None:
            raise Busy(N_("{reason}, and this profile has no copy of it"), reason=e) from None
        reason = f"{e}: the last copy read is used"
        if reason not in _untrusted_logged:
            _untrusted_logged.add(reason)
            log.warning("Machine policies %s", reason)
        return copy.encode("utf-8"), False
    return content, True


def _migrate_history(spec: Settings) -> list[str]:
    """cronologia.jsonl of 0.1.x: copied only if the history is on now (security.history, with the policies)."""
    if spec.user_file is None:
        return []
    try:
        return migrate.migrate_history(spec.user_file.parent, bool(spec.value("security.history")))
    except Exception as e:
        return [f"Migration of the history failed ({type(e).__name__}: {e})"]


def _open(credentials: Credentials | None = None) -> Settings:
    if secure_mode.ACTIVE:
        return _open_secure(credentials)
    # On the Mac the user's and the machine's Application Support, when the variables do not say otherwise (tests).
    mac = sys.platform == "darwin"
    appdata = Path(os.environ.get("APPDATA") or (Path.home() / "Library" / "Application Support" if mac
                                                 else Path.home() / "AppData" / "Roaming"))
    programdata = Path(os.environ.get("PROGRAMDATA") or ("/Library/Application Support" if mac else r"C:\ProgramData"))
    user = _file(("GRILLO_SETTINGS", "GRILLO_IMPOSTAZIONI"), appdata / "Grillo" / migrate.SETTINGS_FILE)
    machine_default = programdata / "Grillo" / migrate.POLICIES_FILE
    machine = _file(("GRILLO_POLICIES", "GRILLO_CRITERI"), machine_default)
    if machine != machine_default:
        machine_files = [machine] if machine else []
    elif _WINDOWS:  # both names, each read by handle (missing: nothing); never chosen by a check of the path
        machine_files = [machine_default.parent / migrate.POLICIES_FILE, machine_default.parent / migrate.OLD_POLICIES_FILE]
    else:
        machine_files = policies_files(machine_default.parent)
    policies = policies_files(ROOT) + machine_files
    notes: list[str] = []
    if user is not None:
        # The files of Grillo 0.1.x, copied once with the new names (the old ones stay, for a rollback).
        try:
            notes = migrate.migrate_user_dir(user.parent, settings=user.name == migrate.SETTINGS_FILE)
        except Exception as e:
            notes = [f"Migration of the user files failed ({type(e).__name__}: {e})"]
    env = ROOT / ".env"
    if DEVELOPMENT or user is None or not env.exists():
        if env.exists():
            from dotenv import load_dotenv

            load_dotenv(env)  # as before: does not replace the variables already set
        spec = Settings(user, policies, credentials=credentials, machine=machine_files if _WINDOWS and
                        machine == machine_default else ())
        spec.note[:0] = notes + _migrate_history(spec)
        return spec
    spec = Settings(user, policies, credentials=credentials, machine=machine_files if _WINDOWS and
                    machine == machine_default else ())
    spec.note[:0] = notes + _migrate_history(spec)
    if spec.to_import(env):
        try:
            outcome = spec.import_env(env)
            spec.note.append(f"Imported {env}: {len(outcome['importate'])} settings, "
                            f"{len(outcome['chiavi'])} keys in the Windows credentials"
                            + (f"; kept the user's {', '.join(outcome['tenute'])}" if outcome["tenute"] else "")
                            + (f"; ignored {', '.join(outcome['ignorate'])}" if outcome["ignorate"] else "")
                            + (f"; discarded {'; '.join(outcome['scartate'])}" if outcome["scartate"] else ""))
        except Exception as e:
            # Better to start as before than not to start: for this time the .env counts.
            from dotenv import load_dotenv

            load_dotenv(env)
            spec.note.append(f"Import of {env} failed ({type(e).__name__}: {e}): using the .env")
    return spec


def _open_secure(credentials: Credentials | None) -> Settings:
    """The copy on the secure desktop (SYSTEM): the values given to secure_mode in place of the user's file, the
    package's policies and the machine's ones in their usual place; no variable (GRILLO_SETTINGS, GRILLO_POLICIES,
    the others of the schema), no .env, no migration. Nothing the user can write chooses anything here."""
    machine_default = Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData") / "Grillo"
    if _WINDOWS:   # both names, each read by handle, as in _open
        machine_files = [machine_default / migrate.POLICIES_FILE, machine_default / migrate.OLD_POLICIES_FILE]
    else:
        machine_files = policies_files(machine_default)
    return Settings(None, policies_files(ROOT) + machine_files, environment={}, credentials=credentials,
                    machine=machine_files if _WINDOWS else (), fixed=secure_mode.values())


# Settings whose value names a model or voice that is looked for in a folder: with uiAccess only a plain
# name is accepted (no path, no hub address), so a setting cannot make the core load files from elsewhere.
_NAMES_ONLY = ("listening.whisper", "reader.voice_piper", "assistant.voice_piper", "assistant.voice_kokoro")


def _plain_name(value: Any) -> bool:
    text = str(value)
    return text == "" or (re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", text) is not None and ".." not in text)


def _has_ui_access() -> bool:
    from . import elevation

    return elevation.protected_process()


SETTINGS = _open()


def read(key: str) -> Any:
    return SETTINGS.value(key)


def offered(spec: Setting, all_users: Callable[[], bool] | None = None) -> bool:
    """Whether the settings window shows spec here: those for the all-users install only (reader.secure_desktop)
    stay hidden in a per-user install, where they would do nothing. So does the phonetic alphabet in a language that has
    only one (English: NATO)."""
    if spec.key == "reader.spelling_alphabet":
        from . import spelling
        from .i18n import current_language

        return len(spelling.load(current_language())["alphabets"]) > 1
    if not spec.all_users_only:
        return True
    if all_users is None:
        # The key too: an all-users install updated with the code only has no key: the switch would do nothing.
        from . import ease_of_access

        return ease_of_access.registered_here(ROOT)
    return bool(all_users())


def tell() -> None:
    """In the journal, as soon as there is one: where the settings come from and what was wrong."""
    i = SETTINGS
    log.info("Settings: %s%s", i.user_file or "no user file", " (development: the .env counts too)"
             if DEVELOPMENT else "")
    for remark in i.note:
        log.info("%s", remark)
    for text in i.problems.values():
        log.warning("%s", text)


# --- python -m grillo.settings ----------------------------------------------------------------

def _show(i: Settings, key: str) -> str:
    spec = SCHEMA[key]
    v = i.value(key)
    if spec.kind == "segreto":
        return _("set") if v else "-"
    if spec.kind == "si_no":
        return _("yes") if v else _("no")
    return str(v) if v != "" else _("(empty)")


def main(argv: list[str] | None = None) -> None:
    import argparse

    p = argparse.ArgumentParser(prog="python -m grillo.settings",
                                description=_("Grillo settings: values, origins and problems."))
    p.add_argument("--schema", action="store_true", help=_("the table of the schema, in Markdown"))
    p.add_argument("--import-env", "--importa-env", nargs="?", const=str(ROOT / ".env"), metavar="FILE",
                   help=_("imports a .env into the user's file and the keys into the credentials"), dest='import_env')
    a = p.parse_args(argv)
    i = SETTINGS
    if a.schema:
        print(_("| Category | Key | Label | Type | Default | Environment variables |"))
        print("|---|---|---|---|---|---|")
        for spec in SCHEMA.values():
            kind = spec.kind + (f" ({', '.join(s or '«»' for s in spec.choices)})" if spec.choices else "")
            if spec.minimum is not None:
                kind += f" {spec.minimum:g}..{spec.maximum:g}"
            print(f"| {category_name(spec.category)} | `{spec.key}` | {spec.label_text()} | {kind} | "
                  f"{spec.default!r} | {', '.join(spec.env) or '-'} |")
        return
    if a.import_env:
        outcome = i.import_env(Path(a.import_env), overwrite=True)  # asked by hand: the .env wins
        print(_("Imported: {names}").format(names=", ".join(outcome["importate"]) or "-"))
        print(_("Keys in the credentials: {names}").format(names=", ".join(outcome["chiavi"]) or "-"))
        print(_("Ignored: {names}").format(names=", ".join(outcome["ignorate"]) or "-"))
        for s in outcome["scartate"]:
            print(_("Discarded: {setting}").format(setting=s))
        return
    print(_("User's file: {file}").format(file=i.user_file or _("(none)")))
    print(_("Policies: {files}").format(files=", ".join(str(f) for f in i.policy_files)))
    print(_("Development: {answer}").format(answer=_("yes, the .env counts too") if DEVELOPMENT else _("no")) + "\n")
    category = ""
    for key, spec in SCHEMA.items():
        if spec.category != category:
            category = spec.category
            print(f"[{category_name(category)}]")
        origin = i.origin(key)
        if origin == "manca":
            origin = "-"  # no key here: often fine (the service's counts)
        if origin != "predefinita" or not spec.advanced:
            print(f"  {key:34} {_show(i, key):28} {origin}")
    for text in i.problems.values():
        print(_("Problem: {problem}").format(problem=text))


if __name__ == "__main__":
    main()
