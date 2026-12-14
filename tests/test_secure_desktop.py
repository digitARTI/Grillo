# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo on the secure desktop (--secure-desktop): the checks before anything is loaded, the cleaned environment
and the watch on the input desktop. Runs everywhere: the Windows parts are given as fake functions."""

import logging
import subprocess
import sys
import threading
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


def test_clean_environment_temp_never_falls_back_to_a_folder_users_make(tmp_path, monkeypatch):
    windows = "F38BF404-1D43-42F2-9305-67DE0B28FC23"
    folders = {windows: tmp_path / "Windows"}   # no LOCALAPPDATA known folder
    environ = {"TEMP": "C:\\temp", "TMP": "C:\\tmp", "SystemRoot": "C:\\evil"}
    secure_desktop.clean_environment(environ, folders.get)
    assert environ["TEMP"] == environ["TMP"] == str(tmp_path / "Windows" / "Temp")
    assert "LOCALAPPDATA" not in environ

    monkeypatch.setattr(secure_desktop, "_registry_system_root", lambda: tmp_path / "Reg")
    environ = {"TEMP": "C:\\temp", "TMP": "C:\\tmp"}
    secure_desktop.clean_environment(environ, lambda guid: None)
    assert environ["TEMP"] == environ["TMP"] == str(tmp_path / "Reg" / "Temp")

    monkeypatch.setattr(secure_desktop, "_registry_system_root", lambda: None)
    environ = {"TEMP": "C:\\temp", "TMP": "C:\\tmp"}
    secure_desktop.clean_environment(environ, lambda guid: None)
    assert "TEMP" not in environ and "TMP" not in environ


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


def _exit_by_raising(code):
    raise SystemExit(code)


class _FakeTimer:
    """threading.Timer that only records: the hard limit of run() is tested without waiting 16 minutes."""
    made: list["_FakeTimer"] = []

    def __init__(self, interval, function):
        self.interval, self.function, self.daemon, self.started = interval, function, False, False
        _FakeTimer.made.append(self)

    def start(self):
        self.started = True


def _fake_run(monkeypatch, tmp_path, *, system=True, desk="Winlogon", all_users=True, trusted=True, patch_log=True,
              keep_serve=False):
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
    if not keep_serve:
        monkeypatch.setattr(secure_desktop, "_serve", step("reader", 0))
    monkeypatch.setattr(secure_desktop, "_end", _exit_by_raising)
    monkeypatch.setattr(secure_desktop, "_Timer", _FakeTimer)
    _FakeTimer.made.clear()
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


def test_run_has_a_hard_limit_for_the_whole_process(monkeypatch, tmp_path):
    """MAX_LIFE counts only inside until_done: a reader that hangs before it (after take_mutex, say) must not leave
    a SYSTEM process holding the mutex. A daemon timer ends the process with EXIT_FAILED after MAX_LIFE + 60 s."""
    from grillo import secure_mode

    code, _calls, _log = _fake_run(monkeypatch, tmp_path)
    assert code == 0
    [timer] = _FakeTimer.made
    assert timer.interval == secure_mode.MAX_LIFE + 60 and timer.daemon and timer.started
    with pytest.raises(SystemExit) as stop:
        timer.function()
    assert stop.value.code == secure_desktop.EXIT_FAILED == 1


@pytest.mark.parametrize("fault", [{"system": False}, {"desk": "Default"}, {"all_users": False}, {"trusted": False}])
def test_no_timer_when_a_check_fails(monkeypatch, tmp_path, fault):
    code, _calls, _log = _fake_run(monkeypatch, tmp_path, **fault)
    assert code in (140, 141, 142, 143) and _FakeTimer.made == []


def test_run_order_and_a_clean_pass(monkeypatch, tmp_path):
    code, calls, log_file = _fake_run(monkeypatch, tmp_path)
    assert code == 0
    assert log_file.exists()   # all the checks passed: the log is open
    assert calls == ["system", "environment", "system", "desktop", "all_users", "trusted", "reader"]


def test_run_reads_the_copy_of_the_session_user(monkeypatch, tmp_path):
    """The values come from stato\\protetto\\<SID>.json of the user of the session; turned off: 144, nothing served."""
    import json

    from grillo import secure_mode

    sid = "S-1-5-21-1111111111-2222222222-3333333333-1001"
    monkeypatch.setattr(secure_mode, "ACTIVE", False)
    monkeypatch.setattr(secure_desktop, "session_user_sid", lambda: sid)
    served = []
    copy = tmp_path / "stato" / "protetto" / f"{sid}.json"
    copy.parent.mkdir(parents=True)
    copy.write_text(json.dumps({"reader.volume": 10}), encoding="utf-8")
    monkeypatch.setattr(secure_desktop, "_serve", lambda values: served.append(values) or 0)
    code, _calls, _log = _fake_run(monkeypatch, tmp_path, keep_serve=True)
    assert code == 0 and served[0]["reader.volume"] == 40
    copy.write_text(json.dumps({"reader.secure_desktop": False}), encoding="utf-8")
    served.clear()
    code, _calls, log_file = _fake_run(monkeypatch, tmp_path, keep_serve=True)
    assert code == secure_desktop.EXIT_DISABLED == 144 and served == []
    assert "Turned off" in log_file.read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows tokens")
def test_session_user_sid_reads_the_user_of_the_token(monkeypatch):
    """WTSQueryUserToken needs SYSTEM: here the token is this process's own, so the SID is this user's."""
    import ctypes
    from ctypes import wintypes

    from grillo import system_task

    def own_token():
        token = wintypes.HANDLE()
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
        assert advapi32.OpenProcessToken(wintypes.HANDLE(-1), 0x0008, ctypes.byref(token))   # TOKEN_QUERY
        return token
    monkeypatch.setattr(secure_desktop, "_session_user_token", own_token)
    assert secure_desktop.session_user_sid() == system_task.user_sid()


def test_session_user_sid_without_a_token(monkeypatch):
    monkeypatch.setattr(secure_desktop, "_session_user_token", lambda: None)
    assert secure_desktop.session_user_sid() is None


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


def test_desktop_watch_that_fails_stops_and_says_only_the_class(caplog):
    """A probe that raises ends the watch (it does not keep a dead thread that seems alive); in the log only the
    class of the error."""
    def broken():
        raise OSError("segreto")

    watch = desktop.DesktopWatch(_never, every=0.01, probe=lambda: True)
    watch.probe = broken
    with caplog.at_level(logging.ERROR, logger="grillo.desktop"):
        watch.start()
        watch._thread.join(2)
    assert not watch._thread.is_alive()
    assert "OSError" in caplog.text and "segreto" not in caplog.text


class _Clock:
    """A fake monotonic clock: each call moves it on by step seconds (the first call gives 0)."""

    def __init__(self, step):
        self.step, self.now, self.calls = step, -step, 0

    def __call__(self):
        self.now += self.step
        self.calls += 1
        return self.now


def _until_done(still_secure, clock, closed=None):
    closed = closed or threading.Event()
    closes = []
    reason = secure_desktop.until_done(closed, still_secure, lambda: closes.append(1), clock=clock, every=0)
    return reason, len(closes)


def test_until_done_stops_when_desktop_returns():
    answers = iter([True, True, False])
    assert _until_done(lambda: next(answers), _Clock(0.2)) == ("desktop", 1)


def test_until_done_stops_after_fifteen_minutes():
    clock = _Clock(60)
    assert _until_done(lambda: True, clock) == ("tempo", 1)
    assert clock.now == 960   # the first round past 900 s, not later


def test_until_done_when_closed():
    closed = threading.Event()
    closed.set()
    assert _until_done(_never, _Clock(0.2), closed) == ("chiuso", 0)


def test_until_done_ends_when_the_desktop_cannot_be_read(caplog):
    """Better silent than stuck: an error while looking at the desktop closes the copy, the log keeps the class."""
    def broken():
        raise OSError("segreto")

    with caplog.at_level(logging.ERROR, logger="grillo.secure_desktop"):
        assert _until_done(broken, _Clock(0.2)) == ("errore", 1)
    assert "OSError" in caplog.text and "segreto" not in caplog.text


def test_serve_activates_the_secure_mode_and_starts_the_reader(monkeypatch):
    """After the checks: the secure mode with its values, the defences of elevation, then reader.main_secure()."""
    import types

    from grillo import secure_mode

    calls = []
    monkeypatch.setattr(secure_mode, "ACTIVE", False)
    monkeypatch.setattr(secure_mode, "_VALUES", {})
    monkeypatch.setattr(sys, "coinit_flags", None, raising=False)
    monkeypatch.setattr(secure_desktop.elevation, "prepare_comtypes",
                        lambda: calls.append(("comtypes", secure_mode.ACTIVE, sys.coinit_flags)))
    monkeypatch.setattr(secure_desktop.elevation, "pywin32_gen_protected", lambda: calls.append(("pywin32",)))
    fake = types.ModuleType("grillo.reader")
    fake.main_secure = lambda: calls.append(("reader",)) or 7
    import grillo

    monkeypatch.setitem(sys.modules, "grillo.reader", fake)
    monkeypatch.setattr(grillo, "reader", fake, raising=False)
    assert secure_desktop._serve({}) == 7
    assert calls == [("comtypes", True, 0), ("pywin32",), ("reader",)]


def test_serve_that_fails_returns_a_code_and_keeps_only_the_class(monkeypatch, caplog):
    import types

    import grillo
    from grillo import secure_mode

    monkeypatch.setattr(secure_mode, "ACTIVE", False)
    monkeypatch.setattr(sys, "coinit_flags", None, raising=False)
    monkeypatch.setattr(secure_desktop.elevation, "prepare_comtypes", lambda: None)
    monkeypatch.setattr(secure_desktop.elevation, "pywin32_gen_protected", lambda: None)
    fake = types.ModuleType("grillo.reader")

    def broken():
        raise RuntimeError("segreto")

    fake.main_secure = broken
    monkeypatch.setitem(sys.modules, "grillo.reader", fake)
    monkeypatch.setattr(grillo, "reader", fake, raising=False)
    with caplog.at_level(logging.ERROR, logger="grillo.secure_desktop"):
        assert secure_desktop._serve({}) == 1
    assert "RuntimeError" in caplog.text and "segreto" not in caplog.text


def test_only_a_mutex_of_system_means_another_copy():
    """Local\\GrilloProtetto is in the session's namespace: a program of the user can make it first. Only one owned
    by SYSTEM stops the copy; any other owner, or one not known, lets it go on."""
    assert secure_desktop.another_copy(183, "S-1-5-18") is True
    assert secure_desktop.another_copy(183, "S-1-5-21-1-2-3-1001") is False
    assert secure_desktop.another_copy(183, "S-1-5-32-544") is False
    assert secure_desktop.another_copy(183, None) is False
    assert secure_desktop.another_copy(0, "S-1-5-18") is False
