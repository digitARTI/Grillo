# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""The installation steps without windows: closing Grillo and removing the user's data.

    python -m grillo.installa_passi --stop --folder DIR         closes Grillo if it runs from DIR
    python -m grillo.installa_passi --clean-data                removes the user's settings, memory and keys (and, in
                                                                an all-users install, the models the account
                                                                downloaded)
    python -I -m grillo.installa_passi --apply-pending --folder DIR
                                                                the system task \Grillo\Aggiorna (all-users install,
                                                                as SYSTEM): carries out the requests in the inbox
    python -I -m grillo.installa_passi --go-back --folder DIR
                                                                as an administrator (all-users install): puts the
                                                                previous version back, one step
    python -I -m grillo.installa_passi --copy-voices OLD --folder DIR
                                                                the elevated installer, from a per-user install
                                                                to the all-users one: the Piper voices of the
                                                                catalog that DIR lacks, checked against it

The Italian spellings --ferma, --pulisci-dati and --cartella are compiled into every installer and uninstaller up to
0.2.1 (and the installer's StopGrillo still writes them, see installatore/grillo.iss): they are accepted forever,
hidden from --help (docs/compat-contracts.md 5.7).

They are called by the Inno installer (installatore/grillo.iss) and also used by grillo/installa.py. They are in a separate
module because they must not import Qt or Grillo's settings: importing them opens the user's file and may
write to it (the .env import), and an installer must not touch the data it is about to keep or remove.
"""

import argparse
import hashlib
import logging
import os
import shutil
import stat
import sys
import uuid
from pathlib import Path

import psutil

log = logging.getLogger("grillo.installa")


def is_grillo_dir(folder: Path) -> bool:
    """A folder where Grillo is installed: only there are processes closed and files deleted."""
    return (folder / "grillo" / "installa.py").is_file() and (folder / "python" / "pythonw.exe").is_file()


def stop_running(folder: Path) -> int:
    """Closes the Grillo and the agent that run from that folder (except this process).

    Only its own programs, python\\ and nativo\\: the uninstaller that asks for this runs from the same folder
    (unins000.exe), and closing it made it end with 15 although everything was removed."""
    if not is_grillo_dir(folder):
        return 0
    folder = folder.resolve()
    own = [folder / "python", folder / "nativo"]
    found = []
    for p in psutil.process_iter(["exe"]):
        try:
            exe = p.info["exe"]
            if p.pid != os.getpid() and exe and any(Path(exe).resolve().is_relative_to(d) for d in own):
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


def remove_downloads(root: Path | None = None) -> int:
    """All-users install (root, else this code's install): the models the account running this downloaded into its
    data folder, %LOCALAPPDATA%\\Grillo\\modelli, and their request (model_fetch.REQUEST); the folders they leave
    empty go too. Only those names, never through a symbolic link or a junction. In a per-user install they are in the
    install folder, which the uninstaller removes: nothing here. The files removed."""
    from . import install_mode, model_files
    from .apply_pending import _is_link

    if not install_mode.all_users(root):
        return 0
    data = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Grillo"
    base = data / "modelli"
    names = [f.path for group in model_files.GROUPS.values() for f in group]
    names += [f"{model_files.WHISPER_DIR}/refs/main", "richiesta.json"]
    names += [name + ".parte" for name in names]

    def plain(path: Path) -> bool:   # path and every folder from data down to it exist and lead nowhere else
        try:
            inside = [data / p for p in reversed(path.relative_to(data).parents[:-1])]
            return all(not _is_link(p) for p in (data, *inside, path))
        except OSError:
            return False

    removed = 0
    for name in names:
        path = base / name
        if plain(path) and path.is_file():
            try:
                path.unlink()
                removed += 1
            except OSError as e:
                log.warning("Not removed %s: %s", path, e)
    folders = {p for name in names for p in (base / name).parents if p == base or base in p.parents}
    for folder in sorted(folders, key=lambda p: len(p.parts), reverse=True):
        if plain(folder):
            try:
                folder.rmdir()   # only if empty: anything else stays
            except OSError:
                pass
    if removed:
        log.info("Removed %d downloaded model files from %s", removed, base)
    return removed


def remove_user_data(root: Path | None = None) -> None:
    """Settings, dictionary and history in %APPDATA%\\Grillo, the models downloaded into the account's data folder
    (remove_downloads), and the Grillo:* keys of the Credential Manager: after uninstalling nothing is left."""
    folder = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "Grillo"
    if folder.name == "Grillo" and folder.is_dir():
        shutil.rmtree(folder, ignore_errors=True)
        log.info("Removed %s", folder)
    try:
        remove_downloads(root)
    except Exception as e:
        log.warning("Downloaded models not removed: %s", e)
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


def _copy_checked(source: Path, target: Path, size: int, sha256: str) -> bool:
    """source into target (a new file) if it is a plain file of exactly that size and SHA-256; False (and nothing left
    behind) otherwise. source is opened as it is, never through a reparse point, with identification only."""
    from .apply_pending import _REPARSE, _open_handle

    try:
        fd = _open_handle(source)
    except OSError:
        return False
    h, done = hashlib.sha256(), 0
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or getattr(st, "st_file_attributes", 0) & _REPARSE or st.st_size != size:
            return False
        with open(target, "xb") as out:
            while block := os.read(fd, min(1 << 20, size + 1 - done)):
                done += len(block)
                if done > size:
                    break
                h.update(block)
                out.write(block)
    except OSError:
        done = -1
    finally:
        os.close(fd)
    if done == size and h.hexdigest() == sha256:
        return True
    target.unlink(missing_ok=True)
    return False


def copy_voices(source: Path, root: Path) -> list[str]:
    """The Piper voices of the catalog that are in source (modelli\\piper of the per-user install being replaced) and
    missing in root\\modelli\\piper: each file copied only if its size and SHA-256 are those of the catalog of this
    code. The elevated installer runs it on a folder the user can change: nothing he could choose reaches Program
    Files, and a voice outside the catalog cannot be checked, so it is not copied. The names of the voices copied."""
    from . import model_urls

    target = root / "modelli" / "piper"
    copied = []
    for voice in model_urls.ALL_PIPER_VOICES:
        name = voice["nome"]
        files = [(name + ".onnx", voice["dimensione"]["onnx"], voice["sha256"]["onnx"]),
                 (name + ".onnx.json", voice["dimensione"]["json"], voice["sha256"]["json"])]
        if all((target / f).exists() for f, _, _ in files) or not (source / files[0][0]).exists():
            continue
        target.mkdir(parents=True, exist_ok=True)
        new = {f: target / f"{f}.{uuid.uuid4().hex}.tmp" for f, _, _ in files}
        if all(_copy_checked(source / f, new[f], size, sha) for f, size, sha in files):
            for f, _, _ in files:
                os.replace(new[f], target / f)
            copied.append(name)
            log.info("Copied the voice %s", name)
        else:
            log.warning("The voice %s of the old install is not the catalog's: not copied", name)
        for path in new.values():
            path.unlink(missing_ok=True)
    return copied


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
    parser.add_argument("--go-back", action="store_true", dest="roll_back",
                        help="elevated: put the previous version back (all-users install of --folder)")
    parser.add_argument("--copy-voices", type=Path, dest="copy_voices", metavar="OLD",
                        help="elevated installer: copy into --folder the catalog's Piper voices found in OLD")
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
    if args.copy_voices:
        if not args.folder:
            sys.exit(2)
        print(f"Copied {len(copy_voices(args.copy_voices, args.folder))} voices")
        return
    if args.stop and args.folder:
        print(f"Stopped {stop_running(args.folder)} processes")
    if args.clean_data:
        remove_user_data(args.folder)


if __name__ == "__main__":
    main()
