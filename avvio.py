# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Start Grillo, after applying a ready update.

    python -m avvio [--after PID]

It sits outside the grillo\ folder precisely because an update never replaces it: if the new version
is broken (even an error in its code that stops it loading), here the old one can still be put back. For the same
reason it imports nothing from the grillo package before having fixed it: it loads
grillo\aggiorna.py from its path (and, if that does not load, the one of the previous version).
--after PID waits for that process to close (a Grillo that restarts itself after an update). --dopo PID, the Italian
spelling, works forever: the supervisor of every version writes it, since this file may be a 0.1.x one that knows
only --dopo (docs/compat-contracts.md 5.2). Every other argument goes on to python -m grillo.

In the all-users install (the mark all-users.json next to this file) the install folder is in Program Files and is
changed only by the system task \Grillo\Aggiorna (grillo/apply_pending.py): here nothing is applied, put back or
written there. Only the outcome the task wrote is read, and said, when the Grillo that restarts names it
(GRILLO_OUTCOME). If grillo\ does not start, nothing goes back by itself (only an administrator goes back, a
decision of the user): it is written in the log, in %LOCALAPPDATA%\Grillo\logs, and said in a message box, with
the way back (the Start menu shortcut "Grillo - previous version", in Italian "Grillo - versione precedente").

On a Mac installed as an app (the mark mac-app.json next to this file) Grillo.app's launcher starts this file and
waits for it. A restart starts no process: this one exits with the code 75 and the launcher starts it again, so the
new Grillo stays a child of the app. If the launcher is killed, this Grillo stays on without it: a second start then
finds the lock of grillo.lock held and changes nothing. The launcher's restart does not keep the environment: the sentence for the
Grillo that restarts waits in aggiornamenti/avviso-riavvio.txt, read and deleted at the next start. If grillo\ does
not start and nothing can go back, a sentence says what to do (the log and /usr/bin/say) and this exits with the
error. The launcher speaks when Python is killed, or ends with an error before _in_charge(): a file of Python missing,
for example. From there on this file does, so there is never a second sentence.
"""

import importlib.util
import json
import logging
import os
import re
import runpy
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ALL_USERS_MARK = "all-users.json"  # the same as grillo/install_mode.py (MARKER)
MUTEX = "Local\\Grillo"  # the same as grillo/config.py (INSTANCE_MUTEX): it exists as long as Grillo is open
MAC_APP_MARK = "mac-app.json"  # the same as grillo/mac/app_install.py (MARKER)
RESTART = 75  # the same as grillo/mac/app_install.py (RESTART): the app's launcher starts this file again
NOTICE_FILE = Path("aggiornamenti") / "avviso-riavvio.txt"  # under ROOT: UTF-8, one sentence


def _json(path: Path, policies: bool = False) -> dict:
    """The JSON object in the file, {} if it is missing or broken. «utf-8-sig»: PowerShell 5 writes a BOM.
    A broken policies file counts as empty (no lock from it), as in grillo/settings.py, with a log line."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except Exception as e:
        if policies:
            logging.getLogger("grillo.avvio").warning("%s cannot be read (%s): no policies from it", path,
                                                      type(e).__name__)
        return {}
    if not isinstance(data, dict):
        if policies:
            logging.getLogger("grillo.avvio").warning("%s: not a JSON object, no policies from it", path)
        return {}
    return data


def _mac_it() -> bool:
    """The first language of the Mac (System Settings, Language and region) is Italian: as i18n.mac_language() in
    grillo\\, which cannot be imported here."""
    try:
        import plistlib

        prefs = plistlib.loads((Path.home() / "Library" / "Preferences" / ".GlobalPreferences.plist").read_bytes())
        first = (prefs.get("AppleLanguages") or [prefs.get("AppleLocale") or ""])[0]
        return str(first).lower().startswith("it")
    except Exception:
        return False


