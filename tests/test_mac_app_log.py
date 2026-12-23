# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo installed as a Mac app: what its processes write to stderr, which the launcher keeps in logs/avvio.log. Only
the errors nobody caught, and never the texts they may hold: that log gets attached to a report."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="the Mac app")

# The real main(), as the supervisor, whose work is replaced by body.
RUN = """
import sys, logging
from pathlib import Path
from grillo import __main__, supervisor
from grillo.mac import app_install
app_install.is_app = lambda root=None: {app}
__main__.logs_dir = lambda: Path({logs!r})
def work():
{body}
supervisor.main = work
sys.argv = ["grillo"]
__main__.main()
"""


def stderr_of(tmp_path, body: str, app: bool = True, **more) -> str:
    body = "\n".join("    " + line for line in body.strip().splitlines())
    r = subprocess.run([sys.executable, "-c", RUN.format(app=app, logs=str(tmp_path / "logs"), body=body)], cwd=ROOT,
                       env={**os.environ, "APPDATA": str(tmp_path), "GRILLO_SETTINGS": "none", **more},
                       capture_output=True, text=True, timeout=60)
    return r.stderr


def test_the_log_lines_go_only_to_the_logs_of_the_processes(tmp_path):
    err = stderr_of(tmp_path, "logging.getLogger('grillo.x').warning('a line')\nreturn 0")
    assert err == ""
    assert "a line" in (tmp_path / "logs" / "supervisor.log").read_text(encoding="utf-8")


def test_from_the_source_the_log_lines_are_shown_too(tmp_path):
    assert "a line" in stderr_of(tmp_path, "logging.getLogger('grillo.x').warning('a line')\nreturn 0", app=False)


@pytest.mark.parametrize("body", [
    "raise ValueError('private words')",
    "try:\n    raise KeyError('private words')\nexcept KeyError as e:\n    raise RuntimeError('private too') from e",
    # An error in a callback, or while an object is thrown away: Python only prints it
    "class A:\n    def __del__(self):\n        raise ValueError('private words')\nA()\nreturn 0",
])
def test_an_error_nobody_caught_is_written_without_its_text(tmp_path, body):
    err = stderr_of(tmp_path, body)
    assert "in work" in err or "in __del__" in err   # where it happened
    assert "Error: <" in err                         # which error, and how long its text is
    # The line of code is in the traceback, and here it holds the words: only the messages are looked at
    assert not [line for line in err.splitlines() if "private" in line and "raise " not in line]


def test_an_error_of_a_file_that_does_not_load_keeps_its_text(tmp_path):
    """A module missing after an update: its name says what to repair, and holds nothing of the person."""
    assert "No module named 'not_there'" in stderr_of(tmp_path, "import not_there")
