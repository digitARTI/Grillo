# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The supervisor starts the core with ShellExecuteEx (core_launch.py), for real.

The first tests use grillo_lettore_prova.exe (uiAccess="false") in an install laid out as in test_launcher_windows.py:
ShellExecuteEx, the start file, the process handle (poll, wait, kill), the core that stops without the channel key.
They call core_launch.shell_start directly, so they run also from an elevated process (the tests over SSH), which
the supervisor itself would never send through the launcher (core_launch.token_kind). test_core_with_ui_access needs the signed launcher in Program Files (a test certificate on
the machine): it runs only with GRILLO_PROVA_UIACCESS=1, the install in GRILLO_PROVA_UIACCESS_ROOT (by default
C:\\Program Files\\Grillo).
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

# The core (grillo.__main__) needs psutil, which the GitHub tests do not install: without it these tests skip.
pytest.importorskip("psutil")

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

if sys.platform == "win32":
    from test_launcher_windows import PROBE, WAIT, _environment, _install, _reader_log, _run, shared_lib  # noqa: F401

    from grillo import core_launch
    from grillo.i18n import _


def test_shell_start_passes_the_start_file(tmp_path, shared_lib, monkeypatch):
    """The launcher gets only the uuid of the start file, and gives it to the core as --start-file; the variables are
    in the file, never in the environment (AppInfo would not pass it on to a uiAccess launcher anyway)."""
    for name, value in _environment(tmp_path).items():  # APPDATA, LOCALAPPDATA of their own; GRILLO_MUTE=1
        if name.upper().startswith(("GRILLO_", "APPDATA", "LOCALAPPDATA")):
            monkeypatch.setenv(name, value)
    monkeypatch.delenv("GRILLO_CHANNEL", raising=False)
    monkeypatch.setenv("GRILLO_RESTARTED", "prima")
    monkeypatch.setattr(core_launch, "start_local", lambda: tmp_path / "Local")
    (tmp_path / "Local").mkdir()
    folder = tmp_path / "Local" / core_launch.START_FOLDER
    exe = _install(tmp_path / "inst", shared_lib, PROBE)
    process = core_launch.shell_start(exe, tmp_path / "inst", {"GRILLO_CHANNEL": "pipe|chiave", "GRILLO_RESTARTED": "1"})
    assert process.pid
    assert process.wait(WAIT) == 0
    assert process.poll() == 0
    seen = json.loads((tmp_path / "inst" / "probe.json").read_text(encoding="utf-8"))
    assert seen["argv"][:2] == ["--core", "--start-file"] and len(seen["argv"]) == 3
    assert Path(seen["cwd"]) == tmp_path / "inst"
    env = {k.upper(): v for k, v in seen["env"].items()}
    assert "GRILLO_CHANNEL" not in env and "GRILLO_RESTARTED" not in env   # with a start file, only from the file
    values = json.loads((folder / f"{seen['argv'][2]}.json").read_text(encoding="utf-8"))  # the probe does not read it
    assert values["GRILLO_CHANNEL"] == "pipe|chiave" and values["GRILLO_RESTARTED"] == "1"
    assert "GRILLO_CHANNEL" not in os.environ and os.environ["GRILLO_RESTARTED"] == "prima"


@pytest.fixture
def real_start_folder():
    """This user's real %LOCALAPPDATA%\\Grillo\\avvio, the only place the real core looks. Afterwards only what the
    test made goes: the start files that were not there, and Grillo\\avvio and Grillo if the test made them and they
    are empty."""
    local = core_launch.start_local()
    made = [p for p in (local / "Grillo", local / core_launch.START_FOLDER) if not p.exists()]
    folder = local / core_launch.START_FOLDER
    before = set(folder.glob("*.json")) if folder.exists() else set()
    yield folder
    for leftover in set(folder.glob("*.json")) - before if folder.exists() else ():
        if core_launch.START_NAME.fullmatch(leftover.stem):
            leftover.unlink(missing_ok=True)
    for path in reversed(made):
        try:
            path.rmdir()
        except OSError:
            pass


