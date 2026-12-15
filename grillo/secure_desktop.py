# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""python -m grillo --secure-desktop: the copy of Grillo that Windows starts for the UAC prompt.

Windows starts the registered program as SYSTEM on the secure desktop (Winlogon), but also as the user on the
Default desktop: there it must leave at once and in silence. So the checks come before anything else of Grillo is
loaded, and their order matters: not SYSTEM (140) exits without a word, not even a line in the log.

Only the standard library, secure_mode, desktop, elevation and install_mode at module level; everything else is
imported inside run(), after the checks (docs: reports/2026-12-14-desktop-protetto-design.md, section 3).
"""

import ctypes
import logging
import logging.handlers
import os
import sys
import threading
import time
from pathlib import Path
from typing import Callable, MutableMapping, NoReturn

from . import elevation, input_desktop, install_mode, secure_mode

log = logging.getLogger("grillo.secure_desktop")

EXIT_NOT_SYSTEM = 140      # not SYSTEM: the copy Windows starts as the user on the Default desktop
EXIT_NOT_WINLOGON = 141    # SYSTEM, but the input desktop is not the secure one
EXIT_NOT_ALL_USERS = 142   # not an install for all users
EXIT_CODE_WRITABLE = 143   # the code or Python can be changed by the user
EXIT_DISABLED = 144        # the user turned it off (reader.secure_desktop)
EXIT_FAILED = 1            # the reduced reader stopped on an error (its class is in the log)
HARD_MARGIN = 60.0         # seconds after MAX_LIFE: the whole process ends, whatever it is doing
_Timer = threading.Timer   # a name of its own so the tests can stand in for it

FOLDERID_ROAMING_APP_DATA = "3EB685DB-65F9-4CF6-A03A-E3EF65729F3D"
FOLDERID_PROFILE = "5E6C858F-0E22-4760-9AFE-EA3317B67173"
FOLDERID_WINDOWS = "F38BF404-1D43-42F2-9305-67DE0B28FC23"
LOG_NAME = "reader.log"
LOG_BYTES = 150_000   # with backupCount=1: 300 kB at most
# Environment variables that could choose a path, a module or a library: none comes from the user here
_DROPPED = ("GRILLO_", "PYTHON", "QT_")


class NoText:
    """(A logging filter, but not a subclass of logging.Filter: tools/rename_identifiers.py would need a new dump of
    foreign classes, made on Windows.) The log of the secure copy keeps no text of what is on the prompt. The records of this module (fixed texts:
    start, times, codes, outcome) pass as they are; of the other loggers only ERROR and above, rewritten to the
    logger's name, the level and the class of the exception: no message, no argument, no traceback."""

    def filter(self, record: logging.LogRecord) -> bool:
        own = record.name == log.name
        if not own and record.levelno < logging.ERROR:
            return False
        error = record.exc_info[0] if record.exc_info else None
        if not own:
            record.msg = f"{record.name} {record.levelname}" + (f" {error.__name__}" if error else "")
            record.args = ()
        elif error:
            record.msg = f"{record.getMessage()} {error.__name__}"
            record.args = ()
        record.exc_info = None
        record.exc_text = None
        return True


def log_to(folder: Path) -> None:
    """The log of the secure copy: folder/reader.log, rotating, through NoText, on the root logger at INFO. Only in a
    protected folder (apply_pending.protected_folder): the user could have made any other."""
    from . import apply_pending

    if not apply_pending.protected_folder(folder):
        return
    handler = logging.handlers.RotatingFileHandler(folder / LOG_NAME, maxBytes=LOG_BYTES, backupCount=1,
                                                   encoding="utf-8")
    handler.addFilter(NoText())
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)


