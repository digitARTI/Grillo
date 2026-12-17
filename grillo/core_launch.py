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

The supervisor uses this only in an all-users install and for an administrator's token split by UAC (token_kind);
otherwise, or if anything goes wrong, it starts the core with Popen as always, with its environment.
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
# The exit code of a core without the channel key (reader_start.main): only this one makes the supervisor give up the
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


_TOKEN_ELEVATION_TYPE = 18
_ELEVATION_DEFAULT, _ELEVATION_FULL, _ELEVATION_LIMITED = 1, 2, 3


def token_kind() -> str:
    """Which token this process has, for the choice of the launcher:

    - "limited": a token split by UAC, not elevated (TokenElevationTypeLimited): an administrator's, or that of a
      member of another group UAC filters (Backup Operators, Power Users, Network Configuration Operators...). The
      only case where the core goes through the uiAccess launcher: the user's apps started with the full token run at
      high integrity, and uiAccess is what lets the core read them;
    - "elevated": an elevated token (TokenElevationTypeFull), or an administrator's token that UAC does not split
      (TokenElevationTypeDefault and member of Administrators: UAC off, the built-in Administrator). The core starts
      without the launcher: elevated, it reads the apps started as administrator anyway, and an elevated supervisor
      must not write where the user's HKCU points (start_local);
    - "standard": a standard account (TokenElevationTypeDefault, not an administrator), or a token that cannot be
      read. No launcher either: there uiAccess is medium integrity + 16, not enough to read apps started with an
      administrator's credentials (high integrity), and that COM ignores the user's HKCU\\Software\\Classes at that
      level was never verified. The core is a normal one, as in a per-user install.

    "standard" off Windows."""
    if sys.platform != "win32":
        return "standard"
    token = wintypes.HANDLE()
    if not _advapi32.OpenProcessToken(_kernel32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)):
        return "standard"
    try:
        kind, size = wintypes.DWORD(), wintypes.DWORD()
        if not _advapi32.GetTokenInformation(token, _TOKEN_ELEVATION_TYPE, ctypes.byref(kind), 4, ctypes.byref(size)):
            return "standard"
    finally:
        _kernel32.CloseHandle(token)
    if kind.value == _ELEVATION_LIMITED:
        return "limited"
    if kind.value == _ELEVATION_FULL or (kind.value == _ELEVATION_DEFAULT and bool(_shell32.IsUserAnAdmin())):
        return "elevated"
    return "standard"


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
    _advapi32.SetSecurityInfo.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p,
                                          ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    _advapi32.SetSecurityInfo.restype = wintypes.DWORD
    _advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    _advapi32.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_wchar_p)]
    _advapi32.GetSecurityDescriptorDacl.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL),
                                                    ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.BOOL)]
    _kernel32.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_char_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                    ctypes.c_void_p]
    _kernel32.WriteFile.restype = wintypes.BOOL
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
        self.start_file: str | None = None   # the uuid of its start file (shell_start), until forget_start_file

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
            process = _shell_execute(exe, cwd, name)
            if isinstance(process, ShellProcess):
                process.start_file = name
            return process
        except BaseException:
            try:
                remove_start_file(name)
            except OSError:
                pass
            raise


# --- the start file ---------------------------------------------------------------------------------------------

def start_local() -> Path:
    """%LOCALAPPDATA% as SHGetKnownFolderPath gives it (HKCU User Shell Folders, not the environment; the core looks
    there by the same rule)."""
    local = install_mode.known_folder(install_mode.FOLDERID_LOCAL_APP_DATA) or os.environ.get("LOCALAPPDATA")
    if not local:
        raise OSError("no LOCALAPPDATA for the start file")   # the supervisor falls back, as for any OSError
    return Path(local)


def start_folder() -> Path:
    """%LOCALAPPDATA%\\Grillo\\avvio of this user."""
    return start_local() / START_FOLDER


def _plain_folder(path: Path) -> None:
    """path is a real folder, made now if missing, never a junction or a link (a normal program of the user can
    write in %LOCALAPPDATA%, and an elevated supervisor must not follow what it put there). Raises OSError."""
    import stat

    try:
        os.mkdir(path)
    except FileExistsError:
        pass
    st = os.lstat(path)
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode) or \
            getattr(st, "st_file_attributes", 0) & _FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError(f"{path} is not a plain folder (a junction or a link?)")


def _start_folder_ready(local: Path) -> Path:
    """<local>\\Grillo\\avvio, both plain folders (_plain_folder)."""
    folder = local
    for part in START_FOLDER.parts:
        folder = folder / part
        _plain_folder(folder)
    return folder


