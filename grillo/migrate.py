# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Old Italian names on disk and their English names (docs/compat-contracts.md, sections 6 to 9).

Grillo 0.1.x wrote its user files with Italian names: impostazioni.json with Italian setting keys and
values, tasti.json with Italian command ids, dizionario.json and cronologia.jsonl with Italian keys,
etichette.json. This version writes English names. Two rules:

- Copy, never move. migrate_user_dir() writes each new file from the old one and leaves the old one as
  it is, so a rollback to 0.1.x finds the user's files as they were when the update happened. It runs
  only when the new file is missing: what the user changes in 0.1.x after a rollback is not carried
  forward when the new version comes back, because the new file already exists (decision 1).
- Old names stay readable forever where people or other versions write them: the IT policies
  (criteri.json, Italian sections and keys), exported settings, .env files, tasti.json command ids.
  The tables below are the one place that knows the old names.

Standard library only, and nothing from grillo: settings.py imports it while it starts.
"""

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("grillo.migrate")

# Setting key in 0.1.x -> setting key now (table 7.A). general.language, braille.driver and braille.brltty
# did not change.
SETTING_ALIASES: dict[str, str] = {
    "aggiornamenti.modo": "updates.mode",
    "generale.avvisa_altri_lettori": "general.warn_other_readers",
    "lettore.ricevi_nvda": "reader.receive_nvda",
    "lettore.ricevi_jaws": "reader.receive_jaws",
    "generale.avvia_lettore": "general.start_reader",
    "generale.avvia_assistente": "general.start_assistant",
    "generale.avvio_con_windows": "general.start_with_windows",
    "generale.suoni": "general.sounds",
    "generale.guida_fatta": "general.first_start_done",
    "lettore.motore": "reader.engine",
    "lettore.voce_piper": "reader.voice_piper",
    "lettore.voce_onecore": "reader.voice_onecore",
    "lettore.voce_sapi5": "reader.voice_sapi5",
    "lettore.voce_sapi5_altre": "reader.voice_sapi5_other",
    "lettore.parole_inglesi": "reader.english_words",
    "lettore.velocita": "reader.rate",
    "lettore.volume": "reader.volume",
    "lettore.fili_piper": "reader.piper_threads",
    "assistente.motore_voce": "assistant.voice_engine",
    "assistente.voce_kokoro": "assistant.voice_kokoro",
    "assistente.voce_piper": "assistant.voice_piper",
    "tastiera.tasto_grillo": "keyboard.grillo_key",
    "tastiera.eco_caratteri": "keyboard.echo_characters",
    "tastiera.eco_parole": "keyboard.echo_words",
    "web.rileggi_dopo": "web.reread_after",
    "braille.attivo": "braille.enabled",
    "braille.produttori": "braille.manufacturer_drivers",
    "braille.porta": "braille.port",
    "braille.tabella": "braille.table",
    "braille.tempo_messaggi": "braille.message_timeout",
    "braille.formattazione": "braille.formatting",
    "braille.cursore_lampeggia": "braille.cursor_blink",
    "motori.cervello.servizio": "engines.brain.service",
    "motori.cervello.modello": "engines.brain.model",
    "motori.cervello.indirizzo": "engines.brain.url",
    "motori.cervello.chiave": "engines.brain.key",
    "motori.cervello.ragionamento": "engines.brain.reasoning",
    "motori.decisore.servizio": "engines.decider.service",
    "motori.decisore.modello": "engines.decider.model",
    "motori.decisore.indirizzo": "engines.decider.url",
    "motori.decisore.chiave": "engines.decider.key",
    "motori.decisore.ragionamento": "engines.decider.reasoning",
    "motori.vista.servizio": "engines.vision.service",
    "motori.vista.modello": "engines.vision.model",
    "motori.vista.indirizzo": "engines.vision.url",
    "motori.vista.chiave": "engines.vision.key",
    "motori.vista.ragionamento": "engines.vision.reasoning",
    "servizi.openai.chiave": "services.openai.key",
    "servizi.openai.indirizzo": "services.openai.url",
    "servizi.openai.modello": "services.openai.model",
    "servizi.openai.ragionamento": "services.openai.reasoning",
    "servizi.openrouter.chiave": "services.openrouter.key",
    "servizi.openrouter.indirizzo": "services.openrouter.url",
    "servizi.openrouter.modello": "services.openrouter.model",
    "servizi.openrouter.ragionamento": "services.openrouter.reasoning",
    "servizi.deepseek.chiave": "services.deepseek.key",
    "servizi.deepseek.indirizzo": "services.deepseek.url",
    "servizi.deepseek.modello": "services.deepseek.model",
    "servizi.deepseek.ragionamento": "services.deepseek.reasoning",
    "servizi.groq.chiave": "services.groq.key",
    "servizi.groq.indirizzo": "services.groq.url",
    "servizi.groq.modello": "services.groq.model",
    "servizi.groq.ragionamento": "services.groq.reasoning",
    "servizi.mistral.chiave": "services.mistral.key",
    "servizi.mistral.indirizzo": "services.mistral.url",
    "servizi.mistral.modello": "services.mistral.model",
    "servizi.mistral.ragionamento": "services.mistral.reasoning",
    "servizi.gemini.chiave": "services.gemini.key",
    "servizi.gemini.indirizzo": "services.gemini.url",
    "servizi.gemini.modello": "services.gemini.model",
    "servizi.gemini.ragionamento": "services.gemini.reasoning",
    "servizi.ollama.chiave": "services.ollama.key",
    "servizi.ollama.indirizzo": "services.ollama.url",
    "servizi.ollama.modello": "services.ollama.model",
    "servizi.ollama.ragionamento": "services.ollama.reasoning",
    "servizi.lmstudio.chiave": "services.lmstudio.key",
    "servizi.lmstudio.indirizzo": "services.lmstudio.url",
    "servizi.lmstudio.modello": "services.lmstudio.model",
    "servizi.lmstudio.ragionamento": "services.lmstudio.reasoning",
    "servizi.compatibile.chiave": "services.compatible.key",
    "servizi.compatibile.indirizzo": "services.compatible.url",
    "servizi.compatibile.modello": "services.compatible.model",
    "servizi.compatibile.ragionamento": "services.compatible.reasoning",
    "decisore.motore": "decider.engine",
    "decisore.modello_locale": "decider.local_model",
    "decisore.attesa": "decider.timeout",
    "decisore.typesafe_indirizzo": "decider.typesafe_url",
    "decisore.typesafe_chiave": "decider.typesafe_key",
    "decisore.jev_modello": "decider.jev_model",
    "ascolto.whisper": "listening.whisper",
    "ascolto.microfono": "listening.microphone",
    "intelligenti.ocr": "smart.ocr",
    "intelligenti.classificatore": "smart.classifier",
    "intelligenti.scelta_locale": "smart.local_choice",
    "intelligenti.contesto_lettore": "smart.reader_context",
    "intelligenti.soglia_comandi": "smart.command_threshold",
    "sicurezza.attesa_conferma": "security.confirm_timeout",
    "sicurezza.powershell": "security.powershell",
    "sicurezza.memoria_app": "security.app_memory",
    "sicurezza.cronologia": "security.history",
    "aspetto.overlay": "appearance.overlay",
    "aspetto.tema": "appearance.theme",
    "scheda.porta": "board.port",
}

# Stored choice values in 0.1.x -> values now, per (new) setting key (table 7.B). Settings.py also accepts
# them as aliases when it reads, so policies and .env files with old values keep working.
VALUE_ALIASES: dict[str, dict[str, str]] = {
    "updates.mode": {"chiedi": "ask", "avvisa": "notify", "spento": "off"},
    "reader.engine": {"sapi5_altre": "sapi5_other"},
    "assistant.voice_engine": {"lettore": "reader"},
    "keyboard.grillo_key": {"entrambi": "both", "ins": "insert", "blocmaiusc": "capslock",
                            "applicazioni": "applications", "bloccscorr": "scrolllock"},
    "decider.engine": {"locale": "local"},
    "appearance.theme": {"sistema": "system", "chiaro": "light", "scuro": "dark"},
    **{f"engines.{role}.service": {"compatibile": "compatible"} for role in ("brain", "decider", "vision")},
    **{f"engines.{role}.reasoning": {"si": "yes"} for role in ("brain", "decider", "vision")},
    **{f"services.{s}.reasoning": {"si": "yes"} for s in ("openai", "openrouter", "deepseek", "groq", "mistral",
                                                              "gemini", "ollama", "lmstudio", "compatible")},
}

# The keys of the settings file itself (7.2) and of the policies files (8.2).
FILE_KEYS = {"versione": "version", "valori": "values", "importato": "imported"}
IMPORTED_KEYS = {"da": "from", "impronta": "fingerprint", "quando": "when", "ignorate": "ignored"}
POLICY_SECTIONS = {"predefinite": "defaults", "bloccate": "locked"}

# Command id in 0.1.x (tasti.json keys, «comando:» in braille_tasti.json) -> command id now, which is the
# reader's method name (table 9.A, decision 5). Kept forever, for reading.
COMMAND_ALIASES: dict[str, str] = {
    "aggiorna": "update",
    "aiuto": "help",
    "annulla": "cancel",
    "cambia_eco_caratteri": "change_character_echo",
    "cambia_eco_parole": "change_word_echo",
    "cambia_modalita": "change_mode",
    "cambia_voce": "change_voice",
    "cerca": "find",
    "cerca_precedente": "find_previous",
    "cerca_successivo": "find_next",
    "chiedi": "ask",
    "chiudi": "close",
    "descrivi_immagine": "describe_image",
    "descrivi_schermata": "describe_screen",
    "dove_sono": "where_am_i",
    "etichetta": "label",
    "etichetta_vista": "vision_label",
    "leggi_da_qui": "read_from_here",
    "leggi_finestra": "read_window",
    "leggi_focus": "read_focus",
    "leggi_ocr": "read_ocr",
    "leggi_ora": "read_time",
    "leggi_riga": "read_line",
    "leggi_selezione": "read_selection",
    "leggi_stato": "read_status_bar",
    "leggi_titolo": "read_title",
    "menu": "menu",
    "modalita_touchpad": "touchpad_mode",
    "oggetto_attiva": "object_activate",
    "oggetto_contenitore": "object_parent",
    "oggetto_contenuto": "object_first_child",
    "oggetto_corrente": "object_current",
    "oggetto_precedente": "object_previous",
    "oggetto_successivo": "object_next",
    "parla_assistente": "talk_to_assistant",
    "piu_forte": "louder",
    "piu_lento": "slower",
    "piu_piano": "quieter",
    "piu_veloce": "faster",
    "revisione": "review",
    "riassumi": "summarize",
    "ripeti_risposta": "repeat_answer",
    "rotore_destra": "rotor_right",
    "rotore_giu": "rotor_down",
    "rotore_sinistra": "rotor_left",
    "rotore_su": "rotor_up",
}

# dizionario.json entries (9.8) and cronologia.jsonl lines (9.12).
DICTIONARY_KEYS = {"scritto": "written", "detto": "spoken", "maiuscole": "match_case"}
HISTORY_KEYS = {"ora": "time", "ruolo": "role", "testo": "text"}

SETTINGS_FILE, OLD_SETTINGS_FILE = "settings.json", "impostazioni.json"
POLICIES_FILE, OLD_POLICIES_FILE = "policies.json", "criteri.json"


def setting_key(key: str) -> str:
    """The setting key now, for an old or a new one (an unknown key stays as it is)."""
    return SETTING_ALIASES.get(key, key)


def setting_value(key: str, value: Any) -> Any:
    """The value now, for the new key `key`: an old choice becomes the new one, anything else stays."""
    if isinstance(value, str):
        return VALUE_ALIASES.get(key, {}).get(value, value)
    return value


def translate_values(values: dict) -> dict:
    """Setting keys and values, old or new, in the new names. Unknown keys stay (a later version may have
    written them). If both the old and the new key are there, the new one wins."""
    out: dict = {}
    for k, v in values.items():
        if k in SETTING_ALIASES:
            out[SETTING_ALIASES[k]] = setting_value(SETTING_ALIASES[k], v)
    for k, v in values.items():
        if k not in SETTING_ALIASES:
            out[k] = setting_value(k, v)
    return out


def _pick(data: dict, new: str, old: str) -> Any:
    return data[new] if new in data else data.get(old)


def translate_settings_file(data: dict) -> dict:
    """A settings file of either format (0.1.x «versione/valori/importato» or the new one) in the new
    format, version 2. The fingerprint of the imported .env is kept: without it the package .env would
    be imported again over the user's choices."""
    values = _pick(data, "values", "valori")
    out: dict = {k: v for k, v in data.items() if k not in FILE_KEYS and k not in FILE_KEYS.values()}
    out["version"] = 2
    imported = _pick(data, "imported", "importato")
    if isinstance(imported, dict):
        out["imported"] = {IMPORTED_KEYS.get(k, k): v for k, v in imported.items()
                           if not (k in IMPORTED_KEYS and IMPORTED_KEYS[k] in imported)}
    out["values"] = translate_values(values) if isinstance(values, dict) else values
    return out


