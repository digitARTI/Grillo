# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Questions to a classic Windows control through its own messages, when UI Automation does not give the answer.

Some messages write their answer into memory that must be in the program's own process (MCM_GETCURSEL of a month
calendar, DTM_GETSYSTEMTIME of a date picker): Windows does not carry it across, as it does for the texts of an Edit.
So a little memory is lent inside the program, the answer read from there and the memory given back.

Every question waits at most WAIT for the program. One that does not answer in time keeps the lent memory: the
answer could still arrive later and write there, and memory given back would be written by a program that no longer
owns it. A question that fails is an OSError. Only on the threads that ask the programs (events._ask), never on the
reader's own.
"""

from __future__ import annotations

import ctypes

WAIT = 300   # milliseconds for one answer: the control is on the thread of an app that may be busy
GWL_STYLE = -16
_PROCESS = 0x0008 | 0x0010 | 0x0020 | 0x1000  # VM_OPERATION, VM_READ, VM_WRITE, QUERY_LIMITED_INFORMATION
_MEM_COMMIT_RESERVE, _MEM_RELEASE, _PAGE_READWRITE = 0x3000, 0x8000, 0x04
_SMTO_ABORTIFHUNG = 0x2
_calls = None


def _windows():
    """The Win32 calls with their types, made once and not when the module loads: macOS loads this module too."""
    global _calls
    if _calls is None:
        from ctypes import wintypes

        user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")  # own copies: the types stay ours
        k = kernel32
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k.VirtualAllocEx.restype = ctypes.c_void_p
        k.VirtualAllocEx.argtypes = (wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, wintypes.DWORD)
        k.VirtualFreeEx.argtypes = (wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD)
        k.ReadProcessMemory.argtypes = (wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                        ctypes.POINTER(ctypes.c_size_t))
        k.CloseHandle.argtypes = (wintypes.HANDLE,)
        u = user32
        u.SendMessageTimeoutW.restype = ctypes.c_size_t
        u.SendMessageTimeoutW.argtypes = (wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_void_p,
                                          wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t))
        u.GetWindowLongW.restype, u.GetWindowLongW.argtypes = ctypes.c_long, (wintypes.HWND, ctypes.c_int)
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        _calls = (user32, kernel32)
    return _calls


class Control:
    """A classic control, by its window."""

    def __init__(self, hwnd: int):
        self.hwnd = hwnd
        self.user32, self.kernel32 = _windows()

    def send(self, message: int, w: int = 0, l: int | None = None) -> int:
        """The control's answer; OSError if it does not come within WAIT."""
        answer = ctypes.c_size_t()
        if not self.user32.SendMessageTimeoutW(self.hwnd, message, w, l, _SMTO_ABORTIFHUNG, WAIT,
                                               ctypes.byref(answer)):
            raise OSError(f"no answer to message {message:#x}")
        return answer.value

    def style(self) -> int:
        return self.user32.GetWindowLongW(self.hwnd, GWL_STYLE) & 0xFFFFFFFF

    def answer_in_memory(self, message: int, size: int) -> tuple[int, bytes]:
        """The control's answer to a message that takes in lParam where to write `size` bytes, and those bytes."""
        from ctypes import wintypes

        pid = wintypes.DWORD()
        self.user32.GetWindowThreadProcessId(self.hwnd, ctypes.byref(pid))
        process = self.kernel32.OpenProcess(_PROCESS, False, pid.value)
        if not process:
            raise OSError("the program cannot be opened")  # one running as administrator, for instance
        try:
            lent = self.kernel32.VirtualAllocEx(process, None, size, _MEM_COMMIT_RESERVE, _PAGE_READWRITE)
            if not lent:
                raise OSError("no memory in the program")
            answered = False
            try:
                answer = self.send(message, 0, lent)
                answered = True
                buffer, read = ctypes.create_string_buffer(size), ctypes.c_size_t()
                if not self.kernel32.ReadProcessMemory(process, lent, buffer, size, ctypes.byref(read)):
                    raise OSError("the answer cannot be read")
                return answer, buffer.raw[:read.value]
            finally:
                if answered:  # without an answer the control may still write there (see above)
                    self.kernel32.VirtualFreeEx(process, lent, 0, _MEM_RELEASE)
        finally:
            self.kernel32.CloseHandle(process)
