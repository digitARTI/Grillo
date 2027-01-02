# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""The first start of this version, before the supervisor starts anything (supervisor.main).

On Windows: since the light installer the Windows defaults are the Windows voices and no assistant (settings._schema): the
package has no models, and nothing is downloaded unless asked. Two steps, in this order:

1. keep_old_defaults: whoever already has Grillo keeps the voices and the assistant of before. Once per account, only
   for what is really on the disk and only where the value is still the schema's default (not a choice of the user,
   also one imported from the .env, nor a policy): the Piper voice of Grillo's language -> reader.engine piper; Kokoro
   -> assistant.voice_engine kokoro; Whisper -> general.start_assistant on. The mark general.old_defaults_kept
   says it was done.
2. apply_choices: the boxes and the voice of the first install, left by the installer in
   %LOCALAPPDATA%\Grillo\scelte-installazione.json (also with /DIR), read as data with a closed list of values, become
   settings of the user, also over an old value of the user, never over a locked policy. The file goes away before
   its values are used: a crash must not apply it at each start.

On the Mac there is no installer: only the assistant was on by default, up to 0.2.22. Whoever already used Grillo there
and never chose keeps it on (keep_mac_assistant), once per account, with the same mark; a new user finds it off,
and so does whoever had a damaged settings file. «Restore the defaults» leaves the mark.

Nothing here downloads. Nothing here may stop Grillo from starting: an error is logged and the reader starts.
"""

import json
import logging
import os
import sys
from pathlib import Path

from . import download_voices, install_mode, model_files, secure_settings, settings
from .languages import profile
from .voices import FAMILIES

log = logging.getLogger("grillo.first_run")

CHOICES = "scelte-installazione.json"
MAX_FILE = 4096
VERSION = 1
# The models of the old package, besides Piper: in an all-users install one of them in the install folder says the
# install is old (see _piper_of_before).
_OLD_PACKAGE = ("whisper", "kokoro", "classificatore", "decisore")


def choices_file() -> Path:
    """Where the installer leaves the choices: the profile of whoever installed, whatever the install folder."""
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local) / "Grillo" / CHOICES


def _piper_of_before() -> bool:
    """The Piper voice of Grillo's language is in the install. In an all-users install the new version puts it there
    whenever any account asks for it, and a second account must not inherit that choice: there it counts only next
    to another model of the old package, in the install or in the account's data folder (where the move from a
    per-user install leaves them: RemovePerUserInstall in installatore/grillo.iss). A new account's data folder is
    empty: it inherits nothing."""
    voice = download_voices.from_catalog(profile().piper_voice)
    if voice is None or not download_voices.present(voice, install_mode.ROOT / "modelli" / "piper"):
        return False
    if not install_mode.all_users():
        return True
    return any(model_files.find(group) is not None for group in _OLD_PACKAGE)


def _used_before(spec: settings.Settings) -> bool:
    """Grillo was already used on this Mac: the guided setup was finished, or the assistant started at least once from
    this folder (the guide can be closed without finishing it). The settings file alone says nothing: at a first start
    the import of the .env has just written it. After a damaged file what the person had chosen is not known: no."""
    if _damaged(spec):
        return False
    done = spec.origin("general.first_start_done") == "utente" and spec.value("general.first_start_done")
    return bool(done) or (install_mode.data_dir() / "logs" / "assistant.log").is_file()


def _damaged(spec: settings.Settings) -> bool:
    """The settings file could not be read, now or earlier: then whoever found it set it aside (Settings._read_json)."""
    return "_file" in spec.problems or any(spec.user_file.parent.glob(f"{spec.user_file.name}.damaged-*"))


def _opens(file: Path) -> bool:
    """False: the file is there, and does not let itself be read now."""
    try:
        with open(file, "rb"):
            return True
    except FileNotFoundError:
        return True
    except OSError:
        return False


def keep_old_defaults(spec: settings.Settings) -> list[str]:
    """The defaults of before for what is on the disk, where the schema's default applies; the keys written."""
    return _keep(spec, (("reader.engine", "piper", _piper_of_before),
                        ("assistant.voice_engine", "kokoro", lambda: model_files.find("kokoro") is not None),
                        ("general.start_assistant", True, lambda: model_files.find("whisper") is not None)))


