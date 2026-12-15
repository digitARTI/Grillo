# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Who runs as administrator, and whether Grillo has uiAccess.

A normal program does not receive the keys of a window started as administrator (UIPI), unless it
has uiAccess. The ctypes part loads only on Windows, as in key_guard.py.

With uiAccess Grillo runs at high integrity: a library it loads from a folder that a normal program can write to
would let that program in. trusted_file() and library_path() decide which libraries of other programs can be loaded.
"""

import ctypes
import logging
import ntpath
import os
import sys
from ctypes import wintypes

from . import secure_mode

log = logging.getLogger("grillo.elevation")

if sys.platform == "win32":
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                             ctypes.POINTER(wintypes.DWORD)]
    advapi32.ConvertStringSidToSidW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
    advapi32.CreateRestrictedToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                               wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                               ctypes.POINTER(wintypes.HANDLE)]
    advapi32.DuplicateTokenEx.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                          ctypes.POINTER(wintypes.HANDLE)]
    advapi32.SetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    advapi32.GetFileSecurityW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                          ctypes.POINTER(wintypes.DWORD)]
    advapi32.AccessCheck.argtypes = [ctypes.c_void_p, wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p,
                                     ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
                                     ctypes.POINTER(wintypes.BOOL)]
    advapi32.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    advapi32.GetSecurityDescriptorOwner.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
                                                    ctypes.POINTER(wintypes.BOOL)]
    advapi32.GetSecurityDescriptorDacl.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL),
                                                   ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.BOOL)]
    advapi32.GetAclInformation.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_int]
    advapi32.GetAce.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)]
    advapi32.IsValidSid.argtypes = [ctypes.c_void_p]
    advapi32.GetLengthSid.argtypes = [ctypes.c_void_p]
    advapi32.GetLengthSid.restype = wintypes.DWORD
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

_TOKEN_QUERY = 0x0008
_TOKEN_USER, _TOKEN_ELEVATION, _TOKEN_UI_ACCESS = 1, 20, 26
_SYSTEM = "S-1-5-18"
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _token_flag(process, info_class: int) -> bool | None:
    """A DWORD flag of the process token (a handle); None if it cannot be read."""
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(process, _TOKEN_QUERY, ctypes.byref(token)):
        return None
    try:
        value, n = wintypes.DWORD(), wintypes.DWORD()
        if not advapi32.GetTokenInformation(token, info_class, ctypes.byref(value), 4, ctypes.byref(n)):
            return None
        return bool(value.value)
    finally:
        kernel32.CloseHandle(token)


def process_elevated(handle) -> bool | None:
    """Whether the process (a handle) runs as administrator; None if it cannot be known."""
    return _token_flag(handle, _TOKEN_ELEVATION)


def process_ui_access(handle) -> bool | None:
    """Whether the process (a handle) runs with uiAccess (On-Screen Keyboard, Steps Recorder, Grillo installed);
    None if it cannot be known."""
    return _token_flag(handle, _TOKEN_UI_ACCESS)


_UI_ACCESS: list[bool] = []


def has_ui_access() -> bool:
    """Whether Grillo itself has uiAccess (TokenUIAccess): asked only once."""
    if not _UI_ACCESS:
        _UI_ACCESS.append(sys.platform == "win32" and bool(_token_flag(kernel32.GetCurrentProcess(), _TOKEN_UI_ACCESS)))
    return _UI_ACCESS[0]


def is_system() -> bool:
    """Whether the user of this process's token is SYSTEM (S-1-5-18); False off Windows or if it cannot be read."""
    if sys.platform != "win32":
        return False
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)):
        return False
    try:
        needed = wintypes.DWORD()
        advapi32.GetTokenInformation(token, _TOKEN_USER, None, 0, ctypes.byref(needed))
        if not needed.value:
            return False
        buffer = ctypes.create_string_buffer(needed.value)
        if not advapi32.GetTokenInformation(token, _TOKEN_USER, buffer, needed, ctypes.byref(needed)):
            return False
        text = wintypes.LPWSTR()
        if not advapi32.ConvertSidToStringSidW(_SidAndAttributes.from_buffer(buffer).Sid, ctypes.byref(text)):
            return False
        try:
            return text.value == _SYSTEM
        finally:
            kernel32.LocalFree(text)
    finally:
        kernel32.CloseHandle(token)


