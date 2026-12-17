# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The policies of the machine on Windows (%PROGRAMDATA%\\Grillo): read only if an administrator put them there, with the
user's last good copy when someone holds the file. What they mean is in settings.py."""

import json
import logging
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from .i18n import N_, _

log = logging.getLogger("grillo.settings")

# The machine policies are trusted only if an administrator put them there (the same rule as the installer,
# installatore/sistema.ps1 LeggiCriteri). On Windows, by handle, from the check to the read: the folder
# %PROGRAMDATA%\Grillo is opened (never through a reparse point) and kept open, so nobody can rename or replace it,
# and checked: owned by SYSTEM or the Administrators, nobody else may replace what is in it. Then the file is opened
# in it (read sharing only: nobody writes it meanwhile) and checked on the same handle: plain, one name, owned by
# them, nobody else may change it, at most 1 MB; and its content is read from that handle. A standard user can make
# that folder when it is not there (ProgramData lets him), with a policies file of his own: it does not count.
# A file that is not there means no machine policies, and that comes only from the open itself.
_ADMIN_OWNERS = ("S-1-5-18", "S-1-5-32-544")
_REPARSE, _DIRECTORY = 0x400, 0x10
# The rights of sistema.ps1: $Scrittura (change the file) and $Sostituzione (replace an entry of the folder).
_FILE_RIGHTS = 0x000D0156 | 0x10000000 | 0x40000000
_FOLDER_RIGHTS = 0x000D0040 | 0x10000000
_MAX_POLICIES = 1 << 20
logged_reasons: set[str] = set()


class Untrusted(Exception):
    """The machine policies file is there but an administrator did not (only) put it there: the reason, as an N_()
    message with its values. str() gives it in English, for the log; text() in Grillo's language."""

    def __init__(self, message: str, **values):
        super().__init__(message.format(**values))
        self.message, self.values = message, values

    def text(self) -> str:
        return _(self.message).format(**{k: v.text() if isinstance(v, Untrusted) else v
                                         for k, v in self.values.items()})


class Busy(Untrusted):
    """The folder or the file is held open by someone who lets nobody else read it (a sharing violation)."""


# How long a sharing violation is waited out; then the user's last good copy of the machine policies counts.
_BUSY_SECONDS = 3.0


