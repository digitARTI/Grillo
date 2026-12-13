# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Starting the core with uiAccess: python\\grillo_lettore.exe (nativo/lettore/) through ShellExecuteEx.

CreateProcess (and so subprocess.Popen) of a uiAccess program fails with error 740; ShellExecuteEx goes through
the AppInfo service and works. The launcher gets its environment from the caller: the supervisor's variables for
the core (GRILLO_CHANNEL...) are put in os.environ only for the time of the call. The supervisor uses this only
in an all-users install; otherwise, or if anything goes wrong, it starts the core with Popen as always.
"""

import ctypes
import logging
import os
import subprocess
import sys
import threading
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

_lock = threading.Lock()  # one call at a time: os.environ is the whole process's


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


def _shell_execute(exe: Path, cwd: Path) -> ShellProcess:
    info = _ShellExecuteInfo()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = _SEE_MASK_NOCLOSEPROCESS | _SEE_MASK_NOASYNC | _SEE_MASK_FLAG_NO_UI
    info.lpFile = _long_path(exe)
    info.lpParameters = ""
    info.lpDirectory = str(cwd)
    info.nShow = _SW_SHOWNORMAL
    if not _shell32.ShellExecuteExW(ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not info.hProcess:
        raise OSError(f"ShellExecuteEx gave no process for {exe}")
    return ShellProcess(info.hProcess, exe.name)


def shell_start(exe: Path, cwd: Path, env: dict[str, str]) -> ShellProcess:
    """Starts exe with ShellExecuteEx; env is in os.environ only for the time of the call (the previous values come
    back, also on error). Raises OSError if it does not start."""
    with _lock:
        before = {name: os.environ.get(name) for name in env}
        try:
            os.environ.update(env)
            return _shell_execute(exe, cwd)
        finally:
            for name, value in before.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value
