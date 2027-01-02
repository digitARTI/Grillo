# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""How the supervisor starts the core: with the uiAccess launcher (python\\grillo_lettore.exe, through ShellExecuteEx)
in an all-users install, otherwise with Popen; and the fallback to Popen when the launcher does not work.

shell_start and Popen are fakes: these tests run everywhere (the real ShellExecuteEx is in test_supervisor_windows.py).
"""

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from grillo import core_launch, install_mode, supervisor
from grillo.i18n import _


class FakeProcess:
    """A child process: alive until it is told to stop (kill) or it gets "esci" (the hub's fake gives it)."""

    def __init__(self, pid: int):
        self.pid = pid
        self.returncode = None
        self.killed = False

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        if self.returncode is None:
            raise subprocess.TimeoutExpired("finto", timeout)
        return self.returncode

    def kill(self):
        self.killed = True
        if self.returncode is None:
            self.returncode = 1


class FakeHub:
    """The supervisor's channel: everyone is linked; "esci" closes the process of whoever gets it."""

    def __init__(self, on_message):
        self.on_message = on_message
        self.sent: list[tuple[str, dict]] = []
        self.processes: dict[str, FakeProcess] = {}

    def environment(self):
        return {"GRILLO_CHANNEL": "pipe|chiave"}

    def close(self):
        pass

    def send(self, who, msg, data=b""):
        self.sent.append((who, msg))
        if msg.get("t") == "esci" and who in self.processes and self.processes[who].returncode is None:
            self.processes[who].returncode = 0
        return True

    def to_all(self, msg, data=b"", except_for=""):
        for who in ("nucleo", "interfaccia", "assistente"):
            if who != except_for:
                self.send(who, msg, data)

    def said(self, text: str) -> list[str]:
        return [who for who, m in self.sent if text in (m.get("testo"), m.get("msg"))]


class Launches:
    """Records the starts: ("shell", exe, cwd, env) and ("popen", command, cwd, env)."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.shell_error: Exception | None = None
        self._pid = 100

    def _new(self) -> FakeProcess:
        self._pid += 1
        return FakeProcess(self._pid)

    def shell_start(self, exe, cwd, env):
        if self.shell_error:
            raise self.shell_error
        self.calls.append(("shell", Path(exe), Path(cwd), dict(env)))
        return self._new()

    def popen(self, command, cwd=None, env=None, **kw):
        self.calls.append(("popen", list(command), Path(cwd), dict(env or {})))
        return self._new()

    def kinds(self) -> list[str]:
        return [c[0] for c in self.calls]


def _install(root: Path, all_users: bool, launcher: bool = True) -> Path:
    (root / "python").mkdir(parents=True)
    if launcher:
        (root / "python" / "grillo_lettore.exe").write_bytes(b"MZ")
    if all_users:
        (root / install_mode.MARKER).write_text("{}", encoding="utf-8")
    return root


@pytest.fixture
def make(tmp_path, monkeypatch):
    """make(all_users=..., launcher=...) -> (supervisor, hub, launches), with the install in tmp_path."""
    def build(all_users: bool = True, launcher: bool = True, processes=("nucleo", "interfaccia"), folder="inst"):
        root = _install(tmp_path / folder, all_users, launcher)
        launches = Launches()
        monkeypatch.setattr(supervisor, "ROOT", root)
        monkeypatch.setattr(supervisor.channel, "Hub", FakeHub)
        monkeypatch.setattr(supervisor.private_env, "MAC", False)   # the starts of Windows, also where it is not
        monkeypatch.setattr(supervisor.updater, "Updater", lambda *a, **kw: None)
        monkeypatch.setattr(supervisor.subprocess, "Popen", launches.popen)
        monkeypatch.setattr(core_launch, "shell_start", launches.shell_start)
        monkeypatch.setattr(core_launch, "token_kind", lambda: "limited")
        monkeypatch.setattr(supervisor, "EXIT_TIME", 0.05)
        s = supervisor.Supervisor(list(processes))
        monkeypatch.setattr(s, "_say_without_core", lambda text: None)  # on the Mac: no real voice from a test
        original_start = s.start

        def start(who, restarting=False):  # the hub's fake closes the process that gets "esci"
            original_start(who, restarting)
            s.hub.processes[who] = s.children[who].process

        monkeypatch.setattr(s, "start", start)
        return s, s.hub, launches

    return build


def _wait(condition, seconds: float = 5.0) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "timeout"
        time.sleep(0.01)


FALLBACK = "I can't read apps started as administrator."


# --- launcher_path ------------------------------------------------------------------------------------------

def test_launcher_path_all_users(tmp_path):
    root = _install(tmp_path, all_users=True)
    assert core_launch.launcher_path(root) == root / "python" / "grillo_lettore.exe"


def test_launcher_path_per_user(tmp_path):
    assert core_launch.launcher_path(_install(tmp_path, all_users=False)) is None


def test_launcher_path_without_the_program(tmp_path):
    assert core_launch.launcher_path(_install(tmp_path, all_users=True, launcher=False)) is None


# --- shell_start and the start file ------------------------------------------------------------------------------

SOURCE = (Path(__file__).resolve().parents[1] / "nativo" / "lettore" / "grillo_lettore.c").read_text(encoding="utf-8")


def test_start_variables_are_the_launchers_list():
    import re

    body = re.search(r"\*GRILLO\[\] = \{(.*?)\};", SOURCE, re.S).group(1)
    assert sorted(re.findall(r'L"([^"]+)"', body)) == sorted(core_launch.START_VARIABLES)
    assert len(core_launch.START_VARIABLES) == 14


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(core_launch, "start_local", lambda: tmp_path / "Local")
    out = tmp_path / "Local" / "Grillo" / "avvio"
    out.mkdir(parents=True)
    return out


def test_shell_start_passes_only_the_uuid(folder, monkeypatch):
    monkeypatch.setenv("GRILLO_MUTE", "1")
    monkeypatch.setenv("GRILLO_SETTINGS", "prove.json")    # for the tests only: never to the core
    monkeypatch.setenv("GRILLO_RESTARTED", "prima")
    monkeypatch.delenv("GRILLO_CHANNEL", raising=False)
    seen = {}

    def execute(exe, cwd, parameters=""):
        seen.update(parameters=parameters, channel=os.environ.get("GRILLO_CHANNEL"))
        return "processo"

    monkeypatch.setattr(core_launch, "_shell_execute", execute)
    out = core_launch.shell_start(Path("x.exe"), Path("."), {"GRILLO_CHANNEL": "a|b", "GRILLO_RESTARTED": "1",
                                                             "ALTRO": "x"})
    assert out == "processo" and seen["channel"] is None    # the key is never in the environment nor on the line
    assert core_launch.START_NAME.fullmatch(seen["parameters"])
    values = json.loads((folder / f"{seen['parameters']}.json").read_text(encoding="utf-8"))
    inherited = {n: os.environ[n] for n in core_launch.START_VARIABLES if n in os.environ}   # GRILLO_LANGUAGE...
    assert values == {**inherited, "GRILLO_CHANNEL": "a|b", "GRILLO_MUTE": "1", "GRILLO_RESTARTED": "1"}
    assert "GRILLO_SETTINGS" not in values and "ALTRO" not in values
    assert "GRILLO_CHANNEL" not in os.environ and os.environ["GRILLO_RESTARTED"] == "prima"


def test_shell_start_removes_the_file_on_error(folder, monkeypatch):
    def execute(exe, cwd, parameters=""):
        raise OSError("finto")

    monkeypatch.setattr(core_launch, "_shell_execute", execute)
    with pytest.raises(OSError):
        core_launch.shell_start(Path("x.exe"), Path("."), {"GRILLO_CHANNEL": "a|b"})
    assert list(folder.iterdir()) == []


def test_write_start_file_never_overwrites(tmp_path, monkeypatch):
    import uuid

    same = uuid.UUID("0f0e0d0c-0b0a-4908-8706-050403020100")
    monkeypatch.setattr(uuid, "uuid4", lambda: same)
    assert core_launch.write_start_file({"GRILLO_CHANNEL": "a|b"}, tmp_path) == str(same)
    with pytest.raises(FileExistsError):
        core_launch.write_start_file({"GRILLO_CHANNEL": "c|d"}, tmp_path)
    folder = tmp_path / core_launch.START_FOLDER
    assert json.loads((folder / f"{same}.json").read_text(encoding="utf-8")) == {"GRILLO_CHANNEL": "a|b"}


@pytest.mark.parametrize("linked", ["Grillo", "Grillo/avvio"])
def test_write_start_file_never_through_a_link(tmp_path, linked):
    """A normal program of the user can put a junction (here a link) in %LOCALAPPDATA%: an elevated supervisor must
    write nothing where it points, and the start fails (OSError: the supervisor falls back)."""
    local, elsewhere = tmp_path / "Local", tmp_path / "altrove"
    elsewhere.mkdir()
    (local / linked).parent.mkdir(parents=True, exist_ok=True)
    os.symlink(elsewhere, local / linked, target_is_directory=True)
    with pytest.raises(OSError, match="not a plain folder"):
        core_launch.write_start_file({"GRILLO_CHANNEL": "a|b"}, local)
    assert list(elsewhere.rglob("*")) == []


def test_stale_start_files_are_removed_only_ours(tmp_path):
    now = time.time()
    folder = tmp_path / core_launch.START_FOLDER
    folder.mkdir(parents=True)
    old, new = "11111111-2222-4333-8444-555555555555", "66666666-7777-4888-9999-aaaaaaaaaaaa"
    names = [f"{old}.json", f"{new}.json", "note.json", f"{new.upper()}-x.json", f"{old}.txt"]
    for name in names:
        (folder / name).write_text("{}", encoding="utf-8")
        if name != f"{new}.json":   # all old, except ours that is new
            os.utime(folder / name, (now - 61, now - 61))
    (folder / f"{new}.json").touch()
    core_launch.remove_stale_start_files(tmp_path, now)
    assert sorted(p.name for p in folder.iterdir()) == sorted(names[1:])


@pytest.mark.skipif(sys.platform == "win32", reason="the junction case is in test_start_file_windows.py")
def test_stale_link_removed_not_its_target(tmp_path):
    folder = tmp_path / core_launch.START_FOLDER
    folder.mkdir(parents=True)
    target = tmp_path / "bersaglio.json"
    target.write_text("{}", encoding="utf-8")
    link = folder / "11111111-2222-4333-8444-555555555555.json"
    os.symlink(target, link)
    os.utime(link, (time.time() - 120, time.time() - 120), follow_symlinks=False)
    core_launch.remove_stale_start_files(tmp_path)
    assert target.exists()


def test_write_start_file_removes_the_stale_ones(tmp_path):
    folder = tmp_path / core_launch.START_FOLDER
    folder.mkdir(parents=True)
    old = folder / "11111111-2222-4333-8444-555555555555.json"
    old.write_text("{}", encoding="utf-8")
    os.utime(old, (time.time() - 120, time.time() - 120))
    name = core_launch.write_start_file({}, tmp_path)
    assert [p.name for p in folder.iterdir()] == [f"{name}.json"]


def test_parse_start_file_keeps_only_the_list():
    data = json.dumps({"GRILLO_CHANNEL": "a|b", "GRILLO_SETTINGS": "x", "PATH": "c:\\x"}).encode()
    assert core_launch.parse_start_file(data) == {"GRILLO_CHANNEL": "a|b"}
    for bad in (b"[1]", b"{\"GRILLO_MUTE\": 1}", b"nonjson", b"\xff\xfe", b" " * (core_launch.START_MAX + 1)):
        with pytest.raises(core_launch.StartFileError):
            core_launch.parse_start_file(bad)


def test_apply_start_file():
    environ = {"GRILLO_MUTE": "0", "PATH": "p"}
    assert core_launch.apply_start_file("x", environ, lambda name: {"GRILLO_CHANNEL": "a|b"}) is None
    assert environ == {"PATH": "p", "GRILLO_CHANNEL": "a|b"}

    def refused(name):
        raise core_launch.StartFileError("its owner is not this user")

    environ = {}
    assert core_launch.apply_start_file("x", environ, refused) == "its owner is not this user" and environ == {}
    for name in ("", "x", "../a", "11111111-2222-4333-8444-55555555555G", "11111111-2222-1333-8444-555555555555",
                 "11111111-2222-4333-8444-555555555555 --settings", "66666666-7777-4888-9999-aaaaaaaaaaaa".upper()):
        assert "not a start file name" in core_launch.apply_start_file(name, environ)
    assert environ == {}


# --- the supervisor -------------------------------------------------------------------------------------------

def test_uses_launcher_when_all_users(make):
    s, hub, launches = make(all_users=True)
    s.start("nucleo")
    kind, exe, cwd, env = launches.calls[0]
    assert kind == "shell"
    assert exe == supervisor.ROOT / "python" / "grillo_lettore.exe" and cwd == supervisor.ROOT
    assert env["GRILLO_CHANNEL"] == "pipe|chiave"
    assert s.children["nucleo"].process.pid == 101 and s.pid()["nucleo"] == 101
    s.start("interfaccia")                       # only the core goes through the launcher
    assert launches.kinds() == ["shell", "popen"]
    assert not s.ui_access_failed


def test_restarted_core_with_launcher_says_so(make):
    s, hub, launches = make(all_users=True)
    s.start("nucleo", restarting=True)
    assert launches.calls[0][3]["GRILLO_RESTARTED"] == "1"


def test_per_user_uses_popen(make):
    s, hub, launches = make(all_users=False)
    s.start("nucleo")
    kind, command, cwd, env = launches.calls[0]
    assert kind == "popen" and command[-1] == "--core" and cwd == supervisor.ROOT
    assert env["GRILLO_CHANNEL"] == "pipe|chiave"
    s._message("nucleo", {"t": "pronto", "ui_access": False}, b"")
    assert s.core_ready.is_set()
    assert not s.ui_access_failed and hub.said(FALLBACK) == []   # nothing was expected: nothing to say


def test_falls_back_when_launcher_fails(make):
    s, hub, launches = make(all_users=True)
    launches.shell_error = OSError(1223, "finto")
    s.start("nucleo")
    assert launches.kinds() == ["popen"]
    assert s.ui_access_failed
    s._message("nucleo", {"t": "collegato"}, b"")
    s._message("interfaccia", {"t": "collegato"}, b"")
    s._message("nucleo", {"t": "pronto", "ui_access": False}, b"")
    assert s.core_ready.is_set()
    assert sorted(hub.said(_(FALLBACK))) == ["interfaccia", "nucleo"]
    s.restart("nucleo")                              # the same session: Popen again, nothing said again
    s._message("nucleo", {"t": "pronto", "ui_access": False}, b"")
    assert launches.kinds() == ["popen", "popen"]
    assert sorted(hub.said(_(FALLBACK))) == ["interfaccia", "nucleo"]


def test_falls_back_when_core_lacks_ui_access(make):
    s, hub, launches = make(all_users=True)
    s.start("nucleo")
    first = s.children["nucleo"].process
    s._message("nucleo", {"t": "collegato"}, b"")
    s._message("nucleo", {"t": "pronto", "ui_access": False}, b"")
    _wait(lambda: launches.kinds() == ["shell", "popen"])
    assert ("nucleo", {"t": "esci"}) in hub.sent and first.returncode == 0 and not first.killed
    assert s.ui_access_failed
    assert not s.core_ready.is_set()                   # the one that counts is the new core
    second = s.children["nucleo"].process
    assert second is not first and len(s.children["nucleo"].starts) == 1   # the fallback is not a crash
    s._message("nucleo", {"t": "pronto", "ui_access": False}, b"")
    assert s.core_ready.is_set()
    assert hub.said(_(FALLBACK)) == ["nucleo", "interfaccia"]
    second.returncode = 1                              # it falls: the check round restarts it, with Popen
    s._look()
    assert launches.kinds() == ["shell", "popen", "popen"]
    s.restart("nucleo")
    assert launches.kinds() == ["shell", "popen", "popen", "popen"]
    assert hub.said(_(FALLBACK)) == ["nucleo", "interfaccia"]


def test_fallback_phrase_in_the_language(make, language):
    s, hub, launches = make(all_users=False)
    s._ui_access_failed()
    s.start("nucleo")
    s._message("nucleo", {"t": "pronto", "ui_access": False}, b"")
    text = _(FALLBACK)
    assert hub.said(text) == ["nucleo", "interfaccia"]
    if language == "it":
        assert text == "Non posso leggere le app avviate come amministratore."


def test_falls_back_when_launcher_core_exits_before_ready(make):
    """E.g. ShellExecuteEx did not pass GRILLO_CHANNEL: the core stops at once (core.channel_key_present)."""
    s, hub, launches = make(all_users=True)
    s.start("nucleo")
    s.children["nucleo"].process.returncode = core_launch.EXIT_NO_CHANNEL
    s._look()
    assert launches.kinds() == ["shell", "popen"] and s.ui_access_failed
    assert "GRILLO_RESTARTED" not in launches.calls[1][3]   # the first start of the session stays a first start
    assert len(s.children["nucleo"].starts) == 1 and not s.children["nucleo"].give_up
    s._message("nucleo", {"t": "pronto", "ui_access": False}, b"")
    assert hub.said(_(FALLBACK)) == ["nucleo", "interfaccia"]


def test_the_launchers_own_codes_are_the_supervisors():
    import re

    assert {int(c) for c in re.findall(r"return (12\d);", SOURCE)} == set(supervisor.LAUNCHER_FAILED)


@pytest.mark.parametrize("code", [120, 121, 122, 123])
def test_falls_back_when_the_launcher_cannot_start_the_core(make, code):
    s, hub, launches = make(all_users=True)
    s.start("nucleo")
    s.children["nucleo"].process.returncode = code
    s._look()
    assert launches.kinds() == ["shell", "popen"] and s.ui_access_failed
    assert len(s.children["nucleo"].starts) == 1


def test_a_launcher_core_that_keeps_falling_before_ready_gets_the_normal_one(make):
    """Before, the supervisor gave up without trying the core without uiAccess: no reader at all. The normal core has
    its own restarts, then the supervisor does give up: no endless loop."""
    s, hub, launches = make(all_users=True)
    s.start("nucleo")
    f = s.children["nucleo"]
    each = supervisor.RESTARTS + 1
    for _n in range(each):
        assert not s.ui_access_failed
        f.process.returncode = 1
        s._look()
    assert launches.kinds() == ["shell"] * each + ["popen"]
    assert s.ui_access_failed and not f.give_up and len(f.starts) == 1
    for _n in range(each):
        assert not f.give_up
        f.process.returncode = 1
        s._look()
    assert f.give_up and launches.kinds() == ["shell"] * each + ["popen"] * each


def test_launcher_core_that_falls_after_ready_restarts_with_launcher(make):
    s, hub, launches = make(all_users=True)
    s.start("nucleo")
    s._message("nucleo", {"t": "pronto", "ui_access": True}, b"")
    s.children["nucleo"].process.returncode = 1
    s._look()
    assert launches.kinds() == ["shell", "shell"] and not s.ui_access_failed
    assert len(s.children["nucleo"].starts) == 2


def test_core_with_ui_access_stays(make):
    s, hub, launches = make(all_users=True)
    s.start("nucleo")
    s._message("nucleo", {"t": "pronto", "ui_access": True}, b"")
    time.sleep(0.1)
    assert launches.kinds() == ["shell"] and s.core_ready.is_set() and not s.ui_access_failed
    assert hub.said(_(FALLBACK)) == []


def test_fallback_phrase_waits_for_the_interface(make):
    """The interface starts after the reader is ready: it gets the phrase when it links up."""
    s, hub, launches = make(all_users=True)
    launches.shell_error = OSError("finto")
    real_send = hub.send
    linked = {"nucleo"}

    def send(who, msg, data=b""):
        real_send(who, msg, data)
        return who in linked

    hub.send = send
    s.start("nucleo")
    s._message("nucleo", {"t": "pronto", "ui_access": False}, b"")
    assert hub.said(_(FALLBACK)) == ["nucleo", "interfaccia"]          # tried both, only the core got it
    linked.add("interfaccia")
    s._message("interfaccia", {"t": "collegato"}, b"")
    s._message("interfaccia", {"t": "collegato"}, b"")
    assert hub.said(_(FALLBACK)) == ["nucleo", "interfaccia", "interfaccia"]


def test_stuck_core_with_launcher_is_left_to_its_guard(make):
    s, hub, launches = make(all_users=True)
    s.start("nucleo")
    s._message("nucleo", {"t": "pronto", "ui_access": True}, b"")
    f = s.children["nucleo"]
    f.heartbeat = time.monotonic() - supervisor.STUCK_AFTER - 1
    s._look()
    assert not f.process.killed and ("nucleo", {"t": "esci"}) not in hub.sent


def test_stuck_core_with_popen_is_stopped(make):
    s, hub, launches = make(all_users=False)
    s.start("nucleo")
    f = s.children["nucleo"]
    process = f.process
    f.heartbeat = time.monotonic() - supervisor.STUCK_AFTER - 1
    s._look()
    assert ("nucleo", {"t": "esci"}) in hub.sent and f.heartbeat == 0.0
    assert process.returncode is not None


def test_stop_asks_first_then_tries_kill(make):
    s, hub, launches = make(all_users=True)
    s.start("nucleo")
    f = s.children["nucleo"]
    hub.processes.pop("nucleo")                        # it does not close by itself
    process = f.process
    s.stop("nucleo")
    assert ("nucleo", {"t": "esci"}) in hub.sent
    assert process.killed and f.process is None


def test_stop_survives_kill_refused(make):
    s, hub, launches = make(all_users=True)
    s.start("nucleo")
    process = s.children["nucleo"].process
    hub.processes.pop("nucleo")

    def refused():
        raise PermissionError(5, "Accesso negato")

    process.kill = refused
    s.stop("nucleo")                                   # no exception: kill() is only an attempt


# --- the core -------------------------------------------------------------------------------------------------

def test_ready_flag_says_ui_access(monkeypatch):
    from grillo import core, elevation

    sent = []
    c = core.Core.__new__(core.Core)
    c.col = type("Col", (), {"send": staticmethod(sent.append)})()
    for value in (True, False):
        monkeypatch.setattr(elevation, "has_ui_access", lambda v=value: v)
        c.ready_flag()
    assert sent == [{"t": "pronto", "a": "supervisore", "ui_access": True},
                    {"t": "pronto", "a": "supervisore", "ui_access": False}]


@pytest.mark.parametrize("value", [None, "", "senza-separatore"])
def test_core_without_channel_key_stops(value, caplog):
    from grillo import core

    environ = {} if value is None else {"GRILLO_CHANNEL": value}
    with caplog.at_level("ERROR", logger="grillo.core"):
        assert not core.channel_key_present(environ)
    assert "GRILLO_CHANNEL" in caplog.text


def test_core_with_channel_key_goes_on():
    from grillo import core

    assert core.channel_key_present({"GRILLO_CHANNEL": "pipe|chiave"})


def test_stuck_launcher_core_not_yet_confirmed_is_stopped(make):
    """Before "pronto" with ui_access True the supervisor's check holds: a refused kill only goes to the log."""
    s, hub, launches = make(all_users=True)
    s.start("nucleo")
    f = s.children["nucleo"]
    hub.processes.pop("nucleo")

    def refused():
        raise PermissionError(5, "Accesso negato")

    f.process.kill = refused
    f.heartbeat = time.monotonic() - supervisor.STUCK_AFTER - 1
    s._look()
    assert ("nucleo", {"t": "esci"}) in hub.sent and f.heartbeat == 0.0


def test_early_exit_with_another_code_is_an_ordinary_crash(make):
    """E.g. the GrilloLettore mutex (exit 0): the launcher stays, the start counts."""
    s, hub, launches = make(all_users=True)
    s.start("nucleo")
    s.greeted.set()   # on the Mac a core that falls before its greeting is over greets again as it would have
    s.children["nucleo"].process.returncode = 0
    s._look()
    assert launches.kinds() == ["shell", "shell"] and not s.ui_access_failed
    assert len(s.children["nucleo"].starts) == 2 and launches.calls[1][3]["GRILLO_RESTARTED"] == "1"
    assert hub.said(_(FALLBACK)) == []


# Who hears what the supervisor says while the core is not ready: on the Mac the system's voice says it in place of
# the core (supervisor._say), so only the interface gets it.
NOT_READY_HEARD = ["interfaccia"] if sys.platform == "darwin" else ["nucleo", "interfaccia"]


def test_restart_waits_for_the_old_core(make):
    """The old core with uiAccess does not close and cannot be killed: no second core until it is gone."""
    s, hub, launches = make(all_users=True)
    s.start("nucleo")
    old = s.children["nucleo"].process
    hub.processes.pop("nucleo")
    old.kill = lambda: None                            # access denied, silently
    s.restart("nucleo")
    assert launches.kinds() == ["shell"] and s.children["nucleo"].process is old
    s._look()
    assert launches.kinds() == ["shell"]               # still alive: still waiting
    s.restart("nucleo")                                # asked again: said only once
    assert hub.said(_("The reader is still closing: it restarts when it has closed.")) == NOT_READY_HEARD
    old.returncode = 0
    s._look()
    assert launches.kinds() == ["shell", "shell"] and launches.calls[1][3]["GRILLO_RESTARTED"] == "1"
    assert not s.ui_access_failed and len(s.children["nucleo"].starts) == 1


def test_restart_flag_kept_by_the_fallbacks(make):
    s, hub, launches = make(all_users=True)
    s.start("nucleo")                                  # the first start of the session
    s._message("nucleo", {"t": "pronto", "ui_access": False}, b"")
    _wait(lambda: launches.kinds() == ["shell", "popen"])
    assert "GRILLO_RESTARTED" not in launches.calls[1][3]

    s, hub, launches = make(all_users=True, folder="inst2")
    s.start("nucleo", restarting=True)
    s._message("nucleo", {"t": "pronto", "ui_access": False}, b"")
    _wait(lambda: launches.kinds() == ["shell", "popen"])
    assert launches.calls[1][3]["GRILLO_RESTARTED"] == "1"

    s, hub, launches = make(all_users=True, folder="inst3")
    s.start("nucleo", restarting=True)
    s.children["nucleo"].process.returncode = core_launch.EXIT_NO_CHANNEL
    s._look()
    assert launches.kinds() == ["shell", "popen"] and launches.calls[1][3]["GRILLO_RESTARTED"] == "1"


@pytest.mark.parametrize("all_users, fail, ready, expected", [
    (True, False, False, "pending"), (True, False, True, "yes"), (True, True, False, "fell_back"),
    (False, False, False, "per_user")])
def test_state_says_ui_access(make, all_users, fail, ready, expected):
    s, hub, launches = make(all_users=all_users)
    if fail:
        launches.shell_error = OSError("finto")
    s.start("nucleo")
    if ready:
        s._message("nucleo", {"t": "pronto", "ui_access": True}, b"")
    s.start("interfaccia")
    rows = {r["chi"]: r for r in s.state()}
    assert rows["nucleo"]["ui_access"] == expected and "ui_access" not in rows["interfaccia"]


def test_state_before_the_core_starts(make):
    s, hub, launches = make(all_users=True)
    assert {r["chi"]: r for r in s.state()}["nucleo"]["ui_access"] == "pending"


def test_restart_environment_leaves_out_the_core_variables():
    env = supervisor.Supervisor.restart_environment({"GRILLO_CHANNEL": "a|b", "GRILLO_RESTARTED": "1", "X": "y"})
    assert env == {"X": "y"}


def test_restart_stops_waiting_after_stuck_after(make, caplog, language):
    s, hub, launches = make(all_users=True)
    s.start("nucleo")
    f = s.children["nucleo"]
    old = f.process
    hub.processes.pop("nucleo")
    old.kill = lambda: None
    s.restart("nucleo")
    if language == "it":
        assert hub.said("Il lettore si sta ancora chiudendo: ripartirà appena chiuso.") == NOT_READY_HEARD
    f.pending_since -= supervisor.STUCK_AFTER + 1
    with caplog.at_level("ERROR", logger="grillo.supervisor"):
        s._look()
    assert "no longer waiting to restart it" in caplog.text
    assert not f.restart_pending and launches.kinds() == ["shell"]    # still no second core
    old.returncode = 1                                 # it exits in the end: restarted as after a crash
    s._look()
    assert launches.kinds() == ["shell", "shell"]


def test_fallback_seen_as_soon_as_the_core_exits_at_startup(make, monkeypatch):
    """Exit 3 of the launcher's core is seen while the supervisor waits for the reader (up to CORE_WAIT), not after:
    the fallback core starts at once, and the rest when it is ready."""
    monkeypatch.setattr(supervisor, "CORE_WAIT", 30.0)
    s, hub, launches = make(all_users=True)
    s._settings_from_start_menu = lambda: None
    s.updater = type("Quiet", (), {"loop": staticmethod(lambda: None)})()
    runner = threading.Thread(target=s.run, daemon=True)
    runner.start()
    try:
        _wait(lambda: launches.kinds() == ["shell"])
        s.children["nucleo"].process.returncode = core_launch.EXIT_NO_CHANNEL
        _wait(lambda: launches.kinds() == ["shell", "popen"], seconds=3.0)
        assert s.ui_access_failed and "--core" in launches.calls[1][1]
        s._message("nucleo", {"t": "pronto", "ui_access": False}, b"")
        _wait(lambda: len(launches.kinds()) == 3, seconds=3.0)
        assert "--interface" in launches.calls[2][1]
    finally:
        s.exit.set()
        runner.join(5)


def test_launcher_hashes_in_the_readme():
    """nativo/lettore/README.md gives the SHA-256 of the two launchers in the repo (built with /Brepro)."""
    import hashlib
    import re

    native = Path(__file__).resolve().parents[1] / "nativo"
    readme = (native / "lettore" / "README.md").read_text(encoding="utf-8")
    for name in ("grillo_lettore.exe", "grillo_lettore_prova.exe"):
        found = re.search(rf"\| `{re.escape(name)}` \| `([0-9a-f]{{64}})` \|", readme)
        assert found and found.group(1) == hashlib.sha256((native / name).read_bytes()).hexdigest(), name


def test_apply_start_file_drops_the_inherited_variables_first():
    """GRILLO_ variables of the user's own environment (HKCU\\Environment, which AppInfo does pass on) never count
    when the core came through the launcher: only the start file's, also when it is refused."""
    environ = {"GRILLO_CHANNEL": "di|altri", "GRILLO_MUTE": "1", "GRILLO_SETTINGS": "x", "PATH": "p"}
    assert core_launch.apply_start_file("x", environ, lambda name: {"GRILLO_CHANNEL": "a|b"}) is None
    assert environ == {"GRILLO_CHANNEL": "a|b", "GRILLO_SETTINGS": "x", "PATH": "p"}

    def refused(name):
        raise core_launch.StartFileError("missing")

    environ = {"GRILLO_CHANNEL": "di|altri", "GRILLO_LANGUAGE": "it"}
    assert core_launch.apply_start_file("x", environ, refused) == "missing" and environ == {}


@pytest.mark.parametrize("code", [core_launch.EXIT_NO_CHANNEL, 120, 122, 1])
def test_the_supervisor_removes_the_start_file_when_the_launcher_ends(make, monkeypatch, code):
    """The launcher died before the core read its file (120-123), or the core stopped: the key does not stay there."""
    removed = []
    monkeypatch.setattr(core_launch, "remove_start_file", lambda name, local=None: removed.append(name))
    s, hub, launches = make(all_users=True)
    s.start("nucleo")
    s.children["nucleo"].process.start_file = "0f0e0d0c-0b0a-4908-8706-050403020100"
    s.children["nucleo"].process.returncode = code
    s._look()
    assert removed == ["0f0e0d0c-0b0a-4908-8706-050403020100"]
    s._look()
    assert len(removed) == 1                           # once


def test_elevated_grillo_starts_the_core_without_the_launcher(make, monkeypatch, caplog):
    """An elevated Grillo (full token, or an administrator without UAC) reads the apps started as administrator
    anyway: no uiAccess launcher, no start file, the core with Popen; the log says which way it went."""
    s, hub, launches = make(all_users=True)
    monkeypatch.setattr(core_launch, "token_kind", lambda: "elevated")
    monkeypatch.setattr(core_launch, "write_start_file", lambda *a, **k: pytest.fail("no start file"))
    with caplog.at_level("INFO", logger="grillo.supervisor"):
        s.start("nucleo")
    assert launches.kinds() == ["popen"] and not s.children["nucleo"].with_launcher
    assert "GRILLO_CHANNEL" in launches.calls[0][3]          # the channel key in its environment, as per-user
    assert "elevated" in caplog.text and "without the uiAccess launcher" in caplog.text
    s._message("nucleo", {"t": "pronto", "ui_access": False}, b"")
    assert not s.ui_access_failed and hub.said(_(FALLBACK)) == []
    assert {r["chi"]: r for r in s.state()}["nucleo"]["ui_access"] == "yes"


def test_standard_account_starts_the_core_without_the_launcher(make, monkeypatch, caplog):
    """A standard account (or a token that cannot be read) on an all-users install: uiAccess would be medium + 16,
    not enough for the apps started with an administrator's credentials, and COM at that level was never checked.
    The core starts as in a per-user install, with no fallback phrase."""
    s, hub, launches = make(all_users=True)
    monkeypatch.setattr(core_launch, "token_kind", lambda: "standard")
    monkeypatch.setattr(core_launch, "write_start_file", lambda *a, **k: pytest.fail("no start file"))
    with caplog.at_level("INFO", logger="grillo.supervisor"):
        s.start("nucleo")
    assert launches.kinds() == ["popen"] and not s.children["nucleo"].with_launcher
    assert "GRILLO_CHANNEL" in launches.calls[0][3]
    assert "standard account" in caplog.text and "without the uiAccess launcher" in caplog.text
    s._message("nucleo", {"t": "pronto", "ui_access": False}, b"")
    assert not s.ui_access_failed and hub.said(_(FALLBACK)) == []
    assert {r["chi"]: r for r in s.state()}["nucleo"]["ui_access"] == "standard"


@pytest.mark.parametrize("kind, launcher", [("limited", True), ("elevated", False), ("standard", False)])
def test_only_a_split_administrator_token_uses_the_launcher(make, monkeypatch, kind, launcher):
    s, hub, launches = make(all_users=True)
    monkeypatch.setattr(core_launch, "token_kind", lambda: kind)
    s.start("nucleo")
    assert launches.kinds() == (["shell"] if launcher else ["popen"])


@pytest.mark.parametrize("elevation_type, admin, expected", [
    (3, True, "limited"), (2, True, "elevated"), (1, True, "elevated"), (1, False, "standard"),
    (None, True, "standard")])
def test_token_kind_reads_the_elevation_type(monkeypatch, elevation_type, admin, expected):
    """TokenElevationType: 3 Limited (split by UAC), 2 Full, 1 Default (an administrator only if IsUserAnAdmin: UAC off,
    the built-in Administrator; otherwise a standard account). A token that cannot be read is standard."""
    import ctypes

    class Advapi:
        @staticmethod
        def OpenProcessToken(process, access, token):
            return 1

        @staticmethod
        def GetTokenInformation(token, info_class, out, size, needed):
            if elevation_type is None:
                return 0
            ctypes.cast(out, ctypes.POINTER(ctypes.c_uint32))[0] = elevation_type
            return 1

    monkeypatch.setattr(core_launch.sys, "platform", "win32")
    monkeypatch.setattr(core_launch, "_advapi32", Advapi, raising=False)
    monkeypatch.setattr(core_launch, "_kernel32", type("K", (), {"GetCurrentProcess": staticmethod(lambda: 0),
                                                                  "CloseHandle": staticmethod(lambda h: 1)}),
                        raising=False)
    monkeypatch.setattr(core_launch, "_shell32", type("S", (), {"IsUserAnAdmin": staticmethod(lambda: admin)}),
                        raising=False)
    monkeypatch.setattr(core_launch, "_TOKEN_QUERY", 8, raising=False)
    assert core_launch.token_kind() == expected


def test_the_log_says_the_core_uses_the_launcher(make, caplog):
    s, hub, launches = make(all_users=True)
    with caplog.at_level("INFO", logger="grillo.supervisor"):
        s.start("nucleo")
    assert launches.kinds() == ["shell"] and "with the uiAccess launcher" in caplog.text


# --- the assistant's "occupato" --------------------------------------------------------------------------------

@pytest.mark.parametrize("how", ["scollegato", "collegato", "stopped"])
def test_the_assistant_busy_flag_does_not_outlive_it(make, how):
    """An assistant that ends (or a new one that connects) is not working: an "occupato" true of the old one, sent
    with a conversation open, must not hold back updates and model loads for ever."""
    s, hub, launches = make(processes=("nucleo", "assistente"))
    s.start("assistente")
    s._message("assistente", {"t": "occupato", "v": True}, b"")
    assert s.busy
    if how == "stopped":
        s.children["assistente"].process.returncode = 1
        s._look()
    else:
        s._message("assistente", {"t": how}, b"")
    assert s.busy is False