def check(root: Path, is_system: Callable[[], bool], desktop_name: Callable[[], str | None],
          all_users: Callable[[Path], bool], code_trusted: Callable[[Path], bool]) -> int | None:
    """The checks in this order; the exit code of the first that fails, None if all pass."""
    if not is_system():
        return EXIT_NOT_SYSTEM
    if desktop_name() != input_desktop.WINLOGON:
        return EXIT_NOT_WINLOGON
    if not all_users(root):
        return EXIT_NOT_ALL_USERS
    if not code_trusted(root):
        return EXIT_CODE_WRITABLE
    return None


def _session_account(session: int | None = None) -> str | None:
    """The "DOMAIN\\user" of the user signed in to this process's session, or to session (WTSQuerySessionInformationW:
    no privilege needed, unlike WTSQueryUserToken, which fails for the copy Windows starts: its SYSTEM token has no
    SeTcbPrivilege). None off Windows, without a user (an empty name) or on any error."""
    if sys.platform != "win32":
        return None
    from ctypes import POINTER, byref, c_void_p, wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)   # its own: no argtypes shared with other modules
    wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)
    kernel32.ProcessIdToSessionId.argtypes = [wintypes.DWORD, POINTER(wintypes.DWORD)]
    wtsapi32.WTSQuerySessionInformationW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_int,
                                                     POINTER(wintypes.LPWSTR), POINTER(wintypes.DWORD)]
    wtsapi32.WTSFreeMemory.argtypes = [c_void_p]
    if session is None:
        own = wintypes.DWORD()
        if not kernel32.ProcessIdToSessionId(kernel32.GetCurrentProcessId(), byref(own)):
            return None
        session = own.value

    def query(kind: int) -> str | None:
        text, size = wintypes.LPWSTR(), wintypes.DWORD()
        # None: WTS_CURRENT_SERVER_HANDLE
        if not wtsapi32.WTSQuerySessionInformationW(None, session, kind, byref(text), byref(size)):
            return None
        try:
            return text.value or ""
        finally:
            wtsapi32.WTSFreeMemory(ctypes.cast(text, c_void_p))

    user = query(5)     # WTSUserName
    domain = query(7)   # WTSDomainName
    if not user or domain is None:
        return None
    return f"{domain}\\{user}" if domain else user


_SID_TYPE_USER = 1   # SidTypeUser


def _account_sid(name: str) -> str | None:
    """The SID (as text) of the user account name (LookupAccountNameW on this computer); None if it is not found or
    is not a user (SidTypeUser)."""
    if sys.platform != "win32":
        return None
    from ctypes import POINTER, byref, c_void_p, c_wchar_p, create_string_buffer, create_unicode_buffer, wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [c_void_p]
    advapi32.LookupAccountNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, c_void_p, POINTER(wintypes.DWORD),
                                            wintypes.LPWSTR, POINTER(wintypes.DWORD), POINTER(ctypes.c_int)]
    advapi32.ConvertSidToStringSidW.argtypes = [c_void_p, POINTER(c_wchar_p)]
    size, domain_size, use = wintypes.DWORD(), wintypes.DWORD(), ctypes.c_int()
    advapi32.LookupAccountNameW(None, name, None, byref(size), None, byref(domain_size), byref(use))
    if not size.value or not domain_size.value:
        return None
    sid, domain = create_string_buffer(size.value), create_unicode_buffer(domain_size.value)
    if not advapi32.LookupAccountNameW(None, name, sid, byref(size), domain, byref(domain_size), byref(use)):
        return None
    if use.value != _SID_TYPE_USER:   # a group, an alias, a well-known SID: never the session's user
        return None
    text = c_wchar_p()
    if not advapi32.ConvertSidToStringSidW(sid, byref(text)):
        return None
    try:
        return text.value
    finally:
        kernel32.LocalFree(ctypes.cast(text, c_void_p))


def session_user_sid() -> str | None:
    """The SID of the user signed in to this process's session: the session's user name, looked up. Only a user
    account's (apply_pending.SID_RE); None otherwise, without a user or on any error."""
    try:
        account = _session_account()
        sid = _account_sid(account) if account else None
    except Exception as error:
        log.warning("Session user not found: %s", type(error).__name__)
        return None
    from .apply_pending import SID_RE

    return sid if sid is not None and SID_RE.fullmatch(sid) else None


