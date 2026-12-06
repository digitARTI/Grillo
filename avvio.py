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
import os
import runpy
import subprocess
import sys
import time
from pathlib import Path

RADICE = Path(__file__).resolve().parent
MUTEX = "Local\\Grillo"  # lo stesso di grillo/config.py (INSTANCE_MUTEX): c'è finché Grillo è aperto


def _json(percorso: Path) -> dict:
    try:
        dati = json.loads(percorso.read_text(encoding="utf-8"))
        return dati if isinstance(dati, dict) else {}
    except Exception:
        return {}


def _windows_it() -> bool:
    try:
        import ctypes

        return ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x10
    except Exception:
        return False


def lingua() -> str:
    """«it» o «en»: GRILLO_LANGUAGE, poi general.language (come grillo/impostazioni.py: criteri bloccati
    dell'IT, file dell'utente, criteri predefiniti), poi la lingua di Windows. Solo libreria standard: non
    importa niente da grillo\\, che a metà aggiornamento può essere a pezzi. Non solleva mai."""
    scelta = os.environ.get("GRILLO_LANGUAGE", "").strip().lower()
    if scelta in ("en", "it"):
        return scelta
    try:
        def file(variabile: str, normale: Path) -> Path | None:
            v = os.environ.get(variabile, "").strip()
            return normale if not v else (None if v.lower() == "nessuno" else Path(v))

        appdata = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        programdata = Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData")
        utente = file("GRILLO_IMPOSTAZIONI", appdata / "Grillo" / "impostazioni.json")
        macchina = file("GRILLO_CRITERI", programdata / "Grillo" / "criteri.json")
        criteri = [_json(f) for f in (RADICE / "criteri.json", macchina) if f is not None]  # l'ultimo vince
        livelli = [(c.get("bloccate") or {}) for c in criteri]
        valori = (_json(utente).get("valori") if utente is not None else None) or {}
        predefinite = [c.get("predefinite") or {} for c in criteri]
        for fonte in (*reversed(livelli), valori, *reversed(predefinite)):
            if isinstance(fonte, dict) and "general.language" in fonte:
                scelta = str(fonte["general.language"]).strip().lower()
                if scelta in ("en", "it"):
                    return scelta
                break  # «auto» o un valore che non va: lingua di Windows
    except Exception:
        pass
    return "it" if _windows_it() else "en"


# I testi di questo file (en, it): non si può usare il catalogo di grillo\\ prima di averlo sistemato.
TESTI = {
    "recuperata": {"en": "The update did not finish: I put the previous version back.",
                   "it": "L'aggiornamento non è finito: ho rimesso la versione precedente."},
    "aggiornato": {"en": "Grillo is updated to version {version}.",
                   "it": "Grillo è aggiornato alla versione {version}."},
    "non_applicato": {"en": "I could not apply the update. I will try again at the next start.",
                      "it": "Non sono riuscito ad applicare l'aggiornamento. Riprovo al prossimo avvio."},
}


def messaggio(key_name: str, **campi) -> str:
    return TESTI[key_name][lingua()].format(**campi)


def _carica(cartella: str):
    spec = importlib.util.spec_from_file_location("grillo_aggiorna", RADICE / cartella / "aggiorna.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _aggiorna():
    for cartella in ("grillo", "grillo.vecchia"):  # la nuova, e se è rotta quella di prima
        try:
            return _carica(cartella)
        except Exception:
            continue
    return None


def _recupera() -> None:
    """Un'applicazione interrotta tra le due rinomine (PC spento, antivirus): senza grillo\\ Grillo resta muto.
    Si rimette la vecchia prima di fare qualsiasi altra cosa, senza dipendere da nessun file di grillo\\."""
    grillo, vecchia = RADICE / "grillo", RADICE / "grillo.vecchia"
    if not grillo.exists() and vecchia.is_dir():
        for tentativo in range(5):
            try:
                os.replace(vecchia, grillo)
                os.environ["GRILLO_AVVISO"] = messaggio("recuperata")
                return
            except OSError:
                time.sleep(1)


def _gia_aperto() -> bool:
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


def _aspetta(pid: int, secondi: float = 30.0) -> None:
    try:
        import psutil
    except ImportError:
        time.sleep(3)
        return
    fine = time.monotonic() + secondi
    while psutil.pid_exists(pid) and time.monotonic() < fine:
        time.sleep(0.2)


def ambiente_rilancio(ambiente=None) -> dict:
    """L'ambiente del Grillo che riparte, come Supervisore.ambiente_rilancio(): la lingua messa da questo
    lanciatore (col segno) non passa, il nuovo avvio la rilegge; quella scelta dall'utente resta."""
    env = dict(os.environ if ambiente is None else ambiente)
    if env.pop("GRILLO_LANGUAGE_FROM_LAUNCHER", ""):
        env.pop("GRILLO_LANGUAGE", None)
    return env


def _rilancia() -> None:
    subprocess.Popen([sys.executable, *(["-E"] if sys.flags.ignore_environment else []),
                      *(["-s"] if sys.flags.no_user_site else []), "-m", "avvio", "--dopo", str(os.getpid())],
                     cwd=RADICE, close_fds=True, env=ambiente_rilancio(),
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))


def main() -> None:
    if "--dopo" in sys.argv:
        i = sys.argv.index("--dopo")
        try:
            _aspetta(int(sys.argv[i + 1]))
        except (IndexError, ValueError):
            pass
        del sys.argv[i:i + 2]
    agg = None
    if not os.environ.get("GRILLO_LANGUAGE", "").strip():
        # Anche aggiorna.py e i processi figli la seguono. Il segno dice a chi rilancia che l'ha messa questo
        # lanciatore (non l'utente): il Grillo nuovo deve rileggere l'impostazione, che può essere cambiata.
        os.environ["GRILLO_LANGUAGE"] = lingua()
        os.environ["GRILLO_LANGUAGE_FROM_LAUNCHER"] = "1"
    if not _gia_aperto():
        _recupera()
        agg = _aggiorna()
        avviso = ""
        if agg:
            try:
                versione = agg.applica(RADICE)
                if versione:
                    avviso = messaggio("aggiornato", version=versione)
            except Exception as e:
                # Solo i testi pensati per essere detti arrivano all'utente; il resto è un errore tecnico.
                avviso = str(e) if type(e).__name__ == "ErroreAggiornamento" else \
                    messaggio("non_applicato")
            try:
                avviso = agg.all_avvio(RADICE) or avviso
            except Exception:
                pass
        if avviso:
            os.environ["GRILLO_AVVISO"] = avviso  # lo dice il supervisore quando il lettore è pronto
    try:
        runpy.run_module("grillo", run_name="__main__", alter_sys=True)
    except SystemExit:
        raise
    except Exception:
        # La versione nuova non si carica: se era in prova si rimette la vecchia e si riparte.
        if agg:
            try:
                testo = agg.fallita(RADICE)
                if testo:
                    os.environ["GRILLO_AVVISO"] = testo  # lo dirà il Grillo che riparte, con la versione di prima
                    _rilancia()
                    return
            except Exception:
                pass
        raise


if __name__ == "__main__":
    main()