def _windows_it() -> bool:
    """The display language of the system is Italian: Windows's, or on a Mac its first language."""
    if sys.platform == "darwin":
        return _mac_it()
    try:
        import ctypes

        return ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x10
    except Exception:
        return False


def language() -> str:
    """One of "it" or "en": GRILLO_LANGUAGE, then general.language (as grillo/settings.py: policies locked by the
    IT administrators, the user's file, default policies), then the system's language (Windows's, or the Mac's
    first one). Standard library only: it imports nothing from grillo\\, which in the middle of an update may be in
    pieces. It never raises. On a Mac the files are where grillo/settings.py (_open) looks for them: the user's and
    the machine's Application Support, unless APPDATA and PROGRAMDATA say otherwise.

    It reads the new names and those of 0.1.x (docs/compat-contracts.md): settings.json, otherwise
    impostazioni.json (the first start after the update has not copied it yet); policies.json and
    criteri.json, both (where they disagree criteri.json wins); the sections locked/defaults and bloccate/predefinite;
    GRILLO_SETTINGS or GRILLO_IMPOSTAZIONI, GRILLO_POLICIES or GRILLO_CRITERI, with the value "none" or "nessuno"."""
    choice = os.environ.get("GRILLO_LANGUAGE", "").strip().lower()
    if choice in ("en", "it"):
        return choice
    try:
        def file(variables: tuple, normal: Path) -> Path | None:
            for variable in variables:
                v = os.environ.get(variable, "").strip()
                if v:
                    return None if v.lower() in ("none", "nessuno") else Path(v)
            return normal

        def first(*paths: Path) -> Path:
            return next((f for f in paths if f.exists()), paths[0])

        def both(folder: Path) -> list[Path]:
            # policies.json and criteri.json of one level both count; criteri.json comes last and wins where
            # they disagree (grillo/settings.py, policies_files): a new policies.json never hides a lock.
            # Here the machine policies are read by path, without the checks of grillo/settings.py
            # (read_machine_policies: only an administrator's file, by handle): only for the language of the few
            # messages before Grillo starts, so the worst a forged file can do is the language of those messages.
            return [f for f in (folder / "policies.json", folder / "criteri.json") if f.exists()]

        def section(data: dict, *names: str) -> dict:
            out = {}
            for name in names:  # the last one wins: the English name
                if isinstance(data.get(name), dict):
                    out.update(data[name])
            return out

        mac = sys.platform == "darwin"
        appdata = Path(os.environ.get("APPDATA") or (Path.home() / "Library" / "Application Support" if mac
                                                     else Path.home() / "AppData" / "Roaming"))
        programdata = Path(os.environ.get("PROGRAMDATA") or ("/Library/Application Support" if mac
                                                             else r"C:\ProgramData"))
        folder = appdata / "Grillo"
        user = file(("GRILLO_SETTINGS", "GRILLO_IMPOSTAZIONI"),
                    first(folder / "settings.json", folder / "impostazioni.json"))
        machine_default = programdata / "Grillo" / "policies.json"
        machine = file(("GRILLO_POLICIES", "GRILLO_CRITERI"), machine_default)
        machine_files = both(machine_default.parent) if machine == machine_default else [machine] if machine else []
        policies = [_json(f, policies=True) for f in both(ROOT) + machine_files]  # the last one wins
        levels = [section(c, "bloccate", "locked") for c in policies]
        data = _json(user) if user is not None else {}
        values = data.get("values") if "values" in data else data.get("valori")
        defaults = [section(c, "predefinite", "defaults") for c in policies]
        for source in (*reversed(levels), values or {}, *reversed(defaults)):
            if isinstance(source, dict) and "general.language" in source:
                choice = str(source["general.language"]).strip().lower()
                if choice in ("en", "it"):
                    return choice
                break  # "auto" or a value that does not work: the system's language
    except Exception:
        pass
    return "it" if _windows_it() else "en"


