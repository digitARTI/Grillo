# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo tells Windows it reads the secure desktop: the registered check, the registry value and the supervisor
(which needs Windows to build its channel). The registry of the machine is never written; Win+U is never pressed."""

import sys
import threading
from pathlib import Path

import pytest

winreg = pytest.importorskip("winreg")

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

if sys.platform == "win32":
    from grillo import ease_of_access, secure_settings, supervisor

ROOT = Path("C:/Program Files/Grillo")


def test_registered_only_for_this_install():
    mine = str(ROOT / "python" / "grillo_protetto.exe")
    assert ease_of_access.registered(ROOT, lambda: mine) is True
    assert ease_of_access.registered(ROOT, lambda: mine.upper()) is True
    assert ease_of_access.registered(ROOT, lambda: r"D:\Other\python\grillo_protetto.exe") is False
    assert ease_of_access.registered(ROOT, lambda: None) is False



def test_hub_gives_the_supervisor_the_changes_for_all(monkeypatch):
    from grillo import channel

    seen, sent = [], []
    hub = object.__new__(channel.Hub)
    hub.on_message = lambda since, msg, data: seen.append((since, msg["t"]))
    monkeypatch.setattr(hub, "to_all", lambda msg, data=b"", except_for=None: sent.append(msg["t"]), raising=False)
    hub._forward("interfaccia", {"t": "impostazioni_cambiate", "a": "tutti", "chiavi": ["reader.rate"]}, b"")
    hub._forward("interfaccia", {"t": "pid", "a": "tutti"}, b"")
    assert seen == [("interfaccia", "impostazioni_cambiate")]
    assert sent == ["impostazioni_cambiate", "pid"]


def test_write_temp_value_round_trip():
    """The value 2 under AccessibilityTemp, with a name of the test, read back and removed."""
    name = "grillo_prova"
    try:
        ease_of_access._write_temp(ease_of_access.OFF, name)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, ease_of_access.TEMP_KEY) as key:
            assert winreg.QueryValueEx(key, name) == (2, winreg.REG_DWORD)
    finally:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, ease_of_access.TEMP_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)
        except OSError:
            pass
    with pytest.raises(OSError), winreg.OpenKey(winreg.HKEY_CURRENT_USER, ease_of_access.TEMP_KEY) as key:
        winreg.QueryValueEx(key, name)


class _Fakes:
    def __init__(self, monkeypatch, wanted=True, here=None):
        self.allowed = wanted
        self.here = wanted if here is None else here   # all-users install with this install's ATs key
        self.calls = []
        self.copied = threading.Event()
        self.asked = threading.Event()   # wanted() was called: the start thread ran
        self.disk = {"reader.rate": 3}   # what the other processes saved
        self.memory = dict(self.disk)    # what this process knows until SETTINGS.reload()
        self.seen = []                   # (language, rate) the copy request was built from
        self.secure_seen = []            # reader.secure_desktop as the copy request carries it
        fake = type("Fake", (), {})()

        def wanted(root, enabled):
            self.asked.set()
            return self.allowed and bool(enabled)

        fake.wanted = wanted
        fake.notify = lambda on: self.calls.append(("notify", on))
        fake.registered_here = lambda root: self.here
        monkeypatch.setattr(supervisor, "ease_of_access", fake)

        def request_copy(read, language):
            self.seen.append((language, read("reader.rate")))
            self.secure_seen.append(read("reader.secure_desktop"))
            self.calls.append("copy")
            self.copied.set()
            return {"esito": secure_settings.OUTCOME}

        monkeypatch.setattr(supervisor.secure_settings, "request_copy", request_copy)
        monkeypatch.setattr(supervisor, "read", lambda key: self.memory.get(key, True))
        monkeypatch.setattr(supervisor.settings.SETTINGS, "reload", lambda: self.memory.update(self.disk))
        monkeypatch.setattr(supervisor.i18n, "current_language", lambda: "it")


def _quiet_supervisor(monkeypatch, reading=True):
    s = supervisor.Supervisor([])
    monkeypatch.setattr(s, "_settings_from_start_menu", lambda: None)
    monkeypatch.setattr(s.updater, "loop", lambda: None)
    monkeypatch.setattr(s, "_reader_running", lambda: reading)
    return s


def _join_secure_threads():
    for thread in threading.enumerate():
        if thread.name in ("desktop-protetto", "copia-protetta"):
            thread.join(5)


@pytest.mark.parametrize("wanted", [True, False])
def test_supervisor_notifies_on_start_and_off_at_close(monkeypatch, wanted):
    fakes = _Fakes(monkeypatch, wanted)
    s = _quiet_supervisor(monkeypatch)
    runner = threading.Thread(target=s.run)
    runner.start()
    assert fakes.asked.wait(5)   # the thread ran, also when it has nothing to do
    if wanted:
        assert fakes.copied.wait(5)
    s.exit.set()
    runner.join(10)
    assert not runner.is_alive()
    for thread in threading.enumerate():
        if thread.name == "desktop-protetto":
            thread.join(5)
    assert fakes.calls == ([("notify", True), "copy", ("notify", False)] if wanted else [])


def test_copy_asked_once_after_a_burst_of_changes(monkeypatch):
    fakes = _Fakes(monkeypatch)
    s = _quiet_supervisor(monkeypatch)
    s.secure_notified = True
    now = [0.0]
    gate = threading.Event()
    s._clock = lambda: now[0]
    s._wait = lambda left: gate.wait(5) and False
    for t in (0.0, 1.0, 2.0):
        now[0] = t
        s._message("interfaccia", {"t": "impostazioni_cambiate", "chiavi": ["reader.rate"]}, b"")
    assert s._copy_due == 2.0 + supervisor.COPY_DELAY
    s._message("interfaccia", {"t": "impostazioni_cambiate", "chiavi": ["web.reread_after"]}, b"")
    assert s._copy_due == 2.0 + supervisor.COPY_DELAY
    assert fakes.calls == []
    fakes.disk["reader.rate"] = 6   # saved by the reader: this process has not seen it yet
    now[0] = 2.0 + supervisor.COPY_DELAY
    gate.set()
    assert fakes.copied.wait(5)
    for thread in threading.enumerate():
        if thread.name == "copia-protetta":
            thread.join(5)
    assert fakes.calls == ["copy"]
    assert fakes.seen == [("it", 6)]   # the new rate, and the language Grillo decided


def test_no_copy_when_windows_was_not_told(monkeypatch):
    fakes = _Fakes(monkeypatch)
    s = _quiet_supervisor(monkeypatch)
    s._message("interfaccia", {"t": "impostazioni_cambiate", "chiavi": ["reader.rate"]}, b"")
    assert s._copy_due == 0.0 and fakes.calls == []


def test_secure_desktop_switch_tells_windows(monkeypatch):
    fakes = _Fakes(monkeypatch)
    monkeypatch.setattr(supervisor.settings.SETTINGS, "reload", lambda: None)
    s = _quiet_supervisor(monkeypatch)
    answer = {"on": True}
    monkeypatch.setattr(supervisor, "read", lambda key: answer["on"])
    s._message("interfaccia", {"t": "impostazioni_cambiate", "chiavi": ["reader.secure_desktop"]}, b"")
    assert fakes.copied.wait(5)
    assert s.secure_notified is True
    answer["on"] = False
    s._message("interfaccia", {"t": "impostazioni_cambiate", "chiavi": ["reader.secure_desktop"]}, b"")
    for thread in threading.enumerate():
        if thread.name == "desktop-protetto":
            thread.join(5)
    # Turned off: Windows is told, and the copy too (the second net: 144 if Windows starts it anyway).
    assert fakes.calls == [("notify", True), "copy", ("notify", False), "copy"]
    assert fakes.secure_seen == [True, False]
    assert s.secure_notified is False


def test_reader_not_started_does_not_tell_windows(monkeypatch):
    """Grillo as the assistant only: no copy speaks on the prompt; the copy is told it is off."""
    fakes = _Fakes(monkeypatch)
    s = _quiet_supervisor(monkeypatch, reading=False)
    s._tell_windows()
    _join_secure_threads()
    assert ("notify", True) not in fakes.calls and s.secure_notified is False
    assert fakes.calls == ["copy"] and fakes.secure_seen == [False]


def test_off_at_start_asks_the_copy_once(monkeypatch):
    """Turned off before this start (a value 3 left by a crash would still make Windows start the copy): the copy
    hears it is off once, not at every look."""
    fakes = _Fakes(monkeypatch)
    s = _quiet_supervisor(monkeypatch)
    monkeypatch.setattr(supervisor, "read", lambda key: False if key == "reader.secure_desktop" else True)
    s._tell_windows()
    s._tell_windows()
    assert fakes.calls == ["copy"] and fakes.secure_seen == [False]


def test_off_without_the_key_of_this_install_asks_nothing(monkeypatch):
    """Per-user install, or the key of another folder: nothing to tell, no request to the system task."""
    fakes = _Fakes(monkeypatch, wanted=False, here=False)
    s = _quiet_supervisor(monkeypatch)
    monkeypatch.setattr(supervisor, "read", lambda key: False)
    s._tell_windows()
    assert fakes.calls == []


def test_a_failed_off_copy_is_asked_again(monkeypatch):
    fakes = _Fakes(monkeypatch)
    s = _quiet_supervisor(monkeypatch)
    monkeypatch.setattr(supervisor, "read", lambda key: False if key == "reader.secure_desktop" else True)
    monkeypatch.setattr(supervisor.secure_settings, "request_copy",
                        lambda read, language: fakes.calls.append("refused") or {"esito": "errore"})
    s._tell_windows()
    monkeypatch.setattr(supervisor.secure_settings, "request_copy",
                        lambda read, language: fakes.calls.append("copy") or {"esito": secure_settings.OUTCOME})
    s._tell_windows()
    s._tell_windows()
    assert fakes.calls == ["refused", "copy"]


class _Alive:
    pid = 4242

    def poll(self):
        return None


def test_reader_running_follows_the_core():
    s = supervisor.Supervisor([])
    assert s._reader_running() is False   # not started (general.start_reader off)
    s.children["nucleo"] = supervisor.Child("nucleo")
    assert s._reader_running() is False   # stopped from the settings: no process
    s.children["nucleo"].process = _Alive()
    assert s._reader_running() is True
    s.children["nucleo"].give_up = True   # fell too many times
    assert s._reader_running() is False


def test_stopping_and_starting_the_core_tells_windows_again(monkeypatch):
    """The interface turns the reader off and on (general.start_reader): Windows hears it each time."""
    fakes = _Fakes(monkeypatch)
    s = supervisor.Supervisor([])
    monkeypatch.setattr(s, "_stop", lambda f, wait=0: None)
    monkeypatch.setattr(s, "_send_pid", lambda: None)

    def start(who, restarting=False):
        s.children[who].process = _Alive()

    monkeypatch.setattr(s, "start", start)
    s.children["nucleo"] = supervisor.Child("nucleo")
    s.children["nucleo"].process = _Alive()
    s._tell_windows()
    assert fakes.calls == [("notify", True), "copy"]
    s.stop("nucleo")
    _join_secure_threads()
    assert fakes.calls[2:] == [("notify", False), "copy"] and fakes.secure_seen[-1] is False
    s.restart("nucleo")
    _join_secure_threads()
    assert fakes.calls[4:] == [("notify", True), "copy"] and fakes.secure_seen[-1] is True
    s.stop("assistente")   # not the reader: nothing for Windows
    _join_secure_threads()
    assert len(fakes.calls) == 6
