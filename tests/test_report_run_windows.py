# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""report_run.py on Windows: the file in the clipboard, as the chats and the File Explorer find it."""

import ctypes
import sys
from ctypes import wintypes

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


def _files_in_the_clipboard():
    user32, shell32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("shell32")
    user32.GetClipboardData.restype = ctypes.c_void_p
    shell32.DragQueryFileW.argtypes = [ctypes.c_void_p, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT]
    assert user32.OpenClipboard(None)
    try:
        drop = user32.GetClipboardData(15)
        assert drop, "no CF_HDROP"
        out = []
        for i in range(shell32.DragQueryFileW(drop, 0xFFFFFFFF, None, 0)):
            buf = ctypes.create_unicode_buffer(1024)
            shell32.DragQueryFileW(drop, i, buf, 1024)
            out.append(buf.value)
        return out
    finally:
        user32.CloseClipboard()


def test_the_path_is_read_back_from_the_clipboard(tmp_path):
    from grillo import report_run

    f = tmp_path / "Segnalazione perché 2027.txt"
    f.write_text("a", encoding="utf-8")
    assert report_run.to_clipboard(f)
    assert _files_in_the_clipboard() == [str(f)]


def test_a_clipboard_held_by_another_program_is_not_waited_for_long(tmp_path, monkeypatch):
    from grillo import report_run

    monkeypatch.setattr(report_run, "_open_clipboard", lambda: False)
    monkeypatch.setattr(report_run, "CLIPBOARD_WAIT", 0.01)
    assert report_run.to_clipboard(tmp_path / "x.txt") is False
