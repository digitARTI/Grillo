# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The supervisor on the Mac: one Grillo at a time, the children started in order and restarted, SIGUSR1 for the
settings, the voice when the reader is not there. The children are small fake scripts that link to the channel; no
real Grillo starts and nothing speaks."""

import logging
import os
import signal
import subprocess
import sys
import threading
import time
import types

import pytest

from grillo import instance, supervisor
from grillo.i18n import _
from grillo.mac import app_install, safety

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the Mac's supervisor: not on Windows")

# A fake child: links to the channel, writes what happens to the file in $FAKE_LOG, and acts by its mode.
FAKE = r"""
import os, sys, threading, time
from grillo import channel

who, mode, path = sys.argv[1:4]

def note(text):
    with open(path, "a") as f:
        f.write(f"{who} {text}\n")

note("start")
if mode == "crash":
    sys.exit(3)
if mode.startswith("early:"):
    # "early:<guardian's seconds>": the first start falls before linking, after starting its guardian (as a core
    # that falls while its voice loads), which is never reported with "pronto".
    with open(path) as f:
        first = f.read().splitlines().count("nucleo start") == 1
    if first:
        import subprocess
        guard = subprocess.Popen(
            [sys.executable, "-c", "import sys, time; time.sleep(float(sys.argv[1])); "
             "open(sys.argv[2], 'a').write('guardian end\\n')", mode.split(":")[1], path,
             "-m", "grillo.mac.guardian", "--pid", str(os.getpid())], start_new_session=True)
        note(f"guardian {guard.pid}")
        time.sleep(0.3)
        note("fall")
        os._exit(3)
done = threading.Event()

def on_message(msg, data):
    t = msg.get("t")
    if t == "esci" and not mode.startswith("stubborn:"):  # a stubborn core must be killed
        done.set()
    elif t == "apri":
        note("apri " + msg.get("cosa", ""))
        if mode == "quit_on_open":
            link.send({"t": "esci", "a": "supervisore"})

link = channel.Link(who, on_message)
if who == "nucleo":
    note("env " + os.environ.get("GRILLO_VOICEOVER_AT_START", "-") + " " + os.environ.get("GRILLO_HANDED_OVER", "-"))
    note("restarted" if os.environ.get("GRILLO_RESTARTED") else "first")
    time.sleep(0.5)
    note("ready")
    # "fall:<falls>:<guardian's seconds>:<handed over>": the first <falls> starts fall after "pronto", each leaving
    # behind a guardian that lives that long. "stubborn:<guardian's seconds>": the first start does not close on
    # "esci" (it is killed) and has a guardian that lives that long.
    if mode.startswith("stubborn:"):
        with open(path) as f:
            first = f.read().splitlines().count("nucleo start") == 1
        if first:
            import subprocess
            guard = subprocess.Popen(
                [sys.executable, "-c", "import sys, time; time.sleep(float(sys.argv[1])); "
                 "open(sys.argv[2], 'a').write('guardian end\\n')", mode.split(":")[1], path], start_new_session=True)
            note(f"guardian {guard.pid}")
            link.send({"t": "pronto", "a": "supervisore", "guardiano": guard.pid})
            time.sleep(60)
    if mode.startswith("fall:"):
        falls, guard_for, handed = mode.split(":")[1:]
        with open(path) as f:
            starts = f.read().splitlines().count("nucleo start")
        if starts <= int(falls):
            import subprocess
            guard = subprocess.Popen(
                [sys.executable, "-c", "import sys, time; time.sleep(float(sys.argv[1])); "
                 "open(sys.argv[2], 'a').write('guardian end\\n')", guard_for, path], start_new_session=True)
            note(f"guardian {guard.pid}")
            link.send({"t": "pronto", "a": "supervisore", "guardiano": guard.pid})
            if handed == "1":
                link.send({"t": "consegnato", "a": "supervisore", "v": True})
            time.sleep(0.3)
            note("fall")
            os._exit(3)
    if mode != "silent":  # "silent": a reader that is never ready
        link.send({"t": "pronto", "a": "supervisore"})
        if mode != "no_greeting":
            time.sleep(1.0)  # the greeting being said
            note("greeted")
            link.send({"t": "salutato", "a": "supervisore"})
if done.wait(30):
    note("end")  # it was asked to close, not killed
