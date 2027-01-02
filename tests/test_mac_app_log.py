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


def run(tmp_path, body: str, app: bool = True) -> subprocess.CompletedProcess:
    body = "\n".join("    " + line for line in body.strip().splitlines())
    return subprocess.run([sys.executable, "-c", RUN.format(app=app, logs=str(tmp_path / "logs"), body=body)], cwd=ROOT,
                          env={**os.environ, "APPDATA": str(tmp_path), "GRILLO_SETTINGS": "none"},
                          capture_output=True, text=True, timeout=60)


def log_of(tmp_path) -> str:
    return (tmp_path / "logs" / "supervisor.log").read_text(encoding="utf-8")


# The words of the person: joined only when the code runs, so that they are in no line of code of a traceback, and such
# that no folder has them in its name.
WORDS = "zucchini-" + "marmalade"
SAY = "words = 'zucchini-' + 'marmalade'\n"


def test_the_log_lines_go_only_to_the_logs_of_the_processes(tmp_path):
    assert run(tmp_path, "logging.getLogger('grillo.x').warning('a line')\nreturn 0").stderr == ""
    assert "a line" in log_of(tmp_path)


def test_from_the_source_the_log_lines_are_shown_too(tmp_path):
    assert "a line" in run(tmp_path, "logging.getLogger('grillo.x').warning('a line')\nreturn 0", app=False).stderr


def test_what_is_printed_goes_nowhere_with_an_older_launcher_too(tmp_path):
    """A Grillo updated without its app: the launcher of before keeps stdout in avvio.log."""
    assert run(tmp_path, SAY + "print(words, flush=True)\nreturn 0").stdout == ""
    assert WORDS in run(tmp_path, SAY + "print(words, flush=True)\nreturn 0", app=False).stdout


@pytest.mark.parametrize("body", [
    "raise ValueError(words)",
    "try:\n    raise KeyError(words)\nexcept KeyError as e:\n    raise RuntimeError(words) from e",
    # An error in a callback, or while an object is thrown away: Python only prints it
    "class A:\n    def __del__(self):\n        raise ValueError(words)\nA()\nreturn 0",
])
def test_an_error_nobody_caught_is_written_without_its_text(tmp_path, body):
    err = run(tmp_path, SAY + body).stderr
    assert "in work" in err or "in __del__" in err   # where it happened
    assert f"Error: <{len(WORDS)} characters>" in err or f"Error: <{len(WORDS) + 2} characters>" in err
    assert WORDS not in err


@pytest.mark.parametrize("body", [
    "try:\n    raise ValueError(words)\nexcept ValueError:\n    logging.getLogger('grillo.x').exception('It failed')",
    "import threading\ndef fail():\n    raise ValueError(words)\nt = threading.Thread(target=fail)\nt.start()\nt.join()",
])
def test_an_error_in_the_logs_of_the_processes_is_without_its_text_too(tmp_path, body):
    """An error of a tool or of the model's service may quote what was said to the assistant."""
    err = run(tmp_path, SAY + body + "\nreturn 0").stderr
    assert "ValueError: <" in log_of(tmp_path) and WORDS not in log_of(tmp_path) + err


def test_a_log_that_cannot_be_written_does_not_put_the_error_in_avvio_log(tmp_path):
    """The disk is full: logging prints to stderr the line it could not write, with the error it was about."""
    err = run(tmp_path, SAY + """
class Full:
    def write(self, *a): raise OSError(28, "No space left on device")
    def tell(self): return 0
    seek = flush = close = lambda self, *a: None
logging.getLogger().handlers[-1].stream = Full()
try:
    raise ValueError(words)
except ValueError:
    logging.getLogger("grillo.x").exception("It failed: %s", words)
return 0""").stderr
    assert WORDS not in err


def test_an_error_of_the_system_keeps_its_number_and_not_its_path(tmp_path):
    err = run(tmp_path, SAY + "raise PermissionError(13, 'Permission denied', '/x/' + words)").stderr
    assert "PermissionError: [Errno 13] <" in err and WORDS not in err


def test_an_error_of_a_file_that_does_not_load_keeps_its_text(tmp_path):
    """A module missing after an update: its name says what to repair, and holds nothing of the person."""
    assert "No module named 'not_there'" in run(tmp_path, "import not_there").stderr
