# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""The system task \Grillo\Aggiorna: code updates and voices for the all-users install.

    python -I -m grillo.installa_passi --apply-pending --folder "<install folder>"

It runs as SYSTEM, started by a user with schtasks (system_task.py), because in Program Files the user cannot
write. Each user leaves his request in his own profile, %LOCALAPPDATA%\Grillo\arrivo\richiesta.json, with the
files of the request next to it under fixed names: nobody else can write there, so nobody can take his name or
block him. SYSTEM does not need to know who started it: it looks at the users of the active sessions
(WTSEnumerateSessions, WTSQueryUserToken: who asks has Grillo open, so he is signed in), and never writes, renames or
deletes anything in their profiles (the user cleans up his own files).

Every file of a user is opened AS THAT USER (ImpersonateLoggedOnUser on the reading thread, the folder from
SHGetKnownFolderPath with his token, so a moved known folder works): a junction or a link of the object manager
towards a share then authenticates as him, never as the computer (no NTLM relay), and nothing he cannot read himself
can be read. RevertToSelf comes before anything is written; the copy into stato\lavoro is made as SYSTEM from the
handle opened as him. Opening and copying the files of a session run in a worker thread with a time limit
(READ_TIMEOUT: an oplock or a slow share would hold the task forever otherwise); when it expires the thread is
abandoned (CancelSynchronousIo, daemon, os._exit at the end) and the next session is served. For each request, oldest
first, at most MAX_REQUESTS_PER_RUN per run:

1. every file is opened by handle (CreateFileW, the reparse point itself and never what it points to, and with
   identification only, so a named pipe cannot impersonate the reader), and on that handle: a plain file with one
   link and no reparse point, its final path (GetFinalPathNameByHandle) exactly the expected one under his
   %LOCALAPPDATA%, its owner that user or the Administrators group (his supervisor may run elevated), and a size
   limit. A read that fails (a lock) refuses. It is copied by content into stato\lavoro (only SYSTEM and the
   administrators write there); from then on only the copy is used. Anything that does not fit refuses that request
   only;
2. the request is checked strictly: the action, the exact keys and types, a uuid4 "id". A request already
   served (stato\esiti\<SID>.<id>.json is there) is not served again until the user writes a new one;