link.close()
"""


@pytest.fixture
def log_file(tmp_path):
    return tmp_path / "fake.log"


@pytest.fixture
def make(monkeypatch, log_file, tmp_path):
    """Supervisor(processes, modes): modes says how each fake child behaves ("good" by default)."""
    monkeypatch.setenv("APPDATA", str(tmp_path))   # where the lock is
    made: list[supervisor.Supervisor] = []

    def build(processes, modes=None):
        modes = modes or {}
        s = supervisor.Supervisor(processes=processes)
        monkeypatch.setattr(s, "_command", lambda who: [sys.executable, "-c", FAKE, who, modes.get(who, "good"),
                                                        str(log_file)])
        monkeypatch.setattr(supervisor, "CORE_WAIT", 10.0)
        spoken: list[str] = []
        monkeypatch.setattr(s, "_say_without_core", spoken.append)
        s.spoken = spoken
        s.voiceover_on = [True]  # what the fake safety.voiceover_running() says: nothing real is asked
        monkeypatch.setattr(safety, "voiceover_running", lambda: s.voiceover_on[0])
        s.voiceover_calls = []  # what the fake safety.voiceover() was asked
        monkeypatch.setattr(safety, "voiceover", s.voiceover_calls.append)
        made.append(s)
        return s

    yield build
    for s in made:
        s.exit.set()
        for f in s.children.values():
            if f.process is not None and f.process.poll() is None:
                f.process.kill()
                f.process.wait(5)
        s.hub.close()
    for line in lines(log_file):  # the fake guardians left behind by the cores that fell
        if line.startswith("nucleo guardian "):
            try:
                os.kill(int(line.split()[-1]), signal.SIGKILL)
            except ProcessLookupError:
                pass


def lines(path) -> list[str]:
    return path.read_text().splitlines() if path.exists() else []


def wait_for(condition, timeout=15.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.05)
    return False


def run_in_thread(s):
    result = []
    t = threading.Thread(target=lambda: result.append(s.run()), daemon=True)
    t.start()
    return t, result


def test_second_lock_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))   # where the lock is
    assert instance.holder() == 0
    first = instance.lock()
    try:
        assert first is not None
        assert instance.lock() is None
        assert instance.holder() == os.getpid()
    finally:
        first.close()
    assert instance.holder() == 0
    second = instance.lock()
    assert second is not None
    second.close()


def test_holder_sees_the_lock_of_another_process(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))   # where the lock is
    code = ("import sys; from grillo import instance; import os; os.environ['APPDATA'] = sys.argv[1];"
            " f = instance.lock(); print('locked', flush=True); sys.stdin.readline()")
    p = subprocess.Popen([sys.executable, "-c", code, str(tmp_path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         text=True)
    try:
        assert p.stdout.readline().strip() == "locked"
        assert instance.holder() == p.pid
        assert instance.lock() is None
    finally:
        p.stdin.write("\n")
        p.stdin.close()
        p.wait(10)
    assert instance.holder() == 0


def test_core_starts_first_then_the_others(make, log_file):
    s = make(["nucleo", "interfaccia", "assistente"])
    t, _result = run_in_thread(s)
    assert wait_for(lambda: {"interfaccia start", "assistente start"} <= set(lines(log_file)))
    order = lines(log_file)
    assert order[0] == "nucleo start"
    assert order.index("nucleo ready") < order.index("interfaccia start")
    assert order.index("nucleo ready") < order.index("assistente start")
    s.exit.set()
    t.join(20)
    assert not t.is_alive()


def test_fallen_child_restarts_then_gives_up(make, log_file):
    s = make(["interfaccia"], {"interfaccia": "crash"})
    t, _result = run_in_thread(s)
    f = s.children["interfaccia"]
    assert wait_for(lambda: f.give_up, 30)
    assert len(f.starts) == supervisor.RESTARTS + 1
    assert lines(log_file).count("interfaccia start") == supervisor.RESTARTS + 1
    assert _("{who} keeps closing: I am not restarting it any more. "
             "Look at the diagnostics in the Grillo menu.").format(who=_("The interface")) in s.spoken
    s.exit.set()
    t.join(20)
    assert not t.is_alive()


def test_a_report_saved_while_closing_is_said_at_the_start(make, monkeypatch):
    monkeypatch.setattr(supervisor.reporting, "saved_while_closing", lambda: "The report is there")
    s = make(["interfaccia"])
    t, _result = run_in_thread(s)
    assert wait_for(lambda: "The report is there" in s.spoken)
    s.exit.set()
    t.join(20)


def test_close_stops_children_and_removes_socket(make, log_file):
    s = make(["nucleo", "interfaccia"])
    t, result = run_in_thread(s)
    assert wait_for(lambda: "interfaccia start" in lines(log_file))
    assert wait_for(lambda: all(f.connected for f in s.children.values()))
    address = s.hub.address
    processes = [f.process for f in s.children.values()]
    assert os.path.exists(address)
    s.exit.set()
    t.join(20)
    assert result == [0]
    assert all(p.poll() is not None for p in processes)
    assert not os.path.exists(address)
    assert not os.path.exists(os.path.dirname(address))


def test_sigusr1_opens_settings(make, log_file):
    s = make(["nucleo", "interfaccia"], {"interfaccia": "quit_on_open"})
    before = signal.getsignal(signal.SIGUSR1)
    # run() in the main thread: that is where a signal handler can be installed
    killer = threading.Timer(60, s.exit.set)
    killer.start()

    def poke():
        if wait_for(lambda: s.children["interfaccia"].connected and "interfaccia start" in lines(log_file)):
            os.kill(os.getpid(), signal.SIGUSR1)

    threading.Thread(target=poke, daemon=True).start()
    try:
        assert s.run() == 0
    finally:
        killer.cancel()
    assert "interfaccia apri impostazioni" in lines(log_file)
    assert signal.getsignal(signal.SIGUSR1) == before


def test_no_windows_calls_on_mac(make, log_file, monkeypatch):
    errors = []
    monkeypatch.setattr(threading, "excepthook", lambda a: errors.append(a.exc_value))
    s = make(["nucleo", "interfaccia"])
    t, _result = run_in_thread(s)
    assert wait_for(lambda: s.core_ready.is_set() and "interfaccia start" in lines(log_file))
    time.sleep(1.0)  # the threads started by run() get their turn
    s.exit.set()
    t.join(20)
    assert not t.is_alive()
    assert errors == []
    assert s._tell_windows() is None


def test_console_refused_while_whole_grillo_runs(tmp_path, monkeypatch, capsys):
    from grillo import __main__ as entry

    monkeypatch.setenv("APPDATA", str(tmp_path))   # where the lock is
    monkeypatch.setattr(entry, "logs_dir", lambda: tmp_path / "logs")
    monkeypatch.setattr(entry, "_assistant_modules", lambda: None)
    monkeypatch.setattr(sys, "argv", ["grillo", "--console"])
    root = logging.getLogger()
    handlers, threading_hook = list(root.handlers), threading.excepthook
    held = instance.lock()
    try:
        entry.main()
    finally:
        held.close()
        for h in list(root.handlers):
            if h not in handlers:
                root.removeHandler(h)
                h.close()
        threading.excepthook = threading_hook
    assert _("Grillo is already open.") in capsys.readouterr().out


def test_ctrl_c_during_start_closes_all(make, log_file, monkeypatch):
    s = make(["nucleo", "interfaccia", "assistente"])

    def interrupted(deadline):
        assert wait_for(lambda: "nucleo start" in lines(log_file))
        raise KeyboardInterrupt

    monkeypatch.setattr(s, "_wait_for_core", interrupted)
    assert s.run() == 0
    assert all(f.process is None or f.process.poll() is not None for f in s.children.values())
    assert not os.path.exists(s.hub.address)
    assert "assistente start" not in lines(log_file)


def test_say_without_core_uses_the_voice_of_the_language(monkeypatch, capsys):
    from grillo import languages
    class Voice:
        def __init__(self, name, language):
            self._name, self._language = name, language

        def name(self):
            return self._name

        def language(self):
            return self._language

        def identifier(self):
            return "com.apple.voice." + self._name

        def quality(self):
            return 1

    voices = [Voice("Alice", "it-IT"), Voice("Samantha", "en-US")]
    fake = types.SimpleNamespace(AVSpeechSynthesisVoice=types.SimpleNamespace(speechVoices=lambda: voices))
    monkeypatch.setitem(sys.modules, "AVFoundation", fake)
    monkeypatch.setattr(languages, "profile", lambda: types.SimpleNamespace(code="it"))
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: started.append((cmd, kw)))
    s = supervisor.Supervisor(processes=[])
    try:
        s._say_without_core("Ciao")
        assert started[0][0] == ["say", "-v", "Alice", "Ciao"]
        assert "Ciao" in capsys.readouterr().out
        voices[:] = [Voice("Samantha", "en-US")]
        s._say_without_core("Hello")
        assert started[1][0] == ["say", "Hello"]
        s._say_without_core("Grillo 0.2.19 è disponibile.")  # a voice can take 0.2 for a date
        assert started[2][0] == ["say", "Grillo zero punto 2 punto 19 è disponibile."]
        assert "Grillo 0.2.19 è disponibile." in capsys.readouterr().out
    finally:
        s.hub.close()


def test_say_without_core_is_written_at_once(monkeypatch):
    """Live test 18/12: the supervisor ends with os._exit, so a text printed without flush was lost when the
    Terminal's output went to a file."""
    import builtins

    printed = []
    monkeypatch.setattr(builtins, "print", lambda *a, **k: printed.append(k))
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: None)
    s = supervisor.Supervisor(processes=[])
    try:
        s._say_without_core("Ciao")
        assert printed and printed[0].get("flush") is True
    finally:
        s.hub.close()


