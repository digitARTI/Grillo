# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo on the secure desktop (--secure-desktop): the checks before anything is loaded, the cleaned environment
and the watch on the input desktop. Runs everywhere: the Windows parts are given as fake functions."""

import logging
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from grillo import desktop, secure_desktop  # noqa: E402


def _never(*_args):
    raise AssertionError("called after a check that failed")


def test_check_order(tmp_path):
    check = secure_desktop.check
    yes = lambda *_: True  # noqa: E731
    no = lambda *_: False  # noqa: E731
    assert check(tmp_path, no, _never, _never, _never) == secure_desktop.EXIT_NOT_SYSTEM == 140
    assert check(tmp_path, yes, lambda: "Default", _never, _never) == secure_desktop.EXIT_NOT_WINLOGON == 141
    assert check(tmp_path, yes, lambda: None, _never, _never) == 141
    assert check(tmp_path, yes, lambda: "Winlogon", no, _never) == secure_desktop.EXIT_NOT_ALL_USERS == 142
    assert check(tmp_path, yes, lambda: "Winlogon", yes, no) == secure_desktop.EXIT_CODE_WRITABLE == 143
    assert check(tmp_path, yes, lambda: "Winlogon", yes, yes) is None
    assert secure_desktop.EXIT_DISABLED == 144


def test_clean_environment(tmp_path):
    folders = {"3EB685DB-65F9-4CF6-A03A-E3EF65729F3D": tmp_path / "roaming",
               "F1B32785-6FBA-4FCF-9D55-7B8E7F157091": tmp_path / "local",
               "62AB5D82-FDC1-4DC3-A9DD-070D1D495D97": tmp_path / "pd",
               "5E6C858F-0E22-4760-9AFE-EA3317B67173": tmp_path / "prof"}
    start = {"GRILLO_SETTINGS": "x", "GRILLO_LANGUAGE": "it", "PYTHONPATH": "x", "QT_PLUGIN_PATH": "x",
             "APPDATA": "C:\\evil", "PATH": "p"}
    environ = dict(start)
    secure_desktop.clean_environment(environ, folders.get)
    assert set(environ) == {"PATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "USERPROFILE", "TEMP", "TMP"}
    assert environ["PATH"] == "p"
    assert environ["APPDATA"] == str(tmp_path / "roaming")
    assert environ["LOCALAPPDATA"] == str(tmp_path / "local")
    assert environ["PROGRAMDATA"] == str(tmp_path / "pd")
    assert environ["USERPROFILE"] == str(tmp_path / "prof")
    assert environ["TEMP"] == environ["TMP"] == str(tmp_path / "local" / "Temp")

    environ = dict(start)
    secure_desktop.clean_environment(
        environ, lambda guid: None if guid == "3EB685DB-65F9-4CF6-A03A-E3EF65729F3D" else folders[guid])
    assert "APPDATA" not in environ
    assert environ["LOCALAPPDATA"] == str(tmp_path / "local")


SCRIPT = """
import runpy, sys
sys.path.insert(0, ".")
sys.argv = ["grillo", "--secure-desktop"]
try:
    runpy.run_module("grillo", run_name="__main__", alter_sys=True)
except SystemExit as e:
    print(e.code)
    print(sorted(m for m in sys.modules if m == "grillo" or m.startswith("grillo.")))