# The code loaded as SYSTEM, as nativo/protetto/grillo_protetto.c checks it in step 6: always there, and there only in
# some installs (checked when they are). Below these folders files are not checked one by one: in an admin-only
# folder (owner and DACL, inherit-only ACEs included) only an administrator can change them.
CODE_REQUIRED = (("grillo", "__main__.py"), ("grillo",), ("python", "python312.dll"), ("python", "Lib"),
                 ("python", "Lib", "site-packages"), ("python", "DLLs"))
CODE_OPTIONAL = (("nativo",), ("python", "python3.dll"), ("python", "vcruntime140.dll"),
                 ("python", "vcruntime140_1.dll"))


def code_trusted(root: Path, program_files: str | None = None) -> bool:
    """Grillo's code, Python's library and DLLs, and nativo can be changed only by SYSTEM, the administrators and
    TrustedInstaller (elevation.admin_only: owner and DACL of each and of every folder up to Program Files;
    program_files for the tests). A second net: the launcher already checked the same before loading Python. No user
    token: the copy cannot have one. Any error: False."""
    try:
        paths = [root.joinpath(*parts) for parts in CODE_REQUIRED]
        paths += [root.joinpath(*parts) for parts in CODE_OPTIONAL if os.path.lexists(root.joinpath(*parts))]
        return all(elevation.admin_only(str(path), program_files) for path in paths)
    except Exception:   # before the checks pass nothing is written, not even to the log
        return False


def clean_environment(environ: MutableMapping[str, str], folder: Callable[[str], Path | None]) -> None:
    """No GRILLO_, PYTHON or QT_ variable; APPDATA, LOCALAPPDATA, PROGRAMDATA, USERPROFILE from the known folders of
    this process (folder: install_mode.known_folder), TEMP and TMP in LOCALAPPDATA (else in the Temp of the
    Windows folder). A folder not found: no variable."""
    for name in [name for name in environ if name.upper().startswith(_DROPPED)]:
        del environ[name]
    known = {"APPDATA": FOLDERID_ROAMING_APP_DATA, "LOCALAPPDATA": install_mode.FOLDERID_LOCAL_APP_DATA,
             "PROGRAMDATA": install_mode.FOLDERID_PROGRAM_DATA, "USERPROFILE": FOLDERID_PROFILE}
    for name, guid in known.items():
        path = folder(guid)
        if path is None:
            environ.pop(name, None)
        else:
            environ[name] = str(path)
    local = environ.get("LOCALAPPDATA")
    if local is not None:
        temp = Path(local) / "Temp"
    else:   # Users can create files in %SystemRoot%\Temp: the secure copy must never use fixed names under TEMP,
        # only tempfile's random, exclusive ones.
        # Never the user's variables: tempfile would fall back to C:\temp or C:\tmp, which a user can create
        root = folder(FOLDERID_WINDOWS) or _registry_system_root()
        temp = None if root is None else root / "Temp"
    for name in ("TEMP", "TMP"):
        if temp is None:
            environ.pop(name, None)
        else:
            environ[name] = str(temp)