def test_say_goes_without_core_only_when_the_core_is_not_ready(monkeypatch):
    s = supervisor.Supervisor(processes=["nucleo"])
    try:
        spoken = []
        monkeypatch.setattr(s, "_say_without_core", spoken.append)
        s._say("one")
        assert spoken == ["one"]
        s.core_ready.set()
        s._say("two")
        assert spoken == ["one"]
        s.children["nucleo"].give_up = True
        s._say("three")
        assert spoken == ["one", "three"]
    finally:
        s.hub.close()


def test_say_is_heard_once_core_or_system_voice(monkeypatch):
    """A core linked but not ready yet may speak it too: with the system's voice, it would be heard twice."""
    s = supervisor.Supervisor(processes=["nucleo"])
    try:
        spoken, sent = [], []
        monkeypatch.setattr(s, "_say_without_core", spoken.append)
        monkeypatch.setattr(s.hub, "send", lambda who, msg: sent.append((who, msg.get("t"))) or True)
        s._say("one")
        assert spoken == ["one"] and sent == [("interfaccia", "avviso")]
        sent.clear()
        s.core_ready.set()
        s._say("two")
        assert spoken == ["one"] and sent == [("nucleo", "parla"), ("interfaccia", "avviso")]
        sent.clear()
        s.children["nucleo"].give_up = True
        s._say("three")
        assert spoken == ["one", "three"] and sent == [("interfaccia", "avviso")]
    finally:
        s.hub.close()


class _Running:
    """A child process that closes as soon as it is asked."""
    pid = 4242

    def __init__(self):
        self.code = None

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        self.code = 0
        return 0

    def kill(self):
        self.code = -9


def test_a_restart_tells_the_core_it_is_a_restart_and_a_stop_does_not(monkeypatch):
    """The core closed to start again must not turn VoiceOver on nor say «Grillo closed»: it is told so."""
    s = supervisor.Supervisor(processes=["nucleo"])
    try:
        sent = []
        monkeypatch.setattr(s.hub, "send", lambda who, msg: sent.append((who, msg)) or True)
        monkeypatch.setattr(s, "_start_when_gone", lambda f, restarting: None)
        monkeypatch.setattr(s, "_tell_windows_soon", lambda who: None)
        f = s.children["nucleo"]
        f.process = _Running()
        s.restart("nucleo")
        assert sent == [("nucleo", {"t": "esci", "riavvio": True})]
        sent.clear()
        f.process = _Running()
        s.stop("nucleo")
        assert sent[0] == ("nucleo", {"t": "esci"})
    finally:
        s.hub.close()


def test_settings_are_asked_of_the_running_grillo(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))   # where the lock is
    assert not supervisor.already_open()
    assert not supervisor.open_settings_in_grillo()
    got = threading.Event()
    before = signal.signal(signal.SIGUSR1, lambda number, frame: got.set())
    held = instance.lock(role="supervisor")
    try:
        assert supervisor.already_open()
        assert supervisor.open_settings_in_grillo()
        assert got.wait(5)
    finally:
        held.close()
        signal.signal(signal.SIGUSR1, before)


def test_settings_are_not_signalled_to_a_console_grillo(tmp_path, monkeypatch):
    """A console Grillo has no handler for SIGUSR1, which would end it: only a supervisor is signalled."""
    monkeypatch.setenv("APPDATA", str(tmp_path))   # where the lock is
    got = threading.Event()
    before = signal.signal(signal.SIGUSR1, lambda number, frame: got.set())
    held = instance.lock()   # no role: a console or overlay Grillo
    try:
        assert supervisor.already_open()
        assert not supervisor.open_settings_in_grillo()
        assert not got.wait(0.5)
    finally:
        held.close()
        signal.signal(signal.SIGUSR1, before)


def test_signal_before_the_interface_links_is_held_and_delivered(make, log_file):
    s = make(["nucleo", "interfaccia"], {"interfaccia": "quit_on_open"})
    supervisor._early_request.set()   # SIGUSR1 came while main() was still starting
    killer = threading.Timer(60, s.exit.set)
    killer.start()
    try:
        assert s.run() == 0
    finally:
        killer.cancel()
        supervisor._early_request.clear()
    assert "interfaccia apri impostazioni" in lines(log_file)
    assert not s._open_pending.is_set()


@pytest.mark.parametrize("app", [True, False])
def test_a_second_start_is_said_aloud_only_by_the_mac_app(tmp_path, monkeypatch, capsys, app):
    """Opened while Grillo is already on (from the source, or left on by a launcher that was killed): nobody reads
    what the app prints, so it is said with the system's voice, once. From the source the Terminal shows it."""
    from grillo.mac import app_install

    monkeypatch.setenv("APPDATA", str(tmp_path))   # where the lock is
    monkeypatch.setattr(app_install, "is_app", lambda root=None: app)
    spoken: list[str] = []
    monkeypatch.setattr(supervisor, "say_without_core", spoken.append)   # nothing is really said
    held = instance.lock(role="supervisor")
    before = signal.getsignal(signal.SIGUSR1)
    try:
        assert supervisor.main() == 0
    finally:
        held.close()
        supervisor._mutex = None
    assert signal.getsignal(signal.SIGUSR1) == before
    sentence = _("Grillo is already open.")
    assert spoken == ([sentence] if app else [])
    assert (sentence in capsys.readouterr().out) is not app   # say_without_core prints it itself


