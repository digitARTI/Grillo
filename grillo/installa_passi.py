# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""The installation steps without windows: closing Grillo and removing the user's data.

    python -m grillo.installa_passi --stop --folder DIR         closes Grillo if it runs from DIR
    python -m grillo.installa_passi --clean-data                removes the user's settings, memory and keys
    python -I -m grillo.installa_passi --apply-pending --folder DIR
                                                                the system task \Grillo\Aggiorna (all-users install,
                                                                as SYSTEM): carries out the requests in the inbox
    python -I -m grillo.installa_passi --torna-indietro --folder DIR
                                                                as an administrator (all-users install): puts the
                                                                previous version back, one step

The Italian spellings --ferma, --pulisci-dati and --cartella are compiled into every installer and uninstaller up to
0.2.1 (and the installer's StopGrillo still writes them, see installatore/grillo.iss): they are accepted forever,
hidden from --help (docs/compat-contracts.md 5.7).

They are called by the Inno installer (installatore/grillo.iss) and also used by grillo/installa.py. They are in a separate
module because they must not import Qt or Grillo's settings: importing them opens the user's file and may
write to it (the .env import), and an installer must not touch the data it is about to keep or remove.
"""

import argparse
import logging
import os
import shutil
import sys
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


# The Italian spellings -> the English option with the same dest
ITALIAN_FLAGS = {"--ferma": "--stop", "--pulisci-dati": "--clean-data", "--cartella": "--folder"}


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="grillo.installa_passi", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--stop", action="store_true", help="close Grillo if it runs from --folder", dest="stop")
    parser.add_argument("--clean-data", action="store_true", help="remove the user's settings, memory and keys",
                        dest="clean_data")
    parser.add_argument("--apply-pending", action="store_true", dest="apply_pending",
                        help="as SYSTEM: carry out the request waiting in the inbox (all-users install of --folder)")
    parser.add_argument("--torna-indietro", action="store_true", dest="roll_back",
                        help="elevated: put the previous version back (all-users install of --folder)")
    parser.add_argument("--folder", type=Path, help="the Grillo folder", dest="folder")
    hidden = {"help": argparse.SUPPRESS, "default": argparse.SUPPRESS}
    parser.add_argument("--ferma", action="store_true", dest="stop", **hidden)
    parser.add_argument("--pulisci-dati", action="store_true", dest="clean_data", **hidden)
    parser.add_argument("--cartella", type=Path, dest="folder", **hidden)
    return parser.parse_args(argv)


def main() -> None:
    args = parse_arguments()
    if args.apply_pending:
        if not args.folder:
            sys.exit(2)
        from . import apply_pending  # it sets up its own log, in the state folder

        sys.exit(apply_pending.main(args.folder))
    if args.roll_back:
        if not args.folder:
            sys.exit(2)
        from . import apply_pending

        logging.basicConfig(level=logging.INFO, format="%(message)s")
        sys.exit(apply_pending.rollback_as_admin(args.folder))
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.stop and args.folder:
        print(f"Stopped {stop_running(args.folder)} processes")
    if args.clean_data:
        remove_user_data()


if __name__ == "__main__":
    main()
