# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Avvia Grillo, dopo aver applicato un aggiornamento pronto.

    python -m avvio [--dopo PID]

Sta fuori dalla cartella grillo\ proprio perché un aggiornamento non la sostituisce mai: se la versione
nuova è rotta (anche un errore nel suo codice che le impedisce di caricarsi), qui si può ancora rimettere
la vecchia. Per lo stesso motivo non importa niente dal pacchetto grillo prima di averlo sistemato: carica
grillo\aggiorna.py dal suo percorso (e, se quello non si carica, quello della versione precedente).
--dopo PID aspetta che quel processo si chiuda (un Grillo che si riavvia da sé dopo un aggiornamento).
"""

import importlib.util
import json
import logging
import os
import runpy
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MUTEX = "Local\\Grillo"  # lo stesso di grillo/config.py (INSTANCE_MUTEX): c'è finché Grillo è aperto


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


def _windows_it() -> bool:
    try:
        import ctypes

        return ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x10
    except Exception:
        return False


def language() -> str:
    """«it» o «en»: GRILLO_LANGUAGE, poi general.language (come grillo/settings.py: criteri bloccati
    dell'IT, file dell'utente, criteri predefiniti), poi la lingua di Windows. Solo libreria standard: non
    importa niente da grillo\\, che a metà aggiornamento può essere a pezzi. Non solleva mai.

    Legge i nomi nuovi e quelli della 0.1.x (docs/compat-contracts.md): settings.json, se no
    impostazioni.json (il primo avvio dopo l'aggiornamento non l'ha ancora copiato); policies.json e
    criteri.json, tutti e due (dove non concordano vince criteri.json); le sezioni locked/defaults e bloccate/predefinite; GRILLO_SETTINGS o GRILLO_IMPOSTAZIONI,
    GRILLO_POLICIES o GRILLO_CRITERI, col valore «none» o «nessuno»."""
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
            return [f for f in (folder / "policies.json", folder / "criteri.json") if f.exists()]

        def section(data: dict, *names: str) -> dict:
            out = {}
            for name in names:  # l'ultimo vince: il nome inglese
                if isinstance(data.get(name), dict):
                    out.update(data[name])
            return out

        appdata = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        programdata = Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData")
        folder = appdata / "Grillo"
        user = file(("GRILLO_SETTINGS", "GRILLO_IMPOSTAZIONI"),
                    first(folder / "settings.json", folder / "impostazioni.json"))
        machine_default = programdata / "Grillo" / "policies.json"
        machine = file(("GRILLO_POLICIES", "GRILLO_CRITERI"), machine_default)
        machine_files = both(machine_default.parent) if machine == machine_default else [machine] if machine else []
        policies = [_json(f, policies=True) for f in both(ROOT) + machine_files]  # l'ultimo vince
        levels = [section(c, "bloccate", "locked") for c in policies]
        data = _json(user) if user is not None else {}
        values = data.get("values") if "values" in data else data.get("valori")
        defaults = [section(c, "predefinite", "defaults") for c in policies]
        for source in (*reversed(levels), values or {}, *reversed(defaults)):
            if isinstance(source, dict) and "general.language" in source:
                choice = str(source["general.language"]).strip().lower()
                if choice in ("en", "it"):
                    return choice
                break  # «auto» o un valore che non va: lingua di Windows
    except Exception:
        pass
    return "it" if _windows_it() else "en"


# I testi di questo file (en, it): non si può usare il catalogo di grillo\\ prima di averlo sistemato.
TEXTS = {
    "recuperata": {"en": "The update did not finish: I put the previous version back.",
                   "it": "L'aggiornamento non è finito: ho rimesso la versione precedente."},
    "aggiornato": {"en": "Grillo is updated to version {version}.",
                   "it": "Grillo è aggiornato alla versione {version}."},
    "non_applicato": {"en": "I could not apply the update. I will try again at the next start.",
                      "it": "Non sono riuscito ad applicare l'aggiornamento. Riprovo al prossimo avvio."},
}


def message(key_name: str, **fields) -> str:
    return TEXTS[key_name][language()].format(**fields)


def _load(folder: str):
    spec = importlib.util.spec_from_file_location("grillo_aggiorna", ROOT / folder / "aggiorna.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _update():
    for folder in ("grillo", "grillo.vecchia"):  # la nuova, e se è rotta quella di prima
        try:
            return _load(folder)
        except Exception:
            continue
    return None


def _recover() -> None:
    """Un'applicazione interrotta tra le due rinomine (PC spento, antivirus): senza grillo\\ Grillo resta muto.
    Si rimette la vecchia prima di fare qualsiasi altra cosa, senza dipendere da nessun file di grillo\\."""
    grillo, old = ROOT / "grillo", ROOT / "grillo.vecchia"
    if not grillo.exists() and old.is_dir():
        for attempt in range(5):
            try:
                os.replace(old, grillo)
                os.environ["GRILLO_NOTICE"] = message("recuperata")
                return
            except OSError:
                time.sleep(1)


def _already_open() -> bool:
    """Un altro Grillo gira: niente scambi di cartelle sotto i suoi piedi, e questo avvio non conta."""
    if sys.platform != "win32":
        return False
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
    """L'ambiente del Grillo che riparte, come Supervisore.ambiente_rilancio(): la lingua messa da questo
    lanciatore (col segno) non passa, il nuovo avvio la rilegge; quella scelta dall'utente resta."""
    env = dict(os.environ if environment is None else environment)
    if env.pop("GRILLO_LANGUAGE_FROM_LAUNCHER", ""):
        env.pop("GRILLO_LANGUAGE", None)
    return env


