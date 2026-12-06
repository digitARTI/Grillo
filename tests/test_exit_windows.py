# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""How the processes of Grillo end (__main__._end): Windows is required.

Run them on Windows (python -m pytest tests/test_exit_windows.py); elsewhere they are skipped.
"""

import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

ROOT = Path(__file__).resolve().parent.parent


def _end(code: int, at_once: bool):
    pytest.importorskip("psutil")
    program = ("import sys; from grillo.__main__ import _end; "
               f"_end({code}, at_once={at_once}); print('still alive'); sys.exit(99)")
    return subprocess.run([sys.executable, "-c", program], cwd=ROOT, capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("at_once", [True, False])
def test_the_process_ends_there_with_its_code(at_once):
    r = _end(7, at_once)
    assert r.returncode == 7
    assert "still alive" not in r.stdout


def test_the_reader_ends_without_the_dlls_closing(monkeypatch):
    """With at_once the reader does not reach os._exit (ExitProcess): there MSTTSEngine_OneCore.dll waits 5 s."""
    pytest.importorskip("psutil")
    import grillo.__main__ as main

    called = []

    class Kernel32:
        @staticmethod
        def TerminateProcess(handle, code):
            called.append(("TerminateProcess", handle.value, code))

    monkeypatch.setattr(main.ctypes, "windll", type("W", (), {"kernel32": Kernel32})())
    monkeypatch.setattr(main.logging, "shutdown", lambda: None)  # the handlers of pytest stay open
    monkeypatch.setattr(main.os, "_exit", lambda code: called.append(("_exit", code)))
    main._end(0, at_once=True)
    assert called[0] == ("TerminateProcess", 2 ** 64 - 1, 0)  # (HANDLE)-1: this process
    called.clear()
    main._end(0)
    assert called == [("_exit", 0)]


def test_a_crashing_reader_ends_at_once_with_a_non_zero_code():
    pytest.importorskip("psutil")
    program = ("from grillo.__main__ import _end, _run_reader\n"
               "def boom(with_channel): raise RuntimeError('boom')\n"
               "_end(_run_reader(boom, False), at_once=True)\n")
    r = subprocess.run([sys.executable, "-c", program], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert r.returncode == 1