def remove_stale_start_files(local: Path, now: float | None = None) -> None:
    """The start files that no core read within START_STALE seconds (the launcher did not start, the core fell):
    only the files named <uuid4>.json, nothing else in the folder. On Windows each is opened and deleted by handle,
    only if it really is in <local>\\Grillo\\avvio (_delete_by_handle)."""
    now = time.time() if now is None else now
    folder = local / START_FOLDER
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return
    for entry in entries:
        if not (entry.name.endswith(".json") and START_NAME.fullmatch(entry.name[:-5])):
            continue
        try:
            if now - entry.stat(follow_symlinks=False).st_mtime > START_STALE:
                remove_start_file(entry.name[:-5], local)
        except OSError:
            log.warning("Old start file not deleted: %s", entry.path)


def forget_start_file(process) -> None:
    """The process started by shell_start has ended or is replaced: its start file goes, if the core did not read it
    (the launcher died first, 120-123): the channel key must not stay on disk. Once per process; never raises."""
    name = getattr(process, "start_file", None)
    if not name:
        return
    process.start_file = None
    try:
        remove_start_file(name)
    except Exception:
        log.warning("Start file %s not removed", name, exc_info=True)


def remove_start_file(name: str, local: Path | None = None) -> None:
    """Deletes the start file name, if it is still there (the core did not read it): never through a junction."""
    if not START_NAME.fullmatch(name or ""):
        return
    local = local or start_local()
    path = local / START_FOLDER / f"{name}.json"
    if sys.platform != "win32":
        if not path.is_symlink():
            path.unlink(missing_ok=True)
        return
    try:
        handle = _open(str(path), _DELETE | _FILE_READ_ATTRIBUTES, 0x7, _FILE_FLAG_OPEN_REPARSE_POINT)
    except StartFileError:
        return   # already gone
    try:
        if os.path.normcase(_final_path(handle)) != os.path.normcase(_expected(local, name)):
            log.warning("Start file %s not deleted: not in its folder", name)
            return
        _dispose(handle)
    finally:
        _kernel32.CloseHandle(handle)


def write_start_file(env: dict[str, str], local: Path | None = None) -> str:
    """A new start file with the START_VARIABLES of env, in <local>\\Grillo\\avvio; returns its uuid. Never
    overwrites. On Windows written by handle (_create_by_handle): no junction is followed, owner the token's user."""
    local = local or start_local()
    folder = _start_folder_ready(local)
    remove_stale_start_files(local)
    values = {n: env[n] for n in START_VARIABLES if isinstance(env.get(n), str)}
    name = str(uuid.uuid4())
    data = json.dumps(values).encode("utf-8")
    if sys.platform == "win32":
        _create_by_handle(local, name, data)
    else:
        with open(folder / f"{name}.json", "xb") as f:
            f.write(data)
    return name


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


_GENERIC_READ, _GENERIC_WRITE, _DELETE = 0x80000000, 0x40000000, 0x00010000
_READ_CONTROL, _WRITE_DAC, _WRITE_OWNER = 0x00020000, 0x00040000, 0x00080000
_FILE_READ_ATTRIBUTES = 0x80
_CREATE_NEW, _OPEN_EXISTING = 1, 3
_DACL_SECURITY_INFORMATION, _PROTECTED_DACL_SECURITY_INFORMATION = 0x4, 0x80000000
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


def _expected(local: Path, name: str) -> str:
    """The final path the start file name must have: <final path of local>\\Grillo\\avvio\\<name>.json."""
    folder = _open(str(local), _FILE_READ_ATTRIBUTES, 0x7, _FILE_FLAG_BACKUP_SEMANTICS)
    try:
        return os.path.join(_final_path(folder), str(START_FOLDER), f"{name}.json")
    finally:
        _kernel32.CloseHandle(folder)


def _dispose(handle) -> bool:
    delete = ctypes.c_ubyte(1)   # FILE_DISPOSITION_INFO: gone when the handle closes
    if _kernel32.SetFileInformationByHandle(handle, _FILE_DISPOSITION_INFO, ctypes.byref(delete), 1):
        return True
    log.warning("Start file not deleted: error %d", ctypes.get_last_error())
    return False


class _SecurityAttributes(ctypes.Structure):
    _fields_ = [("nLength", wintypes.DWORD), ("lpSecurityDescriptor", ctypes.c_void_p),
                ("bInheritHandle", wintypes.BOOL)]


def _descriptor(sddl: str) -> ctypes.c_void_p:
    sd = ctypes.c_void_p()
    if not _advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(sd), None):
        raise OSError(f"security descriptor {sddl}: error {ctypes.get_last_error()}")
    return sd