def _win_open(path: Path, directory: bool):
    """A handle of path itself (a reparse point is opened, never followed), or None if it is not there."""
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                wintypes.DWORD, wintypes.HANDLE]
    READ_CONTROL, FILE_READ_ATTRIBUTES, GENERIC_READ = 0x00020000, 0x80, 0x80000000
    FILE_SHARE_READ, FILE_SHARE_WRITE, OPEN_EXISTING = 0x1, 0x2, 3
    OPEN_REPARSE_POINT, BACKUP_SEMANTICS = 0x00200000, 0x02000000
    SQOS_IDENTIFICATION = 0x00100000 | 0x00010000
    if directory:  # no FILE_SHARE_DELETE: while it is open, nobody renames or deletes the folder
        handle = k32.CreateFileW(str(path), READ_CONTROL | FILE_READ_ATTRIBUTES, FILE_SHARE_READ | FILE_SHARE_WRITE,
                                 None, OPEN_EXISTING, OPEN_REPARSE_POINT | BACKUP_SEMANTICS, None)
    else:
        handle = k32.CreateFileW(str(path), GENERIC_READ | READ_CONTROL, FILE_SHARE_READ, None, OPEN_EXISTING,
                                 OPEN_REPARSE_POINT | SQOS_IDENTIFICATION, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        error = ctypes.get_last_error()
        if error in (2, 3):  # ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND
            return None
        if error in (32, 33):  # ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION
            raise Busy(N_("{path} is held open by another program"), path=path)
        raise Untrusted(N_("{path} cannot be opened (Windows error {error})"), path=path, error=error)
    return handle


def _win_info(handle) -> tuple[int, int, int]:
    """(attributes, number of names, size) of the open handle."""
    import ctypes
    from ctypes import wintypes

    class Info(ctypes.Structure):
        _fields_ = [("attributes", wintypes.DWORD), ("created", wintypes.FILETIME), ("accessed", wintypes.FILETIME),
                    ("written", wintypes.FILETIME), ("volume", wintypes.DWORD), ("size_high", wintypes.DWORD),
                    ("size_low", wintypes.DWORD), ("links", wintypes.DWORD), ("index_high", wintypes.DWORD),
                    ("index_low", wintypes.DWORD)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.POINTER(Info)]
    info = Info()
    if not k32.GetFileInformationByHandle(handle, ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    return info.attributes, info.links, (info.size_high << 32) | info.size_low


def _win_security(handle) -> tuple[str, list[tuple[int, int, int, str]] | None]:
    """(owner SID, [(ACE type, flags, mask, SID)] of the DACL, None for no DACL) of the open handle."""
    import win32security

    sd = win32security.GetSecurityInfo(int(handle), win32security.SE_FILE_OBJECT,
                                       win32security.OWNER_SECURITY_INFORMATION
                                       | win32security.DACL_SECURITY_INFORMATION)
    owner = win32security.ConvertSidToStringSid(sd.GetSecurityDescriptorOwner())
    dacl = sd.GetSecurityDescriptorDacl()
    if dacl is None:
        return owner, None
    aces = []
    for i in range(dacl.GetAceCount()):
        ace = dacl.GetAce(i)
        (kind, flags), mask = ace[0], ace[1]
        sid = ace[-1]
        aces.append((kind, flags, mask, win32security.ConvertSidToStringSid(sid) if kind in (0, 1) else ""))
    return owner, aces


def _win_read(handle, size: int) -> bytes:
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.ReadFile.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                             wintypes.LPVOID]
    buffer = ctypes.create_string_buffer(size + 1)
    data = b""
    while len(data) <= size:
        read = wintypes.DWORD()
        if not k32.ReadFile(handle, ctypes.byref(buffer), size + 1 - len(data), ctypes.byref(read), None):
            error = ctypes.get_last_error()
            if error in (32, 33):  # a byte range locked by someone else (LockFileEx): busy, as an exclusive open
                raise Busy(N_("the content of the file is locked by another program (Windows error {error})"),
                           error=error)
            raise ctypes.WinError(error)
        if not read.value:
            break
        data += buffer.raw[:read.value]
    return data


def _win_close(handle) -> None:
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32")
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle(handle)


def _check(handle, path: Path, directory: bool) -> None:
    """Untrusted if the open entry is not what an administrator alone put there."""
    attributes, links, size = _win_info(handle)
    if attributes & _REPARSE:
        raise Untrusted(N_("{path} is a link"), path=path)
    if bool(attributes & _DIRECTORY) != directory:
        raise Untrusted(N_("{path} is not a folder") if directory else N_("{path} is not a file"), path=path)
    if not directory and links != 1:
        raise Untrusted(N_("{path} has more than one name"), path=path)
    if not directory and size > _MAX_POLICIES:
        raise Untrusted(N_("{path} is too big"), path=path)
    owner, aces = _win_security(handle)
    if owner not in _ADMIN_OWNERS:
        raise Untrusted(N_("{path} belongs to {owner}, not to SYSTEM or the Administrators"), path=path, owner=owner)
    if aces is None:
        raise Untrusted(N_("{path} has no access list: anyone can change it"), path=path)
    rights = _FOLDER_RIGHTS if directory else _FILE_RIGHTS
    for kind, flags, mask, sid in aces:
        if kind == 1 or flags & 0x08:  # a deny ACE, or one only inherited by what is inside
            continue
        if kind != 0:
            raise Untrusted(N_("{path} has an access rule that cannot be checked (type {kind})"), path=path, kind=kind)
        if mask & rights and sid not in _ADMIN_OWNERS:
            raise Untrusted(N_("{sid} can replace what is in {path}") if directory else N_("{sid} can change {path}"),
                            sid=sid, path=path)


# After a Busy, the other reads of this process (the other name, the next opening of the settings) try only once,
# without waiting, for this long: a user holding the file makes Grillo wait 3 seconds once, not at every reload.
_BUSY_MEMORY = 10.0
_busy_until = 0.0


_busy_file: Path | None = None  # the one that was busy: it ends the memory when it reads again


# The reader left behind on a file that did not answer: while it is still stuck, no other one is started (each would
# hold the folder open), and the file is Busy at once.
_stuck: dict[Path, threading.Thread] = {}


def read_machine_policies(file: Path) -> bytes | None:
    """The content of a machine policies file (Windows), None if it is not there; Untrusted if it does not count,
    Busy if it is still held by someone else after _BUSY_SECONDS (or at once, after a recent Busy). The open and the
    read run in a thread of their own: an open that does not answer (an opportunistic lock of someone else) is Busy
    when the time is up, and the thread is left behind; it closes its handles when the call returns."""
    global _busy_until, _busy_file
    left = _stuck.get(file)
    if left is not None and left.is_alive():
        _busy_until, _busy_file = time.monotonic() + _BUSY_MEMORY, file
        raise Busy(N_("{path} does not answer (held by another program)"), path=file)
    _stuck.pop(file, None)
    seconds = 0.0 if time.monotonic() < _busy_until else _BUSY_SECONDS
    result: dict[str, Any] = {}

    def work() -> None:
        end = time.monotonic() + seconds
        while True:
            try:
                result["value"] = _read_machine_policies_once(file)
                return
            except Busy as e:
                if time.monotonic() >= end:
                    result["error"] = e
                    return
                time.sleep(0.1)
            except BaseException as e:
                result["error"] = e
                return

    thread = threading.Thread(target=work, name="grillo-machine-policies", daemon=True)
    thread.start()
    thread.join(max(seconds + 0.5, 1.5))  # without the wait for a lock, a file that is not held still gets 1.5 s
    if thread.is_alive():
        _stuck[file] = thread
        _busy_until, _busy_file = time.monotonic() + _BUSY_MEMORY, file
        raise Busy(N_("{path} does not answer (held by another program)"), path=file)
    error = result.get("error")
    if isinstance(error, Busy):
        _busy_until, _busy_file = time.monotonic() + _BUSY_MEMORY, file
    if error is not None:
        raise error
    if file == _busy_file:
        _busy_until, _busy_file = 0.0, None
    return result.get("value")


def _read_machine_policies_once(file: Path) -> bytes | None:
    folder = _win_open(file.parent, directory=True)
    if folder is None:
        return None
    try:
        _check(folder, file.parent, directory=True)
        handle = _win_open(file, directory=False)  # the folder stays open: its content cannot be replaced
        if handle is None:
            return None
        try:
            _check(handle, file, directory=False)
            return _win_read(handle, _MAX_POLICIES)
        finally:
            _win_close(handle)
    except Untrusted:
        raise
    except Exception as e:
        raise Untrusted(N_("{path} cannot be checked ({error})"), path=file,
                        error=f"{type(e).__name__}: {e}") from None
    finally:
        _win_close(folder)


# The last machine policies read by handle, in the user's own profile: a standard user who holds the IT's file open
# (sharing 0) does not make the other users' Grillo lose them. Another user cannot write in this profile; the user
# himself can, but the policies are not a boundary against him (docs/installer.md). Used only when the file is held
# open: a file that is not there means no machine policies, so policies the IT removes are gone.
def _machine_copy() -> Path:
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local) / "Grillo" / "criteri-macchina.json"