def protected_process() -> bool:
    """Whether the defences meant for uiAccess apply: Grillo has uiAccess, or it is the copy on the secure desktop
    (secure_mode, as SYSTEM)."""
    return has_ui_access() or secure_mode.ACTIVE


def foreground_elevated() -> bool | None:
    """Whether the foreground window belongs to a process started as administrator; None if not known
    (no window, as on the secure desktop; a process that cannot be opened)."""
    if sys.platform != "win32":
        return None
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return None
    process = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not process:
        return None
    try:
        return process_elevated(process)
    finally:
        kernel32.CloseHandle(process)


# --- libraries of other programs, with uiAccess -------------------------------------------------------------

# The roots: with uiAccess the launcher (grillo_lettore.exe) recomputes these variables from HKLM.
_ROOTS = ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432")
# The rights that change a file or a folder: FILE_WRITE_DATA (= FILE_ADD_FILE), FILE_APPEND_DATA
# (= FILE_ADD_SUBDIRECTORY), DELETE, WRITE_DAC, WRITE_OWNER; on a folder also FILE_DELETE_CHILD. FILE_WRITE_EA and
# FILE_WRITE_ATTRIBUTES do not count: they do not change the code.
_WRITE = 0x0002 | 0x0004 | 0x00010000 | 0x00040000 | 0x00080000
_DELETE_CHILD = 0x0040
_MEDIUM = "S-1-16-8192"
_ADMINS = ("S-1-5-32-544", "S-1-5-114")   # Administrators, local account member of Administrators: deny only
_resolve = os.path.realpath   # junctions and links; a name of its own so the tests can stand in for it


def _root_of(path: str) -> str | None:
    """The protected root (resolved) that contains path (resolved), or None."""
    for name in _ROOTS:
        value = os.environ.get(name) or ""
        if not ntpath.isabs(value) or not ntpath.splitdrive(value)[0]:
            continue
        root = _resolve(value)
        try:
            if ntpath.normcase(path) != ntpath.normcase(root) and \
                    ntpath.commonpath([ntpath.normcase(root), ntpath.normcase(path)]) == ntpath.normcase(root):
                return root
        except ValueError:   # another drive
            continue
    return None


class _SidAndAttributes(ctypes.Structure):
    _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]


class _GenericMapping(ctypes.Structure):
    _fields_ = [("read", wintypes.DWORD), ("write", wintypes.DWORD), ("execute", wintypes.DWORD), ("all", wintypes.DWORD)]


# FILE_GENERIC_READ, FILE_GENERIC_WRITE, FILE_GENERIC_EXECUTE, FILE_ALL_ACCESS
_FILE_MAPPING = (0x120089, 0x120116, 0x1200A0, 0x1F01FF)


def _sid(text: str) -> ctypes.c_void_p:
    sid = ctypes.c_void_p()
    if not advapi32.ConvertStringSidToSidW(text, ctypes.byref(sid)):
        raise ctypes.WinError(ctypes.get_last_error())
    return sid


