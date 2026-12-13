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

_TOKEN_QUERY = 0x0008
_TOKEN_ELEVATION, _TOKEN_UI_ACCESS = 20, 26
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


_UI_ACCESS: list[bool] = []


def has_ui_access() -> bool:
    """Whether Grillo itself has uiAccess (TokenUIAccess): asked only once."""
    if not _UI_ACCESS:
        _UI_ACCESS.append(sys.platform == "win32" and bool(_token_flag(kernel32.GetCurrentProcess(), _TOKEN_UI_ACCESS)))
    return _UI_ACCESS[0]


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
# Who a normal program can be: Everyone, Users, Authenticated Users, INTERACTIVE (the current user is added).
_ANYONE = ("S-1-1-0", "S-1-5-32-545", "S-1-5-11", "S-1-5-4")
# FILE_WRITE_DATA/FILE_ADD_FILE, FILE_APPEND_DATA/FILE_ADD_SUBDIRECTORY, DELETE, WRITE_DAC, WRITE_OWNER, GENERIC_ALL,
# GENERIC_WRITE; on a folder also FILE_DELETE_CHILD.
_WRITE = 0x0002 | 0x0004 | 0x00010000 | 0x00040000 | 0x00080000 | 0x10000000 | 0x40000000
_DELETE_CHILD = 0x0040
_ALLOW_ACES = (0, 5, 9, 11)   # ACCESS_ALLOWED_ACE_TYPE, its object and callback forms
_INHERIT_ONLY = 0x08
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


def _writable_by_others(path: str, folder: bool, me) -> bool:
    """Whether a normal program (one of _ANYONE or the current user) can change path: rights in the DACL, or owner."""
    import win32security

    sd = win32security.GetNamedSecurityInfo(path, win32security.SE_FILE_OBJECT,
                                            win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION)
    if sd.GetSecurityDescriptorOwner() == me:
        return True
    dacl = sd.GetSecurityDescriptorDacl()
    if dacl is None:   # no DACL: everyone can do everything
        return True
    others = [win32security.ConvertStringSidToSid(s) for s in _ANYONE] + [me]
    rights = _WRITE | (_DELETE_CHILD if folder else 0)
    for i in range(dacl.GetAceCount()):
        ace = dacl.GetAce(i)
        (kind, flags), mask, sid = ace[0], ace[1], ace[-1]   # the object ACEs have their GUIDs before the SID
        if kind in _ALLOW_ACES and not flags & _INHERIT_ONLY and mask & rights and any(sid == o for o in others):
            return True
    return False


def trusted_file(path: str) -> bool:
    """True only if path, resolved, lies under SystemRoot or a Program Files folder and neither the file nor any
    folder up to that root (included) can be changed by a normal program. Any error: False."""
    try:
        if sys.platform != "win32" or not path:
            return False
        import win32api
        import win32security

        real = _resolve(path)
        root = _root_of(real)
        if root is None or not os.path.isfile(real):
            return False
        token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32security.TOKEN_QUERY)
        me = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
        here, folder = real, False
        while True:
            if _writable_by_others(here, folder, me):
                return False
            if ntpath.normcase(here) == ntpath.normcase(root):
                return True
            up = ntpath.dirname(here)
            if up == here:
                return False
            here, folder = up, True
    except Exception:
        log.debug("trusted_file(%r) failed", path, exc_info=True)
        return False


_SKIPPED: set[str] = set()


def library_path(path: str) -> str | None:
    """The path to load a library of another program from. Without uiAccess, path as it is. With uiAccess, its
    resolved form if trusted_file (loading that form, a junction changed afterwards does not count), else None,
    with a line in the log once per path."""
    if not has_ui_access():
        return path
    try:
        real = _resolve(path)
    except Exception:
        real = None
    if real and trusted_file(real):
        return real
    if path.lower() not in _SKIPPED:
        _SKIPPED.add(path.lower())
        log.info("With uiAccess, not loaded from a folder that is not protected: %s", path)
    return None


def comtypes_in_memory() -> None:
    """With uiAccess, comtypes generates its modules in memory and imports them only from its own comtypes\\gen.

    comtypes writes the modules it generates (UIAutomationClient...) to comtypes\\gen; if it cannot write there,
    as in Program Files, it adds %APPDATA%\\Python\\PythonXY\\comtypes_cache to comtypes.gen.__path__ and imports
    from there, a folder any normal program can write to. To be called before the first GetModule. Without uiAccess
    nothing changes."""
    if not has_ui_access():
        return
    import comtypes
    import comtypes.client   # on import it runs _find_gen_dir, which may pick the user's cache: undone below
    import comtypes.gen

    comtypes.client.gen_dir = None   # _create_module: exec in memory; _my_import adds no folder
    own = ntpath.normcase(_resolve(ntpath.join(ntpath.dirname(comtypes.__file__), "gen")))
    prefix = ntpath.normcase(_resolve(sys.prefix))
    kept = [p for p in comtypes.gen.__path__ if ntpath.normcase(_resolve(p)) == own]
    if not own.startswith(prefix.rstrip("\\") + "\\"):
        kept = []   # comtypes not from the installation: nothing to trust (GetModule will fail, the reader goes on)
    dropped = [p for p in comtypes.gen.__path__ if p not in kept]
    comtypes.gen.__path__[:] = kept
    log.info("With uiAccess, comtypes generates in memory%s", f" (not used: {dropped})" if dropped else "")