def keep_mac_assistant(spec: settings.Settings) -> list[str]:
    """On the Mac: the assistant stays on for whoever had it on without choosing; the keys written."""
    if not _opens(spec.user_file):   # writing would put a new file in its place
        log.warning("The settings file does not open: the defaults of the previous version wait for the next start")
        return []
    return _keep(spec, (("general.start_assistant", True, lambda: _used_before(spec)),))


def _keep(spec: settings.Settings, old: tuple) -> list[str]:
    if spec.value("general.old_defaults_kept"):
        return []
    written = []
    for key, value, there in old:
        if spec.origin(key) == "predefinita" and there():
            spec.set(key, value)
            written.append(key)
    spec.set("general.old_defaults_kept", True)
    written.append("general.old_defaults_kept")
    if written[:-1]:
        log.info("Kept the defaults of the previous version: %s", ", ".join(written[:-1]))
    return written


def _read(file: Path) -> dict | None:
    """The choices, checked; None if the file is not one the installer writes."""
    with open(file, "rb") as f:
        raw = f.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE:
        return None
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or type(data.get("versione")) is not int or data["versione"] != VERSION:
        return None
    if any(type(data.get(box)) is not bool for box in ("assistente", "piper", "kokoro")):
        return None
    if data.get("motore") not in ("", *FAMILIES) or type(data.get("voce")) is not str:
        return None
    return data


def _forget(file: Path) -> None:
    try:
        file.unlink()
    except FileNotFoundError:
        pass
    except OSError as e:
        log.warning("Installer choices %s not deleted (%s): applied anyway", file, e)


def apply_choices(spec: settings.Settings, file: Path) -> bool:
    """The installer's choices into the user's settings, then the file is gone. True: the assistant was asked for
    (and may start), so there is something to download."""
    try:
        choices = _read(file)
    except FileNotFoundError:
        return False
    except OSError as e:
        log.warning("Installer choices %s not read (%s)", file, e)
        choices = None
    _forget(file)
    if choices is None:
        log.warning("Installer choices %s thrown away: not a file of the installer", file)
        return False
    wanted: dict[str, object] = {"general.start_assistant": choices["assistente"]}
    if choices["assistente"]:   # the voices are boxes under the assistant's: without it they ask for nothing
        wanted["assistant.voice_engine"] = ("kokoro" if choices["kokoro"] else
                                            "piper" if choices["piper"] else "reader")
        if choices["kokoro"] and choices["piper"]:
            wanted["assistant.voice_piper"] = profile().piper_voice   # in reserve, when Kokoro does not start
    engine = choices["motore"]
    if engine:
        wanted["reader.engine"] = engine
        name = secure_settings._windows_voice(choices["voce"])
        if name:
            wanted[FAMILIES[engine]] = name
        elif choices["voce"]:
            log.warning("Installer choices: voice name refused, the default voice of %s applies", engine)
    written = []
    for key, value in wanted.items():
        if spec.locked(key):
            log.info("Installer choices: %s is set by the IT policies, not changed", key)
            continue
        spec.set(key, value)
        written.append(f"{key}={value}")
    log.info("Installer choices applied: %s", ", ".join(written) or "none")
    return bool(choices["assistente"] and spec.value("general.start_assistant"))


def prepare(spec: settings.Settings) -> bool:
    """The two steps, in this order; on the Mac only the assistant of before. True: the installer asked for downloads
    (supervisor.main keeps it for them). Never raises."""
    if sys.platform not in ("win32", "darwin") or spec.user_file is None:
        return False
    mac = sys.platform == "darwin"
    try:
        keep_mac_assistant(spec) if mac else keep_old_defaults(spec)
    except Exception:
        log.exception("The defaults of the previous version were not kept")
    if mac:
        return False
    try:
        return apply_choices(spec, choices_file())
    except Exception:
        log.exception("The installer choices were not applied")
        return False