def test_main_installs_the_handler_right_after_the_lock(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))   # where the lock is
    before = signal.getsignal(signal.SIGUSR1)
    seen = []

    def stop(settings_):
        seen.append(signal.getsignal(signal.SIGUSR1))
        os.kill(os.getpid(), signal.SIGUSR1)   # the request arrives during the start
        raise SystemExit

    monkeypatch.setattr(supervisor.first_run, "prepare", stop)
    monkeypatch.setattr("grillo.__main__.mac_permissions", lambda reader=False: None)
    supervisor._early_request.clear()
    try:
        with pytest.raises(SystemExit):
            supervisor.main()
        assert seen[0] != before and supervisor._early_request.wait(2)
        assert instance.holder_role()[1] == "supervisor"
    finally:
        supervisor._early_request.clear()
        signal.signal(signal.SIGUSR1, before)
        supervisor._mutex.close()
        supervisor._mutex = None


# --- VoiceOver across a fall of the core (the guardian of the core that fell puts it back on) -----------------------

def starts_after_guardian(log) -> bool:
    """Every core started after the first came after the guardian of the one that fell had ended."""
    order = lines(log)
    starts = [i for i, line in enumerate(order) if line == "nucleo start"]
    return all("guardian end" in order[a:b] for a, b in zip(starts, starts[1:]))


def test_restart_waits_for_the_old_guardian(make, log_file):
    s = make(["nucleo"], {"nucleo": "fall:1:1:0"})
    t, _result = run_in_thread(s)
    assert wait_for(lambda: lines(log_file).count("nucleo ready") == 2, 20)
    order = lines(log_file)
    assert order.index("guardian end") < len(order) - 1 - order[::-1].index("nucleo start")
    assert starts_after_guardian(log_file)
    s.exit.set()
    t.join(20)
    assert not t.is_alive()


def test_restart_waits_for_voiceover_to_be_back(make, log_file, monkeypatch):
    s = make(["nucleo"], {"nucleo": "fall:1:0:0"})
    s.voiceover_on[0] = False  # the guardian has ended, VoiceOver is still starting
    t, _result = run_in_thread(s)
    assert wait_for(lambda: "nucleo fall" in lines(log_file))
    time.sleep(1.5)
    assert lines(log_file).count("nucleo start") == 1
    s.voiceover_on[0] = True
    assert wait_for(lambda: lines(log_file).count("nucleo start") == 2, 5)
    s.exit.set()
    t.join(20)
    assert not t.is_alive()


def test_restart_does_not_wait_forever(make, log_file, monkeypatch):
    monkeypatch.setattr(supervisor, "GUARDIAN_WAIT", 1.5)
    s = make(["nucleo"], {"nucleo": "fall:1:30:0"})  # a guardian that does not end
    t, _result = run_in_thread(s)
    assert wait_for(lambda: "nucleo fall" in lines(log_file))
    fell = time.monotonic()
    assert wait_for(lambda: lines(log_file).count("nucleo start") == 2, 10)
    assert 1.0 < time.monotonic() - fell < 5.0
    assert "guardian end" not in lines(log_file)
    s.exit.set()
    t.join(20)
    assert not t.is_alive()


def test_two_falls_in_a_row(make, log_file, monkeypatch):
    s = make(["nucleo"], {"nucleo": "fall:2:1:0"})
    together = []
    start = s.start

    def checked(who, restarting=False):
        f = s.children[who]
        together.append(f.process is not None and f.process.poll() is None)  # the one before is still alive
        start(who, restarting)

    monkeypatch.setattr(s, "start", checked)
    t, _result = run_in_thread(s)
    assert wait_for(lambda: lines(log_file).count("nucleo ready") == 3, 30)
    assert lines(log_file).count("guardian end") == 2 and starts_after_guardian(log_file)
    assert together == [False, False, False]
    s.exit.set()
    t.join(20)
    assert not t.is_alive()


def test_handover_travels_to_the_new_core(make, log_file):
    s = make(["nucleo"], {"nucleo": "fall:1:0:1"})
    s.voiceover_on[0] = False  # off when Grillo started
    t, _result = run_in_thread(s)
    assert wait_for(lambda: "nucleo fall" in lines(log_file))
    s.voiceover_on[0] = True  # the guardian has turned it on
    assert wait_for(lambda: lines(log_file).count("nucleo ready") == 2, 20)
    envs = [line for line in lines(log_file) if line.startswith("nucleo env")]
    assert envs == ["nucleo env 0 -", "nucleo env 0 1"]  # the state of the start does not change with a fall
    s.exit.set()
    t.join(20)
    assert not t.is_alive()


def test_a_supervisor_built_without_init_still_closes_and_looks(monkeypatch):
    """The Windows tests build one with object.__new__ and set only what they use: close() and _look() must not
    need what __init__ makes for the Mac."""
    from types import SimpleNamespace

    s = object.__new__(supervisor.Supervisor)
    s.exit = threading.Event()
    s._round_at = time.monotonic()
    s.hub = SimpleNamespace(to_all=lambda msg: None, send=lambda who, msg: True, close=lambda: None)
    s._secure_lock, s.secure_notified = threading.Lock(), False
    s.children = {}
    s._look()
    s.close()
    assert s.exit.is_set()
    # and with a hub that only has what the touchpad test gives it
    s2 = object.__new__(supervisor.Supervisor)
    s2.exit, s2._secure_lock, s2.secure_notified, s2.children = threading.Event(), threading.Lock(), False, {}
    s2.hub = SimpleNamespace(to_all=lambda msg: None)
    monkeypatch.setattr(supervisor.sys, "platform", "win32")
    monkeypatch.setattr(supervisor, "reset_touchpad", lambda: None)
    s2.close()