def policy_sections(data: dict) -> tuple[Any, Any]:
    """(defaults, locked) of a policies file, with Italian or English section names. When a file has both
    names for one section, the two are merged and the English one wins on the same key. A section that is
    not a dictionary is returned as it is, for the caller to report."""
    out = []
    for old, new in POLICY_SECTIONS.items():
        parts = [data[n] for n in (old, new) if n in data]
        if not parts:
            out.append({})
        elif not all(isinstance(p, dict) for p in parts):
            out.append(next(p for p in parts if not isinstance(p, dict)))
        else:
            merged: dict = {}
            for p in parts:
                merged.update(translate_values(p))
            out.append(merged)
    return out[0], out[1]


def command_id(command: str) -> str:
    """The command id now, for an old or a new one."""
    return COMMAND_ALIASES.get(command, command)


def translate_keys_file(data: Any) -> Any:
    """tasti.json: {command id: key} with the new ids; the new id wins if both are there."""
    if not isinstance(data, dict):
        return data
    out = {COMMAND_ALIASES[k]: v for k, v in data.items() if k in COMMAND_ALIASES}
    out.update({k: v for k, v in data.items() if k not in COMMAND_ALIASES})
    return out


def _rename_keys(d: Any, names: dict[str, str]) -> Any:
    if not isinstance(d, dict):
        return d
    out = {names[k]: v for k, v in d.items() if k in names and names[k] not in d}
    out.update({k: v for k, v in d.items() if k not in names})
    return out