# The texts of this file (en, it): the catalog of grillo\\ cannot be used before it has been fixed.
TEXTS = {
    "recuperata": {"en": "The update did not finish: I put the previous version back.",
                   "it": "L'aggiornamento non è finito: ho rimesso la versione precedente."},
    "aggiornato": {"en": "Grillo is updated to version {version}.",
                   "it": "Grillo è aggiornato alla versione {version}."},
    "non_applicato": {"en": "I could not apply the update. I will try again at the next start.",
                      "it": "Non sono riuscito ad applicare l'aggiornamento. Riprovo al prossimo avvio."},
    "non_parte": {"en": "Grillo does not start after the update. An administrator can go back to the previous "
                        "version with the Start menu shortcut \"Grillo - previous version\".",
                  "it": "Grillo non parte dopo l'aggiornamento. Un amministratore può tornare alla versione precedente "
                        "con il collegamento «Grillo - versione precedente» nel menu Start."},
    "non_parte_mac": {"en": "Grillo does not start. Turn on VoiceOver with Command F5, open Terminal and run the "
                            "install command again.",
                      "it": "Grillo non parte. Attiva VoiceOver con Comando F5, apri Terminale ed esegui di nuovo il "
                            "comando di installazione."},
}


def message(key_name: str, **fields) -> str:
    return TEXTS[key_name][language()].format(**fields)


def all_users() -> bool:
    return (ROOT / ALL_USERS_MARK).exists()


def mac_app() -> bool:
    """Grillo installed as a Mac app, as grillo/mac/app_install.py (is_app) says it: macOS, and a mac-app.json that
    holds a JSON object. Read by hand: nothing of grillo\\ is imported before it has been fixed."""
    if sys.platform != "darwin":
        return False
    try:
        data = json.loads((ROOT / MAC_APP_MARK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict)


def _notice_from_file() -> None:
    """The Mac app: the sentence left by the start before this one (_relaunch) goes to GRILLO_NOTICE, and the file is
    deleted, read or not: it is said once."""
    path = ROOT / NOTICE_FILE
    try:
        text = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return
    except (OSError, ValueError) as e:
        logging.getLogger("grillo.avvio").warning("The restart notice cannot be read: %s", type(e).__name__)
        text = ""
    try:
        path.unlink()
    except OSError as e:
        logging.getLogger("grillo.avvio").warning("The restart notice cannot be deleted: %s", type(e).__name__)
    if text:
        os.environ["GRILLO_NOTICE"] = text


def _program_data() -> Path:
    return Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData") / "Grillo"


def _user_sid() -> str | None:
    """The SID of this process's user, from its token (ctypes: no pywin32 before grillo\\ is fixed). None off Windows."""
    try:
        import ctypes
        from ctypes import wintypes

        advapi, k32 = ctypes.WinDLL("advapi32", use_last_error=True), ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        token = wintypes.HANDLE()
        if not advapi.OpenProcessToken(k32.GetCurrentProcess(), 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
            return None
        try:
            size = wintypes.DWORD()
            advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))  # TokenUser
            buffer = ctypes.create_string_buffer(size.value)
            if not advapi.GetTokenInformation(token, 1, buffer, size, ctypes.byref(size)):
                return None
            sid = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0]  # TOKEN_USER.User.Sid
            text = ctypes.c_wchar_p()
            if not advapi.ConvertSidToStringSidW(ctypes.c_void_p(sid), ctypes.byref(text)):
                return None
            try:
                return text.value
            finally:
                k32.LocalFree(text)
        finally:
            k32.CloseHandle(token)
    except Exception:
        return None


def task_outcome() -> str:
    """All-users install: the text for what the system task did, if the Grillo that restarted asks for it
    (GRILLO_OUTCOME, the id of the request). Read only: the state folder belongs to the task."""
    wanted = os.environ.pop("GRILLO_OUTCOME", "").strip()
    sid = _user_sid() if wanted else None
    if not sid:
        return ""
    if not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", wanted):
        return ""
    data = _json(_program_data() / "stato" / "esiti" / f"{sid}.{wanted}.json")
    if data.get("id") != wanted:
        return ""
    if data.get("esito") == "applicato":
        return message("aggiornato", version=str(data.get("versione", "")))
    return ""