def test_a_restart_that_kills_the_core_waits_for_its_guardian(make, log_file, monkeypatch):
    """A deliberate restart whose old core had to be killed: its guardian puts Caps Lock and VoiceOver back, and the
    new core starts only after that. Only the guardian is waited for: after a clean exit VoiceOver may stay off."""
    monkeypatch.setattr(supervisor, "GUARDIAN_WAIT", 10.0)
    s = make(["nucleo"], {"nucleo": "stubborn:5"})
    s.voiceover_on[0] = False
    t, _result = run_in_thread(s)
    assert wait_for(lambda: s.children["nucleo"].guardian_pid != 0)
    asked = time.monotonic()
    threading.Thread(target=s.restart, args=("nucleo",), daemon=True).start()
    assert wait_for(lambda: lines(log_file).count("nucleo start") == 2, 15)
    took = time.monotonic() - asked
    assert starts_after_guardian(log_file)
    assert took < 8.0  # the guardian ends about 5 s after it started; VoiceOver (off) is not waited for
    s.exit.set()
    t.join(20)
    assert not t.is_alive()


def test_a_core_fallen_before_pronto_restarts_at_once(make, log_file, monkeypatch):
    """No guardian was reported, VoiceOver is off: nobody will turn it on, there is nothing to wait for."""
    monkeypatch.setattr(supervisor, "GUARDIAN_WAIT", 10.0)
    s = make(["nucleo"], {"nucleo": "crash"})
    s.voiceover_on[0] = False
    t, _result = run_in_thread(s)
    assert wait_for(lambda: lines(log_file).count("nucleo start") >= 2, 4)
    s.exit.set()
    t.join(20)
    assert not t.is_alive()


def test_a_core_fallen_before_pronto_waits_for_the_guardian_it_had_started(make, log_file, monkeypatch):
    """The guardian starts long before "pronto": a core fallen in between left one, found by its command line."""
    monkeypatch.setattr(supervisor, "GUARDIAN_WAIT", 10.0)
    s = make(["nucleo"], {"nucleo": "early:2"})
    t, _result = run_in_thread(s)
    assert wait_for(lambda: lines(log_file).count("nucleo start") == 2, 15)
    assert starts_after_guardian(log_file)
    s.exit.set()
    t.join(20)
    assert not t.is_alive()


@pytest.mark.parametrize("running, asked", [(False, [True]), (True, [])])
def test_giving_up_on_the_core_turns_voiceover_on(make, log_file, monkeypatch, running, asked):
    """A core that keeps falling before its guardian starts leaves nobody to turn VoiceOver on: the Mac must never be
    left silent, whatever the state of the start."""
    monkeypatch.setattr(supervisor, "GUARDIAN_WAIT", 0.5)
    s = make(["nucleo"], {"nucleo": "crash"})
    s.voiceover_on[0] = running
    t, _result = run_in_thread(s)
    assert wait_for(lambda: s.children["nucleo"].give_up, 30)
    assert wait_for(lambda: s.voiceover_calls == asked, 5)
    time.sleep(0.3)
    assert s.voiceover_calls == asked
    s.exit.set()
    t.join(20)
    assert not t.is_alive()


def test_voiceover_at_start_is_measured_once_even_if_it_fails(monkeypatch):
    """A failed look is final: looked at again after a fall it would see the guardian's VoiceOver as the start's."""
    asked = []

    def running():
        asked.append(1)
        if len(asked) == 1:
            raise RuntimeError("no answer")
        return True

    monkeypatch.setattr(safety, "voiceover_running", running)
    monkeypatch.setattr(supervisor.unexpected, "note", lambda *a, **k: None)
    s = supervisor.Supervisor(processes=[])
    try:
        f = supervisor.Child("nucleo")
        assert "GRILLO_VOICEOVER_AT_START" not in s._voiceover_environment(f)
        assert "GRILLO_VOICEOVER_AT_START" not in s._voiceover_environment(f)
        assert len(asked) == 1
    finally:
        s.hub.close()


# --- Grillo installed as an app: the restart is an exit code, and the updates' loop runs -----------------------------

class _NoProcess:
    def __init__(self, *a, **k):
        raise AssertionError("no process may be started")


@pytest.fixture
def as_app(monkeypatch):
    from grillo.mac import app_install

    monkeypatch.setattr(app_install, "is_app", lambda root=None: True)
    return app_install


def test_in_the_app_relaunch_starts_nothing_and_run_ends_with_the_restart_code(make, as_app, monkeypatch):
    s = make([])
    monkeypatch.setattr(supervisor.subprocess, "Popen", _NoProcess)
    looped = []

    def loop():   # the updater, after an update: it asks for the restart
        looped.append(threading.current_thread().name)
        s.relaunch()

    monkeypatch.setattr(s.updater, "loop", loop)
    t, result = run_in_thread(s)
    t.join(10)
    assert result == [as_app.RESTART] == [75]
    assert looped == ["aggiornamenti"] and s.exit.is_set()


def test_in_the_app_a_normal_close_is_still_zero(make, as_app, monkeypatch):
    s = make([])
    started = threading.Event()
    monkeypatch.setattr(s.updater, "loop", started.set)
    t, result = run_in_thread(s)
    assert started.wait(10)
    s.exit.set()
    t.join(10)
    assert result == [0]


def test_from_the_source_the_updates_loop_does_not_run_and_the_close_is_zero(make, monkeypatch):
    from grillo.mac import app_install

    monkeypatch.setattr(app_install, "is_app", lambda root=None: False)
    s = make([])
    looped = []
    monkeypatch.setattr(s.updater, "loop", lambda: looped.append(1))
    monkeypatch.setattr(s, "_start_models", s.exit.set)   # called right after the place where the loop would start
    assert s.run() == 0 and looped == []


def test_from_the_source_relaunch_still_starts_a_process(make, monkeypatch):
    from grillo.mac import app_install

    monkeypatch.setattr(app_install, "is_app", lambda root=None: False)
    s = make([])
    started = []
    monkeypatch.setattr(supervisor.subprocess, "DETACHED_PROCESS", 8, raising=False)   # Windows's own
    monkeypatch.setattr(supervisor.subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200, raising=False)
    monkeypatch.setattr(supervisor.subprocess, "Popen", lambda command, **k: started.append((command, k)))
    s.relaunch()
    (command, options), = started
    assert command[-4:] == ["-m", "avvio", "--dopo", str(os.getpid())] and options["creationflags"] == 0x208
    assert s.exit.is_set() and s.exit_code == 0