def _registry_system_root() -> Path | None:
    """SystemRoot from HKLM (64-bit view), where only administrators write; None when it cannot be read."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            return Path(winreg.QueryValueEx(key, "SystemRoot")[0])
    except (ImportError, OSError):
        return None


def _open_log() -> None:
    """log_to for the state folder; silent to the user in every case (and no last resort on stderr), but a failure
    leaves its reason in log_failure."""
    global log_failure
    try:
        from . import secure_settings

        log_to(install_mode.state_dir(install_mode.ROOT) / secure_settings.FOLDER)
    except Exception as error:
        log_failure = type(error).__name__
    if not logging.getLogger().handlers:
        logging.getLogger().addHandler(logging.NullHandler())


SYSTEM_SID = "S-1-5-18"
MUTEX_NAME = "Local\\GrilloProtetto"
_ERROR_ALREADY_EXISTS = 183
# Owned by SYSTEM, protected, full access to SYSTEM only: nobody else can open it or change who may.
_MUTEX_SDDL = "O:SYD:P(A;;GA;;;SY)"
_mutex = None   # the handle, kept for the life of the process


def another_copy(error: int, owner: str | None) -> bool:
    """Whether the mutex says that another copy is on the secure desktop: it was already there and SYSTEM owns it.
    The name is in the session's namespace, so any program of the user can make it first: one of his does not count
    (otherwise it could keep the UAC prompt silent)."""
    return error == _ERROR_ALREADY_EXISTS and owner == SYSTEM_SID


def _mutex_owner(kernel32, advapi32, handle) -> str | None:
    """The owner of a kernel object as a SID string (GetSecurityInfo), None if it cannot be read."""
    from ctypes import byref, c_void_p, c_wchar_p

    sid, descriptor = c_void_p(), c_void_p()
    # 6: SE_KERNEL_OBJECT; 1: OWNER_SECURITY_INFORMATION
    if advapi32.GetSecurityInfo(handle, 6, 1, byref(sid), None, None, None, byref(descriptor)) != 0:
        return None
    try:
        text = c_wchar_p()
        if not advapi32.ConvertSidToStringSidW(sid, byref(text)):
            return None
        try:
            return text.value
        finally:
            kernel32.LocalFree(ctypes.cast(text, c_void_p))
    finally:
        kernel32.LocalFree(descriptor)


def take_mutex() -> bool:
    """Creates MUTEX_NAME, owned by and open only to SYSTEM; True if another copy (a SYSTEM one) already holds it. A
    mutex of that name made by someone else, or one that cannot be opened, is logged without names and the copy goes
    on. False off Windows."""
    global _mutex
    if sys.platform != "win32":
        return False
    from ctypes import POINTER, Structure, byref, c_void_p, sizeof, wintypes

    class SecurityAttributes(Structure):
        _fields_ = [("nLength", wintypes.DWORD), ("lpSecurityDescriptor", c_void_p), ("bInheritHandle", wintypes.BOOL)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)   # its own: no argtypes shared with other modules
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [POINTER(SecurityAttributes), wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.LocalFree.argtypes = [c_void_p]
    advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, POINTER(c_void_p), POINTER(wintypes.ULONG)]
    advapi32.GetSecurityInfo.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.DWORD, POINTER(c_void_p),
                                         POINTER(c_void_p), POINTER(c_void_p), POINTER(c_void_p), POINTER(c_void_p)]
    advapi32.GetSecurityInfo.restype = wintypes.DWORD
    advapi32.ConvertSidToStringSidW.argtypes = [c_void_p, POINTER(ctypes.c_wchar_p)]
    descriptor = c_void_p()
    if not advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(_MUTEX_SDDL, 1, byref(descriptor), None):
        raise OSError(ctypes.get_last_error(), "security descriptor")
    try:
        attributes = SecurityAttributes(sizeof(SecurityAttributes), descriptor, False)
        handle = kernel32.CreateMutexW(byref(attributes), False, MUTEX_NAME)
        error = ctypes.get_last_error()
    finally:
        kernel32.LocalFree(descriptor)
    if not handle:   # one of someone else closed to SYSTEM, or (not SYSTEM) an owner that cannot be set
        log.warning("Mutex not available (error %d): going on", error)
        return False
    _mutex = handle
    if error != _ERROR_ALREADY_EXISTS:
        return False
    if another_copy(error, _mutex_owner(kernel32, advapi32, handle)):
        return True
    log.warning("Mutex made by another owner: going on")
    return False


log_failure: str | None = None   # the class of the exception that stopped the log, if any
started_at = time.monotonic()     # set again by run(): the "ready" of the log counts from there


def until_done(closed: threading.Event, still_secure: Callable[[], bool], close: Callable[[], None],
               clock: Callable[[], float] = time.monotonic, every: float = secure_mode.EVERY,
               max_life: float = secure_mode.MAX_LIFE) -> str:
    """Waits for the end of the copy, looking every `every` seconds: "chiuso" if closed is set (close is not
    called), else close() and "desktop" when still_secure() is false, "tempo" past max_life seconds from the call,
    "errore" if still_secure raises (better silent than stuck: only its class goes in the log)."""
    start = clock()
    while True:
        if closed.is_set():
            return "chiuso"
        try:
            secure = still_secure()
        except Exception as error:
            log.error("Desktop watch failed: %s", type(error).__name__)
            close()
            return "errore"
        if not secure:
            close()
            return "desktop"
        if clock() - start > max_life:
            close()
            return "tempo"
        closed.wait(every)


def _settings() -> dict[str, object]:
    """The values of the copy: stato\\protetto\\<SID>.json of the user of this session, checked again
    (secure_settings.load); the defaults if there is none. The language without a file is Windows' one."""
    from . import i18n, secure_settings

    return secure_settings.load(install_mode.state_dir(install_mode.ROOT), session_user_sid(), install_mode.ROOT,
                                i18n.windows_language())


