# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""The system task \Grillo\Aggiorna: code updates, rollbacks and voices for the all-users install.

    python -I -m grillo.installa_passi --apply-pending --folder "<install folder>"

It runs as SYSTEM, started by a user with schtasks (system_task.py), because in Program Files the user cannot
write. It reads one request from the inbox, %PROGRAMDATA%\Grillo\arrivo, where every user can write: everything
there is untrusted. So, in this order:

1. the inbox is copied, file by file, into state\lavoro (a folder only SYSTEM and the administrators can write,
   its ACL is set by the installer), never following links, junctions or other reparse points, and refusing files
   with more than one hard link, folders, too many files or too many bytes; from then on only the copy is used;
2. richiesta.json is read with a size limit and checked strictly (the actions, the exact keys and types);
3. applica: the Ed25519 signature is checked again with the keys of the installed code, then SHA-256 and size of
   the zip, BASE, the minimum packages, the entries of the zip (no binaries), and a version newer than the
   installed one and not discarded; then the folders are swapped as aggiorna.applica does, and the .pyc are
   prepared (Python cannot write them in Program Files);
   torna_indietro: only to grillo.vecchia, which was checked when it came in, one step;
   voce: the SHA-256 comes from the installed catalog (Piper) or from the installed modelli.sha256 (Kokoro),
   never from the inbox;
4. the outcome goes to state\esito.json (users can read it), and the inbox is emptied.