def _medium_token() -> wintypes.HANDLE:
    """An impersonation token like that of a normal program of the same user: the process token with Administrators
    for denying only, at medium integrity. Whoever has uiAccess on an administrator already has the token filtered by
    UAC; the tests over SSH have the full one."""
    sids: list = []
    process, restricted, token = wintypes.HANDLE(), wintypes.HANDLE(), wintypes.HANDLE()
    try:
        for text in _ADMINS + (_MEDIUM,):   # one by one: those already converted are freed even if one fails
            sids.append(_sid(text))
        if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0002 | 0x0008,
                                                          ctypes.byref(process)):
            raise ctypes.WinError(ctypes.get_last_error())   # TOKEN_DUPLICATE | TOKEN_QUERY
        disable = (_SidAndAttributes * len(_ADMINS))(*[_SidAndAttributes(sid, 0) for sid in sids[:len(_ADMINS)]])
        if not advapi32.CreateRestrictedToken(process, 0x1, len(_ADMINS), disable, 0, None, 0, None,
                                              ctypes.byref(restricted)):   # DISABLE_MAX_PRIVILEGE
            raise ctypes.WinError(ctypes.get_last_error())
        # TOKEN_QUERY | TOKEN_IMPERSONATE | TOKEN_DUPLICATE | TOKEN_ADJUST_DEFAULT; SecurityImpersonation, TokenImpersonation
        if not advapi32.DuplicateTokenEx(restricted, 0x0008 | 0x0004 | 0x0002 | 0x0080, None, 2, 2, ctypes.byref(token)):
            raise ctypes.WinError(ctypes.get_last_error())
        label = _SidAndAttributes(sids[-1], 0x20)   # SE_GROUP_INTEGRITY
        if not advapi32.SetTokenInformation(token, 25, ctypes.byref(label), ctypes.sizeof(label)):   # TokenIntegrityLevel
            kernel32.CloseHandle(token)
            raise ctypes.WinError(ctypes.get_last_error())
        return token
    finally:
        for handle in (process, restricted):
            if handle:
                kernel32.CloseHandle(handle)
        for sid in sids:
            kernel32.LocalFree(sid)


def _granted(path: str, token) -> int:
    """The rights Windows gives the token on path (AccessCheck with MAXIMUM_ALLOWED): owner, groups, conditional
    ACEs and labels included."""
    what = 0x1 | 0x2 | 0x4 | 0x10   # OWNER, GROUP, DACL, LABEL
    needed = wintypes.DWORD()
    advapi32.GetFileSecurityW(path, what, None, 0, ctypes.byref(needed))
    if not needed.value:
        raise ctypes.WinError(ctypes.get_last_error())
    sd = ctypes.create_string_buffer(needed.value)
    if not advapi32.GetFileSecurityW(path, what, sd, needed, ctypes.byref(needed)):
        raise ctypes.WinError(ctypes.get_last_error())
    mapping = _GenericMapping(*_FILE_MAPPING)
    privileges, size = ctypes.create_string_buffer(256), wintypes.DWORD(256)
    granted, status = wintypes.DWORD(), wintypes.BOOL()
    if not advapi32.AccessCheck(sd, token, 0x02000000, ctypes.byref(mapping), privileges, ctypes.byref(size),
                                ctypes.byref(granted), ctypes.byref(status)):   # MAXIMUM_ALLOWED
        raise ctypes.WinError(ctypes.get_last_error())
    return granted.value if status.value else 0


def trusted_file(path: str) -> bool:
    """True only if path, resolved, lies under SystemRoot or a Program Files folder and neither the file nor any
    folder up to that root (included) can be changed by a normal program of this user (AccessCheck at medium
    integrity). Any error: False."""
    try:
        if sys.platform != "win32" or not path:
            return False
        real = _resolve(path)
        root = _root_of(real)
        if root is None or not os.path.isfile(real):
            return False
        token = _medium_token()
        try:
            here, folder = real, False
            while True:
                if _granted(here, token) & (_WRITE | (_DELETE_CHILD if folder else 0)):
                    return False
                if ntpath.normcase(here) == ntpath.normcase(root):
                    return True
                up = ntpath.dirname(here)
                if up == here:
                    return False
                here, folder = up, True
        finally:
            kernel32.CloseHandle(token)
    except Exception:
        log.debug("trusted_file(%r) failed", path, exc_info=True)
        return False


# --- code only the administrators can change: the copy on the secure desktop ----------------------------------

