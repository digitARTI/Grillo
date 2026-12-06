# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""I passi senza finestre dell'installazione: chiudere Grillo e togliere i dati dell'utente.

    python -m grillo.installa_passi --ferma --cartella DIR      chiude Grillo se gira da DIR
    python -m grillo.installa_passi --pulisci-dati              toglie impostazioni, memoria e chiavi dell'utente

Li chiama l'installatore di Inno (installatore/grillo.iss) e li usa anche grillo/installa.py. Sono in un modulo a
parte perché non devono importare Qt né le impostazioni di Grillo: importarle apre il file dell'utente e può
scriverci (l'importazione del .env), e un installatore non deve toccare i dati che sta per lasciare o togliere.
"""

import argparse
import logging
import os
import shutil
from pathlib import Path

import psutil

log = logging.getLogger("grillo.installa")


def is_grillo_dir(folder: Path) -> bool:
    """Una cartella dove è installato Grillo: solo lì si chiudono processi e si cancella."""
    return (folder / "grillo" / "installa.py").is_file() and (folder / "python" / "pythonw.exe").is_file()


def stop_running(folder: Path) -> int:
    """Chiude Grillo e l'agente che girano da quella cartella (tranne questo processo)."""
    if not is_grillo_dir(folder):
        return 0
    folder = folder.resolve()
    found = []
    for p in psutil.process_iter(["exe"]):
        try:
            exe = p.info["exe"]
            if p.pid != os.getpid() and exe and Path(exe).resolve().is_relative_to(folder):
                p.terminate()
                found.append(p)
        except (psutil.Error, OSError, ValueError):
            continue
    _, alive = psutil.wait_procs(found, timeout=5)
    for p in alive:
        try:
            p.kill()
        except psutil.Error:
            pass
    return len(found)


def remove_user_data() -> None:
    """Impostazioni, dizionario e cronologia in %APPDATA%\\Grillo, e le chiavi Grillo:* della Gestione
    credenziali: dopo la disinstallazione non resta niente."""
    folder = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "Grillo"
    if folder.name == "Grillo" and folder.is_dir():
        shutil.rmtree(folder, ignore_errors=True)
        log.info("Tolta %s", folder)
    try:
        import pywintypes
        import win32cred

        try:
            names = [c["TargetName"] for c in win32cred.CredEnumerate("Grillo:*", 0)]
        except pywintypes.error:
            names = []
        for name in names:
            win32cred.CredDelete(name, win32cred.CRED_TYPE_GENERIC, 0)
        log.info("Tolte %d chiavi dalla Gestione credenziali", len(names))
    except Exception as e:
        log.warning("Chiavi non tolte dalla Gestione credenziali: %s", e)


def main() -> None:
    parser = argparse.ArgumentParser(prog="grillo.installa_passi", description=__doc__)
    parser.add_argument("--ferma", action="store_true", help="close Grillo if it runs from --cartella", dest='stop')
    parser.add_argument("--pulisci-dati", action="store_true", help="remove the user's settings, memory and keys")
    parser.add_argument("--cartella", type=Path, help="the Grillo folder", dest='folder')
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.stop and args.folder:
        print(f"Fermati {stop_running(args.folder)} processi")
    if args.pulisci_dati:
        remove_user_data()


if __name__ == "__main__":
    main()