def _read_copy() -> dict[str, str]:
    try:
        data = json.loads(_machine_copy().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}


def write_copy(name: str, content: bytes | None) -> None:
    """The copy of one machine policies file brought up to date (None: the file is not there, its copy goes)."""
    copies = _read_copy()
    try:
        text = None if content is None else content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = None
    if copies.get(name) == text:
        return
    if text is None:
        copies.pop(name, None)
    else:
        copies[name] = text
    target = _machine_copy()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f"{target.name}.tmp-{uuid.uuid4().hex}")
        try:
            temporary.write_text(json.dumps(copies, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
    except OSError as e:
        log.info("The copy of the machine policies cannot be written (%s: %s)", type(e).__name__, e)


def load(file: Path) -> tuple[bytes | None, bool]:
    """read_machine_policies, with the user's last good copy when the file is held by someone else: (content,
    whether it was read now). The caller saves the copy (write_copy) once the content is valid JSON."""
    try:
        content = read_machine_policies(file)
    except Busy as e:
        copy = _read_copy().get(file.name)
        if copy is None:
            raise Busy(N_("{reason}, and this profile has no copy of it"), reason=e) from None
        reason = f"{e}: the last copy read is used"
        if reason not in logged_reasons:
            logged_reasons.add(reason)
            log.warning("Machine policies %s", reason)
        return copy.encode("utf-8"), False
    return content, True