def test_in_the_app_main_returns_the_restart_code(make, as_app, monkeypatch):
    """supervisor.main() gives run()'s code, and grillo/__main__.py ends the process with it (_end)."""
    s = make([])
    monkeypatch.setattr(s.updater, "loop", s.relaunch)
    monkeypatch.setattr(supervisor, "Supervisor", lambda download_asked=False, permissions_missing=None: s)
    monkeypatch.setattr(supervisor.first_run, "prepare", lambda settings_: False)
    monkeypatch.setattr("grillo.__main__.mac_permissions", lambda reader=False: None)
    before = signal.getsignal(signal.SIGUSR1)
    give_up = threading.Timer(20, s.exit.set)   # a supervisor that never restarts must fail the test, not hang it
    give_up.daemon = True
    give_up.start()
    try:
        assert supervisor.main() == 75
    finally:
        give_up.cancel()
        supervisor._early_request.clear()
        signal.signal(signal.SIGUSR1, before)
        if supervisor._mutex is not None:
            supervisor._mutex.close()
            supervisor._mutex = None


def test_the_process_ends_with_the_code_the_supervisor_returns(tmp_path):
    """The real grillo/__main__.py in a process of its own, with a supervisor that only returns 75: the process ends
    with 75. Nothing of Grillo starts; the logs and the settings are in the test's folder."""
    code = ("import sys\nfrom pathlib import Path\nimport grillo.__main__ as entry\nfrom grillo import supervisor\n"
            "logs = Path(sys.argv[1])\nentry.logs_dir = lambda: logs\nsupervisor.main = lambda: 75\n"
            "sys.argv = ['grillo']\nentry.main()\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GRILLO_")}
    env.update(HOME=str(tmp_path), APPDATA=str(tmp_path), PROGRAMDATA=str(tmp_path / "machine"), GRILLO_LANGUAGE="en")
    root = os.path.dirname(os.path.dirname(os.path.abspath(supervisor.__file__)))
    r = subprocess.run([sys.executable, "-c", code, str(tmp_path / "logs")], cwd=root, env=env, capture_output=True,
                       text=True, timeout=120)
    assert r.returncode == 75, r.stderr[-2000:]
    assert (tmp_path / "logs" / "supervisor.log").exists()


def test_in_the_app_the_updater_gets_the_mac_install_and_only_the_voices_in_use(make, as_app):
    s = make([])
    assert s.updater.open_installer == s._open_mac_installer
    assert s.updater.wanted_voices == s._wanted_voices


def test_in_the_app_closing_for_good_is_not_the_restart_code(make, as_app, monkeypatch):
    """updater.fail(), when a restart already failed to put the old version back: the launcher must not start again."""
    s = make([])
    monkeypatch.setattr(supervisor.subprocess, "Popen", _NoProcess)
    assert s.updater.give_up == s._close_for_good
    monkeypatch.setattr(s.updater, "loop", s.updater.give_up)
    t, result = run_in_thread(s)
    t.join(10)
    assert result == [1] and s.exit.is_set()


def test_from_the_source_the_updater_cannot_close_for_good(make, monkeypatch):
    from grillo.mac import app_install

    monkeypatch.setattr(app_install, "is_app", lambda root=None: False)
    assert make([]).updater.give_up is None


def test_in_the_app_the_menus_way_back_goes_all_the_way_to_the_restart_code(make, as_app, monkeypatch, tmp_path):
    """"Go back to the previous version" from the Grillo menu: the interface's message marks the version, says so
    and ends with the code the launcher starts Grillo again on. avvio.py then puts the old one back."""
    from grillo import aggiorna, updater

    root = tmp_path / "root"
    (root / "grillo.vecchia").mkdir(parents=True)
    (root / "aggiornamenti").mkdir()
    monkeypatch.setattr(aggiorna, "_root", lambda: root)
    monkeypatch.setattr(updater, "RESTART_WAIT", 0)
    monkeypatch.setattr(supervisor.subprocess, "Popen", _NoProcess)
    s = make([])
    s._message("interfaccia", {"t": "torna_indietro"}, b"")
    assert s.exit.wait(10) and s.exit_code == as_app.RESTART
    assert aggiorna.marked_failed(root)
    assert any(_("I am going back to the previous version. I am restarting, I will be back in a few seconds.") == text
               for text in s.spoken)


def test_in_the_app_the_menus_update_item_asks_the_updater(make, as_app, monkeypatch):
    s = make([])
    asked = threading.Event()
    monkeypatch.setattr(s.updater, "request", asked.set)
    s._message("interfaccia", {"t": "aggiorna"}, b"")
    assert asked.wait(10)


@pytest.fixture
def late_sigterm_harmless():
    """A second SIGTERM that a loaded Mac delivers after run() has put the previous handler back must not end pytest:
    that handler is one that does nothing."""
    before = signal.signal(signal.SIGTERM, lambda number, frame: None)
    senders: list[threading.Thread] = []
    yield senders
    for sender in senders:  # nothing left to send once the previous handler is back
        sender.join(60)
    signal.signal(signal.SIGTERM, before)


def terminate_when_ready(s, log_file, senders, times=1):
    """SIGTERM to this process once the children are up, only while the supervisor's handler is there: without it the
    signal would end pytest."""
    before = signal.getsignal(signal.SIGTERM)
    sent: list[float] = []

    def send():
        if wait_for(lambda: s.core_ready.is_set() and s.children["interfaccia"].connected
                    and signal.getsignal(signal.SIGTERM) != before):
            for _ in range(times):
                sent.append(time.monotonic())
                os.kill(os.getpid(), signal.SIGTERM)
                time.sleep(0.1)
        else:
            s.exit.set()

    senders.append(threading.Thread(target=send, daemon=True))
    senders[-1].start()
    return sent


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
def test_sigterm_closes_grillo_like_the_exit_of_the_menu(make, log_file, tmp_path, late_sigterm_harmless):
    """The app's launcher forwards SIGTERM, and install-grillo.sh closes Grillo with it."""
    before = signal.getsignal(signal.SIGTERM)
    s = make(["nucleo", "interfaccia"])
    s.exit_code = app_install.RESTART  # even with a restart pending it must not ask to be started again
    sent = terminate_when_ready(s, log_file, late_sigterm_harmless, times=2)
    assert s.run() == 0
    assert sent and time.monotonic() - sent[0] < 10
    assert all(f.process is None or f.process.poll() is not None for f in s.children.values())
    assert {"nucleo end", "interfaccia end"} <= set(lines(log_file))  # asked with "esci", not killed
    assert signal.getsignal(signal.SIGTERM) == before


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
def test_sigterm_while_waiting_for_the_reader_closes_all(make, log_file, monkeypatch):
    s = make(["nucleo", "interfaccia"], {"nucleo": "silent"})
    before = signal.getsignal(signal.SIGTERM)

    def send():
        if wait_for(lambda: "nucleo start" in lines(log_file) and signal.getsignal(signal.SIGTERM) != before):
            os.kill(os.getpid(), signal.SIGTERM)
        else:
            s.exit.set()

    threading.Thread(target=send, daemon=True).start()
    t0 = time.monotonic()
    assert s.run() == 0
    assert time.monotonic() - t0 < supervisor.CORE_WAIT
    assert "interfaccia start" not in lines(log_file)


