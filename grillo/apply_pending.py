# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""The system task \Grillo\Aggiorna: code updates, rollbacks and voices for the all-users install.

    python -I -m grillo.installa_passi --apply-pending --folder "<install folder>"

It runs as SYSTEM, started by a user with schtasks (system_task.py), because in Program Files the user cannot
write. Each user leaves his request in his own profile, %LOCALAPPDATA%\Grillo\arrivo\richiesta.json, with the
files of the request next to it under fixed names: nobody else can write there, so nobody can take his name or
block him. SYSTEM does not need to know who started it: it looks at the default path of that folder in every user
profile listed in HKLM (ProfileList, trusted), and never writes, renames or deletes anything there (the user cleans
up his own files). For each request, oldest first, at most MAX_REQUESTS_PER_RUN per run:

1. every file is opened by handle (CreateFileW, the reparse point itself and never what it points to, and with
   identification only, so a named pipe cannot impersonate SYSTEM), and on that handle: a plain file with one link
   and no reparse point, its final path (GetFinalPathNameByHandle) exactly the expected one under the real
   profile folder from HKLM (a junction swapped in anywhere along the path shows here), its owner that user or
   the Administrators group (his supervisor may run elevated), and a size limit. It is copied by content into stato\lavoro (only SYSTEM and the administrators write there);
   from then on only the copy is used. Anything that does not fit refuses that request only;
2. the request is checked strictly: the action, the exact keys and types, a uuid4 "id". A request already
   served (same id in stato\esiti\<SID>.json) is not served again until the user writes a new one;
3. applica: the Ed25519 signature again, with the keys of the installed code; SHA-256 and size of the zip, BASE,
   the minimum packages, the entries of the zip (no binaries), a version newer than the installed one and not
   discarded; then the folders are swapped as aggiorna.applica does (the zip is extracted into grillo.nuova, next
   to grillo, on the same volume) and the .pyc are prepared (Python cannot write them in Program Files);
   voce: the SHA-256 comes from the installed catalog (Piper) or from the installed modelli.sha256 (Kokoro),
   never from the inbox;
4. the outcome goes to stato\esiti\<SID>.json, with the id of the request.

