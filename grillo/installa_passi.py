# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""The installation steps without windows: closing Grillo and removing the user's data.

    python -m grillo.installa_passi --ferma --cartella DIR      closes Grillo if it runs from DIR
    python -m grillo.installa_passi --pulisci-dati              removes the user's settings, memory and keys

They are called by the Inno installer (installatore/grillo.iss) and also used by grillo/installa.py. They are in a separate
module because they must not import Qt or Grillo's settings: importing them opens the user's file and may
write to it (the .env import), and an installer must not touch the data it is about to keep or remove.
"""

import argparse
import logging
import os
import shutil
from pathlib import Path

import psutil

log = logging.getLogger("grillo.installa")


def is_grillo_dir(folder: Path) -> bool:
    """A folder where Grillo is installed: only there are processes closed and files deleted."""
    return (folder / "grillo" / "installa.py").is_file() and (folder / "python" / "pythonw.exe").is_file()


def stop_running(folder: Path) -> int:
    """Closes the Grillo and the agent that run from that folder (except this process)."""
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
    """Settings, dictionary and history in %APPDATA%\\Grillo, and the Grillo:* keys of the Credential
    Manager: after uninstalling nothing is left."""
    folder = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "Grillo"
    if folder.name == "Grillo" and folder.is_dir():
        shutil.rmtree(folder, ignore_errors=True)
        log.info("Removed %s", folder)
    try:
        import pywintypes
        import win32cred

        try:
            names = [c["TargetName"] for c in win32cred.CredEnumerate("Grillo:*", 0)]
        except pywintypes.error:
            names = []
        for name in names:
            win32cred.CredDelete(name, win32cred.CRED_TYPE_GENERIC, 0)
        log.info("Removed %d keys from Credential Manager", len(names))
    except Exception as e:
        log.warning("Keys not removed from Credential Manager: %s", e)


def main() -> None:
    parser = argparse.ArgumentParser(prog="grillo.installa_passi", description=__doc__)
    parser.add_argument("--ferma", action="store_true", help="close Grillo if it runs from --cartella", dest='stop')
    parser.add_argument("--pulisci-dati", action="store_true", help="remove the user's settings, memory and keys")
    parser.add_argument("--cartella", type=Path, help="the Grillo folder", dest='folder')
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.stop and args.folder:
        print(f"Stopped {stop_running(args.folder)} processes")
    if args.pulisci_dati:
        remove_user_data()


if __name__ == "__main__":
    main()