def test_the_core_reads_the_start_file(tmp_path, shared_lib, monkeypatch, real_start_folder):
    """The real core through the launcher: the channel key comes from the start file (in this user's real
    %LOCALAPPDATA%\\Grillo\\avvio, the only place the core looks), which is then gone."""
    for name, value in _environment(tmp_path).items():
        if name.upper().startswith(("GRILLO_", "APPDATA", "LOCALAPPDATA")):
            monkeypatch.setenv(name, value)
    monkeypatch.delenv("GRILLO_CHANNEL", raising=False)
    exe = _install(tmp_path / "inst", shared_lib)
    before = set(real_start_folder.glob("*.json")) if real_start_folder.exists() else set()
    process = core_launch.shell_start(exe, tmp_path / "inst", {"GRILLO_CHANNEL": "nessuno|chiave"})
    try:
        code = process.wait(WAIT)
    finally:
        process.kill()
    log = _reader_log(tmp_path / "inst")
    assert "Starting the screen reader (Grillo core)" in log, log
    assert "No channel key" not in log and "Start file" not in log, log
    assert code != core_launch.EXIT_NO_CHANNEL
    assert set(real_start_folder.glob("*.json")) <= before   # read and deleted


def test_the_core_without_its_start_file_stops(tmp_path, shared_lib, monkeypatch, real_start_folder):
    """The file is gone before the core reads it: the core says why and stops with EXIT_NO_CHANNEL (fallback)."""
    for name, value in _environment(tmp_path).items():
        if name.upper().startswith(("GRILLO_", "APPDATA", "LOCALAPPDATA")):
            monkeypatch.setenv(name, value)
    monkeypatch.delenv("GRILLO_CHANNEL", raising=False)
    exe = _install(tmp_path / "inst", shared_lib)
    real_execute = core_launch._shell_execute

    def execute(exe, cwd, parameters=""):
        (real_start_folder / f"{parameters}.json").unlink()
        return real_execute(exe, cwd, parameters)

    monkeypatch.setattr(core_launch, "_shell_execute", execute)
    process = core_launch.shell_start(exe, tmp_path / "inst", {"GRILLO_CHANNEL": "nessuno|chiave"})
    assert process.wait(WAIT) == core_launch.EXIT_NO_CHANNEL
    log = _reader_log(tmp_path / "inst")
    assert "Start file" in log and "not used: cannot open" in log and "No channel key" in log, log


def test_shell_process_poll_wait_kill(tmp_path, shared_lib):
    exe = _install(tmp_path / "inst", shared_lib, "import time\ntime.sleep(120)\n")
    process = core_launch._shell_execute(exe, tmp_path / "inst")
    try:
        time.sleep(0.5)
        assert process.poll() is None
        with pytest.raises(subprocess.TimeoutExpired):
            process.wait(0.2)
    finally:
        process.kill()
    assert process.wait(10) == 1 and process.poll() == 1
    process.kill()                                     # already ended: nothing happens


def test_shell_start_fails_with_oserror(tmp_path, monkeypatch):
    monkeypatch.setattr(core_launch, "start_local", lambda: tmp_path / "Local")
    (tmp_path / "Local").mkdir()
    folder = tmp_path / "Local" / core_launch.START_FOLDER
    with pytest.raises(OSError):
        core_launch.shell_start(tmp_path / "non_ce.exe", tmp_path, {"GRILLO_CHANNEL": "x|y"})
    assert "GRILLO_CHANNEL" not in os.environ or os.environ["GRILLO_CHANNEL"] != "x|y"
    assert list(folder.iterdir()) == []                # the start file is gone


def test_core_without_channel_key_stops_at_once(tmp_path, shared_lib):
    """Through the launcher, without GRILLO_CHANNEL: the core says so in its log and stops before the reader starts."""
    exe = _install(tmp_path / "inst", shared_lib)
    env = _environment(tmp_path)
    env.pop("GRILLO_CHANNEL")
    t0 = time.monotonic()
    done = _run(exe, env=env)
    log = _reader_log(tmp_path / "inst")
    assert "No channel key (GRILLO_CHANNEL) from the supervisor: the core stops" in log, (done, log)
    assert done.returncode == core_launch.EXIT_NO_CHANNEL     # the only code that makes the supervisor fall back
    assert "The reader did not start fully" not in log
    assert time.monotonic() - t0 < WAIT