Nothing here reads a user's profile: no settings, no grillo.config (they would open %APPDATA% files), and the
texts are English (the user's supervisor translates them). The log names SIDs and fixed file names only.
"""

import compileall
import hashlib
import json
import logging
import ntpath
import os
import re
import stat
import sys
import time
from pathlib import Path
from typing import Callable

from . import aggiorna, install_mode, model_urls
from .i18n import _

log = logging.getLogger("grillo.apply_pending")

MAX_REQUEST = 4096                 # richiesta.json
MAX_REQUESTS_PER_RUN = 10          # a PC with dozens of users: the rest waits for the next run
REQUEST = "richiesta.json"
MAX_MANIFEST, MAX_SIGNATURE = 1 << 16, 1 << 10   # as aggiorna.check() downloads them
# The Kokoro files: kokoro-v1.0.onnx is about 310 MB, voices-v1.0.bin about 27 MB. The Piper files have their exact
# size in the catalog, the zip at most aggiorna.MAX_ZIP: no request can fill the system disk.
MAX_KOKORO_FILE = 400 << 20
WORK = "lavoro"
OUTCOMES = "esiti"
# The SID of a user account: local or domain (S-1-5-21-a-b-c-rid) or Microsoft Entra ID (S-1-12-1-a-b-c-d).
# Every part is a 32-bit number. Never a well-known SID (SYSTEM, the service accounts, Administrators...).
SID_RE = re.compile(r"S-1-(?:5-21|12-1)-[0-9]{1,10}-[0-9]{1,10}-[0-9]{1,10}-[0-9]{1,10}", re.ASCII)
PROFILE_LIST = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList"
ID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", re.ASCII)
VERSION_RE = re.compile(r"[0-9]+(\.[0-9]+){0,3}", re.ASCII)
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", re.ASCII)
KOKORO = "kokoro"
SYSTEM_SID, ADMINISTRATORS_SID = "S-1-5-18", "S-1-5-32-544"
# Names of processes that may be a Grillo when their executable cannot be read.
GRILLO_NAMES = {"python.exe", "pythonw.exe", "grillo_lettore.exe", "python", "pythonw"}
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class Refused(Exception):
    """The request is not valid. The text is English, translated by whoever says it."""


def _refused() -> Refused:
    return Refused(_("The request to the update task is not valid: I am discarding it."))


# --- what the handle says (Windows; elsewhere enough for the tests) -------------------------------------------------

def _is_link(path: Path, st: os.stat_result | None = None) -> bool:
    """A symbolic link, a junction or any other reparse point (they all lead somewhere else)."""
    st = st or os.lstat(path)
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & _REPARSE)


def _open_handle(path: Path) -> int:
    """A read-only descriptor of the file itself: a reparse point is opened as it is (and then refused), never
    followed. On Windows the open asks for identification only, so a named pipe cannot impersonate SYSTEM; the
    share mode lets nobody write or delete it while it is copied."""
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


def _final_path(fd: int) -> str:
    """The path the open file really has: GetFinalPathNameByHandle (after every junction and link)."""
    if sys.platform == "win32":
        import ctypes
        import msvcrt
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
        k32.GetFinalPathNameByHandleW.restype = wintypes.DWORD
        buffer = ctypes.create_unicode_buffer(32768)
        n = k32.GetFinalPathNameByHandleW(msvcrt.get_osfhandle(fd), buffer, len(buffer), 0)
        if not n or n >= len(buffer):
            raise ctypes.WinError(ctypes.get_last_error())
        path = buffer.value
        if path.startswith("\\\\?\\UNC\\"):
            return "\\\\" + path[8:]
        return path[4:] if path.startswith("\\\\?\\") else path
    if sys.platform == "darwin":
        import fcntl

        return os.fsdecode(fcntl.fcntl(fd, fcntl.F_GETPATH, b"\0" * 1024).rstrip(b"\0"))
    return os.readlink(f"/proc/self/fd/{fd}")


def _owner_sid(fd: int) -> str | None:
    """The owner of the open file, as a SID string (GetSecurityInfo on the handle). None off Windows."""
    if sys.platform != "win32":
        return None
    import msvcrt

    import win32security

    sd = win32security.GetSecurityInfo(msvcrt.get_osfhandle(fd), win32security.SE_FILE_OBJECT,
                                       win32security.OWNER_SECURITY_INFORMATION)
    return win32security.ConvertSidToStringSid(sd.GetSecurityDescriptorOwner())


def _path_owner_sid(path: Path) -> str | None:
    """The owner of a folder already checked not to be a reparse point. None off Windows."""
    if sys.platform != "win32":
        return None
    import win32security

    sd = win32security.GetFileSecurity(str(path), win32security.OWNER_SECURITY_INFORMATION)
    return win32security.ConvertSidToStringSid(sd.GetSecurityDescriptorOwner())


def _same_path(a: str, b: str) -> bool:
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def read_checked(path: Path, sid: str, maximum: int, into: Path | None = None) -> bytes:
    """The file at path, read by handle: plain, one link, no reparse point, its final path exactly path, its owner
    sid or the Administrators group (an elevated supervisor of that user; an administrator writing in someone else's
    profile is already an administrator: he gains nothing), at most maximum bytes. Into a file (into) or returned.
    Refused otherwise."""
    try:
        fd = _open_handle(path)
    except OSError:
        raise _refused() from None
    with open(fd, "rb") as source:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or getattr(st, "st_file_attributes", 0) & _REPARSE:
            log.warning("Request of %s: %s is not a plain file", sid, path.name)
            raise _refused()
        try:
            final, owner = _final_path(fd), _owner_sid(fd)
        except Exception:
            log.warning("Request of %s: %s cannot be checked", sid, path.name, exc_info=True)
            raise _refused() from None
        if not _same_path(final, str(path)):
            log.warning("Request of %s: %s is somewhere else", sid, path.name)
            raise _refused()
        if owner not in (sid, ADMINISTRATORS_SID):
            log.warning("Request of %s: %s belongs to someone else", sid, path.name)
            raise _refused()
        if st.st_size > maximum:
            raise _refused()
        if into is None:
            data = source.read(maximum + 1)
            if len(data) > maximum:
                raise _refused()
            return data
        budget = maximum
        with open(into, "xb") as copy:
            while block := source.read(1 << 20):
                budget -= len(block)
                if budget < 0:
                    raise _refused()
                copy.write(block)
        return b""


# --- the protected folders (state, work) ---------------------------------------------------------------------------

def _wipe(folder: Path) -> None:
    """Empties a protected folder without following anything: a link is removed itself, never what it points to."""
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
                _wipe(path)
                os.rmdir(path)
            else:
                os.unlink(path)
        except OSError:
            log.exception("Cannot remove an entry of %s", folder.name)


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


def protected_folder(path: Path) -> bool:
    """A real folder (no reparse point) owned by SYSTEM or the Administrators: only they can have made it."""
    try:
        st = os.lstat(path)
        return (stat.S_ISDIR(st.st_mode) and not _is_link(path, st)
                and _path_owner_sid(path) in (SYSTEM_SID, ADMINISTRATORS_SID))
    except Exception:
        return False


# --- the request -------------------------------------------------------------------------------------------------

def parse_request(data: bytes) -> dict:
    """The request, checked: the action, its keys and their types, nothing more."""
    try:
        request = json.loads(data.decode("utf-8"))
    except ValueError:
        raise _refused() from None
    if not isinstance(request, dict) or type(request.get("azione")) is not str:
        raise _refused()
    action = request["azione"]
    # No torna_indietro: going back is for an administrator only (rollback_as_admin), decided by the user.
    keys = {"applica": {"azione", "id", "versione"}, "voce": {"azione", "id", "nome"}}.get(action)
    if keys is None or set(request) != keys or not (type(request["id"]) is str and ID_RE.fullmatch(request["id"])):
        raise _refused()
    if action == "applica" and not (type(request["versione"]) is str and VERSION_RE.fullmatch(request["versione"])):
        raise _refused()
    if action == "voce" and not (type(request["nome"]) is str and NAME_RE.fullmatch(request["nome"])):
        raise _refused()
    return request


def _expected_files(request: dict) -> dict[str, int]:
    """{fixed file name: maximum size} of the files of a request."""
    action = request["azione"]
    if action == "applica":
        name = f"grillo-{request['versione']}"
        return {f"{name}.zip": aggiorna.MAX_ZIP, f"{name}.json": MAX_MANIFEST, f"{name}.json.sig": MAX_SIGNATURE}
    if action == "voce":
        if request["nome"] == KOKORO:
            return {model_urls.KOKORO_MODEL: MAX_KOKORO_FILE, model_urls.KOKORO_VOICES: MAX_KOKORO_FILE}
        voice = _piper_voice(request["nome"])
        return {request["nome"] + ".onnx": voice["dimensione"]["onnx"],
                request["nome"] + ".onnx.json": voice["dimensione"]["json"]}
    return {}


def profiles() -> dict[str, Path]:
    """{SID: default inbox} of every user profile of the PC, from HKLM ProfileList (written by Windows, not by the
    users): <ProfileImagePath>\\AppData\\Local\\Grillo\\arrivo. Only user accounts (SID_RE)."""
    import winreg

    found = {}
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, PROFILE_LIST) as key:
        for i in range(winreg.QueryInfoKey(key)[0]):
            sid = winreg.EnumKey(key, i)
            if not SID_RE.fullmatch(sid):
                continue
            try:
                with winreg.OpenKey(key, sid) as sub:
                    value, kind = winreg.QueryValueEx(sub, "ProfileImagePath")
            except OSError:
                continue
            if kind == winreg.REG_EXPAND_SZ:
                value = winreg.ExpandEnvironmentStrings(value)
            if isinstance(value, str) and ntpath.isabs(value):  # a Windows path, also when tested elsewhere
                found[sid] = Path(value) / "AppData" / "Local" / "Grillo" / "arrivo"
    return found


def pending(inboxes: dict[str, Path]) -> list[tuple[str, Path]]:
    """The requests waiting, (SID, inbox), oldest first."""
    found = []
    for sid, inbox in inboxes.items():
        if not SID_RE.fullmatch(sid):
            continue
        try:
            found.append((os.lstat(inbox / REQUEST).st_mtime_ns, sid, inbox))
        except OSError:
            continue
    return [(sid, inbox) for _t, sid, inbox in sorted(found)]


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


def recover_interrupted(root: Path) -> None:
    """An application cut between the two renames (PC switched off): grillo\\ is missing, grillo.vecchia is there.
    avvio.py does this for the per-user install; here it cannot write."""
    if not (root / "grillo").exists() and (root / "grillo.vecchia").is_dir():
        aggiorna._rename(root / "grillo.vecchia", root / "grillo")
        log.warning("grillo was missing: grillo.vecchia put back in its place")


# --- the actions -------------------------------------------------------------------------------------------------

def _apply(root: Path, work: Path, keys: tuple[str, ...], version: str) -> dict:
    A = aggiorna
    name = f"grillo-{version}"
    manifest = A.verify_manifest((work / f"{name}.json").read_bytes(), (work / f"{name}.json.sig").read_bytes(), keys)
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
    except A.ErroreAggiornamento:  # a folder was locked: the files were fine, the user may ask again
        return {"esito": "non_applicato",
                "messaggio": _("I could not apply the update: a Grillo folder was locked. Press Grillo plus U to try "
                               "again.")}
    if applied != version:
        raise A.ErroreAggiornamento(_("The update could not be prepared: I am discarding it"))
    # Nobody counts the starts of an all-users install (avvio.py writes nothing there): no trial left behind. An
    # administrator goes back with rollback_as_admin (the menu, or the Start menu shortcut).
    A.mark_succeeded(root)
    _compile(root)
    return {"esito": "applicato", "versione": version}


def _piper_voice(name: str) -> dict:
    voice = next((v for v in model_urls.ALL_PIPER_VOICES if v["nome"] == name), None)
    if voice is None:
        raise _refused()
    return voice


def _voice_hashes(root: Path, name: str) -> dict[str, str]:
    """{file name: SHA-256} of a voice, from the installed code only: the catalog (Piper), modelli.sha256 (Kokoro, it
    changes only with a new BASE)."""
    if name != KOKORO:
        voice = _piper_voice(name)
        return {name + ".onnx": voice["sha256"]["onnx"], name + ".onnx.json": voice["sha256"]["json"]}
    try:
        lines = (root / "modelli.sha256").read_text(encoding="utf-8").splitlines()
    except OSError:
        raise _refused() from None
    found = {}
    for line in lines:
        parts = line.split()
        if len(parts) == 2 and parts[1].startswith(KOKORO + "/"):
            found[parts[1][len(KOKORO) + 1:]] = parts[0].lower()
    return {f: found.get(f, "") for f in (model_urls.KOKORO_MODEL, model_urls.KOKORO_VOICES)}


def _voice(root: Path, work: Path, name: str) -> dict:
    files = _voice_hashes(root, name)
    target = root / "modelli" / ("kokoro" if name == KOKORO else "piper")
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
        try:
            with open(work / file, "rb") as source, open(part, "wb") as out:
                while block := source.read(1 << 20):
                    out.write(block)
            os.replace(part, target / file)
        finally:
            part.unlink(missing_ok=True)
    return {"esito": "voce_installata", "nome": name}


# --- the task --------------------------------------------------------------------------------------------------

def _serve(root: Path, inbox: Path, work: Path, keys: tuple[str, ...], sid: str, request: dict,
           running_elsewhere: Callable[[str], bool]) -> dict:
    _fresh_folder(work)
    for name, maximum in _expected_files(request).items():
        read_checked(inbox / name, sid, maximum, into=work / name)
    if request["azione"] == "applica":
        if running_elsewhere(sid):
            return {"esito": "occupato"}  # never swap the folders under a Grillo that runs
        return _apply(root, work, keys, request["versione"])
    return _voice(root, work, request["nome"])


def run(root: Path, inboxes: dict[str, Path], state: Path, keys: tuple[str, ...],
        running_elsewhere: Callable[[str], bool]) -> dict[str, dict]:
    """Serves the requests waiting in the inboxes ({SID: that user's inbox}), one at a time, oldest first, at most
    MAX_REQUESTS_PER_RUN. {SID: outcome} of those served; each outcome is also written to state\\esiti\\<SID>.json
    with the id of its request. running_elsewhere(sid): a Grillo of this install runs for someone other than that
    user."""
    if aggiorna._cart(root).resolve() != state.resolve():
        raise RuntimeError("The state folder is not the one of this install")
    recover_interrupted(root)
    work, outcomes = state / WORK, state / OUTCOMES
    if os.path.lexists(outcomes) and _is_link(outcomes):
        raise RuntimeError("The outcomes folder is a link")
    outcomes.mkdir(exist_ok=True)
    served: dict[str, dict] = {}
    waiting = pending(inboxes)
    for n, (sid, inbox) in enumerate(waiting):
        if len(served) >= MAX_REQUESTS_PER_RUN:
            log.info("%d requests wait for the next run", len(waiting) - n)
            break
        try:
            data = read_checked(inbox / REQUEST, sid, MAX_REQUEST)
        except Refused:
            continue  # who wrote it is not that user: no outcome in his name
        try:
            request = parse_request(data)
        except Refused as e:
            outcome = {"esito": "rifiutato", "messaggio": str(e), "id": ""}
        else:
            if aggiorna._read(outcomes / f"{sid}.json", {}).get("id") == request["id"]:
                continue  # already served: the user writes a new request to ask again
            log.info("Request of %s: %s", sid, request["azione"])
            try:
                outcome = _serve(root, inbox, work, keys, sid, request, running_elsewhere)
            except (Refused, aggiorna.ErroreAggiornamento) as e:
                outcome = {"esito": "rifiutato", "messaggio": str(e)}
            except Exception as e:
                log.exception("Request of %s failed", sid)
                outcome = {"esito": "errore", "messaggio": type(e).__name__}
            finally:
                try:
                    if os.path.lexists(work):
                        _fresh_folder(work)
                except OSError:
                    log.exception("Cannot empty the work folder")
            outcome["id"] = request["id"]
        outcome["quando"] = time.time()
        aggiorna._write(outcomes / f"{sid}.json", outcome)
        log.info("Outcome for %s: %s", sid, outcome["esito"])
        served[sid] = outcome
    return served


# --- the real "running elsewhere" ----------------------------------------------------------------------------------

def account_name(sid: str) -> str | None:
    """DOMAIN\\name of a SID, as psutil gives it. None if it is not known: then every Grillo counts."""
    if sys.platform != "win32":
        return None
    try:
        import win32security

        name, domain, _kind = win32security.LookupAccountSid(None, win32security.ConvertStringSidToSid(sid))
        return f"{domain}\\{name}"
    except Exception:
        log.warning("Account of %s not known", sid)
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


def program_data() -> Path | None:
    """%PROGRAMDATA% as Windows knows it (SHGetKnownFolderPath), not as the environment says."""
    if sys.platform != "win32":
        value = os.environ.get("PROGRAMDATA")
        return Path(value) if value else None
    return install_mode.known_folder(install_mode.FOLDERID_PROGRAM_DATA)


def this_install(root: Path) -> bool:
    """root is the all-users install of the code that runs (never another folder, whatever --folder says)."""
    return os.path.normcase(str(root)) == os.path.normcase(str(Path(__file__).resolve().parent.parent)) \
        and install_mode.all_users(root)


def is_elevated() -> bool:
    """This process runs as an administrator (elevated token). False off Windows."""
    if sys.platform != "win32":
        return False
    import ctypes

    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def rollback_as_admin(folder: Path) -> int:
    """python -I -m grillo.installa_passi --go-back --folder DIR, elevated: grillo.vecchia goes back in place of
    grillo, one step, and the version is discarded. 0: done; 1: no previous version; 2: not an all-users install of
    this code; 3: not elevated. An interrupted swap is repaired first, as the task does."""
    os.environ["GRILLO_LANGUAGE"] = os.environ.get("GRILLO_LANGUAGE") or "en"
    root = Path(folder).resolve()
    if not this_install(root):
        print("Not the all-users install of this Grillo:", folder, file=sys.stderr)
        return 2
    if not is_elevated():
        print("Going back to the previous version needs an administrator: run this elevated.", file=sys.stderr)
        return 3
    recover_interrupted(root)
    if not (root / "grillo.vecchia").is_dir():
        print("There is no previous version to go back to.", file=sys.stderr)
        return 1
    version = aggiorna._read(aggiorna._cart(root) / "stato.json", {}).get("ultima", "")
    aggiorna._go_back(root, str(version), requested=True)
    _compile(root)
    print("Grillo is back to version", installed_version(root)[0])
    return 0


def main(folder: Path) -> int:
    """The task's entry point. 0: the requests were served; 2: the folder is not this all-users install; 3: the
    Grillo folders under %PROGRAMDATA% are not protected (nothing is written, not even the log)."""
    os.environ["GRILLO_LANGUAGE"] = "en"  # no user here: no settings file is opened to choose the language
    root = Path(folder).resolve()
    if not this_install(root):
        return 2
    data = program_data()
    if data is None:
        return 3
    os.environ["PROGRAMDATA"] = str(data)  # install_mode and aggiorna read it: the real one
    grillo_data, state = data / "Grillo", install_mode.state_dir(root)
    if not (protected_folder(grillo_data) and protected_folder(state)):
        return 3
    try:
        logging.basicConfig(filename=str(state / "attivita.log"), filemode="w", level=logging.INFO,
                            format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    except OSError:
        pass
    try:
        inboxes = profiles()
    except OSError:
        log.exception("The profiles cannot be listed")
        return 0
    run(root, inboxes, state, aggiorna.KEYS,
        lambda sid: grillo_running_elsewhere(root, account_name(sid)))
    return 0
