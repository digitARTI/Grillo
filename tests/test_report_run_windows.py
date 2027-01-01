# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""report_run.py on Windows: the file in the clipboard, as the chats and the File Explorer find it."""

import ctypes
import json
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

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


@pytest.mark.parametrize("mode", ["photo", "record"])
def test_the_process_works_while_its_stdin_stays_open(tmp_path, mode):
    """As the supervisor starts it. A read waiting on the pipe of stdin stops every library that looks at stdin when it
    is loaded (numpy does): the photograph never ended, and the recording recorded nothing until «stop»."""
    code = ("import sys; from pathlib import Path; from grillo import diagnosis, report, report_run\n"
            f"report.folders = lambda: [(Path({str(tmp_path)!r}), 'desktop')]\n"
            "report_run.to_clipboard = lambda path: False\n"
            "load = diagnosis.load\n"
            f"diagnosis.load = lambda: (load(), Path({str(tmp_path / 'loaded')!r}).touch())[0]\n"
            "report_run.main()")
    p = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         cwd=Path(__file__).parents[1])
    try:
        p.stdin.write(json.dumps({"mode": mode, "hwnd": 0, "element": {}, "processes": []}).encode() + b"\n")
        p.stdin.flush()
        end = time.monotonic() + 20
        while not (tmp_path / "loaded").exists() and time.monotonic() < end:
            time.sleep(0.1)
        assert (tmp_path / "loaded").exists()
        if mode == "record":
            assert p.poll() is None
            p.stdin.write(b"stop\n")
            p.stdin.flush()
        p.wait(30)  # the photograph ends without a word from the supervisor
        assert json.loads(p.stdout.readline())["ok"] is True
    finally:
        p.kill()
        p.stdin.close()
        p.stdout.close()