# The copy Windows starts for the prompt runs as SYSTEM, but its token has no SeTcbPrivilege: WTSQueryUserToken fails
# there (1314), so there is no user token to ask AccessCheck with. admin_only() reads the owner and the DACL instead
# and accepts only what is provably admin-only. The same rule is in nativo/protetto/grillo_protetto.c (step 6).
SYSTEM_SID = _SYSTEM
ADMINISTRATORS_SID = "S-1-5-32-544"
TRUSTED_INSTALLER_SID = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"
_ADMIN_SIDS = frozenset({SYSTEM_SID, ADMINISTRATORS_SID, TRUSTED_INSTALLER_SID})
_CREATOR_OWNER, _OWNER_RIGHTS = "S-1-3-0", "S-1-3-4"   # they stand for whoever owns the object: never accepted
_INHERIT_ONLY_ACE = 0x08
_ACCESS_ALLOWED = 0
# ACCESS_ALLOWED_COMPOUND, _OBJECT, _CALLBACK, _CALLBACK_OBJECT: judged by their mask only, whoever they name
_ALLOWED_OTHER = frozenset({4, 5, 9, 11})
# ACCESS_DENIED, _OBJECT, _CALLBACK, _CALLBACK_OBJECT and the mandatory label: they can only take rights away
_IGNORED = frozenset({1, 6, 10, 12, 0x11})
# GENERIC_READ, GENERIC_WRITE, GENERIC_EXECUTE, GENERIC_ALL and the file rights they stand for (_FILE_MAPPING)
_GENERIC = ((0x80000000, 0x120089), (0x40000000, 0x120116), (0x20000000, 0x1200A0), (0x10000000, 0x1F01FF))
# FILE_WRITE_DATA, FILE_APPEND_DATA, FILE_WRITE_EA, FILE_WRITE_ATTRIBUTES, DELETE, WRITE_DAC, WRITE_OWNER; on a
# folder also FILE_DELETE_CHILD (_DELETE_CHILD)
_CHANGE = 0x0002 | 0x0004 | 0x0010 | 0x0100 | 0x00010000 | 0x00040000 | 0x00080000


def _mapped(mask: int) -> int:
    """mask with its generic rights turned into the file rights they stand for."""
    for generic, specific in _GENERIC:
        if mask & generic:
            mask = (mask & ~generic) | specific
    return mask


def admin_owner(sid: str | None) -> bool:
    """The owner is SYSTEM, Administrators or TrustedInstaller."""
    return sid in _ADMIN_SIDS


def entry_can_change(kind: int, flags: int, mask: int, sid: str | None, folder: bool) -> bool:
    """Whether one ACE of a DACL (type, flags, access mask, SID as text or None) could let someone other than SYSTEM,
    Administrators and TrustedInstaller change the object (a folder: also delete what it holds, or what it hands down
    to the files and folders it holds). Deny ACEs and the label only take away. On a folder an inherit-only ACE is
    judged as one that applies (Users:(CI)(IO)(M) makes every subfolder, Lib and site-packages too, modifiable), except
    an inherit-only CREATOR OWNER: it becomes whoever creates, and only an administrator creates in an admin-only
    folder; on a file an inherit-only ACE applies to nothing. Any other allow-type ACE with a change right counts
    whoever it names; CREATOR OWNER and OWNER RIGHTS otherwise always count; an unknown type counts."""
    if kind in _IGNORED:
        return False
    if flags & _INHERIT_ONLY_ACE and (not folder or (kind == _ACCESS_ALLOWED and sid == _CREATOR_OWNER)):
        return False
    change = bool(_mapped(mask) & (_CHANGE | (_DELETE_CHILD if folder else 0)))
    if kind == _ACCESS_ALLOWED:
        if sid in (_CREATOR_OWNER, _OWNER_RIGHTS):
            return True
        return change and sid not in _ADMIN_SIDS
    if kind in _ALLOWED_OTHER:
        return change
    return True


