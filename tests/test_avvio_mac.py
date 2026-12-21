# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""avvio.py on a Mac installed as an app: a restart is the exit code 75 (the app's launcher starts it again), and the
sentence for the Grillo that restarts waits in a file, since the launcher's restart loses the environment. The root is
a folder of the test; the real avvio.py also runs as a process, with a fake grillo package."""

import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import avvio  # noqa: E402

from grillo.mac import app_install  # noqa: E402

MARK = {"base_mac": 1, "arch": "arm64", "app_mac": 1}


@pytest.fixture
def root(tmp_path, monkeypatch):
    """A fake root, and nothing of this process's environment left changed."""
    monkeypatch.setattr(avvio, "ROOT", tmp_path)
    monkeypatch.setenv("GRILLO_LANGUAGE", "en")
    for name in ("GRILLO_NOTICE", "GRILLO_OUTCOME", "GRILLO_LANGUAGE_FROM_LAUNCHER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sys, "argv", ["avvio"])
    monkeypatch.setattr(avvio, "_already_open", lambda: False)
    return tmp_path


def mark(root, monkeypatch, platform="darwin", text=None):
    monkeypatch.setattr(sys, "platform", platform)
    (root / "mac-app.json").write_text(json.dumps(MARK) if text is None else text, encoding="utf-8")


def notice_file(root) -> Path:
    return root / "aggiornamenti" / "avviso-riavvio.txt"


def leave_notice(root, text="I put the previous version back."):
    notice_file(root).parent.mkdir(exist_ok=True)
    notice_file(root).write_text(text, encoding="utf-8")


class NoProcess:
    def __init__(self, *a, **k):
        raise AssertionError("no process may be started")


# --- the same names and values as the package -------------------------------------------------------------------

def test_the_values_are_those_of_app_install():
    assert avvio.RESTART == app_install.RESTART == 75
    assert avvio.MAC_APP_MARK == app_install.MARKER
    assert avvio.NOTICE_FILE == Path("aggiornamenti") / "avviso-riavvio.txt"


def test_avvio_imports_nothing_of_grillo_to_know_it_is_an_app():
    code = ("import sys, avvio; avvio.mac_app(); avvio._notice_from_file(); "
            "print([m for m in sys.modules if m == 'grillo' or m.startswith('grillo.')])")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert r.stdout.strip() == "[]", r.stdout + r.stderr


# --- the mark ---------------------------------------------------------------------------------------------------

def test_the_mark_is_seen_on_the_mac_only(root, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert not avvio.mac_app()
    mark(root, monkeypatch)
    assert avvio.mac_app() and app_install.is_app(root)
    monkeypatch.setattr(sys, "platform", "win32")
    assert not avvio.mac_app()


@pytest.mark.parametrize("text", ["", "{", "[1]", "null", "3"])
def test_a_broken_mark_is_no_app_as_for_the_package(root, monkeypatch, text):
    mark(root, monkeypatch, text=text)
    assert not avvio.mac_app() and not app_install.is_app(root)


# --- the restart ------------------------------------------------------------------------------------------------

def test_relaunch_in_the_app_leaves_the_notice_and_exits_with_75(root, monkeypatch):
    mark(root, monkeypatch)
    monkeypatch.setattr(avvio.subprocess, "Popen", NoProcess)
    monkeypatch.setenv("GRILLO_NOTICE", "L'aggiornamento non è partito: ho rimesso la versione precedente.")
    with pytest.raises(SystemExit) as e:
        avvio._relaunch()
    assert e.value.code == 75
    assert notice_file(root).read_text(encoding="utf-8") == "L'aggiornamento non è partito: ho rimesso la versione precedente."


def test_relaunch_in_the_app_without_a_notice_leaves_no_file(root, monkeypatch):
    mark(root, monkeypatch)
    monkeypatch.setattr(avvio.subprocess, "Popen", NoProcess)
    with pytest.raises(SystemExit) as e:
        avvio._relaunch()
    assert e.value.code == 75 and not notice_file(root).exists()


def test_relaunch_in_the_app_restarts_even_if_the_notice_cannot_be_written(root, monkeypatch, caplog):
    mark(root, monkeypatch)
    monkeypatch.setattr(avvio.subprocess, "Popen", NoProcess)
    monkeypatch.setenv("GRILLO_NOTICE", "a sentence that must not be in the log")
    (root / "aggiornamenti").write_text("a file where the folder should be")
    with caplog.at_level(logging.WARNING), pytest.raises(SystemExit) as e:
        avvio._relaunch()
    assert e.value.code == 75
    assert "cannot be written" in caplog.text and "must not be in the log" not in caplog.text


@pytest.mark.parametrize("marked", [False, True])
def test_relaunch_elsewhere_starts_a_process_as_before(root, monkeypatch, marked):
    if marked:   # the mark of a Mac on another system counts for nothing
        mark(root, monkeypatch, platform="win32")
    else:
        monkeypatch.setattr(sys, "platform", "darwin")   # Grillo from the source
    started = []
    monkeypatch.setattr(avvio.subprocess, "Popen", lambda command, **k: started.append((command, k)))
    monkeypatch.setenv("GRILLO_NOTICE", "said through the environment")
    avvio._relaunch()
    (command, options), = started
    assert command[-4:-1] == ["-m", "avvio", "--after"] and options["cwd"] == root
    assert options["env"]["GRILLO_NOTICE"] == "said through the environment"
    assert not notice_file(root).exists()


# --- the notice at the next start -------------------------------------------------------------------------------

def run_main(monkeypatch, grillo=lambda: None, update=None):
    """avvio.main() with a fake grillo and a fake aggiorna.py; what GRILLO_NOTICE was when grillo started."""
    seen = []

    def run_module(name, **k):
        seen.append(os.environ.get("GRILLO_NOTICE"))
        grillo()

    monkeypatch.setattr(avvio.runpy, "run_module", run_module)
    monkeypatch.setattr(avvio, "_update", lambda: update)
    avvio.main()
    return seen


def test_main_in_the_app_reads_the_notice_and_deletes_it(root, monkeypatch):
    mark(root, monkeypatch)
    leave_notice(root, "Ho rimesso la versione precedente.\n")
    assert run_main(monkeypatch) == ["Ho rimesso la versione precedente."]
    assert not notice_file(root).exists()
    assert run_main(monkeypatch) == ["Ho rimesso la versione precedente."]  # same process: the environment stays


def test_main_in_the_app_without_a_notice_says_nothing(root, monkeypatch):
    mark(root, monkeypatch)
    assert run_main(monkeypatch) == [None]


def test_main_in_the_app_deletes_a_notice_it_cannot_read(root, monkeypatch, caplog):
    mark(root, monkeypatch)
    notice_file(root).parent.mkdir()
    notice_file(root).write_bytes(b"\xff\xfe\xff not UTF-8")
    with caplog.at_level(logging.WARNING):
        assert run_main(monkeypatch) == [None]
    assert not notice_file(root).exists() and "cannot be read" in caplog.text


def test_main_elsewhere_leaves_the_file_alone(root, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")   # Grillo from the source: no mark
    leave_notice(root)
    assert run_main(monkeypatch) == [None]
    assert notice_file(root).exists()


def test_what_this_start_did_wins_over_the_notice_of_the_start_before(root, monkeypatch):
    mark(root, monkeypatch)
    leave_notice(root, "old")

    class Update:
        applica = staticmethod(lambda root: "9.0.0")
        all_avvio = staticmethod(lambda root: None)

    assert run_main(monkeypatch, update=Update) == ["Grillo is updated to version 9.0.0."]


class Trial:
    """A fake aggiorna.py with a version on trial that goes back."""
    applica = staticmethod(lambda root: None)
    all_avvio = staticmethod(lambda root: None)
    fallita = staticmethod(lambda root: "The update did not start: I put the previous version back.")


def broken():
    raise ImportError("the new version does not load")


def test_a_version_that_does_not_load_goes_back_and_restarts_with_75(root, monkeypatch):
    mark(root, monkeypatch)
    monkeypatch.setattr(avvio.subprocess, "Popen", NoProcess)
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, grillo=broken, update=Trial)
    assert e.value.code == 75
    assert notice_file(root).read_text(encoding="utf-8") == "The update did not start: I put the previous version back."
    # the start the launcher does next, with an environment that knows nothing
    monkeypatch.delenv("GRILLO_NOTICE")
    assert run_main(monkeypatch) == ["The update did not start: I put the previous version back."]


def test_a_version_that_does_not_load_elsewhere_restarts_as_before(root, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")   # Grillo from the source: no mark
    started = []
    monkeypatch.setattr(avvio.subprocess, "Popen", lambda command, **k: started.append(k["env"]["GRILLO_NOTICE"]))
    assert run_main(monkeypatch, grillo=broken, update=Trial) == [None]
    assert started == ["The update did not start: I put the previous version back."]
    assert not notice_file(root).exists()


def test_the_message_box_of_windows_is_a_line_in_the_log_on_the_mac(monkeypatch, caplog):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "ctypes", None)   # an import of ctypes would fail the test
    with caplog.at_level(logging.WARNING):
        avvio._show("Grillo does not start after the update.")
    assert "Grillo does not start after the update." in caplog.text


# --- the real file, as a process: is 75 really the exit code of `python -m avvio`? --------------------------------

# grillo/__main__.py ends as the real one does (_end): os._exit with the code the supervisor returned.
EXITS = "import os, sys\nwith open('started.txt', 'a') as f:\n    f.write(os.environ.get('GRILLO_NOTICE', '-') + '\\n')\n" \
        "os._exit(int(open('code.txt').read()))\n"
# aggiorna.py, loaded by path: a version on trial that goes back. Once only, as the real one (the trial is over): a
# start that fails again ends there, whatever the code under test does.
AGGIORNA = "def applica(root):\n    return None\n\ndef all_avvio(root):\n    return None\n\n" \
           "def fallita(root):\n    done = root / 'went-back.txt'\n    if done.exists():\n        return None\n" \
           "    done.write_text('')\n    return 'I put it back.'\n"


def installed(tmp_path, main=EXITS, code=75, aggiorna=None, app=True):
    root = tmp_path / "Grillo"
    (root / "grillo").mkdir(parents=True)
    shutil.copy(ROOT / "avvio.py", root / "avvio.py")
    (root / "grillo" / "__init__.py").write_text("")
    (root / "grillo" / "__main__.py").write_text(main)
    (root / "code.txt").write_text(str(code))
    if aggiorna:
        (root / "grillo" / "aggiorna.py").write_text(aggiorna)
    if app:
        (root / "mac-app.json").write_text(json.dumps(MARK))
    return root


def start(root, tmp_path) -> int:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GRILLO_") and k != "PYTHONPATH"}
    env.update(HOME=str(tmp_path / "home"), APPDATA=str(tmp_path / "home"), PROGRAMDATA=str(tmp_path / "machine"),
               GRILLO_LANGUAGE="en")
    return subprocess.run([sys.executable, "-m", "avvio"], cwd=root, env=env, capture_output=True, timeout=60).returncode


@pytest.mark.parametrize("code", [75, 0, 3])
def test_the_exit_code_of_grillo_is_the_exit_code_of_avvio(tmp_path, code):
    root = installed(tmp_path, code=code)
    assert start(root, tmp_path) == code
    assert (root / "started.txt").read_text() == "-\n"


@pytest.mark.skipif(sys.platform != "darwin", reason="the mark of a Mac app counts only on macOS")
def test_as_a_process_a_version_that_does_not_load_exits_with_75_and_the_next_start_says_it(tmp_path):
    root = installed(tmp_path, main="raise ImportError('broken')\n", aggiorna=AGGIORNA)
    assert start(root, tmp_path) == 75
    assert notice_file(root).read_text(encoding="utf-8") == "I put it back."
    (root / "grillo" / "__main__.py").write_text(EXITS)   # the previous version is back
    (root / "code.txt").write_text("0")
    assert start(root, tmp_path) == 0
    assert (root / "started.txt").read_text() == "I put it back.\n"
    assert not notice_file(root).exists()
