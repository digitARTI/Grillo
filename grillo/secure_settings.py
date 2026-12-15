# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""The settings of the copy on the secure desktop (secure_desktop.py): a closed list of keys and their checks.

The user's Grillo writes a snapshot of these keys (snapshot, request_copy) and asks the system task for the action
impostazioni_protette (apply_pending.py): SYSTEM reads it as data only (validate), and writes the result to
%PROGRAMDATA%\Grillo\stato\protetto\<SID>.json, which only SYSTEM and the administrators can change. The copy on
the UAC prompt reads that file for the user of its session (load) and checks it again. No value chooses a path, a
program or a library: voices are names looked up among those installed (Piper: the catalog only, never Kokoro), the
other values are numbers within limits, yes/no, or one of the fixed choices of the settings.

Standard library, model_urls and languages only: never settings (it would open the user's files as SYSTEM).
"""

import hashlib
import json
import math
import os
import re
import stat
import tempfile
from pathlib import Path
from typing import Callable

from . import languages, model_urls

# Percent: the copy on the UAC prompt never starts below it (speech.Speaker) nor goes below it with the keys
# (Reader.volume_of), whatever a program of the user writes in the settings.
MIN_VOLUME = 40
RATE_RANGE = (-5, 7)
FOLDER = "protetto"                 # stato\protetto: <SID>.json and the log of the copy
REQUEST_FILE = "protetto.json"      # the file of the request in the user's inbox
MAX_FILE = 16384
ACTION = "impostazioni_protette"
OUTCOME = "impostazioni_copiate"

KEYS: tuple[str, ...] = (
    "general.language", "reader.engine", "reader.voice_piper", "reader.voice_onecore", "reader.voice_sapi5",
    "reader.rate", "reader.volume", "keyboard.grillo_key", "keyboard.echo_characters", "keyboard.echo_words",
    "braille.enabled", "braille.manufacturer_drivers", "braille.driver", "braille.port", "braille.table",
    "braille.message_timeout", "braille.cursor_blink", "reader.secure_desktop",
)

# The values of settings.SCHEMA, written here as data (tests/test_secure_settings.py compares them with the schema).
# reader.secure_desktop: on unless the user turns it off.
DEFAULTS: dict[str, object] = {
    "general.language": "en", "reader.engine": "onecore", "reader.voice_piper": "", "reader.voice_onecore": "",
    "reader.voice_sapi5": "", "reader.rate": 3, "reader.volume": 100, "keyboard.grillo_key": "both",
    "keyboard.echo_characters": True, "keyboard.echo_words": True, "braille.enabled": True,
    "braille.manufacturer_drivers": True, "braille.driver": "auto", "braille.port": "auto", "braille.table": "",
    "braille.message_timeout": 4.0, "braille.cursor_blink": True, "reader.secure_desktop": True,
}
LANGUAGES = ("en", "it")
ENGINES = ("piper", "onecore", "sapi5")   # sapi5_other: voices of other programs, not loaded as SYSTEM
GRILLO_KEYS = ("both", "insert", "capslock", "applications", "scrolllock")
BRAILLE_DRIVERS = ("auto", "hid", "handytech", "eurobraille", "baum", "brailliant")   # never brltty (network)
BRAILLE_TABLES = ("", "it-it-comp6", "it-it-comp8", "en-ueb-g1", "en-us-comp8", "grillo8")
_CHOICES = {"keyboard.grillo_key": GRILLO_KEYS, "braille.driver": BRAILLE_DRIVERS, "braille.table": BRAILLE_TABLES}
_SWITCHES = ("keyboard.echo_characters", "keyboard.echo_words", "braille.enabled", "braille.manufacturer_drivers",
             "braille.cursor_blink", "reader.secure_desktop")
_PORT_RE = re.compile(r"auto|COM[0-9]{1,3}", re.ASCII)
_NOT_IN_NAMES = set('\\/:*?"<>|')
MAX_NAME = 100


def _integer(value: object, low: int, high: int, default: int) -> int:
    if type(value) is not int:
        return default
    return min(max(value, low), high)


def _windows_voice(value: object) -> str:
    """A voice name Speaker looks up among the installed ones (it opens no file); "" if it could be anything else."""
    if (type(value) is not str or len(value) > MAX_NAME
            or any(c in _NOT_IN_NAMES or ord(c) < 32 or 0x7F <= ord(c) <= 0x9F for c in value)):
        return ""
    return value


def validate(data: object, root: Path, language: str, piper_ok: Callable[[Path, str], bool]) -> dict[str, object]:
    """Exactly the KEYS, each checked: what does not fit takes its default, nothing raises for the content. language:
    the one to use when the data has none (never "auto"); piper_ok(root, name): the files of that Piper voice are
    there (and right)."""
    data = data if isinstance(data, dict) else {}
    values = dict(DEFAULTS)
    fallback = language if language in LANGUAGES else "en"
    values["general.language"] = data.get("general.language") if data.get("general.language") in LANGUAGES \
        else fallback
    engine = data.get("reader.engine")
    engine = engine if engine in ENGINES or engine == "sapi5_other" else DEFAULTS["reader.engine"]
    # sapi5_other: voices of other programs are not loaded as SYSTEM; onecore (the Windows default): OneCore as SYSTEM
    # was never measured. SAPI5 speaks for both.
    values["reader.engine"] = "sapi5" if engine in ("sapi5_other", "onecore") else engine
    names = {voice["nome"] for voice in model_urls.ALL_PIPER_VOICES}
    chosen = data.get("reader.voice_piper")
    base = languages.profile(values["general.language"]).piper_voice
    if type(chosen) is str and chosen in names and piper_ok(root, chosen):
        values["reader.voice_piper"] = chosen
    elif base in names and piper_ok(root, base):
        values["reader.voice_piper"] = base
    else:
        values["reader.voice_piper"] = ""
        values["reader.engine"] = "sapi5"   # no Piper voice: SAPI speaks (OneCore as SYSTEM was never measured)
    for key in ("reader.voice_onecore", "reader.voice_sapi5"):
        values[key] = _windows_voice(data.get(key))
    values["reader.rate"] = _integer(data.get("reader.rate"), *RATE_RANGE, DEFAULTS["reader.rate"])
    values["reader.volume"] = _integer(data.get("reader.volume"), MIN_VOLUME, 100, DEFAULTS["reader.volume"])
    timeout = data.get("braille.message_timeout")
    if type(timeout) in (int, float) and math.isfinite(timeout):
        values["braille.message_timeout"] = float(min(max(timeout, 1), 30))
    for key, choices in _CHOICES.items():
        if type(data.get(key)) is str and data[key] in choices:
            values[key] = data[key]
    port = data.get("braille.port")
    if type(port) is str and _PORT_RE.fullmatch(port):
        values["braille.port"] = port
    for key in _SWITCHES:
        if type(data.get(key)) is bool:
            values[key] = data[key]
    return values


def _voice_files(root: Path, name: str) -> tuple[Path, Path]:
    folder = root / "modelli" / "piper"
    return folder / (name + ".onnx"), folder / (name + ".onnx.json")


def _plain_file(path: Path) -> os.stat_result | None:
    """The stat of a plain file that is not a link nor a reparse point, else None."""
    try:
        st = os.lstat(path)
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:   # REPARSE_POINT
        return None
    return st


def piper_present(root: Path, name: str) -> bool:
    """The two files of the Piper voice are in root\\modelli\\piper (the copy on the prompt: the system task already
    checked them against the catalog, and only the administrators change that folder)."""
    return all(_plain_file(path) is not None for path in _voice_files(root, name))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def piper_matches_catalog(root: Path, name: str) -> bool:
    """The two files of the Piper voice have the size and the SHA-256 of the catalog (the system task)."""
    voice = next((v for v in model_urls.ALL_PIPER_VOICES if v["nome"] == name), None)
    if voice is None:
        return False
    try:
        for part, path in zip(("onnx", "json"), _voice_files(root, name)):
            st = _plain_file(path)
            if st is None or st.st_size != voice["dimensione"][part] or _sha256(path) != voice["sha256"][part]:
                return False
    except OSError:
        return False
    return True


def snapshot(read: Callable[[str], object], language: str) -> dict[str, object]:
    """The values of the KEYS as the user's Grillo sees them; general.language is the language it decided (never
    "auto": SYSTEM would see the Windows language of the system, not the person's). A key read() does not know is
    left out (validate gives its default)."""
    values: dict[str, object] = {}
    for key in KEYS:
        try:
            values[key] = read(key)
        except KeyError:
            continue
    values["general.language"] = language
    return values


def copy_path(state: Path, sid: str) -> Path:
    return state / FOLDER / f"{sid}.json"


def load(state: Path, sid: str | None, root: Path, language: str) -> dict[str, object]:
    """The values of the copy on the prompt: stato\\protetto\\<SID>.json checked again, or the defaults when the SID is
    not a user's, the file is missing, is a link, is too big or is not JSON."""
    from .apply_pending import SID_RE

    data: object = {}
    if sid is not None and SID_RE.fullmatch(sid):
        path = copy_path(state, sid)
        st = _plain_file(path)
        if st is not None and st.st_size <= MAX_FILE:
            try:
                fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
                try:
                    raw = os.read(fd, MAX_FILE + 1)
                finally:
                    os.close(fd)
                if len(raw) <= MAX_FILE:
                    data = json.loads(raw.decode("utf-8"))
            except (OSError, ValueError, RecursionError):
                data = {}
    return validate(data, root, language, piper_present)


def request_copy(read: Callable[[str], object], language: str) -> dict:
    """Asks the system task to copy the snapshot for the secure desktop; its outcome (system_task.request)."""
    from . import system_task

    with tempfile.TemporaryDirectory(prefix="grillo-") as folder:
        path = Path(folder) / REQUEST_FILE
        path.write_text(json.dumps(snapshot(read, language), ensure_ascii=False), encoding="utf-8")
        return system_task.request({"azione": ACTION}, [path], timeout=60.0)