def translate_dictionary(data: Any) -> Any:
    return [_rename_keys(v, DICTIONARY_KEYS) for v in data] if isinstance(data, list) else data


def dictionary_entry(d: dict) -> dict:
    """One dictionary entry with the new keys, whichever names it was written with."""
    return _rename_keys(d, DICTIONARY_KEYS)


def history_line(d: dict) -> dict:
    """One history line with the new keys, whichever names it was written with."""
    return _rename_keys(d, HISTORY_KEYS)


def _json(old: Path) -> Callable[[Callable[[Any], Any]], bytes]:
    def make(translate):
        data = json.loads(old.read_text(encoding="utf-8-sig"))
        return (json.dumps(translate(data), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return make


def _history(old: Path) -> bytes:
    lines = []
    for line in old.read_text(encoding="utf-8").splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        lines.append(json.dumps(history_line(d), ensure_ascii=False) if isinstance(d, dict) else line)
    return "".join(line + "\n" for line in lines).encode("utf-8")


def _settings(data: Any) -> Any:
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    return translate_settings_file(data)


# (old name, new name, how the new content is made from the old file)
_FILES: list[tuple[str, str, Callable[[Path], bytes]]] = [
    (OLD_SETTINGS_FILE, SETTINGS_FILE, lambda f: _json(f)(_settings)),
    ("tasti.json", "keys.json", lambda f: _json(f)(translate_keys_file)),
    ("dizionario.json", "dictionary.json", lambda f: _json(f)(translate_dictionary)),
    ("etichette.json", "labels.json", lambda f: f.read_bytes()),
    ("cronologia.jsonl", "history.jsonl", _history),
]


def _create(new: Path, content: bytes) -> bool:
    """Writes `new` only if it does not exist, all at once: another Grillo process starting at the same
    moment either finds the whole file or writes it itself. False if it was already there."""
    tmp = new.with_name(f"{new.name}.{os.getpid()}.tmp")
    tmp.write_bytes(content)
    try:
        if sys.platform == "win32":
            os.rename(tmp, new)  # on Windows it never replaces a file that exists
        else:
            os.link(tmp, new)  # fails if new exists
            tmp.unlink()
        return True
    except FileExistsError:
        tmp.unlink(missing_ok=True)
        return False
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def _noted(new: Path) -> Path:
    return new.with_name(f"{new.name}.noted")


def _newer_note(old: Path, new: Path) -> str | None:
    """A note when the old file changed after the copy (Grillo 0.1.x after a rollback): it is not read.
    Once per change of the old file, not at every start of every process: <new>.noted keeps the time of the
    old file already noted. The old file itself is never touched."""
    try:
        when = old.stat().st_mtime_ns
        if when <= new.stat().st_mtime_ns:
            return None
        marker = _noted(new)
        try:
            if marker.read_text(encoding="utf-8").strip() == str(when):
                return None
        except (OSError, ValueError):
            pass
        try:
            marker.write_text(str(when), encoding="utf-8")
        except OSError:
            pass  # without the marker the note simply comes again next time
        return (f"{old.name} is newer than {new.name} (changed by Grillo 0.1.x after a rollback?): "
                f"{new.name} is used, {old.name} is not read. Delete {new.name} with Grillo closed to copy it again")
    except OSError:
        return None


def _copy(folder: Path, old_name: str, new_name: str, make: Callable[[Path], bytes]) -> list[str]:
    old, new = folder / old_name, folder / new_name
    try:
        if not old.is_file():
            return []
        if new.exists():
            note = _newer_note(old, new)
            return [note] if note else []
        if _create(new, make(old)):
            _noted(new).unlink(missing_ok=True)  # a fresh copy: the old notes no longer apply
            return [f"Copied {old_name} to {new_name} with the new names; {old_name} is left as it was"]
        return []
    except (OSError, ValueError) as e:
        # The old file stays where it is; the new one is simply not there (the defaults apply).
        return [f"{old_name} not copied to {new_name} ({type(e).__name__}: {e})"]


def migrate_history(folder: Path, on: bool) -> list[str]:
    """cronologia.jsonl -> history.jsonl only while the history is on (security.history). When it is off,
    nothing is copied and a history.jsonl left over is removed: the user asked for no history on disk.
    The old file is never touched."""
    if on:
        return _copy(folder, "cronologia.jsonl", "history.jsonl", _history)
    new = folder / "history.jsonl"
    try:
        if new.exists():
            new.unlink()
            return ["Removed history.jsonl: the history is off"]
    except OSError as e:
        return [f"history.jsonl not removed ({type(e).__name__}: {e})"]
    return []


def migrate_user_dir(folder: Path, settings: bool = True, history: bool | None = None) -> list[str]:
    """Writes the English user files in `folder` from the Italian ones of 0.1.x, when the English one is
    missing. Each file on its own: a file that appears later (first created by 0.1.x during a rollback) is
    copied then, while changes to a file already copied are not carried forward (a note says so). Idempotent;
    the old files are never changed. settings=False leaves out the settings file (when GRILLO_SETTINGS names
    another file). history: whether the history is on (migrate_history); None leaves the history files alone,
    for the caller to do once it knows the setting. Returns what it did, in English, for the log."""
    done: list[str] = []
    for old_name, new_name, make in _FILES:
        if not settings and old_name == OLD_SETTINGS_FILE:
            continue
        if old_name == "cronologia.jsonl":
            if history is not None:
                done += migrate_history(folder, history)
            continue
        done += _copy(folder, old_name, new_name, make)
    return done