def _relaunch() -> None:
    subprocess.Popen([sys.executable, *(["-E"] if sys.flags.ignore_environment else []),
                      *(["-s"] if sys.flags.no_user_site else []), "-m", "avvio", "--dopo", str(os.getpid())],
                     cwd=ROOT, close_fds=True, env=restart_environment(),
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))


def main() -> None:
    if "--dopo" in sys.argv:
        i = sys.argv.index("--dopo")
        try:
            _wait_for(int(sys.argv[i + 1]))
        except (IndexError, ValueError):
            pass
        del sys.argv[i:i + 2]
    update = None
    if not os.environ.get("GRILLO_LANGUAGE", "").strip():
        # Anche aggiorna.py e i processi figli la seguono. Il segno dice a chi rilancia che l'ha messa questo
        # lanciatore (non l'utente): il Grillo nuovo deve rileggere l'impostazione, che può essere cambiata.
        os.environ["GRILLO_LANGUAGE"] = language()
        os.environ["GRILLO_LANGUAGE_FROM_LAUNCHER"] = "1"
    if not _already_open():
        _recover()
        update = _update()
        notice = ""
        if update:
            try:
                version = update.applica(ROOT)
                if version:
                    notice = message("aggiornato", version=version)
            except Exception as e:
                # Solo i testi pensati per essere detti arrivano all'utente; il resto è un errore tecnico.
                notice = str(e) if type(e).__name__ == "ErroreAggiornamento" else \
                    message("non_applicato")
            try:
                notice = update.all_avvio(ROOT) or notice
            except Exception:
                pass
        if notice:
            os.environ["GRILLO_NOTICE"] = notice  # lo dice il supervisore quando il lettore è pronto
    try:
        runpy.run_module("grillo", run_name="__main__", alter_sys=True)
    except SystemExit:
        raise
    except Exception:
        # La versione nuova non si carica: se era in prova si rimette la vecchia e si riparte.
        if update:
            try:
                text = update.fallita(ROOT)
                if text:
                    os.environ["GRILLO_NOTICE"] = text  # lo dirà il Grillo che riparte, con la versione di prima
                    _relaunch()
                    return
            except Exception:
                pass
        raise


if __name__ == "__main__":
    main()
