# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""avvio.py on a Mac installed as an app: a restart is the exit code 75 (the app's launcher starts it again), and the
sentence for the Grillo that restarts waits in a file, since the launcher's restart loses the environment. The root is
a folder of the test; the real avvio.py also runs as a process, with a fake grillo package."""

import importlib.util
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
ALREADY_OPEN = avvio._already_open  # the real one: the fixture root replaces it
needs_fcntl = pytest.mark.skipif(importlib.util.find_spec("fcntl") is None, reason="needs a real file lock (flock)")
# Another Grillo: it holds grillo.lock as grillo/instance.py does, until its input is closed.
HOLDER = "import fcntl, sys\nf = open(sys.argv[1], 'a')\nfcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)\n" \
         "print('held', flush=True)\nsys.stdin.read()\n"


@pytest.fixture
def root(tmp_path, monkeypatch):
    """A fake root, and nothing of this process's environment left changed."""
    monkeypatch.setattr(avvio, "ROOT", tmp_path)
    monkeypatch.setenv("GRILLO_LANGUAGE", "en")
    monkeypatch.setenv("GRILLO_LAUNCHER_QUIET", "1")   # nothing is spoken on the Mac that runs the tests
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
    monkeypatch.setenv("GRILLO_LAUNCHER_QUIET", "1")
    monkeypatch.setitem(sys.modules, "ctypes", None)   # an import of ctypes would fail the test
    with caplog.at_level(logging.WARNING):
        avvio._show("Grillo does not start after the update.")
    assert "Grillo does not start after the update." in caplog.text


# --- a Grillo that does not load ---------------------------------------------------------------------------------

@pytest.fixture
def voice(monkeypatch):
    """What would be started to speak; nothing is."""
    started = []
    monkeypatch.delenv("GRILLO_LAUNCHER_QUIET", raising=False)
    monkeypatch.setattr(avvio.subprocess, "Popen", lambda command, **k: started.append((command, k)))
    return started


def test_on_the_mac_the_notice_is_also_spoken_without_waiting(monkeypatch, voice):
    monkeypatch.setattr(sys, "platform", "darwin")
    avvio._show("Grillo does not start.")
    [(command, options)] = voice   # Popen only: nothing waits for the end of the sentence
    assert command == ["/usr/bin/say", "Grillo does not start."]
    assert options["start_new_session"]   # it goes on when avvio has ended and the app with it


def test_on_the_mac_the_notice_is_not_spoken_under_the_quiet_switch(monkeypatch, voice):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setenv("GRILLO_LAUNCHER_QUIET", "1")
    avvio._show("Grillo does not start.")
    assert voice == []


def test_a_say_that_cannot_start_does_not_hide_the_error(monkeypatch, voice):
    monkeypatch.setattr(sys, "platform", "darwin")

    def no(*a, **k):
        raise OSError("no say")

    monkeypatch.setattr(avvio.subprocess, "Popen", no)
    avvio._show("Grillo does not start.")


class NothingOnTrial(Trial):
    fallita = staticmethod(lambda root: None)


class GoingBackFails(Trial):
    @staticmethod
    def fallita(root):
        raise OSError("the folder cannot be moved")


@pytest.mark.parametrize("update", [None, NothingOnTrial, GoingBackFails])
@pytest.mark.parametrize("language, said", [("en", "Grillo does not start. Turn on VoiceOver with Command F5"),
                                            ("it", "Grillo non parte. Attiva VoiceOver con Comando F5")])
def test_in_the_app_a_grillo_that_does_not_load_says_what_to_do(root, monkeypatch, voice, update, language, said):
    mark(root, monkeypatch)
    monkeypatch.setenv("GRILLO_LANGUAGE", language)
    with pytest.raises(ImportError):
        run_main(monkeypatch, grillo=broken, update=update)
    [(command, _)] = voice   # one sentence; the exit code 1 keeps the launcher from adding another
    assert command[0] == "/usr/bin/say" and command[1].startswith(said)