"""
LEAN = {"grillo", "grillo.__main__", "grillo.secure_desktop", "grillo.secure_mode", "grillo.desktop",
        "grillo.elevation", "grillo.install_mode"}


def test_off_system_exits_silently_and_lean():
    """Not SYSTEM (this test, also over SSH): exit 140 at once, nothing printed, only the few modules loaded."""
    done = subprocess.run([sys.executable, "-I", "-c", SCRIPT], cwd=ROOT, capture_output=True, timeout=30)
    lines = done.stdout.decode().splitlines()
    assert done.stderr == b""
    assert len(lines) == 2, lines
    assert lines[0] == "140"
    loaded = set(eval(lines[1]))
    assert loaded <= LEAN, loaded - LEAN
    assert not loaded & {"grillo.settings", "grillo.config", "grillo.i18n"}


def _log_root(monkeypatch):
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [])
    monkeypatch.setattr(root, "level", logging.WARNING)
    return root


def test_log_keeps_no_text(tmp_path, monkeypatch):
    from grillo import apply_pending

    root = _log_root(monkeypatch)
    monkeypatch.setattr(apply_pending, "protected_folder", lambda _path: True)
    secure_desktop.log_to(tmp_path)
    try:
        logging.getLogger("grillo.reader").info("Page: %s", "segreto")
        logging.getLogger("grillo.reader").error("Focus %s", "segreto")
        try:
            raise ValueError("segreto")
        except ValueError:
            logging.getLogger("grillo.reader").exception("Read %s", "segreto")
        logging.getLogger("grillo.secure_desktop").info("Started in %.2f s", 0.5)
    finally:
        for handler in root.handlers:
            handler.close()
    text = (tmp_path / secure_desktop.LOG_NAME).read_text(encoding="utf-8")
    assert "segreto" not in text and "Page" not in text and "Traceback" not in text
    assert "grillo.reader ERROR" in text
    assert "ValueError" in text
    assert "Started in 0.50 s" in text


def test_no_log_in_a_folder_that_is_not_protected(tmp_path, monkeypatch):
    from grillo import apply_pending

    root = _log_root(monkeypatch)
    monkeypatch.setattr(apply_pending, "protected_folder", lambda _path: False)
    secure_desktop.log_to(tmp_path)
    assert root.handlers == []
    assert list(tmp_path.iterdir()) == []


def test_log_strips_the_traceback_of_its_own_records(tmp_path, monkeypatch):
    from grillo import apply_pending

    root = _log_root(monkeypatch)
    monkeypatch.setattr(apply_pending, "protected_folder", lambda _path: True)
    secure_desktop.log_to(tmp_path)
    try:
        try:
            raise KeyError("segreto")
        except KeyError:
            secure_desktop.log.exception("Failed")
    finally:
        for handler in root.handlers:
            handler.close()
    text = (tmp_path / secure_desktop.LOG_NAME).read_text(encoding="utf-8")
    assert "segreto" not in text and "Traceback" not in text
    assert "Failed KeyError" in text


def _fake_run(monkeypatch, tmp_path, *, system=True, desk="Winlogon", all_users=True, trusted=True, patch_log=True):
    """run() with the Windows parts faked; returns (exit code, the order of the calls, the folder of the log)."""
    from grillo import install_mode

    calls = []
    root = _log_root(monkeypatch)
    folder = tmp_path / "stato" / "protetto"
    folder.mkdir(parents=True, exist_ok=True)

    def step(name, value):
        def fake(*_args):
            calls.append(name)
            return value
        return fake

    monkeypatch.setattr(secure_desktop.elevation, "is_system", step("system", system))
    monkeypatch.setattr(secure_desktop, "clean_environment", step("environment", None))
    monkeypatch.setattr(secure_desktop.desktop, "input_desktop_name", step("desktop", desk))
    monkeypatch.setattr(install_mode, "all_users", step("all_users", all_users))
    monkeypatch.setattr(secure_desktop, "code_trusted", step("trusted", trusted))
    monkeypatch.setattr(install_mode, "state_dir", lambda _root=None: tmp_path / "stato")
    if patch_log:
        from grillo import apply_pending

        monkeypatch.setattr(apply_pending, "protected_folder", lambda _path: True)
    monkeypatch.setattr(secure_desktop, "log_failure", None)
    with pytest.raises(SystemExit) as stop:
        secure_desktop.run()
    for handler in list(root.handlers):
        handler.close()
    return stop.value.code, calls, folder / secure_desktop.LOG_NAME


def test_run_not_system_writes_nothing(monkeypatch, tmp_path):
    code, calls, log_file = _fake_run(monkeypatch, tmp_path, system=False)
    assert code == 140
    assert calls == ["system"]
    assert not log_file.exists()


@pytest.mark.parametrize("fault, expected, last", [({"desk": "Default"}, 141, "desktop"),
                                                    ({"all_users": False}, 142, "all_users")])
def test_run_141_and_142_write_nothing_and_load_nothing(monkeypatch, tmp_path, fault, expected, last):
    """The code was not yet proved to be the installation's: no log, nothing of Grillo imported, no trust check."""
    import grillo

    monkeypatch.delitem(sys.modules, "grillo.apply_pending", raising=False)
    monkeypatch.delattr(grillo, "apply_pending", raising=False)
    code, calls, log_file = _fake_run(monkeypatch, tmp_path, patch_log=False, **fault)
    assert code == expected
    assert calls[-1] == last and "trusted" not in calls
    assert not log_file.exists()
    assert "grillo.apply_pending" not in sys.modules


def test_run_order_and_a_clean_pass(monkeypatch, tmp_path):
    code, calls, log_file = _fake_run(monkeypatch, tmp_path)
    assert code == 0
    assert log_file.exists()   # all the checks passed: the log is open
    assert calls == ["system", "environment", "system", "desktop", "all_users", "trusted"]


def test_run_writes_nothing_and_loads_nothing_for_143(monkeypatch, tmp_path):
    import grillo

    monkeypatch.delitem(sys.modules, "grillo.apply_pending", raising=False)
    monkeypatch.delattr(grillo, "apply_pending", raising=False)
    code, calls, log_file = _fake_run(monkeypatch, tmp_path, trusted=False, patch_log=False)
    assert code == 143
    assert not log_file.exists()
    assert "grillo.apply_pending" not in sys.modules


def test_a_log_that_cannot_open_leaves_its_reason(monkeypatch, tmp_path):
    def broken(_folder):
        raise PermissionError("x")

    monkeypatch.setattr(secure_desktop, "log_to", broken)
    code, _calls, _log = _fake_run(monkeypatch, tmp_path)
    assert code == 0
    assert secure_desktop.log_failure == "PermissionError"


def test_desktop_watch_calls_only_on_change():
    values = iter([True, True, False, False, True])
    seen = []
    watch = desktop.DesktopWatch(seen.append, probe=lambda: next(values))
    for _ in range(4):
        watch.step()
    assert seen == [False, True]