def test_sigterm_is_left_alone_off_the_mac(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    before = signal.getsignal(signal.SIGTERM)
    s = supervisor.Supervisor.__new__(supervisor.Supervisor)
    s._terminate_from_signal()
    assert signal.getsignal(signal.SIGTERM) == before


@pytest.fixture
def permissions_given(monkeypatch):
    """follow(looks): the supervisor's wait for the permissions finds what each look says, the last one for ever, a
    look every 0.1 s; no page of System Settings is opened. The pages asked for are in follow.opened."""
    from grillo.mac import permission_wait, permissions

    def follow(looks):
        looks = list(looks)
        monkeypatch.setattr(permission_wait, "probe",
                            lambda keys=True: looks.pop(0) if len(looks) > 1 else looks[0])

    follow.opened = []
    monkeypatch.setattr(permission_wait, "EVERY", 0.1)
    monkeypatch.setattr(permissions, "open_pane", follow.opened.append)
    return follow


def test_permissions_given_start_the_reader_again_and_then_open_the_guide(make, log_file, monkeypatch,
                                                                          permissions_given):
    monkeypatch.setattr(supervisor, "read", lambda key: False if key == "general.first_start_done" else None)
    permissions_given([["accessibility", "input"], ["input"], []])
    s = make(["nucleo", "interfaccia"])
    s.permissions_missing = ["accessibility", "input"]
    t, result = run_in_thread(s)
    assert wait_for(lambda: "interfaccia apri guida" in lines(log_file))
    seen = lines(log_file)
    assert seen.count("nucleo start") == 2 and seen.count("interfaccia start") == 1
    # The guide waits for the reader that has the permissions
    assert seen.index("interfaccia apri guida") > [i for i, x in enumerate(seen) if x == "nucleo ready"][1]
    # and until it has finished its greeting, which says how to go back to VoiceOver: a new window would cut it
    second = [i for i, x in enumerate(seen) if x == "nucleo start"][1]
    assert "nucleo greeted" in seen[second:seen.index("interfaccia apri guida")]
    # For the person it is the first start: the greeting and the words about VoiceOver are those of a first start
    assert [x for x in seen if x in ("nucleo first", "nucleo restarted")] == ["nucleo first"] * 2
    assert permissions_given.opened == ["input"]
    s.exit.set()
    t.join(10)


def test_a_permission_given_after_the_first_start_opens_no_guide(make, log_file, monkeypatch, permissions_given):
    monkeypatch.setattr(supervisor, "read", lambda key: True if key == "general.first_start_done" else None)
    permissions_given([["screen"], []])
    s = make(["nucleo", "interfaccia", "assistente"])
    s.permissions_missing = ["screen"]
    t, result = run_in_thread(s)
    assert wait_for(lambda: lines(log_file).count("nucleo ready") == 2
                    and lines(log_file).count("assistente start") == 2)
    time.sleep(0.5)
    assert "interfaccia apri guida" not in lines(log_file)
    # Screen recording alone: the reader had already said its greeting, and says it has restarted
    assert [x for x in lines(log_file) if x in ("nucleo first", "nucleo restarted")] == ["nucleo first",
                                                                                        "nucleo restarted"]
    s.exit.set()
    t.join(10)


def follow_now(s, monkeypatch, given=("accessibility", "input"), meanwhile=lambda: None):
    """_follow_permissions() on a supervisor whose children are running, with the permissions given after meanwhile()."""
    from grillo.mac import permission_wait

    def follow(*a, **k):
        meanwhile()
        return set(given)

    monkeypatch.setattr(permission_wait, "follow", follow)
    s.permissions_missing = list(given)
    s._follow_permissions()


@pytest.mark.parametrize("who, other", [("assistente", "nucleo"), ("nucleo", "assistente")])
def test_who_was_turned_off_does_not_start_again_with_the_permissions(make, log_file, monkeypatch, who, other):
    monkeypatch.setattr(supervisor, "read", lambda key: True)
    s = make(["nucleo", "interfaccia", "assistente"])
    t, result = run_in_thread(s)
    assert wait_for(lambda: s.children["assistente"].connected and "nucleo greeted" in lines(log_file))
    follow_now(s, monkeypatch, meanwhile=lambda: s.stop(who))
    assert wait_for(lambda: lines(log_file).count(f"{other} start") == 2)
    time.sleep(1)
    assert lines(log_file).count(f"{who} start") == 1
    assert s.children[who].process is None
    s.restart(who)   # turned on again by the person: it starts
    assert wait_for(lambda: lines(log_file).count(f"{who} start") == 2)
    s.exit.set()
    t.join(10)


def test_who_gave_up_without_the_permissions_starts_again_with_them(make, log_file, monkeypatch):
    monkeypatch.setattr(supervisor, "read", lambda key: True)
    s = make(["nucleo", "interfaccia", "assistente"], {"assistente": "crash"})
    t, result = run_in_thread(s)
    assert wait_for(lambda: s.children["assistente"].give_up)
    before = lines(log_file).count("assistente start")
    follow_now(s, monkeypatch)
    assert wait_for(lambda: lines(log_file).count("assistente start") > before)
    s.exit.set()
    t.join(10)


@pytest.mark.parametrize("at_start, now", [(False, True), (True, True), (True, False)])
def test_voiceover_turned_on_to_give_the_permissions_is_looked_at_again(make, log_file, monkeypatch, at_start, now):
    """Turned on after Grillo, to reach System Settings: the reader says it turns it off, and puts it back at the end.
    One that was on at the start still comes back at the end, even if a reader has turned it off meanwhile."""
    monkeypatch.setattr(supervisor, "read", lambda key: True)
    s = make(["nucleo", "interfaccia"])
    s.voiceover_on[0] = at_start
    t, result = run_in_thread(s)
    assert wait_for(lambda: "nucleo greeted" in lines(log_file))
    follow_now(s, monkeypatch, meanwhile=lambda: s.voiceover_on.__setitem__(0, now))
    assert wait_for(lambda: lines(log_file).count("nucleo start") == 2)
    assert wait_for(lambda: len([x for x in lines(log_file) if x.startswith("nucleo env")]) == 2)
    assert [x for x in lines(log_file) if x.startswith("nucleo env")] == [f"nucleo env {int(at_start)} -",
                                                                         "nucleo env 1 -"]
    s.exit.set()
    t.join(10)


def test_a_reader_that_falls_before_the_end_of_its_greeting_greets_again_as_the_first(make, log_file):
    """Its words about VoiceOver were not heard: the next one says them. After the greeting it says it restarted."""
    s = make(["nucleo"], {"nucleo": "fall:1:0.1:0"})
    t, result = run_in_thread(s)
    assert wait_for(lambda: "nucleo greeted" in lines(log_file) and s.greeted.is_set())
    kinds = lambda: [x for x in lines(log_file) if x in ("nucleo first", "nucleo restarted")]
    assert kinds() == ["nucleo first", "nucleo first"]
    s.children["nucleo"].process.kill()
    assert wait_for(lambda: len(kinds()) == 3)
    assert kinds()[-1] == "nucleo restarted"
    s.exit.set()
    t.join(10)


@pytest.mark.parametrize("given, reader_waits", [(("accessibility", "input"), False), (("screen",), True)])
def test_the_permissions_do_not_cut_an_answer(make, log_file, monkeypatch, given, reader_waits):
    """The assistant starts again when it has finished. The reader, whose voice says the answer, waits too if it already
    works (only Screen recording was missing); without its own permissions it is of no use until it starts again."""
    monkeypatch.setattr(supervisor, "read", lambda key: True)
    monkeypatch.setattr(supervisor, "BUSY_POLL", 0.05)
    s = make(["nucleo", "interfaccia", "assistente"])
    t, result = run_in_thread(s)
    assert wait_for(lambda: s.children["assistente"].connected and "nucleo greeted" in lines(log_file))
    s.busy = True
    f = threading.Thread(target=follow_now, args=(s, monkeypatch, given), daemon=True)
    f.start()
    if not reader_waits:
        assert wait_for(lambda: lines(log_file).count("nucleo start") == 2)
    time.sleep(1)
    assert lines(log_file).count("nucleo start") == (1 if reader_waits else 2)
    assert lines(log_file).count("assistente start") == 1
    s.busy = False
    assert wait_for(lambda: lines(log_file).count("assistente start") == 2 and lines(log_file).count("nucleo start") == 2)
    s.exit.set()
    t.join(10)
    f.join(10)


def first_start(monkeypatch, done=False):
    monkeypatch.setattr(supervisor, "read", lambda key: done if key == "general.first_start_done" else None)


def test_in_the_app_the_guide_of_the_first_start_waits_for_the_greeting(make, as_app, log_file, monkeypatch):
    first_start(monkeypatch)
    s = make(["nucleo", "interfaccia"])
    t, result = run_in_thread(s)
    assert wait_for(lambda: "interfaccia apri guida" in lines(log_file))
    seen = lines(log_file)
    assert seen.index("nucleo greeted") < seen.index("interfaccia apri guida")
    assert seen.count("nucleo start") == 1
    s.exit.set()
    t.join(10)


def test_a_guide_done_by_hand_meanwhile_does_not_open_again(make, as_app, log_file, monkeypatch):
    """The settings are written by the interface, another process: they are read again before opening it."""
    done = [False]
    monkeypatch.setattr(supervisor, "read", lambda key: done[0] if key == "general.first_start_done" else None)
    monkeypatch.setattr(supervisor.settings.SETTINGS, "reload",
                        lambda: done.__setitem__(0, "nucleo greeted" in lines(log_file)))
    s = make(["nucleo", "interfaccia"])
    t, result = run_in_thread(s)
    assert wait_for(lambda: s.greeted.is_set())
    time.sleep(1.5)
    assert "interfaccia apri guida" not in lines(log_file)
    s.exit.set()
    t.join(10)


def test_the_guide_comes_back_with_an_interface_that_fell(make, as_app, log_file, monkeypatch):
    done = [False]
    monkeypatch.setattr(supervisor, "read", lambda key: done[0] if key == "general.first_start_done" else None)
    s = make(["nucleo", "interfaccia"])
    t, result = run_in_thread(s)
    opened = lambda: lines(log_file).count("interfaccia apri guida")
    assert wait_for(lambda: opened() == 1)
    s.children["interfaccia"].process.kill()
    assert wait_for(lambda: opened() == 2)
    done[0] = True   # finished: an interface that falls later does not open it
    s.children["interfaccia"].process.kill()
    assert wait_for(lambda: lines(log_file).count("interfaccia start") == 3 and s.children["interfaccia"].connected)
    time.sleep(0.5)
    assert opened() == 2
    s.exit.set()
    t.join(10)


def test_a_greeting_that_never_ends_does_not_keep_the_guide_closed(make, as_app, log_file, monkeypatch):
    first_start(monkeypatch)
    monkeypatch.setattr(supervisor, "GREETING_WAIT", 1.0)
    s = make(["nucleo", "interfaccia"], {"nucleo": "no_greeting"})
    t, result = run_in_thread(s)
    assert wait_for(lambda: "interfaccia apri guida" in lines(log_file))
    s.exit.set()
    t.join(10)


def test_in_the_app_the_guide_already_done_does_not_open(make, as_app, log_file, monkeypatch):
    first_start(monkeypatch, done=True)
    s = make(["nucleo", "interfaccia"])
    t, result = run_in_thread(s)
    assert wait_for(lambda: "nucleo greeted" in lines(log_file))
    time.sleep(1)
    assert "interfaccia apri guida" not in lines(log_file)
    s.exit.set()
    t.join(10)


def test_no_permission_missing_follows_nothing(make, log_file, monkeypatch, permissions_given):
    permissions_given([["accessibility"]])
    s = make(["nucleo", "interfaccia"])
    t, result = run_in_thread(s)
    assert wait_for(lambda: "interfaccia start" in lines(log_file))
    time.sleep(0.5)
    assert not [x for x in threading.enumerate() if x.name == "permessi"]
    assert lines(log_file).count("nucleo start") == 1
    s.exit.set()
    t.join(10)