Nothing here reads a user's profile: no settings, no grillo.config (they would open %APPDATA% files), and the
texts are English (the user's supervisor translates them).
"""

import compileall
import hashlib
import json
import logging
import os
import re
import secrets
import stat
import sys
import time
from pathlib import Path
from typing import Callable

from . import aggiorna, install_mode, model_urls
from .i18n import _

log = logging.getLogger("grillo.apply_pending")

# The inbox, before anything is copied. The biggest request is the Kokoro voice: kokoro-v1.0.onnx (about 310 MB)
# and voices-v1.0.bin (about 27 MB); a Piper voice is about 63 MB, a code update at most aggiorna.MAX_ZIP (50 MB).
# A request has at most 4 files. Above these limits nothing is copied: a user cannot fill the system disk.
MAX_INBOX_BYTES = 400 << 20
MAX_INBOX_FILES = 8
MAX_REQUEST = 4096                 # richiesta.json
MAX_MANIFEST, MAX_SIGNATURE = 1 << 16, 1 << 10   # as aggiorna.check() downloads them
REQUEST = "richiesta.json"
OUTCOME = "esito.json"
WORK = "lavoro"
VERSION_RE = re.compile(r"\d+(\.\d+){0,3}")
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
KOKORO = "kokoro"
# Names of processes that may be a Grillo when their executable cannot be read.
GRILLO_NAMES = {"python.exe", "pythonw.exe", "grillo_lettore.exe", "python", "pythonw"}
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class Refused(Exception):
    """The request is not valid. The text is English, translated by whoever says it."""


def _refused() -> Refused:
    return Refused(_("The request to the update task is not valid: I am discarding it."))


# --- links, copies and clean-ups ---------------------------------------------------------------------------------

def _is_link(path: Path, st: os.stat_result | None = None) -> bool:
    """A symbolic link, a junction or any other reparse point (they all lead somewhere else)."""
    st = st or os.lstat(path)
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & _REPARSE)


def _wipe(folder: Path, deep: bool = True) -> None:
    """Empties the folder without following anything: a link is removed itself, never what it points to.
    deep=False for a folder users can write (the inbox): a subfolder is removed only if empty, never walked into,
    because between the check and the walk a user could turn it into a junction to a system folder."""
    with os.scandir(folder) as it:
        entries = list(it)
    for entry in entries:
        path = Path(entry.path)
        try:
            st = os.lstat(path)
            if _is_link(path, st):
                if stat.S_ISDIR(st.st_mode) or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_DIRECTORY:
                    os.rmdir(path)  # a junction or directory link (Windows): RemoveDirectory takes away the link only
                else:
                    os.unlink(path)
            elif stat.S_ISDIR(st.st_mode):
                if deep:
                    _wipe(path)
                os.rmdir(path)
            else:
                os.unlink(path)
        except OSError:
            log.exception("Cannot remove %s", path)


def _fresh_folder(folder: Path) -> None:
    """The folder, empty and real: a link in its place is removed (not followed) and a real folder made."""
    try:
        st = os.lstat(folder)
    except FileNotFoundError:
        folder.mkdir(parents=True)
        return
    if _is_link(folder, st) or not stat.S_ISDIR(st.st_mode):
        try:
            os.rmdir(folder)
        except OSError:
            os.unlink(folder)
        folder.mkdir()
        return
    _wipe(folder)


def _open_untrusted(path: Path) -> int:
    """A read-only descriptor of the file itself: a reparse point is opened as it is (and then refused), never
    followed. On Windows the open asks for identification only, so a named pipe cannot impersonate SYSTEM."""
    if sys.platform != "win32":
        return os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    import ctypes
    import msvcrt
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                wintypes.DWORD, wintypes.HANDLE]
    GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING = 0x80000000, 0x1, 3
    FILE_FLAG_OPEN_REPARSE_POINT, FILE_FLAG_SEQUENTIAL_SCAN = 0x00200000, 0x08000000
    SECURITY_SQOS_PRESENT, SECURITY_IDENTIFICATION = 0x00100000, 0x00010000
    # FILE_SHARE_READ only: while it is copied nobody writes it.
    handle = k32.CreateFileW(str(path), GENERIC_READ, FILE_SHARE_READ, None, OPEN_EXISTING,
                             FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_SEQUENTIAL_SCAN | SECURITY_SQOS_PRESENT
                             | SECURITY_IDENTIFICATION, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except OSError:
        k32.CloseHandle(handle)
        raise


def copy_inbox(inbox: Path, work: Path) -> None:
    """Copies the inbox into work (already empty), or Refused. Only plain files at the top level, each with one link,
    within the limits; each is checked again on its open descriptor, so a file swapped after the listing is refused."""
    try:
        st = os.lstat(inbox)
    except OSError:
        raise _refused() from None
    if _is_link(inbox, st) or not stat.S_ISDIR(st.st_mode):
        raise _refused()
    listed = []
    with os.scandir(inbox) as it:
        entries = list(it)
    for entry in entries:
        st = os.lstat(entry.path)
        if _is_link(Path(entry.path), st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            log.warning("Inbox: %s is not a plain file", entry.name)
            raise _refused()
        listed.append((entry.name, st))
    if len(listed) > MAX_INBOX_FILES or sum(st.st_size for _, st in listed) > MAX_INBOX_BYTES:
        log.warning("Inbox: %d files, %d bytes: too much", len(listed), sum(st.st_size for _, st in listed))
        raise _refused()
    budget = MAX_INBOX_BYTES
    for name, before in listed:
        try:
            fd = _open_untrusted(inbox / name)
        except OSError:
            log.warning("Inbox: %s cannot be opened without following it", name)
            raise _refused() from None
        with open(fd, "rb") as source:
            now = os.fstat(source.fileno())
            if (_is_link(inbox / name, now) or not stat.S_ISREG(now.st_mode) or now.st_nlink != 1
                    or (now.st_ino, now.st_dev) != (before.st_ino, before.st_dev)):
                log.warning("Inbox: %s changed while it was read", name)
                raise _refused()
            with open(work / name, "xb") as copy:
                while block := source.read(1 << 20):
                    budget -= len(block)
                    if budget < 0:
                        raise _refused()
                    copy.write(block)


def _read_limited(path: Path, maximum: int) -> bytes:
    with open(path, "rb") as f:
        data = f.read(maximum + 1)
    if len(data) > maximum:
        raise _refused()
    return data


# --- the request -------------------------------------------------------------------------------------------------

def read_request(work: Path) -> dict:
    """The request, checked: the action, its keys and their types, nothing more."""
    try:
        request = json.loads(_read_limited(work / REQUEST, MAX_REQUEST).decode("utf-8"))
    except (OSError, ValueError):
        raise _refused() from None
    if not isinstance(request, dict) or type(request.get("azione")) is not str:
        raise _refused()
    action = request["azione"]
    keys = {"applica": {"azione", "versione"}, "torna_indietro": {"azione"}, "voce": {"azione", "nome"}}.get(action)
    if keys is None or set(request) != keys:
        raise _refused()
    if action == "applica" and not (type(request["versione"]) is str and VERSION_RE.fullmatch(request["versione"])):
        raise _refused()
    if action == "voce" and not (type(request["nome"]) is str and NAME_RE.fullmatch(request["nome"])):
        raise _refused()
    return request


def _expected_files(request: dict) -> set[str]:
    action = request["azione"]
    if action == "applica":
        name = f"grillo-{request['versione']}"
        return {f"{name}.zip", f"{name}.json", f"{name}.json.sig"}
    if action == "voce":
        return set(_voice_files(request["nome"]))
    return set()


# --- the installed version ---------------------------------------------------------------------------------------

def installed_version(root: Path) -> tuple[str, int]:
    """VERSION and BASE of the installed code, read from grillo\\version.py (not imported: root may not be the code
    that runs, in the tests)."""
    text = (root / "grillo" / "version.py").read_text(encoding="utf-8")
    version = re.search(r'^VERSION\s*=\s*"([^"]+)"', text, re.M)
    base = re.search(r"^BASE\s*=\s*(\d+)", text, re.M)
    if not version or not base:
        raise aggiorna.ErroreAggiornamento(_("The installed version cannot be read"))
    return version.group(1), int(base.group(1))


def _compile(root: Path) -> None:
    if not compileall.compile_dir(str(root / "grillo"), quiet=1, workers=1):
        log.warning("Some .pyc files were not prepared")


# --- the actions -------------------------------------------------------------------------------------------------

def _apply(root: Path, work: Path, keys: tuple[str, ...], version: str) -> dict:
    A = aggiorna
    name = f"grillo-{version}"
    manifest = A.verify_manifest(_read_limited(work / f"{name}.json", MAX_MANIFEST),
                                 _read_limited(work / f"{name}.json.sig", MAX_SIGNATURE), keys)
    if not isinstance(manifest, dict) or str(manifest.get("versione")) != version:
        raise A.ErroreAggiornamento(_("The manifest does not match the release"))
    now_version, now_base = installed_version(root)
    if A.numbers(version) <= A.numbers(now_version) or version in A.discarded(root):
        raise A.ErroreAggiornamento(_("This version is not newer than the installed one: I am discarding it"))
    try:
        base, sha256, size = int(manifest["base"]), str(manifest["sha256"]), int(manifest["dimensione"])
        minimums = manifest.get("pacchetti_minimi", {})
    except (KeyError, TypeError, ValueError):
        raise A.ErroreAggiornamento(_("The manifest does not match the release")) from None
    if base != now_base or not isinstance(minimums, dict) or not A.packages_ok(minimums):
        raise A.ErroreAggiornamento(_("Grillo {version} is available, but it needs the full package: download it "
                                        "from the releases page.").format(version=version))
    z = work / f"{name}.zip"
    h, total = hashlib.sha256(), 0
    with open(z, "rb") as f:
        while block := f.read(1 << 20):
            total += len(block)
            h.update(block)
    if size > A.MAX_ZIP or total != size or h.hexdigest() != sha256:
        raise A.ErroreAggiornamento(_("The downloaded update fails the check: I am discarding it"))
    A.prepare(z, A.Available(version, str(manifest.get("note", "")), base, minimums, "", sha256, size), root)
    try:
        applied = A.applica(root)
    except A.ErroreAggiornamento as e:  # a folder was locked: the files were fine, the user may ask again
        return {"esito": "non_applicato", "messaggio": str(e)}
    if applied != version:
        raise A.ErroreAggiornamento(_("I could not apply the update: a Grillo folder was locked. I will try again at "
                                        "the next start."))
    # Nobody counts the starts of an all-users install (avvio.py writes nothing there): no trial left behind,
    # the user goes back from the menu (torna_indietro).
    A.mark_succeeded(root)
    _compile(root)
    return {"esito": "applicato", "versione": version}


def _go_back(root: Path) -> dict:
    if not (root / "grillo.vecchia").is_dir():
        return {"esito": "niente", "messaggio": _("There is no previous version to go back to.")}
    version = aggiorna._read(aggiorna._cart(root) / "stato.json", {}).get("ultima", "")
    aggiorna._go_back(root, str(version), requested=True)  # grillo.vecchia becomes grillo: one step, never two
    _compile(root)
    return {"esito": "tornato_indietro", "versione": installed_version(root)[0]}


def _voice_files(name: str) -> dict[str, str]:
    """{file name: SHA-256} of a voice, from the installed code only. Refused if it is not a known voice."""
    if name == KOKORO:
        return {model_urls.KOKORO_MODEL: "", model_urls.KOKORO_VOICES: ""}
    voice = next((v for v in model_urls.ALL_PIPER_VOICES if v["nome"] == name), None)
    if voice is None:
        raise _refused()
    return {name + ".onnx": voice["sha256"]["onnx"], name + ".onnx.json": voice["sha256"]["json"]}


def _kokoro_hashes(root: Path) -> dict[str, str]:
    """The SHA-256 of the Kokoro files in modelli.sha256 of the install (it changes only with a new BASE)."""
    try:
        lines = (root / "modelli.sha256").read_text(encoding="utf-8").splitlines()
    except OSError:
        raise _refused() from None
    found = {}
    for line in lines:
        parts = line.split()
        if len(parts) == 2 and parts[1].startswith(KOKORO + "/"):
            found[parts[1][len(KOKORO) + 1:]] = parts[0].lower()
    return found


def _voice(root: Path, work: Path, name: str) -> dict:
    files = _voice_files(name)
    if name == KOKORO:
        known = _kokoro_hashes(root)
        files = {f: known.get(f, "") for f in files}
        target = root / "modelli" / "kokoro"
    else:
        target = root / "modelli" / "piper"
    for file, expected in files.items():
        h = hashlib.sha256()
        with open(work / file, "rb") as f:
            while block := f.read(1 << 20):
                h.update(block)
        if not re.fullmatch(r"[0-9a-f]{64}", expected) or h.hexdigest() != expected:
            log.warning("Voice %s: %s does not match", name, file)
            raise _refused()
    target.mkdir(parents=True, exist_ok=True)
    # The .json, which makes a Piper voice appear in the lists, goes last (as download_voices.py does).
    for file in sorted(files, key=lambda f: f.endswith(".json")):
        part = target / (file + ".parte")
        with open(work / file, "rb") as source, open(part, "wb") as out:
            while block := source.read(1 << 20):
                out.write(block)
        os.replace(part, target / file)
    return {"esito": "voce_installata", "nome": name}


# --- the task --------------------------------------------------------------------------------------------------

def run(root: Path, inbox: Path, state: Path, keys: tuple[str, ...], running_elsewhere: Callable[[], bool]) -> dict:
    """Carries out the request in the inbox. The outcome, also written to state\\esito.json with a new "id"."""
    work = state / WORK
    try:
        if aggiorna._cart(root).resolve() != state.resolve():
            raise RuntimeError(f"State folder {state} is not the one of {root}")
        _fresh_folder(work)
        copy_inbox(inbox, work)
        request = read_request(work)
        if {p.name for p in work.iterdir()} != _expected_files(request) | {REQUEST}:
            raise _refused()
        action = request["azione"]
        if action in ("applica", "torna_indietro") and running_elsewhere():
            outcome = {"esito": "occupato"}  # never swap the folders under a Grillo that runs
        elif action == "applica":
            outcome = _apply(root, work, keys, request["versione"])
        elif action == "torna_indietro":
            outcome = _go_back(root)
        else:
            outcome = _voice(root, work, request["nome"])
    except (Refused, aggiorna.ErroreAggiornamento) as e:
        log.warning("Request refused: %s", e)
        outcome = {"esito": "rifiutato", "messaggio": str(e)}
    except Exception as e:
        log.exception("Request failed")
        outcome = {"esito": "errore", "messaggio": f"{type(e).__name__}: {e}"}
    finally:
        for folder in (work, inbox):
            try:
                if os.path.lexists(folder) and not _is_link(folder):
                    _wipe(folder, deep=folder == work)
            except OSError:
                log.exception("Cannot empty %s", folder)
    outcome["id"] = secrets.token_hex(16)
    outcome["quando"] = time.time()
    aggiorna._write(state / OUTCOME, outcome)
    log.info("Outcome: %s", outcome)
    return outcome


# --- the real "running elsewhere" ----------------------------------------------------------------------------------

def requester(inbox: Path) -> str | None:
    """DOMAIN\\name of the owner of richiesta.json: who made the request (a user cannot give a file to someone
    else). None if it is not known: then every Grillo counts."""
    if sys.platform != "win32":
        return None
    try:
        import win32security

        sd = win32security.GetFileSecurity(str(inbox / REQUEST), win32security.OWNER_SECURITY_INFORMATION)
        name, domain, _kind = win32security.LookupAccountSid(None, sd.GetSecurityDescriptorOwner())
        return f"{domain}\\{name}"
    except Exception:
        log.warning("Owner of the request not known", exc_info=True)
        return None


def grillo_running_elsewhere(root: Path, asking: str | None) -> bool:
    """A Grillo of this install runs for someone other than who asks, in any session (SYSTEM sees them all).
    The one who asks is closing his own Grillo to update it. A process whose executable cannot be read counts
    if its name is one of Grillo's: busy rather than overwrite an install in use."""
    import psutil

    root = Path(os.path.normcase(os.path.abspath(root)))
    asking = (asking or "").casefold()
    for p in psutil.process_iter(["exe", "name", "username"]):
        try:
            if p.pid == os.getpid():
                continue
            info = p.info
            user = (info.get("username") or "").casefold()
            if asking and user == asking:
                continue
            exe = info.get("exe")
            if exe:
                if Path(os.path.normcase(os.path.abspath(exe))).is_relative_to(root):
                    return True
            elif (info.get("name") or "").lower() in GRILLO_NAMES:
                return True
        except (psutil.Error, OSError, ValueError):
            continue
    return False


def main(folder: Path) -> int:
    """The task's entry point. 0: an outcome was written; 2: the folder is not this all-users install."""
    os.environ["GRILLO_LANGUAGE"] = "en"  # no user here: no settings file is opened to choose the language
    root = Path(folder).resolve()
    if os.path.normcase(str(root)) != os.path.normcase(str(Path(__file__).resolve().parent.parent)) \
            or not install_mode.all_users(root):
        log.error("%s is not the all-users install of this code", folder)
        return 2
    state = install_mode.state_dir(root)
    try:
        logging.basicConfig(filename=str(state / "attivita.log"), filemode="w", level=logging.INFO,
                            format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    except OSError:
        pass
    inbox = install_mode.inbox_dir()
    asking = requester(inbox)
    run(root, inbox, state, aggiorna.KEYS, lambda: grillo_running_elsewhere(root, asking))
    return 0