def _create_by_handle(local: Path, name: str, data: bytes) -> None:
    """Creates <local>\\Grillo\\avvio\\<name>.json by handle: CREATE_NEW without following a reparse point, at first
    with a DACL for SYSTEM only. If its final path is not the expected one (a junction swapped in after the folder
    check), it is deleted through the same handle and nothing is written. Otherwise the data is written, then owner
    and DACL become the token's user and SYSTEM, by handle: never by name, never for a file elsewhere. An elevated
    supervisor would otherwise give the user a file wherever a junction pointed. Raises OSError."""
    path = str(local / START_FOLDER / f"{name}.json")
    expected = _expected(local, name)
    user = _token_user()
    sid_text = ctypes.c_wchar_p()
    if not _advapi32.ConvertSidToStringSidW(ctypes.c_void_p.from_buffer(user).value, ctypes.byref(sid_text)):
        raise OSError(f"no SID: error {ctypes.get_last_error()}")
    try:
        final_sddl = f"D:P(A;;FA;;;SY)(A;;FA;;;{sid_text.value})"
    finally:
        _kernel32.LocalFree(sid_text)
    first, final = _descriptor("D:P(A;;FA;;;SY)"), _descriptor(final_sddl)
    try:
        attributes = _SecurityAttributes(ctypes.sizeof(_SecurityAttributes), first, False)
        handle = _kernel32.CreateFileW(path, _GENERIC_WRITE | _DELETE | _READ_CONTROL | _WRITE_DAC | _WRITE_OWNER |
                                       _FILE_READ_ATTRIBUTES, 0, ctypes.byref(attributes), _CREATE_NEW,
                                       _FILE_FLAG_OPEN_REPARSE_POINT | _SECURITY_SQOS_PRESENT |
                                       _SECURITY_IDENTIFICATION, None)
        if handle in (None, _INVALID_HANDLE):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            try:
                there = _final_path(handle)
            except StartFileError as e:
                there = str(e)
            if os.path.normcase(there) != os.path.normcase(expected):
                _dispose(handle)
                raise OSError(f"the start file would be {there}, not {expected} (a junction on the way?)")
            written = wintypes.DWORD()
            if not _kernel32.WriteFile(handle, data, len(data), ctypes.byref(written), None) or \
                    written.value != len(data):
                error = ctypes.get_last_error()
                _dispose(handle)
                raise OSError(f"start file not written: error {error}")
            present, dacl, defaulted = wintypes.BOOL(), ctypes.c_void_p(), wintypes.BOOL()
            if not _advapi32.GetSecurityDescriptorDacl(final, ctypes.byref(present), ctypes.byref(dacl),
                                                       ctypes.byref(defaulted)) or not present.value or not dacl.value:
                error = ctypes.get_last_error()
                _dispose(handle)   # a NULL DACL would open the file to everyone
                raise OSError(f"start file: no DACL for it (error {error})")
            error = _advapi32.SetSecurityInfo(handle, _SE_FILE_OBJECT, _OWNER_SECURITY_INFORMATION |
                                              _DACL_SECURITY_INFORMATION | _PROTECTED_DACL_SECURITY_INFORMATION,
                                              ctypes.c_void_p.from_buffer(user).value, None, dacl, None)
            if error:
                _dispose(handle)
                raise OSError(f"start file: owner not set (error {error})")
        finally:
            _kernel32.CloseHandle(handle)
    finally:
        _kernel32.LocalFree(first)
        _kernel32.LocalFree(final)


def read_start_file(name: str, local: Path | None = None) -> dict[str, str]:
    """Reads and deletes the start file name (a uuid4) of this user, by one handle: opened without following a
    reparse point; its final path must be <LOCALAPPDATA>\\Grillo\\avvio\\<name>.json, with LOCALAPPDATA from
    SHGetKnownFolderPath (its own final path), not the environment's: no junction below it. That folder comes from
    HKCU User Shell Folders, which the user may change, not from the token: what really holds is the owner, the
    token's user. One link; at most START_MAX bytes. local: that folder, for the tests. Raises StartFileError."""
    if not START_NAME.fullmatch(name or ""):
        raise StartFileError(f"not a start file name: {name!r}")
    if sys.platform != "win32":
        raise StartFileError("only on Windows")
    local = local or install_mode.known_folder(install_mode.FOLDERID_LOCAL_APP_DATA)
    if local is None:
        raise StartFileError("no LOCALAPPDATA for this user")
    expected = _expected(local, name)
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
        _dispose(handle)
        return parse_start_file(buffer.raw[:read.value])
    finally:
        _kernel32.CloseHandle(handle)


def apply_start_file(name: str, environ=os.environ, reader=read_start_file) -> str | None:
    """Puts the variables of the start file name in environ; None if done, otherwise why not (for the log: the core
    then stops for lack of the channel key, and the supervisor falls back). First the START_VARIABLES the process
    inherited go, whatever happens: AppInfo gives the user's default environment, HKCU\\Environment included, and
    a GRILLO_CHANNEL from there must never stand in for the supervisor's."""
    for variable in START_VARIABLES:
        environ.pop(variable, None)
    try:
        values = reader(name)
    except StartFileError as e:
        return str(e)
    except OSError as e:
        return f"{type(e).__name__}: {e}"
    environ.update(values)
    return None
