# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Starting the core with uiAccess: python\\grillo_lettore.exe (nativo/lettore/) through ShellExecuteEx.

CreateProcess (and so subprocess.Popen) of a uiAccess program fails with error 740; ShellExecuteEx goes through
the AppInfo service and works, but AppInfo gives the new process the user's default environment, not the caller's:
GRILLO_CHANNEL and the other variables for the core would not arrive. So the supervisor writes them to a start file
of this user, %LOCALAPPDATA%\\Grillo\\avvio\\<uuid4>.json (only the names of START_VARIABLES, the launcher's closed
list), and passes only the uuid on the command line, never the key (any program can read a command line). The
launcher checks the uuid and gives it to the core (--start-file); the core opens the file by handle, checks it
(read_start_file), reads it, deletes it and puts its variables in os.environ (apply_start_file).

The supervisor uses this only in an all-users install; otherwise, or if anything goes wrong, it starts the core with
Popen as always, with its environment.
"""

import ctypes
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from ctypes import wintypes
from pathlib import Path

from . import install_mode
from .settings import ROOT

log = logging.getLogger("grillo.core_launch")

LAUNCHER = Path("python") / "grillo_lettore.exe"
# The exit code of a core without the channel key (reader.main): only this one makes the supervisor give up the
# launcher. Any other early exit (the GrilloLettore mutex of a core still closing...) is an ordinary crash.
EXIT_NO_CHANNEL = 3

_SEE_MASK_NOCLOSEPROCESS = 0x40   # we keep the process handle, to know when it exits
_SEE_MASK_NOASYNC = 0x100         # the call is finished when it returns: the caller has no message loop
_SEE_MASK_FLAG_NO_UI = 0x400      # no error dialogs: the supervisor falls back by itself
_SW_SHOWNORMAL = 1
_WAIT_OBJECT_0, _WAIT_TIMEOUT, _WAIT_FAILED = 0, 0x102, 0xFFFFFFFF
_INFINITE = 0xFFFFFFFF
_ERROR_ACCESS_DENIED = 5

_lock = threading.Lock()  # one start at a time

# The variables the core gets through the start file: the same closed list as GRILLO in
# nativo/lettore/grillo_lettore.c (a test compares them). Not GRILLO_SETTINGS, GRILLO_POLICIES and their 0.1.x names.
START_VARIABLES = ("GRILLO_CHANNEL", "GRILLO_MUTE", "GRILLO_MUTO", "GRILLO_LANGUAGE", "GRILLO_LANGUAGE_FROM_LAUNCHER",
                   "GRILLO_NOTICE", "GRILLO_AVVISO", "GRILLO_KEYS", "GRILLO_JAWS", "GRILLO_OVERLAY_THEME",
                   "GRILLO_OVERLAY_TEMA", "GRILLO_RESTARTED", "GRILLO_LOCAL_CHOICE", "GRILLO_SCELTA_LOCALE")
START_FOLDER = Path("Grillo") / "avvio"   # under %LOCALAPPDATA%
START_MAX = 64 * 1024                    # bytes
START_STALE = 60.0                       # seconds after which a start file nobody read is deleted
# A uuid4 as str(uuid.uuid4()) writes it; the launcher checks the same form (grillo_lettore.c, valid_uuid).
START_NAME = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")


class StartFileError(Exception):
    """The start file is missing or cannot be trusted: the core goes on without it (and stops: no channel key)."""


def launcher_path(root: Path = ROOT) -> Path | None:
    """The uiAccess launcher, only in an all-users install and if it is there."""
    path = root / LAUNCHER
    if install_mode.all_users(root) and path.is_file():
        return path
    return None


class _ShellExecuteInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


if sys.platform == "win32":
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    _shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_ShellExecuteInfo)]
    _shell32.ShellExecuteExW.restype = wintypes.BOOL
    _kernel32.GetLongPathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    _kernel32.GetLongPathNameW.restype = wintypes.DWORD
    _kernel32.GetProcessId.argtypes = [wintypes.HANDLE]
    _kernel32.GetProcessId.restype = wintypes.DWORD
    _kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _kernel32.WaitForSingleObject.restype = wintypes.DWORD
    _kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    _kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.TerminateProcess.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                      wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    _kernel32.CreateFileW.restype = wintypes.HANDLE
    _kernel32.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    _kernel32.GetFinalPathNameByHandleW.restype = wintypes.DWORD
    _kernel32.GetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    _kernel32.GetFileInformationByHandle.restype = wintypes.BOOL
    _kernel32.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                   ctypes.c_void_p]
    _kernel32.ReadFile.restype = wintypes.BOOL
    _kernel32.SetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _kernel32.SetFileInformationByHandle.restype = wintypes.BOOL
    _kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    _advapi32.GetSecurityInfo.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p),
                                          ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                          ctypes.POINTER(ctypes.c_void_p)]
    _advapi32.GetSecurityInfo.restype = wintypes.DWORD
    _advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    _advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                              ctypes.POINTER(wintypes.DWORD)]
    _advapi32.SetNamedSecurityInfoW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p,
                                                ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    _advapi32.SetNamedSecurityInfoW.restype = wintypes.DWORD
    _advapi32.EqualSid.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    _advapi32.EqualSid.restype = wintypes.BOOL


class ShellProcess:
    """The process ShellExecuteEx started, with the same methods the supervisor uses on a Popen."""

    def __init__(self, handle: int, name: str = "grillo_lettore.exe"):
        self._handle = handle
        self._name = name
        self.pid = _kernel32.GetProcessId(handle)
        self.returncode: int | None = None
        self._wait_failed = False

    def _exit_code(self) -> int:
        code = wintypes.DWORD()
        if not _kernel32.GetExitCodeProcess(self._handle, ctypes.byref(code)):
            return -1
        return ctypes.c_int32(code.value).value

    def poll(self) -> int | None:
        if self.returncode is None:
            result = _kernel32.WaitForSingleObject(self._handle, 0)
            if result == _WAIT_OBJECT_0:
                self.returncode = self._exit_code()
            elif result == _WAIT_FAILED and not self._wait_failed:
                self._wait_failed = True  # once in the log: the supervisor asks every half second
                log.warning("Cannot wait for the core %d: error %d", self.pid, ctypes.get_last_error())
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        if self.returncode is not None:
            return self.returncode
        ms = _INFINITE if timeout is None else max(0, int(timeout * 1000))
        result = _kernel32.WaitForSingleObject(self._handle, ms)
        if result == _WAIT_OBJECT_0:
            self.returncode = self._exit_code()
            return self.returncode
        if result == _WAIT_FAILED:
            raise ctypes.WinError(ctypes.get_last_error())
        raise subprocess.TimeoutExpired(self._name, timeout)

    def kill(self) -> None:
        """Only an attempt: a process with uiAccess cannot be stopped from medium level (access denied)."""
        if self.poll() is not None:
            return
        if not _kernel32.TerminateProcess(self._handle, 1):
            error = ctypes.get_last_error()
            if error == _ERROR_ACCESS_DENIED:
                log.info("The core %d cannot be stopped from here (access denied)", self.pid)
            else:
                log.warning("The core %d was not stopped: error %d", self.pid, error)

    def __del__(self):
        handle, self._handle = getattr(self, "_handle", None), None
        if handle and sys.platform == "win32":
            _kernel32.CloseHandle(handle)


def _long_path(path: Path) -> str:
    """The long form of the path (no 8.3 names): AppInfo checks the uiAccess program's folder by its path."""
    text = str(path)
    size = _kernel32.GetLongPathNameW(text, None, 0)
    if not size:
        raise ctypes.WinError(ctypes.get_last_error())
    buffer = ctypes.create_unicode_buffer(size)
    if not _kernel32.GetLongPathNameW(text, buffer, size):
        raise ctypes.WinError(ctypes.get_last_error())
    return buffer.value