def broken_update_notice() -> None:
    """All-users install, grillo\\ does not start: the log and a message box (a screen reader reads it) say that an
    administrator can go back. Nothing is changed: only an administrator goes back."""
    text = message("non_parte")
    try:
        logs = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Grillo" / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        with open(logs / "avvio.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
    except OSError:
        pass
    _show(text)


def _show(text: str) -> None:
    if sys.platform == "darwin":  # no Windows message box: a line in the log, and the Mac's voice
        logging.getLogger("grillo.avvio").warning("%s", text)
        if os.environ.get("GRILLO_LAUNCHER_QUIET") != "1":  # the launcher's switch, for the tests
            try:
                # Not waited for, in a session of its own: it finishes the sentence after this process and the app.
                subprocess.Popen(["/usr/bin/say", text], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError as e:
                logging.getLogger("grillo.avvio").warning("The voice of the Mac cannot be used: %s", type(e).__name__)
        return
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, "Grillo", 0x00000030 | 0x00010000)  # MB_ICONWARNING, MB_SETFOREGROUND
    except Exception:
        logging.getLogger("grillo.avvio").warning("%s", text)


def _load(folder: str):
    spec = importlib.util.spec_from_file_location("grillo_aggiorna", ROOT / folder / "aggiorna.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _update():
    for folder in ("grillo", "grillo.vecchia"):  # the new one, and if it is broken the previous one
        try:
            return _load(folder)
        except Exception:
            continue
    return None


def _recover() -> None:
    """An application interrupted between the two renames (PC switched off, antivirus): without grillo\\ Grillo stays mute.
    The old one is put back before doing anything else, without depending on any file of grillo\\."""
    grillo, old = ROOT / "grillo", ROOT / "grillo.vecchia"
    if not grillo.exists() and old.is_dir():
        for attempt in range(5):
            try:
                os.replace(old, grillo)
                os.environ["GRILLO_NOTICE"] = message("recuperata")
                return
            except OSError:
                time.sleep(1)


def _mac_lock_held() -> bool:
    """Another process holds grillo.lock of the settings folder, the lock of grillo/instance.py (APPDATA only if set,
    as there). It looks by taking a shared lock for a moment, and never creates the file. False when it cannot look:
    a Grillo not known to be open must not keep every start from applying its update."""
    try:
        import fcntl
    except ImportError:  # macOS always has it: never a reason for Grillo not to start
        logging.getLogger("grillo.avvio").warning("The lock of Grillo cannot be looked at: no fcntl")
        return False

    support = Path(os.environ.get("APPDATA") or Path.home() / "Library" / "Application Support")
    try:
        f = open(support / "Grillo" / "grillo.lock")
    except OSError:
        return False
    with f:
        try:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        except OSError as e:
            logging.getLogger("grillo.avvio").warning("The lock of Grillo cannot be looked at: %s", type(e).__name__)
            return False
        fcntl.flock(f, fcntl.LOCK_UN)
        return False


def _already_open() -> bool:
    """Another Grillo is running: no folder swaps under its feet, and this start does not count. In the Mac app the
    launcher holds app.lock, but a Grillo whose launcher was killed stays on without it."""
    if sys.platform != "win32":
        return mac_app() and _mac_lock_held()
    import ctypes

    k = ctypes.windll.kernel32
    k.OpenMutexW.restype = ctypes.c_void_p
    h = k.OpenMutexW(0x00100000, False, MUTEX)  # SYNCHRONIZE
    if h:
        k.CloseHandle(ctypes.c_void_p(h))
    return bool(h)


def _wait_for(pid: int, seconds: float = 30.0) -> None:
    try:
        import psutil
    except ImportError:
        time.sleep(3)
        return
    end = time.monotonic() + seconds
    while psutil.pid_exists(pid) and time.monotonic() < end:
        time.sleep(0.2)


def restart_environment(environment=None) -> dict:
    """The environment of the Grillo that restarts, like Supervisor.restart_environment(): the language set by this
    launcher (with the mark) does not pass, the new start reads it again; the one the user chose stays."""
    env = dict(os.environ if environment is None else environment)
    if env.pop("GRILLO_LANGUAGE_FROM_LAUNCHER", ""):
        env.pop("GRILLO_LANGUAGE", None)
    return env


def _relaunch() -> None:
    if mac_app():
        # The app's launcher starts this file again, without this environment: the sentence waits in a file.
        text = os.environ.get("GRILLO_NOTICE", "")
        if text:
            try:
                path = ROOT / NOTICE_FILE
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            except OSError as e:
                logging.getLogger("grillo.avvio").warning("The restart notice cannot be written: %s", type(e).__name__)
        raise SystemExit(RESTART)
    subprocess.Popen([sys.executable, *(["-E"] if sys.flags.ignore_environment else []),
                      *(["-s"] if sys.flags.no_user_site else []), "-m", "avvio", "--after", str(os.getpid())],  # this same file
                     cwd=ROOT, close_fds=True, env=restart_environment(),
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))