def test_token_kind_is_the_token():
    """Over SSH the tests run elevated (a full token, or an administrator that UAC does not split): "elevated". A
    standard account would say "standard"; only a split, not elevated, administrator says "limited"."""
    import ctypes

    expected = "elevated" if ctypes.windll.shell32.IsUserAnAdmin() else ("limited", "standard")
    assert core_launch.token_kind() in ((expected,) if isinstance(expected, str) else expected)


@pytest.mark.skipif(os.environ.get("GRILLO_PROVA_UIACCESS") != "1",
                    reason="needs the signed launcher in Program Files: GRILLO_PROVA_UIACCESS=1")
@pytest.mark.skipif(sys.platform == "win32" and core_launch.token_kind() != "limited",
                    reason="only a split administrator token, not elevated, uses the uiAccess launcher: run it at "
                           "medium level as an administrator, e.g. from a Limited scheduled task")
def test_core_with_ui_access(tmp_path, monkeypatch):
    """The real supervisor starts the installed core with the launcher: the core answers ui_access True, and a
    Stop-Process from medium level fails (the core's own guard stops it if it gets stuck)."""
    from grillo import supervisor

    root = Path(os.environ.get("GRILLO_PROVA_UIACCESS_ROOT", r"C:\Program Files\Grillo"))
    assert core_launch.launcher_path(root), f"no all-users install with the launcher in {root}"
    for name in ("APPDATA", "LOCALAPPDATA"):
        (tmp_path / name).mkdir()
        monkeypatch.setenv(name, str(tmp_path / name))
    monkeypatch.setenv("GRILLO_MUTE", "1")
    monkeypatch.setattr(supervisor, "ROOT", root)
    s = supervisor.Supervisor(["nucleo"])
    try:
        with s._lock:
            s.start("nucleo")
        f = s.children["nucleo"]
        assert f.with_launcher and isinstance(f.process, core_launch.ShellProcess)
        assert s.core_ready.wait(WAIT), "the core did not say pronto (no GRILLO_CHANNEL through ShellExecuteEx?)"
        assert not s.ui_access_failed and f.with_launcher
        pid = f.process.pid
        stop = subprocess.run(["powershell", "-NoProfile", "-Command", f"Stop-Process -Id {pid} -Force"],
                              capture_output=True, text=True, timeout=WAIT)
        assert stop.returncode != 0, stop
        time.sleep(1)
        assert f.process.poll() is None
    finally:
        s.close()
    assert f.process.poll() is not None                # "esci" on the channel closes it


def test_diagnostics_shows_ui_access(language):
    pytest.importorskip("PySide6")
    from grillo.ui.windows import DiagnosticsWindow

    text = DiagnosticsWindow._ui_access_text
    assert text("yes") == _("readable") and text("fell_back") == _("not readable (fell back)")
    assert text("per_user") == _("not expected (per-user install)") and text("pending") == _("not yet known")
    assert text("standard") == _("not expected (standard account)")
    assert text(None) == "-"
    if language == "it":
        assert text("fell_back") == "non le leggo (ripiegato)"


def test_a_launcher_that_dies_first_leaves_no_key(tmp_path, shared_lib, monkeypatch):
    """No python312.dll: the launcher ends with 120 before any core reads the file; forget_start_file (the
    supervisor calls it when the process ends) deletes it."""
    monkeypatch.setattr(core_launch, "start_local", lambda: tmp_path / "Local")
    (tmp_path / "Local").mkdir()
    folder = tmp_path / "Local" / core_launch.START_FOLDER
    exe = _install(tmp_path / "inst", shared_lib, PROBE)
    (exe.parent / "python312.dll").unlink()
    process = core_launch.shell_start(exe, tmp_path / "inst", {"GRILLO_CHANNEL": "pipe|chiave"})
    assert process.wait(WAIT) == 120
    assert [p.name for p in folder.iterdir()] == [f"{process.start_file}.json"]
    core_launch.forget_start_file(process)
    assert list(folder.iterdir()) == [] and process.start_file is None