def _shell_execute(exe: Path, cwd: Path, parameters: str = "") -> ShellProcess:
    info = _ShellExecuteInfo()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = _SEE_MASK_NOCLOSEPROCESS | _SEE_MASK_NOASYNC | _SEE_MASK_FLAG_NO_UI
    info.lpFile = _long_path(exe)
    info.lpParameters = parameters
    info.lpDirectory = str(cwd)
    info.nShow = _SW_SHOWNORMAL
    if not _shell32.ShellExecuteExW(ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not info.hProcess:
        raise OSError(f"ShellExecuteEx gave no process for {exe}")
    return ShellProcess(info.hProcess, exe.name)


def shell_start(exe: Path, cwd: Path, env: dict[str, str]) -> ShellProcess:
    """Starts exe with ShellExecuteEx, its variables (env over os.environ, only START_VARIABLES) in a start file whose
    uuid is the only argument. The file goes away if exe does not start. Raises OSError if it does not start."""
    with _lock:
        name = write_start_file({**os.environ, **env})
        try:
            return _shell_execute(exe, cwd, name)
        except BaseException:
            try:
                (start_folder() / f"{name}.json").unlink()
            except OSError:
                pass
            raise


# --- the start file ---------------------------------------------------------------------------------------------

def start_folder() -> Path:
    """%LOCALAPPDATA%\\Grillo\\avvio of this user, as Windows knows it (the core looks there by the same rule)."""
    local = install_mode.known_folder(install_mode.FOLDERID_LOCAL_APP_DATA) or os.environ.get("LOCALAPPDATA")
    if not local:
        raise OSError("no LOCALAPPDATA for the start file")   # the supervisor falls back, as for any OSError
    return Path(local) / START_FOLDER


def remove_stale_start_files(folder: Path, now: float | None = None) -> None:
    """The start files that no core read within START_STALE seconds (the launcher did not start, the core fell):
    only the files named <uuid4>.json, nothing else in the folder."""
    now = time.time() if now is None else now
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return
    for entry in entries:
        if not (entry.name.endswith(".json") and START_NAME.fullmatch(entry.name[:-5])):
            continue
        try:
            if entry.is_file(follow_symlinks=False) and now - entry.stat(follow_symlinks=False).st_mtime > START_STALE:
                os.unlink(entry.path)
        except OSError:
            log.warning("Old start file not deleted: %s", entry.path)


def write_start_file(env: dict[str, str], folder: Path | None = None) -> str:
    """A new start file with the START_VARIABLES of env; returns its uuid. Never overwrites (mode "x")."""
    folder = folder or start_folder()
    folder.mkdir(parents=True, exist_ok=True)
    remove_stale_start_files(folder)
    values = {n: env[n] for n in START_VARIABLES if isinstance(env.get(n), str)}
    name = str(uuid.uuid4())
    with open(folder / f"{name}.json", "x", encoding="utf-8") as f:
        json.dump(values, f)
    if sys.platform == "win32":
        _owner_to_this_user(folder / f"{name}.json")
    return name


def _owner_to_this_user(path: Path) -> None:
    """The file's owner becomes the token's user: an elevated supervisor makes files owned by Administrators, which
    the core refuses. A token can always name its own user as owner. On failure the core refuses the file (fallback)."""
    try:
        user = _token_user()
    except StartFileError as e:
        log.warning("Start file: %s", e)
        return
    error = _advapi32.SetNamedSecurityInfoW(str(path), _SE_FILE_OBJECT, _OWNER_SECURITY_INFORMATION,
                                            ctypes.c_void_p.from_buffer(user).value, None, None, None)
    if error:
        log.warning("Start file: owner not set (error %d)", error)


def parse_start_file(data: bytes) -> dict[str, str]:
    """The variables of a start file's content: a JSON object of strings; only the names of START_VARIABLES."""
    if len(data) > START_MAX:
        raise StartFileError(f"more than {START_MAX} bytes")
    try:
        values = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        raise StartFileError(f"not JSON: {e}") from None
    if not isinstance(values, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in values.items()):
        raise StartFileError("not an object of strings")
    return {n: values[n] for n in START_VARIABLES if n in values}


_GENERIC_READ, _DELETE = 0x80000000, 0x00010000
_FILE_READ_ATTRIBUTES = 0x80
_OPEN_EXISTING = 3
_FILE_FLAG_OPEN_REPARSE_POINT, _FILE_FLAG_BACKUP_SEMANTICS = 0x00200000, 0x02000000
# If the path ends at a named pipe after all (an object manager link), its server may only identify the core, never
# act as it: as the system task opens the users' files (apply_pending.py).
_SECURITY_SQOS_PRESENT, _SECURITY_IDENTIFICATION = 0x00100000, 0x00010000
_FILE_ATTRIBUTE_DIRECTORY, _FILE_ATTRIBUTE_REPARSE_POINT = 0x10, 0x400
_INVALID_HANDLE = wintypes.HANDLE(-1).value
_FILE_DISPOSITION_INFO = 4
_SE_FILE_OBJECT, _OWNER_SECURITY_INFORMATION = 1, 0x1
_TOKEN_QUERY, _TOKEN_USER = 0x0008, 1


class _FileInformation(ctypes.Structure):
    _fields_ = [("attributes", wintypes.DWORD), ("times", wintypes.DWORD * 6), ("volume", wintypes.DWORD),
                ("size_high", wintypes.DWORD), ("size_low", wintypes.DWORD), ("links", wintypes.DWORD),
                ("index_high", wintypes.DWORD), ("index_low", wintypes.DWORD)]


def _open(path: str, access: int, share: int, flags: int) -> int:
    for _attempt in range(20):   # an antivirus may hold the new file for a moment (ERROR_SHARING_VIOLATION)
        handle = _kernel32.CreateFileW(path, access, share, None, _OPEN_EXISTING, flags, None)
        if handle not in (None, _INVALID_HANDLE):
            return handle
        error = ctypes.get_last_error()
        if error != 32:
            break
        time.sleep(0.05)
    raise StartFileError(f"cannot open {path}: error {error}")


def _final_path(handle) -> str:
    size = _kernel32.GetFinalPathNameByHandleW(handle, None, 0, 0)
    buffer = ctypes.create_unicode_buffer(size + 1)
    if not size or not _kernel32.GetFinalPathNameByHandleW(handle, buffer, size + 1, 0):
        raise StartFileError(f"no final path: error {ctypes.get_last_error()}")
    return buffer.value


def _token_user() -> ctypes.Array:
    """The TOKEN_USER of this process (its first field points to the user's SID, inside the buffer)."""
    token = wintypes.HANDLE()
    if not _advapi32.OpenProcessToken(_kernel32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)):
        raise StartFileError(f"no process token: error {ctypes.get_last_error()}")
    try:
        needed = wintypes.DWORD()
        _advapi32.GetTokenInformation(token, _TOKEN_USER, None, 0, ctypes.byref(needed))
        buffer = ctypes.create_string_buffer(needed.value or 256)
        if not _advapi32.GetTokenInformation(token, _TOKEN_USER, buffer, len(buffer), ctypes.byref(needed)):
            raise StartFileError(f"no token user: error {ctypes.get_last_error()}")
        return buffer
    finally:
        _kernel32.CloseHandle(token)