def _in_charge() -> None:
    """Tells the Mac app's launcher that from now on this file says why Grillo does not start: a byte on the pipe whose
    number is in GRILLO_LAUNCHER_FD. The variable goes: what Grillo starts has nothing to do with it."""
    number = os.environ.pop("GRILLO_LAUNCHER_FD", "")
    if number:
        try:
            os.write(int(number), b"1")
            os.close(int(number))
        except (OSError, ValueError) as e:
            logging.getLogger("grillo.avvio").warning("The launcher was not told: %s", type(e).__name__)


def main() -> None:
    for flag in ("--after", "--dopo"):
        if flag in sys.argv:
            i = sys.argv.index(flag)
            try:
                _wait_for(int(sys.argv[i + 1]))
            except (IndexError, ValueError):
                pass
            del sys.argv[i:i + 2]
    update = None
    if not os.environ.get("GRILLO_LANGUAGE", "").strip():
        # aggiorna.py and the child processes follow it too. The mark tells whoever relaunches that this
        # launcher set it (not the user): the new Grillo must read the setting again, which may have changed.
        os.environ["GRILLO_LANGUAGE"] = language()
        os.environ["GRILLO_LANGUAGE_FROM_LAUNCHER"] = "1"
    if all_users():
        notice = task_outcome()
        if notice:
            os.environ["GRILLO_NOTICE"] = notice
    elif not _already_open():
        if mac_app():
            _notice_from_file()  # only by the start that goes on: otherwise it waits for one
        _recover()
        update = _update()
        notice = ""
        if update:
            try:
                version = update.applica(ROOT)
                if version:
                    notice = message("aggiornato", version=version)
            except Exception as e:
                # Only the texts meant to be said reach the user; the rest is a technical error.
                notice = str(e) if type(e).__name__ == "ErroreAggiornamento" else \
                    message("non_applicato")
            try:
                notice = update.all_avvio(ROOT) or notice
            except Exception:
                pass
        if notice:
            os.environ["GRILLO_NOTICE"] = notice  # the supervisor says it when the reader is ready
    _in_charge()
    try:
        runpy.run_module("grillo", run_name="__main__", alter_sys=True)
    except SystemExit:
        raise
    except Exception:
        # The new version does not load: if it was on trial the old one is put back and it restarts.
        if update:
            try:
                text = update.fallita(ROOT)
                if text:
                    os.environ["GRILLO_NOTICE"] = text  # said by the Grillo that restarts, with the previous version
                    _relaunch()
                    return
            except Exception:
                pass
        elif all_users():
            broken_update_notice()
        # Nothing went back: in the Mac app nobody else would say a word (the launcher is silent on a plain error).
        if mac_app():
            _show(message("non_parte_mac"))
        raise


if __name__ == "__main__":
    main()
