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

from grillo import input_desktop, secure_desktop  # noqa: E402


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
LEAN = {"grillo", "grillo.__main__", "grillo.secure_desktop", "grillo.secure_mode", "grillo.input_desktop",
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
    monkeypatch.setattr(secure_desktop.input_desktop, "input_desktop_name", step("desktop", desk))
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


USER_SID = "S-1-5-21-1111111111-2222222222-3333333333-1001"


def _session(monkeypatch, account, sid):
    """The session's account name and its lookup, faked: the real ones need Windows."""
    looked = []
    monkeypatch.setattr(secure_desktop, "_session_account", lambda: account)
    monkeypatch.setattr(secure_desktop, "_account_sid", lambda name: looked.append(name) or sid)
    return looked


def test_session_user_sid_from_the_session_name(monkeypatch):
    """No user token (the AT's SYSTEM token has no SeTcbPrivilege, so WTSQueryUserToken fails): the session's user
    name, looked up."""
    looked = _session(monkeypatch, "PC\\anna", USER_SID)
    assert secure_desktop.session_user_sid() == USER_SID
    assert looked == ["PC\\anna"]


@pytest.mark.parametrize("account, sid", [(None, USER_SID), ("", USER_SID), ("PC\\anna", None),
                                          ("NT AUTHORITY\\SYSTEM", "S-1-5-18"), ("PC\\Users", "S-1-5-32-545"),
                                          ("PC\\anna", USER_SID + "-x")])
def test_session_user_sid_only_for_a_user_account(monkeypatch, account, sid):
    _session(monkeypatch, account, sid)
    assert secure_desktop.session_user_sid() is None


def test_session_user_sid_never_raises(monkeypatch):
    def broken(_name):
        raise OSError(1332, "none mapped")
    monkeypatch.setattr(secure_desktop, "_session_account", lambda: "PC\\anna")
    monkeypatch.setattr(secure_desktop, "_account_sid", broken)
    assert secure_desktop.session_user_sid() is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows accounts and sessions")
def test_session_helpers_on_windows():
    """Without SYSTEM: the account of this process is found by its name; every session with a user gives the name
    WTS gives, and its SID is that account's; the session of this process (session 0 over SSH: no user) gives a name
    that is looked up the same way, or None."""
    win32security = pytest.importorskip("win32security")
    import win32ts

    from grillo import system_task

    name, domain, _kind = win32security.LookupAccountSid(None, win32security.ConvertStringSidToSid(
        system_task.user_sid()))   # (USERDOMAIN over SSH says WORKGROUP)
    assert secure_desktop._account_sid(f"{domain}\\{name}") == system_task.user_sid()
    assert secure_desktop._account_sid("grillo-no-such-account-x") is None
    for group in ("BUILTIN\\Users", "BUILTIN\\Administrators", "Everyone", "NT AUTHORITY\\SYSTEM",
                  win32security.LookupAccountSid(None, win32security.ConvertStringSidToSid("S-1-5-32-545"))[0]):
        assert secure_desktop._account_sid(group) is None, group   # a group, an alias, a well-known SID: not a user
    users = 0
    for session in win32ts.WTSEnumerateSessions(None):
        number = session["SessionId"]
        user = win32ts.WTSQuerySessionInformation(None, number, win32ts.WTSUserName)
        account = secure_desktop._session_account(number)
        if not user:
            assert account is None
            continue
        users += 1
        domain = win32ts.WTSQuerySessionInformation(None, number, win32ts.WTSDomainName)
        assert account == f"{domain}\\{user}"
        sid = secure_desktop._account_sid(account)
        assert sid == win32security.ConvertSidToStringSid(win32security.LookupAccountName(None, account)[0])
        assert sid.startswith("S-1-5-21-")
    if not users:
        pytest.skip("no session with a user")
    account = secure_desktop._session_account()
    if account is not None:
        assert account and secure_desktop._account_sid(account) is not None
    sid = secure_desktop.session_user_sid()
    assert sid is None or sid.startswith(("S-1-5-21-", "S-1-12-1-"))


@pytest.mark.skipif(sys.platform == "win32", reason="off Windows only")
def test_session_helpers_off_windows():
    assert secure_desktop._session_account() is None
    assert secure_desktop.session_user_sid() is None


CODE_REQUIRED = [("grillo", "__main__.py"), ("grillo",), ("python", "python312.dll"), ("python", "Lib"),
                 ("python", "Lib", "site-packages"), ("python", "DLLs")]
CODE_OPTIONAL = [("nativo",), ("python", "python3.dll"), ("python", "vcruntime140.dll"),
                 ("python", "vcruntime140_1.dll")]


def test_code_trusted_asks_admin_only_for_all_the_code_loaded_as_system(monkeypatch, tmp_path):
    """Grillo's package and Python's library, DLLs and site-packages; nativo and Python's other DLLs when they are
    there. Below those folders files are not checked one by one: changing them needs an administrator."""
    from grillo import elevation

    asked = []
    answers = {}

    def admin_only(path, program_files=None):
        asked.append((path, program_files))
        return answers.get(path, True)
    monkeypatch.setattr(elevation, "admin_only", admin_only)
    required = [str(tmp_path.joinpath(*p)) for p in CODE_REQUIRED]
    assert secure_desktop.code_trusted(tmp_path) is True
    assert sorted(p for p, _root in asked) == sorted(required)
    assert {root for _p, root in asked} == {None}
    (tmp_path / "nativo").mkdir()
    (tmp_path / "python").mkdir()
    for name in ("python3.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        (tmp_path / "python" / name).write_bytes(b"MZ")
    asked.clear()
    assert secure_desktop.code_trusted(tmp_path, program_files="X:\\PF") is True
    every = required + [str(tmp_path.joinpath(*p)) for p in CODE_OPTIONAL]
    assert sorted(p for p, _root in asked) == sorted(every)
    assert {root for _p, root in asked} == {"X:\\PF"}
    for path in every:
        answers.clear()
        answers[path] = False
        assert secure_desktop.code_trusted(tmp_path) is False, path
    assert not hasattr(secure_desktop, "_session_user_token")


def test_code_trusted_never_raises(monkeypatch, tmp_path):
    from grillo import elevation

    def broken(_path, program_files=None):
        raise OSError("x")
    monkeypatch.setattr(elevation, "admin_only", broken)
    assert secure_desktop.code_trusted(tmp_path) is False


TRUSTED_INSTALLER = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"


@pytest.mark.parametrize("sid, ok", [("S-1-5-18", True), ("S-1-5-32-544", True), (TRUSTED_INSTALLER, True),
                                     (USER_SID, False), ("S-1-5-32-545", False), ("S-1-3-0", False), (None, False),
                                     ("", False)])
def test_admin_owner(sid, ok):
    from grillo import elevation

    assert elevation.admin_owner(sid) is ok


GENERIC_READ, GENERIC_WRITE, GENERIC_EXECUTE, GENERIC_ALL = 0x80000000, 0x40000000, 0x20000000, 0x10000000
READ_EXECUTE = 0x1200A9
INHERIT_ONLY = 0x08
USERS, EVERYONE = "S-1-5-32-545", "S-1-1-0"


@pytest.mark.parametrize("kind, flags, mask, sid, folder, changes", [
    (0, 0, READ_EXECUTE, USERS, True, False),                    # reading is fine
    (0, 0, GENERIC_READ | GENERIC_EXECUTE, USERS, True, False),
    (0, 0, 0x1F01FF, "S-1-5-18", True, False),                    # full control to the three
    (0, 0, 0x1F01FF, "S-1-5-32-544", True, False),
    (0, 0, GENERIC_ALL, TRUSTED_INSTALLER, True, False),
    (0, 0, GENERIC_WRITE, USERS, False, True),                    # generic rights are mapped
    (0, 0, GENERIC_ALL, EVERYONE, False, True),
    (0, 0, 0x0002, USERS, False, True),                           # FILE_WRITE_DATA
    (0, 0, 0x0004, USERS, False, True),                           # FILE_APPEND_DATA
    (0, 0, 0x0010, USERS, False, True),                           # FILE_WRITE_EA
    (0, 0, 0x0100, USERS, False, True),                           # FILE_WRITE_ATTRIBUTES
    (0, 0, 0x00010000, USERS, False, True),                       # DELETE
    (0, 0, 0x00040000, USERS, False, True),                       # WRITE_DAC
    (0, 0, 0x00080000, USERS, False, True),                       # WRITE_OWNER
    (0, 0, 0x0040, USERS, True, True),                            # FILE_DELETE_CHILD: on a folder
    (0, 0, 0x0040, USERS, False, False),                          # but not on a file
    (0, INHERIT_ONLY, GENERIC_ALL, USERS, True, True),            # inherit-only on a folder: what it will hold gets it
    (0, INHERIT_ONLY | 0x02, 0x1301BF, USERS, True, True),        # (CI)(IO)(M): every subfolder modifiable
    (0, INHERIT_ONLY, GENERIC_ALL, USERS, False, False),          # on a file it applies to nothing
    (0, INHERIT_ONLY, GENERIC_READ | GENERIC_EXECUTE, USERS, True, False),
    (0, INHERIT_ONLY, GENERIC_ALL, "S-1-5-18", True, False),
    (0, INHERIT_ONLY, GENERIC_ALL, TRUSTED_INSTALLER, True, False),
    (0, INHERIT_ONLY, GENERIC_ALL, "S-1-3-0", True, False),       # CREATOR OWNER, as on Program Files: only an
                                                                  # administrator creates in an admin-only folder
    (0, INHERIT_ONLY, READ_EXECUTE, "S-1-3-4", True, True),       # OWNER RIGHTS is inherited as it is
    (1, INHERIT_ONLY, GENERIC_ALL, USERS, True, False),           # an inherited deny takes away
    (9, INHERIT_ONLY, 0x0002, None, True, True),                  # other allow types: by the mask
    (9, INHERIT_ONLY, 0x0002, None, False, False),
    (0, 0, READ_EXECUTE, "S-1-3-0", True, True),                  # CREATOR OWNER that applies: never
    (0, 0, READ_EXECUTE, "S-1-3-4", False, True),                 # OWNER RIGHTS that applies: never
    (0, 0, GENERIC_WRITE, None, False, True),                     # a SID that could not be read
    (1, 0, GENERIC_ALL, USERS, True, False),                      # deny ACEs are ignored
    (6, 0, GENERIC_ALL, USERS, True, False),
    (10, 0, GENERIC_ALL, USERS, True, False),
    (12, 0, GENERIC_ALL, USERS, True, False),
    (0x11, 0, 0x1, "S-1-16-12288", True, False),                  # the mandatory label
    (5, 0, 0x0002, None, False, True),                            # object, callback, compound: by the mask only
    (9, 0, 0x0002, None, False, True),
    (9, 0, 0x0002, "S-1-5-18", False, True),
    (11, 0, GENERIC_WRITE, None, False, True),
    (4, 0, 0x00040000, None, False, True),
    (5, 0, READ_EXECUTE, None, True, False),
    (9, 0, READ_EXECUTE, None, True, False),
    (2, 0, 0, None, False, True),                                 # an audit ACE in a DACL: unknown, fails
    (0x13, 0, 0, None, False, True),
    (0xFF, 0, 0, None, False, True),
])
def test_entry_can_change(kind, flags, mask, sid, folder, changes):
    from grillo import elevation

    assert elevation.entry_can_change(kind, flags, mask, sid, folder) is changes


def test_the_default_program_files_dacl_passes():
    """C:\\Program Files as Windows 10 makes it (owner TrustedInstaller): (A;OICIIO;GA;;;CO)(A;OICIIO;GA;;;SY)
    (A;;0x1301bf;;;SY)(A;OICIIO;GA;;;BA)(A;;0x1301bf;;;BA)(A;OICIIO;GXGR;;;BU)(A;;0x1200a9;;;BU)(A;CIIO;GA;;;TI)
    (A;;FA;;;TI)(A;;0x1200a9;;;AC)(A;OICIIO;GXGR;;;AC)(A;;0x1200a9;;;S-1-15-2-2)(A;OICIIO;GXGR;;;S-1-15-2-2)."""
    from grillo import elevation

    oici_io, ci_io = 0x01 | 0x02 | INHERIT_ONLY, 0x02 | INHERIT_ONLY
    packages, restricted = "S-1-15-2-1", "S-1-15-2-2"
    entries = [(0, oici_io, GENERIC_ALL, "S-1-3-0"), (0, oici_io, GENERIC_ALL, "S-1-5-18"),
               (0, 0, 0x1301BF, "S-1-5-18"),
               (0, oici_io, GENERIC_ALL, "S-1-5-32-544"), (0, 0, 0x1301BF, "S-1-5-32-544"),
               (0, oici_io, GENERIC_READ | GENERIC_EXECUTE, USERS), (0, 0, READ_EXECUTE, USERS),
               (0, ci_io, GENERIC_ALL, TRUSTED_INSTALLER), (0, 0, 0x1F01FF, TRUSTED_INSTALLER),
               (0, 0, READ_EXECUTE, packages), (0, oici_io, GENERIC_READ | GENERIC_EXECUTE, packages),
               (0, 0, READ_EXECUTE, restricted), (0, oici_io, GENERIC_READ | GENERIC_EXECUTE, restricted)]
    assert elevation.admin_owner(TRUSTED_INSTALLER)
    assert not any(elevation.entry_can_change(*entry, True) for entry in entries)
    inherited = [(kind, flags | 0x10, mask, sid) for kind, flags, mask, sid in entries]   # INHERITED_ACE, as below it
    assert not any(elevation.entry_can_change(*entry, True) for entry in inherited)


@pytest.mark.skipif(sys.platform == "win32", reason="off Windows only")
def test_admin_only_off_windows(tmp_path):
    from grillo import elevation

    (tmp_path / "f.dll").write_bytes(b"MZ")
    assert elevation.admin_only(str(tmp_path / "f.dll"), program_files=str(tmp_path)) is False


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
    watch = input_desktop.DesktopWatch(seen.append, probe=lambda: next(values))
    for _ in range(4):
        watch.step()
    assert seen == [False, True]


def test_desktop_watch_that_fails_stops_and_says_only_the_class(caplog):
    """A probe that raises ends the watch (it does not keep a dead thread that seems alive); in the log only the
    class of the error."""
    def broken():
        raise OSError("segreto")

    watch = input_desktop.DesktopWatch(_never, every=0.01, probe=lambda: True)
    watch.probe = broken
    with caplog.at_level(logging.ERROR, logger="grillo.input_desktop"):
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
    """After the checks: the secure mode with its values, the defences of elevation, then reader_start.main_secure()."""
    import types

    from grillo import secure_mode

    calls = []
    monkeypatch.setattr(secure_mode, "ACTIVE", False)
    monkeypatch.setattr(secure_mode, "_VALUES", {})
    monkeypatch.setattr(sys, "coinit_flags", None, raising=False)
    monkeypatch.setattr(secure_desktop.elevation, "prepare_comtypes",
                        lambda: calls.append(("comtypes", secure_mode.ACTIVE, sys.coinit_flags)))
    monkeypatch.setattr(secure_desktop.elevation, "pywin32_gen_protected", lambda: calls.append(("pywin32",)))
    fake = types.ModuleType("grillo.reader_start")
    fake.main_secure = lambda: calls.append(("reader",)) or 7
    import grillo

    monkeypatch.setitem(sys.modules, "grillo.reader_start", fake)
    monkeypatch.setattr(grillo, "reader_start", fake, raising=False)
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
    fake = types.ModuleType("grillo.reader_start")

    def broken():
        raise RuntimeError("segreto")

    fake.main_secure = broken
    monkeypatch.setitem(sys.modules, "grillo.reader_start", fake)
    monkeypatch.setattr(grillo, "reader_start", fake, raising=False)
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