def _sid_text(sid: int | None) -> str:
    if not sid or not advapi32.IsValidSid(sid):
        raise OSError("not a valid SID")
    text = wintypes.LPWSTR()
    if not advapi32.ConvertSidToStringSidW(sid, ctypes.byref(text)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return text.value
    finally:
        kernel32.LocalFree(text)


def _file_security(path: str) -> tuple[str, list[tuple[int, int, int, str | None]] | None]:
    """The owner of path (a SID as text) and the ACEs of its DACL as (type, flags, mask, SID or None: the SID only for
    ACCESS_ALLOWED_ACE_TYPE); None for a missing or NULL DACL. Raises on any error."""
    import struct

    what = 0x1 | 0x4   # OWNER, DACL
    needed = wintypes.DWORD()
    advapi32.GetFileSecurityW(path, what, None, 0, ctypes.byref(needed))
    if not needed.value:
        raise ctypes.WinError(ctypes.get_last_error())
    sd = ctypes.create_string_buffer(needed.value)
    if not advapi32.GetFileSecurityW(path, what, sd, needed, ctypes.byref(needed)):
        raise ctypes.WinError(ctypes.get_last_error())
    owner, present, dacl, defaulted = ctypes.c_void_p(), wintypes.BOOL(), ctypes.c_void_p(), wintypes.BOOL()
    if not advapi32.GetSecurityDescriptorOwner(sd, ctypes.byref(owner), ctypes.byref(defaulted)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not advapi32.GetSecurityDescriptorDacl(sd, ctypes.byref(present), ctypes.byref(dacl), ctypes.byref(defaulted)):
        raise ctypes.WinError(ctypes.get_last_error())
    owner_sid = _sid_text(owner.value)
    if not present.value or not dacl.value:
        return owner_sid, None
    info = (wintypes.DWORD * 3)()   # ACL_SIZE_INFORMATION: AceCount, AclBytesInUse, AclBytesFree
    if not advapi32.GetAclInformation(dacl, info, ctypes.sizeof(info), 2):   # AclSizeInformation
        raise ctypes.WinError(ctypes.get_last_error())
    entries = []
    for i in range(info[0]):
        ace = ctypes.c_void_p()
        if not advapi32.GetAce(dacl, i, ctypes.byref(ace)):
            raise ctypes.WinError(ctypes.get_last_error())
        kind, flags, size = struct.unpack("<BBH", ctypes.string_at(ace.value, 4))   # ACE_HEADER
        if size < 8:
            raise OSError("ACE too short")
        mask = ctypes.c_uint32.from_address(ace.value + 4).value
        sid = None
        if kind == _ACCESS_ALLOWED:
            start = ace.value + 8   # ACCESS_ALLOWED_ACE.SidStart
            if size < 16 or not advapi32.IsValidSid(start) or advapi32.GetLengthSid(start) > size - 8:
                raise OSError("ACE with a bad SID")
            sid = _sid_text(start)
        entries.append((kind, flags, mask, sid))
    return owner_sid, entries


def _program_files() -> str | None:
    """ProgramFilesDir from HKLM (64-bit view), where only administrators write; %SystemDrive% is the drive of
    SystemRoot from HKLM, any other variable makes it unusable. None when it cannot be read."""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion", 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            value = winreg.QueryValueEx(key, "ProgramFilesDir")[0]
        if "%" in value:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", 0,
                                winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                drive = ntpath.splitdrive(winreg.QueryValueEx(key, "SystemRoot")[0])[0]
            value = value.replace("%SystemDrive%", drive) if drive else value
            if "%" in value:
                return None
        return value if ntpath.isabs(value) and ntpath.splitdrive(value)[0] else None
    except OSError:
        return None


def admin_only(path: str, program_files: str | None = None) -> bool:
    """True only if path is a file or a folder in Program Files, or Program Files itself (ProgramFilesDir of HKLM;
    program_files instead, for the tests), reached without links or junctions, and it and every folder from it up to
    Program Files (included) are owned by SYSTEM, Administrators or TrustedInstaller and have a DACL in which no ACE
    could let anyone else change them or, for a folder, what it holds (entry_can_change). No user token needed: the
    rule of grillo_protetto.c, step 6. Any error: False."""
    try:
        if sys.platform != "win32" or not path:
            return False
        base = program_files if program_files is not None else _program_files()
        if not base:
            return False
        root = ntpath.normcase(_resolve(base)).rstrip("\\")
        real = _resolve(path)
        if ntpath.normcase(real) != ntpath.normcase(ntpath.abspath(path)):   # a link or a junction on the way
            return False
        inside = ntpath.normcase(real).rstrip("\\")
        if len(root) < 3 or not (inside == root or inside.startswith(root + "\\")) or \
                not (os.path.isfile(real) or os.path.isdir(real)):
            return False
        here, folder = real, os.path.isdir(real)
        while True:
            owner, entries = _file_security(here)
            if not admin_owner(owner) or entries is None or \
                    any(entry_can_change(*entry, folder) for entry in entries):
                return False
            if ntpath.normcase(here).rstrip("\\") == root:
                return True
            up = ntpath.dirname(here)
            if up == here:
                return False
            here, folder = up, True
    except Exception:
        log.debug("admin_only(%r) failed", path, exc_info=True)
        return False


_SKIPPED: set[str] = set()


def library_path(path: str) -> str | None:
    """The path to load a library of another program from. Without uiAccess, path as it is. With uiAccess, its
    resolved form if trusted_file (loading that form, a junction changed afterwards does not count), else None,
    with a line in the log once per path."""
    if not protected_process():
        return path
    try:
        real = _resolve(path)
    except Exception:
        real = None
    if real and trusted_file(real):
        return real
    if path.lower() not in _SKIPPED:
        _SKIPPED.add(path.lower())
        log.info("In a protected process, not loaded from a folder that is not protected: %s", path)
    return None


def prepare_comtypes() -> None:
    """Before the first GetModule of a process that uses UI Automation (the core, the assistant): with uiAccess,
    comtypes_in_memory(); otherwise comtypes_cache_if_read_only()."""
    if protected_process():
        comtypes_in_memory()
    else:
        comtypes_cache_if_read_only()


def _can_write(folder: str) -> bool:
    """A file can really be created in folder. os.access, which comtypes uses, says yes for every folder on Windows,
    also Program Files for a normal program. One attempt (tempfile would retry on access denied for a long time on
    Windows); the file goes away when it is closed."""
    import uuid

    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_TEMPORARY", 0)
    path = os.path.join(folder, f"~grillo-{uuid.uuid4().hex}.tmp")
    try:
        os.close(os.open(path, flags, 0o600))
    except OSError:
        return False
    if not getattr(os, "O_TEMPORARY", 0):
        try:
            os.remove(path)
        except OSError:
            pass
    return True


def comtypes_cache_if_read_only() -> None:
    """Without uiAccess: if comtypes\\gen cannot be written (the package's one in Program Files, for a normal program),
    comtypes writes what it generates to the user's cache, as it does when it sees that it cannot write there.
    The package carries comtypes\\gen (tools/create_package.py), but a module generated on another PC is out of date as
    soon as the typelib differs, and comtypes generates it again."""
    if sys.platform != "win32":
        return
    try:
        import comtypes.client
        from comtypes.client import _code_cache
    except Exception:
        log.warning("comtypes not loaded", exc_info=True)
        return
    gen_dir = comtypes.client.gen_dir
    if not gen_dir or _can_write(gen_dir):
        return
    major, minor = sys.version_info[:2]
    cache = os.path.join(_code_cache._get_appdata_dir(), "Python", f"Python{major}{minor}", "comtypes_cache")
    try:
        os.makedirs(cache, exist_ok=True)
    except OSError:
        log.warning("comtypes cannot write to %s nor to %s", gen_dir, cache, exc_info=True)
        return
    comtypes.client.gen_dir = cache   # _create_module writes here; _my_import adds it to comtypes.gen.__path__
    log.info("comtypes cannot write to %s: it uses %s", gen_dir, cache)


def comtypes_in_memory() -> None:
    """With uiAccess, comtypes generates its modules in memory and imports them only from its own comtypes\\gen.

    comtypes writes the modules it generates (UIAutomationClient...) to comtypes\\gen; if it cannot write there,
    as in Program Files, it adds %APPDATA%\\Python\\PythonXY\\comtypes_cache to comtypes.gen.__path__ and imports
    from there, a folder any normal program can write to. To be called before the first GetModule. Without uiAccess
    nothing changes.

    comtypes.gen.__path__ is left with the installation's comtypes\\gen only, even if that folder is missing (a package
    without it): comtypes needs one entry there to generate in memory (with none, GetModule fails with IndexError),
    and under Program Files a normal program cannot create it. The package carries it (tools/create_package.py), so
    comtypes does not even create the user's cache."""
    if not protected_process():
        return
    try:
        import comtypes
        import comtypes.client   # on import it runs _find_gen_dir, which may pick the user's cache: undone below
        import comtypes.gen
    except Exception:
        log.warning("comtypes not loaded, the user's cache cannot be closed", exc_info=True)
        return

    comtypes.client.gen_dir = None   # _create_module: exec in memory; _my_import adds no folder
    own_path = _resolve(ntpath.join(ntpath.dirname(comtypes.__file__), "gen"))
    own = ntpath.normcase(own_path)
    prefix = ntpath.normcase(_resolve(sys.prefix))
    dropped = [p for p in comtypes.gen.__path__ if ntpath.normcase(_resolve(p)) != own]
    if own.startswith(prefix.rstrip("\\") + "\\"):
        comtypes.gen.__path__[:] = [own_path]
        if not ntpath.isdir(own_path):
            log.warning("In a protected process: %s is missing, every comtypes module is generated in memory", own_path)
    else:
        comtypes.gen.__path__[:] = []   # comtypes not from the installation: nothing to trust (GetModule will fail)
    log.info("In a protected process, comtypes generates in memory%s", f" (not used: {dropped})" if dropped else "")


# --- pywin32's cache of generated modules, with uiAccess --------------------------------------------------------

PYWIN32_INDEX = "dicts.dat"   # pywin32's index of its cache: a pickle, which runs code when it is read


def _pywin32_gen_dir() -> str:
    """win32com\\gen_py of the installation, resolved: tools/create_package.py puts it in the package, with an
    empty index, and tools/package_check.py checks it. A name of its own so the tests can stand in for it."""
    import win32com

    return _resolve(os.path.join(os.path.dirname(win32com.__file__), "gen_py"))


def pywin32_gen_protected() -> None:
    """With uiAccess, pywin32 reads its cache of generated modules only from the installation's win32com\\gen_py.

    win32com.client.Dispatch (the SAPI voices of speech.py) loads win32com.client.gencache, which at import reads
    <win32com.__gen_path__>\\dicts.dat with pickle and later imports win32com.gen_py.<module> from there. When the
    installation has no win32com\\gen_py, __gen_path__ is %TEMP%\\gen_py\\X.Y: a folder any normal program of the user
    can write to, and a pickle runs what it says. So, before the first import of win32com.client, __gen_path__ and the
    __path__ of win32com.gen_py point to the installation's folder, which a normal program cannot change in Program
    Files. Without uiAccess nothing changes. To be called after sys.coinit_flags is chosen: it loads pythoncom."""
    if not protected_process():
        return
    try:
        import win32com
    except Exception:
        log.warning("pywin32 not loaded, its cache cannot be closed", exc_info=True)
        return
    if "win32com.client.gencache" in sys.modules:
        log.error("In a protected process: pywin32's cache was already read from %s", win32com.__gen_path__)
    own = _pywin32_gen_dir()
    before = win32com.__gen_path__
    win32com.__gen_path__ = own
    gen_py = sys.modules.get("win32com.gen_py")
    if gen_py is None:   # win32com's __init__ always makes one; just in case
        import types

        gen_py = sys.modules["win32com.gen_py"] = types.ModuleType("win32com.gen_py")
        win32com.gen_py = gen_py
    gen_py.__path__ = [own]
    if not os.path.isfile(os.path.join(own, PYWIN32_INDEX)):
        # gencache would rebuild the index there and fail (Program Files): win32com.client does not load, the
        # Windows voices with it. Never the user's folder instead.
        log.error("In a protected process: %s has no %s, pywin32 cannot load win32com.client", own, PYWIN32_INDEX)
    log.info("In a protected process, pywin32's cache only from %s%s", own,
             f" (not used: {before})" if os.path.normcase(before or "") != os.path.normcase(own) else "")