def test_a_version_that_goes_back_is_not_told_to_be_installed_again(root, monkeypatch, voice):
    mark(root, monkeypatch)
    with pytest.raises(SystemExit):
        run_main(monkeypatch, grillo=broken, update=Trial)
    assert voice == []


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_elsewhere_a_grillo_that_does_not_load_says_nothing_new(root, monkeypatch, voice, platform):
    monkeypatch.setattr(sys, "platform", platform)   # from the source, or Windows
    with pytest.raises(ImportError):
        run_main(monkeypatch, grillo=broken, update=NothingOnTrial)
    assert voice == []


@pytest.mark.skipif(sys.platform != "darwin", reason="the mark of a Mac app counts only on macOS")
def test_as_a_process_a_grillo_that_does_not_load_exits_with_1_and_logs_the_sentence(tmp_path):
    root = installed(tmp_path, main="raise ImportError('broken')\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GRILLO_") and k != "PYTHONPATH"}
    env.update(HOME=str(tmp_path / "home"), GRILLO_LAUNCHER_QUIET="1", GRILLO_LANGUAGE="en")
    r = subprocess.run([sys.executable, "-m", "avvio"], cwd=root, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 1
    assert r.stderr.count("Grillo does not start. Turn on VoiceOver") == 1


# --- the language, without GRILLO_LANGUAGE: the Mac's own folders and the Mac's own language -------------------------

@pytest.fixture
def mac_home(tmp_path, monkeypatch):
    """A Mac with a home of the test and nothing in the environment that says the language or where the files are.
    .setting(value) writes general.language where grillo/settings.py looks for it; .system(first) the Mac's language."""
    import plistlib
    from types import SimpleNamespace

    home = tmp_path / "home"
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(avvio.Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(avvio, "ROOT", tmp_path / "root")
    for name in ("GRILLO_LANGUAGE", "GRILLO_LANGUAGE_FROM_LAUNCHER", "GRILLO_SETTINGS", "GRILLO_IMPOSTAZIONI",
                 "GRILLO_POLICIES", "GRILLO_CRITERI", "APPDATA", "GRILLO_NOTICE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "machine"))   # never the real /Library

    def setting(value, folder=None):
        folder = folder or home / "Library" / "Application Support" / "Grillo"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "settings.json").write_text(json.dumps({"values": {"general.language": value}}), encoding="utf-8")

    def system(*languages):
        (home / "Library" / "Preferences").mkdir(parents=True, exist_ok=True)
        (home / "Library" / "Preferences" / ".GlobalPreferences.plist").write_bytes(
            plistlib.dumps({"AppleLanguages": list(languages)}))

    return SimpleNamespace(home=home, setting=setting, system=system, tmp=tmp_path)


def test_on_the_mac_the_setting_in_application_support_counts(mac_home):
    mac_home.system("en-US")
    mac_home.setting("it")
    assert avvio.language() == "it"
    mac_home.system("it-IT")
    mac_home.setting("en")
    assert avvio.language() == "en"


@pytest.mark.parametrize("languages, expected", [(("it-IT", "en-US"), "it"), (("en-GB", "it-IT"), "en"),
                                                 (("fr-FR",), "en")])
def test_on_the_mac_without_a_setting_the_first_language_of_the_mac_counts(mac_home, languages, expected):
    mac_home.system(*languages)
    assert avvio.language() == expected
    mac_home.setting("auto")
    assert avvio.language() == expected


def test_on_the_mac_with_no_setting_and_no_preferences_it_is_english(mac_home):
    assert avvio.language() == "en"


def test_on_the_mac_grillo_language_still_wins(mac_home, monkeypatch):
    mac_home.system("it-IT")
    mac_home.setting("it")
    monkeypatch.setenv("GRILLO_LANGUAGE", "en")
    assert avvio.language() == "en"


def test_on_the_mac_appdata_and_grillo_settings_still_say_where(mac_home, monkeypatch):
    mac_home.setting("en")
    mac_home.setting("it", mac_home.tmp / "elsewhere" / "Grillo")
    monkeypatch.setenv("APPDATA", str(mac_home.tmp / "elsewhere"))
    assert avvio.language() == "it"
    monkeypatch.setenv("GRILLO_SETTINGS", "none")
    assert avvio.language() == "en"   # no file: the Mac's language, which nothing says


def test_on_the_mac_a_locked_policy_of_the_machine_wins(mac_home):
    mac_home.setting("en")
    (mac_home.tmp / "machine" / "Grillo").mkdir(parents=True)
    (mac_home.tmp / "machine" / "Grillo" / "policies.json").write_text(json.dumps({"locked": {"general.language": "it"}}))
    assert avvio.language() == "it"


def test_on_the_mac_main_gives_grillo_the_language_the_person_chose(mac_home, monkeypatch):
    """What was wrong: main() exported "en" whatever the setting said, and grillo puts GRILLO_LANGUAGE above it."""
    mac_home.system("en-US")
    mac_home.setting("it")
    (mac_home.tmp / "root").mkdir()
    (mac_home.tmp / "root" / "mac-app.json").write_text(json.dumps(MARK))
    monkeypatch.setattr(sys, "argv", ["avvio"])
    monkeypatch.setattr(avvio, "_update", lambda: None)
    monkeypatch.setattr(avvio, "_already_open", lambda: False)   # about the language: no look at any lock
    seen = []
    monkeypatch.setattr(avvio.runpy, "run_module", lambda name, **k: seen.append(
        (os.environ.get("GRILLO_LANGUAGE"), os.environ.get("GRILLO_LANGUAGE_FROM_LAUNCHER"))))
    avvio.main()
    assert seen == [("it", "1")]


def test_elsewhere_the_folders_and_the_language_are_those_of_windows(mac_home, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    mac_home.system("it-IT")
    mac_home.setting("it")   # the Mac's folder: not looked at
    monkeypatch.setattr(avvio, "_mac_it", lambda: pytest.fail("the Mac's language asked on another system"))
    monkeypatch.setitem(sys.modules, "ctypes", None)   # no Windows here to ask: English
    assert avvio.language() == "en"
    folder = mac_home.home / "AppData" / "Roaming" / "Grillo"
    mac_home.setting("it", folder)
    assert avvio.language() == "it"


# --- a Grillo left running by a launcher that was killed ----------------------------------------------------------

@pytest.fixture
def other_grillo():
    """Start a process that holds the lock of Grillo in the given Application Support folder."""
    started = []

    def start(support: Path):
        (support / "Grillo").mkdir(parents=True, exist_ok=True)
        p = subprocess.Popen([sys.executable, "-c", HOLDER, str(support / "Grillo" / "grillo.lock")],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        started.append(p)
        assert p.stdout.readline() == "held\n"
        return p

    yield start
    for p in started:
        p.communicate(timeout=60)


@needs_fcntl
def test_in_the_app_a_grillo_that_holds_the_lock_is_already_open(root, monkeypatch, other_grillo):
    mark(root, monkeypatch)
    monkeypatch.setenv("APPDATA", str(root / "support"))
    assert not ALREADY_OPEN()   # no file yet
    holder = other_grillo(root / "support")
    assert ALREADY_OPEN()
    holder.communicate(timeout=60)
    assert not ALREADY_OPEN()   # the file stays, the lock does not


@needs_fcntl
def test_the_look_at_the_lock_is_released_at_once(root, monkeypatch):
    import fcntl

    mark(root, monkeypatch)
    monkeypatch.setenv("APPDATA", str(root))
    (root / "Grillo").mkdir()
    (root / "Grillo" / "grillo.lock").write_text("1 supervisor")
    assert not ALREADY_OPEN()
    with open(root / "Grillo" / "grillo.lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)   # raises if something still holds it
    assert (root / "Grillo" / "grillo.lock").read_text() == "1 supervisor"


@needs_fcntl
def test_without_appdata_the_lock_looked_at_is_in_application_support(root, monkeypatch, other_grillo):
    mark(root, monkeypatch)
    monkeypatch.delenv("APPDATA", raising=False)
    monkeypatch.setattr(avvio.Path, "home", classmethod(lambda cls: root / "home"))
    other_grillo(root / "home" / "Library" / "Application Support")
    assert ALREADY_OPEN()


@needs_fcntl
def test_from_the_source_the_lock_is_not_looked_at(root, monkeypatch, other_grillo):
    monkeypatch.setattr(sys, "platform", "darwin")   # no mark
    monkeypatch.setenv("APPDATA", str(root / "support"))
    other_grillo(root / "support")
    assert not ALREADY_OPEN()


def test_without_fcntl_the_look_at_the_lock_does_not_stop_a_start(root, monkeypatch, caplog):
    mark(root, monkeypatch)
    monkeypatch.setitem(sys.modules, "fcntl", None)   # an import of it raises ImportError
    with caplog.at_level(logging.WARNING):
        assert not ALREADY_OPEN()
    assert "cannot be looked at" in caplog.text


@needs_fcntl
def test_with_another_grillo_open_main_changes_nothing(root, monkeypatch, other_grillo):
    mark(root, monkeypatch)
    monkeypatch.setattr(avvio, "_already_open", ALREADY_OPEN)
    monkeypatch.setenv("APPDATA", str(root / "support"))
    other_grillo(root / "support")
    leave_notice(root)

    class Untouchable:
        def __getattr__(self, name):
            pytest.fail(f"aggiorna.{name} with another Grillo open")

    monkeypatch.setattr(avvio, "_recover", lambda: pytest.fail("folders moved with another Grillo open"))
    assert run_main(monkeypatch, update=Untouchable()) == [None]   # grillo starts, and says itself it is open
    assert notice_file(root).read_text(encoding="utf-8") == "I put the previous version back."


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
    """`python -m avvio` in the root, with a home of the test and no GRILLO_LANGUAGE: avvio.py decides it."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GRILLO_") and k not in ("PYTHONPATH", "APPDATA")}
    env.update(HOME=str(tmp_path / "home"), USERPROFILE=str(tmp_path / "home"), PROGRAMDATA=str(tmp_path / "machine"),
               GRILLO_LAUNCHER_QUIET="1")
    return subprocess.run([sys.executable, "-m", "avvio"], cwd=root, env=env, capture_output=True, timeout=60).returncode


SAYS_LANGUAGE = "import os\nwith open('language.txt', 'w') as f:\n    f.write(os.environ.get('GRILLO_LANGUAGE', '-'))\n" \
                "os._exit(0)\n"


@pytest.mark.skipif(sys.platform != "darwin", reason="the Mac's folders and language")
@pytest.mark.parametrize("setting, first, expected", [("it", "en-US", "it"), ("en", "it-IT", "en"),
                                                      (None, "it-IT", "it"), (None, "en-US", "en"), (None, None, "en")])
def test_as_a_process_grillo_gets_the_language_of_the_person(tmp_path, setting, first, expected):
    import plistlib

    root = installed(tmp_path, main=SAYS_LANGUAGE)
    home = tmp_path / "home"
    if setting:
        (home / "Library" / "Application Support" / "Grillo").mkdir(parents=True)
        (home / "Library" / "Application Support" / "Grillo" / "settings.json").write_text(
            json.dumps({"values": {"general.language": setting}}))
    if first:
        (home / "Library" / "Preferences").mkdir(parents=True)
        (home / "Library" / "Preferences" / ".GlobalPreferences.plist").write_bytes(
            plistlib.dumps({"AppleLanguages": [first]}))
    assert start(root, tmp_path) == 0
    assert (root / "language.txt").read_text() == expected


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