def _owned_by_this_user(handle) -> bool:
    owner, descriptor = ctypes.c_void_p(), ctypes.c_void_p()
    error = _advapi32.GetSecurityInfo(handle, _SE_FILE_OBJECT, _OWNER_SECURITY_INFORMATION, ctypes.byref(owner),
                                      None, None, None, ctypes.byref(descriptor))
    if error:
        raise StartFileError(f"no owner: error {error}")
    try:
        user = _token_user()
        return bool(_advapi32.EqualSid(owner, ctypes.c_void_p.from_buffer(user).value))
    finally:
        _kernel32.LocalFree(descriptor)


def read_start_file(name: str, local: Path | None = None) -> dict[str, str]:
    """Reads and deletes the start file name (a uuid4) of this user, by one handle: opened without following a
    reparse point; its final path must be <LOCALAPPDATA>\\Grillo\\avvio\\<name>.json, with LOCALAPPDATA the folder
    Windows gives for this process's user (its own final path), not the environment's; its owner the token's user;
    one link; at most START_MAX bytes. local: that folder, for the tests. Raises StartFileError."""
    if not START_NAME.fullmatch(name or ""):
        raise StartFileError(f"not a start file name: {name!r}")
    if sys.platform != "win32":
        raise StartFileError("only on Windows")
    local = local or install_mode.known_folder(install_mode.FOLDERID_LOCAL_APP_DATA)
    if local is None:
        raise StartFileError("no LOCALAPPDATA for this user")
    folder = _open(str(local), _FILE_READ_ATTRIBUTES, 0x7, _FILE_FLAG_BACKUP_SEMANTICS)
    try:
        expected = os.path.join(_final_path(folder), str(START_FOLDER), f"{name}.json")
    finally:
        _kernel32.CloseHandle(folder)
    handle = _open(str(local / START_FOLDER / f"{name}.json"), _GENERIC_READ | _DELETE, 0,
                   _FILE_FLAG_OPEN_REPARSE_POINT | _SECURITY_SQOS_PRESENT | _SECURITY_IDENTIFICATION)
    try:
        info = _FileInformation()
        if not _kernel32.GetFileInformationByHandle(handle, ctypes.byref(info)):
            raise StartFileError(f"no file information: error {ctypes.get_last_error()}")
        if info.attributes & (_FILE_ATTRIBUTE_DIRECTORY | _FILE_ATTRIBUTE_REPARSE_POINT):
            raise StartFileError("a folder or a reparse point")
        final = _final_path(handle)
        if os.path.normcase(final) != os.path.normcase(expected):
            raise StartFileError(f"it is {final}, not {expected} (a junction on the way?)")
        if not _owned_by_this_user(handle):
            raise StartFileError("its owner is not this user")
        if info.links != 1:
            raise StartFileError(f"{info.links} links")
        if info.size_high or info.size_low > START_MAX:
            raise StartFileError(f"more than {START_MAX} bytes")
        buffer, read = ctypes.create_string_buffer(START_MAX + 1), wintypes.DWORD()
        if not _kernel32.ReadFile(handle, buffer, START_MAX + 1, ctypes.byref(read), None):
            raise StartFileError(f"not read: error {ctypes.get_last_error()}")
        delete = ctypes.c_ubyte(1)   # FILE_DISPOSITION_INFO: gone when the handle closes
        if not _kernel32.SetFileInformationByHandle(handle, _FILE_DISPOSITION_INFO, ctypes.byref(delete), 1):
            log.warning("Start file not deleted: error %d", ctypes.get_last_error())
        return parse_start_file(buffer.raw[:read.value])
    finally:
        _kernel32.CloseHandle(handle)


def apply_start_file(name: str, environ=os.environ, reader=read_start_file) -> str | None:
    """Puts the variables of the start file name in environ; None if done, otherwise why not (for the log: the core
    then stops for lack of the channel key, and the supervisor falls back)."""
    try:
        values = reader(name)
    except StartFileError as e:
        return str(e)
    except OSError as e:
        return f"{type(e).__name__}: {e}"
    environ.update(values)
    return None