def _serve(values: dict[str, object]) -> int:
    """After the checks: the secure mode with these values, the defences of a protected process (as
    __main__.prepare_core), then the reduced reader (reader.main_secure). Its exit code; EXIT_FAILED on an error."""
    try:
        secure_mode.activate(values)
        if values.get("general.language"):
            os.environ["GRILLO_LANGUAGE"] = str(values["general.language"])
        # Before comtypes (events) and win32com.client (the SAPI voices): multithreaded, from the installation only.
        sys.coinit_flags = 0
        elevation.prepare_comtypes()
        elevation.pywin32_gen_protected()
        from . import reader

        return reader.main_secure()
    except Exception as error:
        log.error("The reduced reader stopped: %s", type(error).__name__)
        return EXIT_FAILED


def _end(code: int) -> NoReturn:
    """As __main__._end(code, at_once=True), without importing it: the log closed, then TerminateProcess (no
    closing of the DLLs, which could wait), os._exit off Windows."""
    logging.shutdown()
    if sys.platform == "win32":
        ctypes.windll.kernel32.TerminateProcess(ctypes.c_void_p(-1), code)   # -1: this process
    os._exit(code)


def _too_long() -> None:
    log.error("Hard time limit reached: ending the process")
    _end(EXIT_FAILED)


def _hard_limit() -> None:
    """MAX_LIFE counts only inside until_done: a reader that hangs before it (after take_mutex, loading a voice or
    the braille display) would leave a SYSTEM process holding the mutex. A daemon timer ends the process."""
    timer = _Timer(secure_mode.MAX_LIFE + HARD_MARGIN, _too_long)
    timer.daemon = True
    timer.start()


def run() -> NoReturn:
    """The secure copy: the checks, then the reduced reader. Always ends the process (SystemExit for a failed check,
    _end afterwards)."""
    global started_at
    started_at = time.monotonic()
    if not elevation.is_system():   # 140: the user's copy on the Default desktop, nothing at all
        raise SystemExit(EXIT_NOT_SYSTEM)
    clean_environment(os.environ, install_mode.known_folder)
    code = check(install_mode.ROOT, elevation.is_system, input_desktop.input_desktop_name, install_mode.all_users,
                 code_trusted)
    if code is not None:   # a check failed: no log, nothing of Grillo loaded (the folder is not proven protected)
        raise SystemExit(code)
    _open_log()   # all the checks passed: the code is the installation's
    log.info("Started")
    _hard_limit()
    try:
        values = _settings()
    except Exception as error:
        log.error("The settings cannot be read: %s", type(error).__name__)
        _end(EXIT_FAILED)
    if not values["reader.secure_desktop"]:
        log.info("Turned off by the user")
        _end(EXIT_DISABLED)
    code = _serve(values)
    log.info("Exit code %d", code)
    _end(code)
