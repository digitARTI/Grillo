# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""grillo/edit_text.py on a real Edit control, hidden, of another process: the messages cross the process there, as
with an app. Windows only."""

import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")

CHILD = r'''
import ctypes, sys
from ctypes import wintypes
u = ctypes.windll.user32
u.CreateWindowExW.restype = wintypes.HWND
style = int(sys.argv[1], 16)
h = u.CreateWindowExW(0, "Edit", "", style, 0, 0, 300, 100, None, None, None, None)
u.SetWindowTextW(wintypes.HWND(h), "ciao \U0001f600 mondo\r\n\r\nterza riga" if style & 4 else "segreto")
u.SendMessageW(wintypes.HWND(h), 0xB1, 8, 13)
print(h, flush=True)
m = wintypes.MSG()
while u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
    u.DispatchMessageW(ctypes.byref(m))
'''


@pytest.fixture
def edit():
    children = []

    def open_it(style: int) -> int:
        child = subprocess.Popen([sys.executable, "-c", CHILD, hex(style)], stdout=subprocess.PIPE, text=True)
        children.append(child)
        return int(child.stdout.readline())
    yield open_it
    for child in children:
        child.kill()
        child.wait()


def test_a_real_edit_of_another_process_is_read(edit):
    from grillo import edit_text

    f = edit_text.of(edit(0x80000000 | 4))   # WS_POPUP | ES_MULTILINE
    assert f.selection(100) == "mondo"
    assert f.line_with_selection() == ("ciao \U0001f600 mondo", 7, (7, 12))
    assert f.at_cursor(edit_text.WORD) == "mondo" and f.at_cursor(edit_text.CHARACTER) == "m"
    assert f.document(1000) == "ciao \U0001f600 mondo\r\n\r\nterza riga"
    assert f.from_cursor(1000).endswith("terza riga")


def test_a_password_is_never_read(edit):
    from grillo import edit_text

    assert edit_text.of(edit(0x80000000 | 0x20)) is None   # ES_PASSWORD