3. applica: the Ed25519 signature again, with the keys of the installed code; SHA-256 and size of the zip, BASE,
   the minimum packages, the entries of the zip (no binaries), a version newer than the installed one and not
   discarded; then the folders are swapped as aggiorna.applica does (the zip is extracted into grillo.nuova, next
   to grillo, on the same volume) and the .pyc are prepared (Python cannot write them in Program Files);
   voce: the SHA-256 comes from the installed catalog (Piper) or from the installed modelli.sha256 (Kokoro, asked
   only by older versions: this one downloads it into the user's data), never from the inbox;
   impostazioni_protette: protetto.json is read as data only, checked key by key (secure_settings.validate: no
   path, no program, no unknown key, the minimums of volume and rate) and written to
   stato\protetto\<SID>.json for the copy of Grillo on the UAC prompt (secure_desktop.py), SYSTEM and the
   Administrators only; a Grillo running for someone else does not matter here;
4. the outcome goes to a new file, stato\esiti\<SID>.<id>.json, readable by that user only; his older ones
   are deleted by handle.

At every run, before anything else, the task protects its own folders (secure): %PROGRAMDATA%\Grillo and stato must be
real folders owned by SYSTEM or the Administrators; then each folder gets a protected DACL, without inheritance, from
the top down (SYSTEM and Administrators full control; Users read on Grillo itself only). Whatever a user made there
(owned by someone else, a reparse point, a file with more links) is NEVER removed: by path, with an oplock and a
junction, he would choose what SYSTEM deletes. The task stops (3) and the log names it; the installer cleans up by
renaming the whole folder (Task 8). The task deletes only what it made itself, by handle (delete_own). Outcomes are
new files, esiti\<SID>.<id>.json, readable by that user only; the only other file the users read is scartate.json,
published by the administrator's rollback with a time limit.

Nothing here reads a user's profile as SYSTEM: no settings, no grillo.config (they would open %APPDATA% files), and
the texts are English (the user's supervisor translates them). The log names SIDs and fixed file names only.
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
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

from . import aggiorna, install_mode, model_urls, secure_settings
from .i18n import N_, _, windows_language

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
ID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", re.ASCII)
VERSION_RE = re.compile(r"[0-9]+(\.[0-9]+){0,3}", re.ASCII)
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", re.ASCII)
KOKORO = "kokoro"
SYSTEM_SID, ADMINISTRATORS_SID, USERS_SID = "S-1-5-18", "S-1-5-32-544", "S-1-5-32-545"
READ_TIMEOUT = 30.0                # seconds to open and copy the files of one session
# Access masks and ACE flags of the DACLs (winnt.h): FILE_ALL_ACCESS, read and execute, read; OBJECT_INHERIT_ACE |
# CONTAINER_INHERIT_ACE.
FULL, READ_EXECUTE, READ, INHERIT = 0x1F01FF, 0x1200A9, 0x120089, 0x3
# Names of processes that may be a Grillo when their executable cannot be read (grillo_protetto.exe: a secure copy
# reading a prompt, as SYSTEM, is one too).
GRILLO_NAMES = {"python.exe", "pythonw.exe", "grillo_lettore.exe", "grillo_protetto.exe", "python", "pythonw"}
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class Refused(Exception):
    """The request is not valid. The text is English, translated by whoever says it. why: for the log only, written by
    whoever catches it once the thread is SYSTEM again (see impersonating)."""
    why = ""


class TimedOut(Exception):
    """The files of a session were not read within READ_TIMEOUT."""


@dataclass
class User:
    """A user of an active session: his SID and an impersonation token of his (Windows; None in the tests)."""
    sid: str
    token: object = None


def _refused(why: str = "") -> Refused:
    refused = Refused(_("The request to the update task is not valid: I am discarding it."))
    refused.why = why
    return refused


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


def _open_checked(path: Path, sid: str, maximum: int) -> tuple[int, os.stat_result]:
    """A descriptor of the file at path, opened by handle (as the user, by whoever calls): plain, one link, no reparse
    point, its final path exactly path, its owner sid or the Administrators group (an elevated supervisor of that user;
    an administrator writing in someone else's profile is already an administrator: he gains nothing), at most maximum
    bytes. Refused otherwise; FileNotFoundError if it is not there. Nothing is logged here: see impersonating."""
    try:
        fd = _open_handle(path)
    except FileNotFoundError:
        raise
    except OSError:
        raise _refused() from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or getattr(st, "st_file_attributes", 0) & _REPARSE:
            raise _refused(f"{path.name} is not a plain file")
        try:
            final, owner = _final_path(fd), _owner_sid(fd)
        except Exception as e:
            raise _refused(f"{path.name} cannot be checked ({type(e).__name__})") from None
        if not _same_path(final, str(path)):
            raise _refused(f"{path.name} is somewhere else")
        if owner not in (sid, ADMINISTRATORS_SID):
            raise _refused(f"{path.name} belongs to someone else")
        if st.st_size > maximum:
            raise _refused()
        return fd, st
    except BaseException:
        os.close(fd)
        raise


def _read(fd: int, size: int) -> bytes:
    return os.read(fd, size)


def _read_all(fd: int, maximum: int) -> bytes:
    """At most maximum bytes of the descriptor; a read that fails (a lock held by the user) refuses."""
    data = b""
    try:
        while block := _read(fd, min(1 << 20, maximum + 1 - len(data))):
            data += block
            if len(data) > maximum:
                raise _refused()
    except OSError:
        raise _refused() from None
    return data


def _copy(fd: int, maximum: int, into: Path, cancelled: threading.Event) -> None:
    """The content of the descriptor into a new file, at most maximum bytes; nothing more is written once the time of
    the session is over (cancelled)."""
    if cancelled.is_set():
        raise TimedOut()
    budget = maximum
    with open(into, "xb") as copy:
        while True:
            try:
                block = _read(fd, 1 << 20)
            except OSError:
                raise _refused() from None
            if not block:
                return
            if cancelled.is_set():
                raise TimedOut()
            budget -= len(block)
            if budget < 0:
                raise _refused()
            copy.write(block)


# --- the protected folders (state, work) ---------------------------------------------------------------------------

def _is_dir(st: os.stat_result) -> bool:
    return stat.S_ISDIR(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_DIRECTORY)


def _remove(path: Path) -> None:
    """Removes an entry of the work folder (only SYSTEM and the administrators write there) without following
    anything: a link is removed itself, never what it points to. Never used on what a user made."""
    st = os.lstat(path)
    if _is_link(path, st):
        if _is_dir(st):
            os.rmdir(path)  # a junction or directory link (Windows): RemoveDirectory takes away the link only
        else:
            os.unlink(path)
    elif stat.S_ISDIR(st.st_mode):
        _wipe(path, strict=True)
        os.rmdir(path)
    else:
        os.unlink(path)


def _wipe(folder: Path, strict: bool = False) -> None:
    """Empties a protected folder without following anything. strict: an entry that cannot be removed raises."""
    with os.scandir(folder) as it:
        entries = list(it)
    for entry in entries:
        try:
            _remove(Path(entry.path))
        except OSError:
            if strict:
                raise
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


def _folder_aces(users: bool) -> list[tuple[str, int, int]]:
    aces = [(SYSTEM_SID, FULL, INHERIT), (ADMINISTRATORS_SID, FULL, INHERIT)]
    return aces + [(USERS_SID, READ_EXECUTE, INHERIT)] if users else aces


def _outcome_aces(sid: str) -> list[tuple[str, int, int]]:
    return [(SYSTEM_SID, FULL, 0), (ADMINISTRATORS_SID, FULL, 0), (sid, READ, 0)]


def set_dacl(path: Path, aces: list[tuple[str, int, int]], directory: bool) -> None:
    """A protected DACL (no inheritance from above) of these ACEs (SID, mask, flags), set through a handle of the
    entry itself (never what a reparse point leads to), which must be a real folder (directory) or a file with one
    link, owned by SYSTEM or the Administrators. OSError otherwise. Nothing off Windows (the tests check the rest)."""
    if sys.platform != "win32":
        return
    import win32file
    import win32security

    FILE_FLAG_OPEN_REPARSE_POINT, FILE_FLAG_BACKUP_SEMANTICS = 0x00200000, 0x02000000
    READ_CONTROL, WRITE_DAC, FILE_READ_ATTRIBUTES = 0x00020000, 0x00040000, 0x80
    handle = win32file.CreateFile(str(path), READ_CONTROL | WRITE_DAC | FILE_READ_ATTRIBUTES,
                                  win32file.FILE_SHARE_READ | win32file.FILE_SHARE_WRITE | win32file.FILE_SHARE_DELETE,
                                  None, win32file.OPEN_EXISTING,
                                  FILE_FLAG_OPEN_REPARSE_POINT | (FILE_FLAG_BACKUP_SEMANTICS if directory else 0), None)
    try:
        info = win32file.GetFileInformationByHandle(handle)
        attributes, links = info[0], info[7]
        if attributes & _REPARSE or bool(attributes & stat.FILE_ATTRIBUTE_DIRECTORY) != directory \
                or (not directory and links != 1):
            raise OSError(f"{path.name} is not what it should be")
        sd = win32security.GetSecurityInfo(handle, win32security.SE_FILE_OBJECT,
                                           win32security.OWNER_SECURITY_INFORMATION)
        if win32security.ConvertSidToStringSid(sd.GetSecurityDescriptorOwner()) not in (SYSTEM_SID, ADMINISTRATORS_SID):
            raise OSError(f"{path.name} belongs to someone else")
        dacl = win32security.ACL()
        for sid, mask, flags in aces:
            dacl.AddAccessAllowedAceEx(win32security.ACL_REVISION, flags, mask,
                                       win32security.ConvertStringSidToSid(sid))
        win32security.SetSecurityInfo(handle, win32security.SE_FILE_OBJECT,
                                      win32security.DACL_SECURITY_INFORMATION
                                      | win32security.PROTECTED_DACL_SECURITY_INFORMATION, None, None, dacl, None)
    finally:
        handle.Close()


def _outcome_name(name: str) -> tuple[str, str] | None:
    """(SID, id) of an outcome file name, <SID>.<id>.json; None if it is not one."""
    parts = name.split(".")
    if len(parts) == 3 and parts[2] == "json" and SID_RE.fullmatch(parts[0]) and ID_RE.fullmatch(parts[1]):
        return parts[0], parts[1]
    return None


def _secure_tree(folder: Path, foreign: list[Path]) -> None:
    """Under a folder whose DACL is already protected: each of our folders gets its protected DACL (no Users) before
    what is in it is looked at, each outcome its own. Whatever is not ours (owned by someone else, a reparse point, a
    file with more links) is only noted in foreign: never removed, nor followed. Removing by path what a user owns
    would let him choose, with an oplock and a junction, what SYSTEM deletes."""
    with os.scandir(folder) as it:
        entries = sorted(Path(e.path) for e in it)
    for path in entries:
        st = os.lstat(path)
        ours = not _is_link(path, st) and (_is_dir(st) or st.st_nlink == 1) \
            and _path_owner_sid(path) in (SYSTEM_SID, ADMINISTRATORS_SID)
        if not ours:
            foreign.append(path)
        elif stat.S_ISDIR(st.st_mode):
            set_dacl(path, _folder_aces(users=False), directory=True)
            _secure_tree(path, foreign)
        elif path.parent.name == OUTCOMES and (found := _outcome_name(path.name)):
            set_dacl(path, _outcome_aces(found[0]), directory=False)


def secure(grillo_data: Path, state: Path) -> list[Path] | None:
    """The task's folders made safe (see the top of the file): %PROGRAMDATA%\\Grillo and stato real and ours, a
    protected DACL on every folder from the top down (Users only on Grillo itself: they read their outcome by its
    name, Bypass traverse checking lets them through), esiti and lavoro there and checked again. [] if all is safe;
    the entries that are not the task's (nothing is removed: the installer cleans up, Task 8); None if the folders are
    not ours or cannot be protected."""
    if not (protected_folder(grillo_data) and protected_folder(state)):
        return None
    foreign: list[Path] = []
    try:
        set_dacl(grillo_data, _folder_aces(users=True), directory=True)
        _secure_tree(grillo_data, foreign)
        if foreign:
            return foreign
        for folder in (state / OUTCOMES, state / WORK):
            folder.mkdir(exist_ok=True)
            set_dacl(folder, _folder_aces(users=False), directory=True)
    except OSError:
        log.exception("The task's folders cannot be protected")
        return None
    return [] if protected_folder(state / OUTCOMES) and protected_folder(state / WORK) else None


def delete_own(path: Path) -> None:
    """Deletes a file of the task's own folder through a handle of the entry itself (DELETE, the reparse point and
    never what it leads to, delete on close). Errors are ignored: it is only tidying up."""
    try:
        if sys.platform != "win32":
            os.unlink(path)
            return
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.restype = wintypes.HANDLE
        k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        DELETE, SHARE_ALL, OPEN_EXISTING = 0x00010000, 0x7, 3
        FILE_FLAG_OPEN_REPARSE_POINT, FILE_FLAG_DELETE_ON_CLOSE = 0x00200000, 0x04000000
        FILE_FLAG_BACKUP_SEMANTICS = 0x02000000  # a junction too: the link goes, what it leads to stays
        handle = k32.CreateFileW(str(path), DELETE, SHARE_ALL, None, OPEN_EXISTING,
                                 FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_DELETE_ON_CLOSE | FILE_FLAG_BACKUP_SEMANTICS,
                                 None)
        if handle not in (None, wintypes.HANDLE(-1).value):
            k32.CloseHandle(handle)
    except OSError:
        pass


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
    keys = {"applica": {"azione", "id", "versione"}, "voce": {"azione", "id", "nome"},
            secure_settings.ACTION: {"azione", "id"}}.get(action)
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
    if action == secure_settings.ACTION:
        return {secure_settings.REQUEST_FILE: secure_settings.MAX_FILE}
    return {}


# --- the users, read as themselves ----------------------------------------------------------------------------------

def sessions() -> list[User]:
    """The users of the active sessions (WTSEnumerateSessions), each with an impersonation token from
    WTSQueryUserToken (SYSTEM only). Only user accounts (SID_RE), each once. Whoever calls closes the tokens."""
    import win32security
    import win32ts

    users, seen = [], set()
    for session in win32ts.WTSEnumerateSessions(win32ts.WTS_CURRENT_SERVER_HANDLE):
        if session["State"] != win32ts.WTSActive:
            continue
        try:
            primary = win32ts.WTSQueryUserToken(session["SessionId"])
        except Exception:
            continue  # nobody signed in there
        try:
            sid = win32security.ConvertSidToStringSid(
                win32security.GetTokenInformation(primary, win32security.TokenUser)[0])
            if sid in seen or not SID_RE.fullmatch(sid):
                continue
            token = win32security.DuplicateTokenEx(
                primary, win32security.SecurityImpersonation,
                win32security.TOKEN_QUERY | win32security.TOKEN_IMPERSONATE | win32security.TOKEN_DUPLICATE,
                win32security.TokenImpersonation)
            seen.add(sid)
            users.append(User(sid, token))
        except Exception:
            log.warning("Session %s cannot be read", session["SessionId"], exc_info=True)
        finally:
            primary.Close()
    return users


def _load_before() -> None:
    """Loads what the code inside impersonating() uses, while the thread is still SYSTEM."""
    import ctypes
    import ctypes.wintypes  # noqa: F401

    _refused()  # the catalog of the texts
    if sys.platform == "win32":
        import msvcrt  # noqa: F401

        import win32security  # noqa: F401

        for name in ("kernel32", "shell32", "ole32"):
            ctypes.WinDLL(name)


@contextmanager
def impersonating(user: User) -> Iterator[Path]:
    """This thread runs as the user (ImpersonateLoggedOnUser) until the end of the block, then as SYSTEM again
    (RevertToSelf). It gives his %LOCALAPPDATA%, as Windows knows it for his token.

    Inside the block files are opened and nothing else. Windows looks up C: in the drive map of the logon session the
    thread acts for, and the user can change his: an import, or a traceback (Python reads the source lines again, and
    the encoding a source declares is an import too) would then run his code as SYSTEM. So no log and no import in
    there: _load_before() has loaded the modules, and a refusal carries its reason out (Refused.why, _logged)."""
    if sys.platform != "win32":
        raise OSError("Impersonation is Windows only")
    _load_before()
    import win32security

    win32security.ImpersonateLoggedOnUser(user.token)
    try:
        local = install_mode.known_folder(install_mode.FOLDERID_LOCAL_APP_DATA, token=user.token)
        if local is None or not ntpath.isabs(str(local)):
            raise _refused()
        yield local
    finally:
        win32security.RevertToSelf()


@contextmanager
def _logged(sid: str) -> Iterator[None]:
    """Around an impersonating() block: the reason of a refusal goes to the log once the thread is SYSTEM again."""
    try:
        yield
    except Refused as e:
        if e.why:
            log.warning("Request of %s: %s", sid, e.why)
        raise


def _inbox(local: Path) -> Path:
    return local / "Grillo" / "arrivo"


def _cancel_io(thread: threading.Thread) -> None:
    """CancelSynchronousIo on a worker thread held in a system call (an oplock, a share that does not answer)."""
    if sys.platform != "win32" or thread.native_id is None:
        return
    import ctypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenThread.restype = ctypes.c_void_p
    k32.OpenThread.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    k32.CancelSynchronousIo.argtypes = [ctypes.c_void_p]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = k32.OpenThread(0x0001, False, thread.native_id)  # THREAD_TERMINATE: what CancelSynchronousIo needs
    if handle:
        k32.CancelSynchronousIo(handle)
        k32.CloseHandle(handle)


abandoned: list[threading.Thread] = []  # worker threads still held when their time ran out


def _timed(work: Callable[[threading.Event], object], sid: str, seconds: float | None = None):
    """work(cancelled) in a worker thread, for at most seconds (READ_TIMEOUT if not given): its result, or its exception. When the
    time runs out: cancelled is set, the thread's I/O cancelled, the thread abandoned, TimedOut."""
    result: dict = {}
    cancelled = threading.Event()

    def target():
        try:
            result["value"] = work(cancelled)
        except BaseException as e:  # noqa: BLE001 - given to the caller
            result["error"] = e

    thread = threading.Thread(target=target, daemon=True, name="grillo-lettura")
    thread.start()
    seconds = READ_TIMEOUT if seconds is None else seconds
    thread.join(seconds)
    if thread.is_alive():
        cancelled.set()
        _cancel_io(thread)
        abandoned.append(thread)
        log.warning("Request of %s: the files were not read in %.0f seconds, abandoned", sid, seconds)
        raise TimedOut()
    if "error" in result:
        raise result["error"]
    return result.get("value")


def _read_request(user: User, cancelled: threading.Event) -> tuple[int, bytes] | None:
    """(time, content) of the user's richiesta.json, opened as him and read as SYSTEM; None if there is none."""
    with _logged(user.sid), impersonating(user) as local:
        try:
            fd, st = _open_checked(_inbox(local) / REQUEST, user.sid, MAX_REQUEST)
        except FileNotFoundError:
            return None
    try:
        return st.st_mtime_ns, _read_all(fd, MAX_REQUEST)
    finally:
        os.close(fd)


COPY_SECONDS_PER_10MB = 1.0  # the copy's time limit: READ_TIMEOUT, plus this for every 10 MB (Kokoro: 340 MB)


def _open_all(user: User, files: dict[str, int], cancelled: threading.Event) -> list[tuple[str, int, int, int]]:
    """The files of a request opened as the user: (name, maximum, descriptor, size)."""
    opened: list[tuple[str, int, int, int]] = []
    try:
        with _logged(user.sid), impersonating(user) as local:
            for name, maximum in files.items():
                try:
                    fd, st = _open_checked(_inbox(local) / name, user.sid, maximum)
                except FileNotFoundError:
                    raise _refused() from None
                opened.append((name, maximum, fd, st.st_size))
    except BaseException:
        _close_all(opened)
        raise
    if cancelled.is_set():  # too late: the caller has given up
        _close_all(opened)
        raise TimedOut()
    return opened


def _gather(user: User, files: dict[str, int], work: Path) -> None:
    """The files of a request, opened as the user (within READ_TIMEOUT), copied as SYSTEM into work (within a time
    that grows with their size)."""
    opened = _timed(lambda cancelled: _open_all(user, files, cancelled), user.sid)
    total = sum(size for _name, _maximum, _fd, size in opened)
    seconds = READ_TIMEOUT + COPY_SECONDS_PER_10MB * total / (10 << 20)

    def copy(cancelled):
        for name, maximum, fd, _size in opened:  # as SYSTEM: work is ours
            _copy(fd, maximum, work / name, cancelled)
    try:
        _timed(copy, user.sid, seconds)
    except TimedOut:
        raise  # the abandoned thread may still read them: left open (a number reused could be read in their place)
    except BaseException:
        _close_all(opened)
        raise
    _close_all(opened)


def _close_all(opened: list[tuple[str, int, int, int]]) -> None:
    for _name, _maximum, fd, _size in opened:
        try:
            os.close(fd)
        except OSError:
            pass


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


def _secure_copy(root: Path, work: Path, sid: str) -> dict:
    """impostazioni_protette: the copy of protetto.json, read as data and checked (secure_settings.validate, Piper
    voices against the catalog), as stato\\protetto\\<SID>.json: a new file next to it, protected (SYSTEM and the
    Administrators only), then put in place with os.replace."""
    try:
        data = json.loads((work / secure_settings.REQUEST_FILE).read_bytes().decode("utf-8"))
    except (ValueError, RecursionError):
        data = {}   # not JSON: the defaults (the user's Grillo wrote it, so it is only damaged)
    values = secure_settings.validate(data, root, "en", secure_settings.piper_matches_catalog)
    folder = work.parent / secure_settings.FOLDER
    folder.mkdir(exist_ok=True)
    set_dacl(folder, _folder_aces(users=False), directory=True)   # also refuses a folder that is not ours
    part = folder / f"{sid}.{uuid.uuid4().hex}.parte"
    try:
        with open(part, "x", encoding="utf-8") as f:
            json.dump(values, f, ensure_ascii=False)
        set_dacl(part, [(SYSTEM_SID, FULL, 0), (ADMINISTRATORS_SID, FULL, 0)], directory=False)
        os.replace(part, secure_settings.copy_path(work.parent, sid))
    finally:
        if os.path.lexists(part):
            delete_own(part)
    return {"esito": secure_settings.OUTCOME}


# --- the task --------------------------------------------------------------------------------------------------

def _serve(root: Path, user: User, work: Path, keys: tuple[str, ...], request: dict,
           running_elsewhere: Callable[[str], bool]) -> dict:
    _fresh_folder(work)
    _gather(user, _expected_files(request), work)
    if request["azione"] == secure_settings.ACTION:
        return _secure_copy(root, work, user.sid)   # nothing of the install changes: a running Grillo does not count
    if request["azione"] == "applica":
        if running_elsewhere(user.sid):
            return {"esito": "occupato"}  # never swap the folders under a Grillo that runs
        return _apply(root, work, keys, request["versione"])
    return _voice(root, work, request["nome"])


def _answer(root: Path, user: User, data: bytes, state: Path, keys: tuple[str, ...],
            running_elsewhere: Callable[[str], bool]) -> dict | None:
    """The outcome of one request; None if it was already served."""
    work, outcomes = state / WORK, state / OUTCOMES
    try:
        request = parse_request(data)
    except Refused as e:
        return {"esito": "rifiutato", "messaggio": str(e), "id": _request_id(data)}
    if os.path.lexists(outcomes / f"{user.sid}.{request['id']}.json"):
        return None  # already served: the user writes a new request to ask again
    log.info("Request of %s: %s", user.sid, request["azione"])
    try:
        outcome = _serve(root, user, work, keys, request, running_elsewhere)
    except TimedOut:
        outcome = {"esito": "tempo_scaduto"}
    except (Refused, aggiorna.ErroreAggiornamento) as e:
        outcome = {"esito": "rifiutato", "messaggio": str(e)}
    except Exception as e:
        log.exception("Request of %s failed", user.sid)
        outcome = {"esito": "errore", "messaggio": type(e).__name__}
    finally:
        try:
            if os.path.lexists(work):
                _fresh_folder(work)
        except OSError:
            log.exception("Cannot empty the work folder")
    outcome["id"] = request["id"]
    return outcome


def _request_id(data: bytes) -> str:
    """The id of a request that is not valid, if it has a good one: its outcome can then be given."""
    try:
        request_id = json.loads(data.decode("utf-8")).get("id")
    except (ValueError, AttributeError):
        return ""
    return request_id if type(request_id) is str and ID_RE.fullmatch(request_id) else ""


def _write_outcome(outcomes: Path, sid: str, outcome: dict) -> None:
    """stato\\esiti\\<SID>.<id>.json, a new file (never one a user may hold open), readable by that user only (and
    SYSTEM, the Administrators); then the older outcomes of that user are deleted by handle. Without a good id there is
    nobody waiting: nothing is written."""
    if not outcome.get("id"):
        return
    path = outcomes / f"{sid}.{outcome['id']}.json"
    with open(path, "x", encoding="utf-8") as f:  # esiti gives Users nothing: nobody else sees it until the DACL
        json.dump(outcome, f, ensure_ascii=False)
    try:
        set_dacl(path, _outcome_aces(sid), directory=False)
    except OSError:
        log.exception("The outcome for %s cannot be protected", sid)
    with os.scandir(outcomes) as it:
        older = [Path(e.path) for e in it if (_outcome_name(e.name) or ("", ""))[0] == sid and e.name != path.name]
    for old in older:
        delete_own(old)


def run(root: Path, users: list[User], state: Path, keys: tuple[str, ...],
        running_elsewhere: Callable[[str], bool]) -> dict[str, dict]:
    """Serves the requests waiting in the inboxes of these users, read as each of them, one at a time, oldest first, at
    most MAX_REQUESTS_PER_RUN. {SID: outcome} of those served; each outcome is also written to state\\esiti\\<SID>.<id>.json
    with the id of its request. running_elsewhere(sid): a Grillo of this install runs for someone other than that
    user. Whatever goes wrong with one user is logged, and the next is served."""
    if aggiorna._cart(root).resolve() != state.resolve():
        raise RuntimeError("The state folder is not the one of this install")
    recover_interrupted(root)
    outcomes = state / OUTCOMES
    if os.path.lexists(outcomes) and _is_link(outcomes):
        raise RuntimeError("The outcomes folder is a link")
    outcomes.mkdir(exist_ok=True)
    waiting = []
    for user in users:
        if not SID_RE.fullmatch(user.sid):
            continue
        try:
            found = _timed(lambda cancelled, u=user: _read_request(u, cancelled), user.sid)
        except (Refused, TimedOut):
            continue  # who wrote it is not that user, or it cannot be read: no outcome in his name
        except Exception:
            log.exception("The request of %s cannot be read", user.sid)
            continue
        if found is not None:
            waiting.append((found[0], user, found[1]))
    waiting.sort(key=lambda w: w[0])
    served: dict[str, dict] = {}
    for n, (_t, user, data) in enumerate(waiting):
        if len(served) >= MAX_REQUESTS_PER_RUN:
            log.info("%d requests wait for the next run", len(waiting) - n)
            break
        try:
            outcome = _answer(root, user, data, state, keys, running_elsewhere)
            if outcome is None:
                continue
            outcome["quando"] = time.time()
            _write_outcome(outcomes, user.sid, outcome)
        except Exception:
            log.exception("The request of %s cannot be answered", user.sid)
            continue
        log.info("Outcome for %s: %s", user.sid, outcome["esito"])
        served[user.sid] = outcome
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
    The processes of who asks never count, in any of his sessions: his Grillo is still open while the task swaps the
    folders (updater._apply_with_task asks first, and restarts Grillo only after "applicato"). A process whose executable cannot be read, or is not
    an absolute path, counts if its name is one of Grillo's: busy rather than overwrite an install in use."""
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
            if exe and not os.path.isabs(exe):
                exe = None  # "Registry", "MemCompression": not a path, and abspath would put it in the current folder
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


def _parent_user() -> str | None:
    """DOMAIN\\name of who started this process: the Grillo that asked to go back (ShellExecuteEx "runas" makes it the
    parent), or the Explorer of who used the Start menu shortcut. His own Grillo is not "elsewhere"."""
    try:
        import psutil

        parent = psutil.Process().parent()
        return parent.username() if parent else None
    except Exception:
        return None


def _prepare_state(root: Path) -> tuple[Path | None, list[Path]]:
    """What main and rollback_as_admin do first: the real %PROGRAMDATA% (SHGetKnownFolderPath, also for install_mode
    and aggiorna), and the task's folders made safe (secure). (the state folder, []) if they are; (None, the entries
    that are not the task's) if a user made something there; (None, []) if they are not ours at all."""
    data = program_data()
    if data is None:
        return None, []
    os.environ["PROGRAMDATA"] = str(data)  # install_mode and aggiorna read it: the real one
    state = install_mode.state_dir(root)
    foreign = secure(data / "Grillo", state)
    if foreign is None:
        return None, []
    return (None, foreign) if foreign else (state, [])


_FOREIGN = N_("{path} was not made by the Grillo task: nothing changed. An administrator must remove it (reinstalling "
              "Grillo does it).")  # in English in the log, translated on the console


def publish_discarded(root: Path) -> None:
    """stato\\\\scartate.json: the discarded versions, the only file of stato the users read (stato.json is the task's
    alone), so their Grillo does not offer them again. A new file, its DACL (Users read) set before it takes the
    place of the old one; the replace runs with a time limit (a user may hold the old one with an oplock)."""
    state = aggiorna._cart(root)
    new = state / f"scartate.{uuid.uuid4().hex}.tmp"
    try:
        with open(new, "x", encoding="utf-8") as f:
            json.dump(aggiorna.discarded(root), f)
        set_dacl(new, [(SYSTEM_SID, FULL, 0), (ADMINISTRATORS_SID, FULL, 0), (USERS_SID, READ, 0)], directory=False)
        _timed(lambda cancelled: os.replace(new, state / "scartate.json"), "scartate.json")
    except (OSError, TimedOut):
        log.warning("The discarded versions cannot be published", exc_info=True)
        delete_own(new)


def rollback_as_admin(folder: Path) -> int:
    """python -I -m grillo.installa_passi --go-back --folder DIR, elevated: grillo.vecchia goes back in place of
    grillo, one step, and the version is discarded. 0: done; 1: no previous version; 2: not an all-users install of
    this code; 3: not elevated; 4: a Grillo of this install is open for another user; 5: the Grillo folders under
    %PROGRAMDATA% are not safe. An interrupted swap is repaired first, as the task does."""
    # The language of Windows: no settings file of a user is opened here to choose it.
    os.environ["GRILLO_LANGUAGE"] = os.environ.get("GRILLO_LANGUAGE") or windows_language()
    root = Path(folder).resolve()
    if not this_install(root):
        print(_("This is not the all-users install of this Grillo: {folder}").format(folder=folder), file=sys.stderr)
        return 2
    if not is_elevated():
        print(_("Going back to the previous version needs an administrator: run this elevated."), file=sys.stderr)
        return 3
    state, foreign = _prepare_state(root)
    if state is None:
        for path in foreign:
            print(_(_FOREIGN).format(path=path), file=sys.stderr)
        print(_("The Grillo folders in ProgramData are not safe: nothing changed."), file=sys.stderr)
        return 5
    recover_interrupted(root)
    if not (root / "grillo.vecchia").is_dir():
        print(_("There is no previous version to go back to."), file=sys.stderr)
        return 1
    if grillo_running_elsewhere(root, _parent_user()):
        print(_("Grillo is running for another user of this PC: close it there first."), file=sys.stderr)
        return 4
    version = aggiorna._read(aggiorna._cart(root) / "stato.json", {}).get("ultima", "")
    aggiorna._go_back(root, str(version), requested=True)
    publish_discarded(root)
    _compile(root)
    print(_("Grillo is back to version {version}").format(version=installed_version(root)[0]))
    return 0


def _exit(code: int) -> None:
    """The end of the task: os._exit, so a worker thread held in the kernel cannot keep the process alive."""
    logging.shutdown()
    os._exit(code)


def main(folder: Path) -> int:
    """The task's entry point. 0: the requests were served; 2: the folder is not this all-users install; 3: the
    Grillo folders under %PROGRAMDATA% are not safe: nothing is served or removed, and the log (if it is not itself
    one of them) says which entry a user made there."""
    os.environ["GRILLO_LANGUAGE"] = "en"  # no user here: no settings file is opened to choose the language
    root = Path(folder).resolve()
    if not this_install(root):
        return 2
    state, foreign = _prepare_state(root)
    if state is None:
        log_folder = install_mode.state_dir(root)
        # The log only if stato is ours and attivita.log is not one of the foreign entries (a link, a hard link).
        if foreign and not any(_same_path(str(f), str(log_folder / "attivita.log")) for f in foreign):
            _log_to(log_folder)
            for path in foreign:
                log.error(_FOREIGN.format(path=path))
        return 3
    _log_to(state)  # only now: stato and what is in it are the task's
    users: list[User] = []
    try:
        users = sessions()
        run(root, users, state, aggiorna.KEYS, lambda sid: grillo_running_elsewhere(root, account_name(sid)))
    except Exception:
        log.exception("The task stopped")
    finally:
        for user in users:
            _close(user.token)
    _exit(0)
    return 0


def _log_to(state: Path) -> None:
    try:
        logging.basicConfig(filename=str(state / "attivita.log"), filemode="w", level=logging.INFO,
                            format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    except OSError:
        pass


def _close(token) -> None:
    try:
        if token is not None and hasattr(token, "Close"):
            token.Close()
    except Exception:
        pass
