# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of settings saved by two processes (the Reader and the interface) on the same file."""

import json
import sys

from grillo import settings


def _due(tmp_path, monkeypatch):
    """Two Settings on the same file, like the core and the interface: both opened before the changes."""
    monkeypatch.setenv("GRILLO_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("GRILLO_POLICIES", str(tmp_path / "policies.json"))
    for spec in settings.SCHEMA.values():
        for name in spec.env:
            monkeypatch.delenv(name, raising=False)
    return settings._open(), settings._open()


def test_the_defaults_of_windows_and_of_the_mac():
    """On Windows the reader and the assistant speak with the Windows voices and the assistant waits for a request:
    nothing is downloaded unless asked. On the Mac the defaults stay those of before."""
    keys = ("reader.engine", "assistant.voice_engine", "general.start_assistant", "general.old_defaults_kept")
    windows, mac = settings._schema("win32"), settings._schema("darwin")
    assert [windows[k].default for k in keys] == ["onecore", "reader", False, False]
    assert [mac[k].default for k in keys] == ["piper", "kokoro", True, False]
    assert windows["general.old_defaults_kept"].advanced and windows["general.old_defaults_kept"].kind == "si_no"
    assert settings.SCHEMA["reader.engine"].default == ("onecore" if sys.platform == "win32" else "piper")


def test_the_secure_desktop_switch_is_offered_only_for_all_users():
    """The per-user install sees no change: the switch for Windows prompts is only where it works."""
    spec = settings.SCHEMA["reader.secure_desktop"]
    assert settings.offered(spec, all_users=lambda: True) is True
    assert settings.offered(spec, all_users=lambda: False) is False
    assert settings.offered(settings.SCHEMA["general.start_reader"], all_users=lambda: False) is True
    assert [k for k, s in settings.SCHEMA.items() if s.all_users_only] == ["reader.secure_desktop"]


def test_secure_settings_ignore_the_user_profile(tmp_path, monkeypatch):
    """The copy on the secure desktop (SYSTEM) never reads the user's profile nor the environment: only the
    fixed values, then the policies and the defaults; nothing can be saved."""
    import pytest

    from grillo import secure_mode

    user = tmp_path / "settings.json"
    user.write_text(json.dumps({"values": {"reader.rate": 9}}), encoding="utf-8")
    monkeypatch.setenv("GRILLO_SETTINGS", str(user))
    monkeypatch.setenv("READER_RATE", "8")
    monkeypatch.delenv("READER_VOLUME", raising=False)
    monkeypatch.setattr(secure_mode, "ACTIVE", True)
    monkeypatch.setattr(secure_mode, "_VALUES", {"reader.rate": 2})
    s = settings._open()
    assert s.user_file is None
    assert s.value("reader.rate") == 2
    assert s.value("reader.volume") == 100
    with pytest.raises(RuntimeError):
        s.set("reader.rate", 5)
    assert json.loads(user.read_text(encoding="utf-8")) == {"values": {"reader.rate": 9}}


def test_set_does_not_rewrite_what_another_saved(tmp_path, monkeypatch):
    core, ui = _due(tmp_path, monkeypatch)
    core.set("reader.rate", 5)              # from the rotor
    ui.set("reader.volume", 50)          # from the window, which did not reread the file
    third = settings._open()
    assert third.value("reader.rate") == 5 and third.value("reader.volume") == 50
    assert ui.value("reader.rate") == 5


def test_restore_does_not_rewrite_what_another_saved(tmp_path, monkeypatch):
    core, ui = _due(tmp_path, monkeypatch)
    ui.set("reader.volume", 50)
    core.set("reader.rate", 5)
    ui.reset("reader.volume")
    third = settings._open()
    assert third.value("reader.rate") == 5 and third.origin("reader.volume") != "utente"


def test_if_the_file_does_not_open_what_is_known_is_saved(tmp_path, monkeypatch):
    core, _ = _due(tmp_path, monkeypatch)
    core.set("reader.volume", 50)
    real_open = open

    def busy(f, *a, **k):  # the other process is replacing it
        if str(f) == str(core.user_file) and a == ("rb",):
            raise PermissionError("occupato")
        return real_open(f, *a, **k)

    monkeypatch.setattr("builtins.open", busy)
    core.set("reader.rate", 5)
    monkeypatch.setattr("builtins.open", real_open)
    third = settings._open()
    assert third.value("reader.volume") == 50 and third.value("reader.rate") == 5


def test_the_reader_volume_does_not_reach_silence():
    # With the volume at zero the Reader is mute and there is no going back by voice: same limit as the keys.
    from grillo.settings import SCHEMA

    v, notice = SCHEMA["reader.volume"].convert(0)
    assert v == 10 and notice
    assert SCHEMA["reader.volume"].convert(10) == (10, "")


def test_model_names_that_are_paths_are_ignored_with_ui_access(tmp_path, monkeypatch):
    # With uiAccess a setting must not make the core load a model from a folder of the user.
    from grillo import elevation

    monkeypatch.setenv("GRILLO_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("GRILLO_POLICIES", str(tmp_path / "policies.json"))
    for spec in settings.SCHEMA.values():
        for name in spec.env:
            monkeypatch.delenv(name, raising=False)
    s = settings._open()
    s.set("listening.whisper", "C:\\Users\\x\\mio-modello")
    s.set("assistant.voice_piper", "..\\..\\x\\voce")
    s.set("reader.voice_piper", "it_IT-paola-medium")
    monkeypatch.setattr(elevation, "has_ui_access", lambda: False)
    assert s.value("listening.whisper") == "C:\\Users\\x\\mio-modello"
    monkeypatch.setattr(elevation, "has_ui_access", lambda: True)
    assert s.value("listening.whisper") == "small"
    assert s.value("assistant.voice_piper") == ""
    assert s.value("reader.voice_piper") == "it_IT-paola-medium"  # a plain name stays
    s.set("listening.whisper", "medium")
    assert s.value("listening.whisper") == "medium"



ADMINS, USER = "S-1-5-32-544", "S-1-5-21-1-2-3-1001"


def _machine(tmp_path, monkeypatch, write=True):
    """The real %PROGRAMDATA%\\Grillo layout in tmp_path, with a policies file that locks reader.rate."""
    monkeypatch.setenv("GRILLO_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "ProgramData"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setattr(settings, "_BUSY_SECONDS", 0.3)
    monkeypatch.setattr(settings, "_busy_until", 0.0)
    monkeypatch.setattr(settings, "_busy_file", None)
    monkeypatch.setattr(settings, "_stuck", {})
    for name in ("GRILLO_POLICIES", "GRILLO_CRITERI"):
        monkeypatch.delenv(name, raising=False)
    for spec in settings.SCHEMA.values():
        for name in spec.env:
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(settings, "_untrusted_logged", set())
    policies = tmp_path / "ProgramData" / "Grillo" / "policies.json"
    if write:
        policies.parent.mkdir(parents=True)
        policies.write_text('{"locked": {"reader.rate": 7}}', encoding="utf-8")
    return policies


class FakeWindows:
    """The handle functions of settings over the files of tmp_path: owners and ACEs by name, the reads recorded."""

    def __init__(self, monkeypatch):
        self.owners: dict[str, str] = {}
        self.aces: dict[str, list] = {}
        self.read: list = []
        self.on_missing = None
        self.busy: set[str] = set()
        self.opened: list[str] = []
        self.closed: list = []
        self.block = None
        self.slow = 0.0
        monkeypatch.setattr(settings, "_WINDOWS", True)
        monkeypatch.setattr(settings, "_win_open", self.open)
        monkeypatch.setattr(settings, "_win_info", self.info)
        monkeypatch.setattr(settings, "_win_security", lambda h: (self.owners.get(h.name, ADMINS),
                                                                 self.aces.get(h.name, [])))
        monkeypatch.setattr(settings, "_win_read", self.read_handle)
        monkeypatch.setattr(settings, "_win_close", self.closed.append)

    def open(self, path, directory):
        self.opened.append(path.name)
        if self.block is not None and path.name == "policies.json":
            self.block.wait(10)  # an open that does not answer (an opportunistic lock of someone else)
        if self.slow and path.name == "policies.json":
            import time

            time.sleep(self.slow)
        if path.name in self.busy:
            raise settings.Busy(f"{path} is held open by another program")
        if not path.exists():
            if self.on_missing:
                self.on_missing()
            return None
        return path

    def info(self, handle):
        return (0x10 if handle.is_dir() else 0x20), 1, (0 if handle.is_dir() else handle.stat().st_size)

    def read_handle(self, handle, size):
        self.read.append(handle)
        return handle.read_bytes()


def _locked(**kw) -> bool:
    return settings._open().origin("reader.rate") == "bloccata"


def test_machine_policies_only_if_an_administrator_owns_them(tmp_path, monkeypatch, caplog):
    import logging

    _machine(tmp_path, monkeypatch)
    fake = FakeWindows(monkeypatch)
    assert _locked()
    # Made by a standard user (ProgramData lets him make Grillo when it is not there): ignored, said, logged once.
    fake.owners["policies.json"] = USER
    with caplog.at_level(logging.WARNING, logger="grillo.settings"):
        s = settings._open()
        assert s.origin("reader.rate") != "bloccata" and "not to SYSTEM or the Administrators" in s.problems["_criteri"]
        assert not _locked()
    assert len([r for r in caplog.records if "ignored" in r.getMessage()]) == 1
    fake.owners["policies.json"] = "S-1-5-18"
    fake.owners["Grillo"] = USER  # an admin's file in a user's folder: the user can replace it
    assert not _locked()
    fake.owners["Grillo"] = ADMINS
    assert _locked()


def test_machine_policies_follow_the_rule_of_the_installer(tmp_path, monkeypatch):
    _machine(tmp_path, monkeypatch)
    fake = FakeWindows(monkeypatch)
    # Users may add files to the folder (a Grillo made by hand in ProgramData): they cannot replace the admin's one.
    fake.aces["Grillo"] = [(0, 0, 0x6, "S-1-5-32-545"), (0, 0x3, 0x1F01FF, ADMINS)]
    assert _locked()
    fake.aces["Grillo"] = [(0, 0, 0x40, "S-1-5-32-545")]  # DeleteChild: they could
    assert not _locked()
    fake.aces["Grillo"] = []
    fake.aces["policies.json"] = [(0, 0, 0x2, "S-1-5-11")]  # Authenticated Users may write it
    assert not _locked()
    fake.aces["policies.json"] = [(1, 0, 0x2, "S-1-5-11"), (0, 0x8, 0x2, "S-1-5-11")]  # denied, inherit-only
    assert _locked()
    fake.aces["policies.json"] = None  # no DACL: anyone
    assert not _locked()


def test_machine_policies_made_after_the_check_are_not_read(tmp_path, monkeypatch):
    # The folder is not there when it is opened; a standard user makes it, with his policies, right after.
    policies = _machine(tmp_path, monkeypatch, write=False)
    fake = FakeWindows(monkeypatch)

    def race():
        policies.parent.mkdir(parents=True, exist_ok=True)
        policies.write_text('{"locked": {"reader.rate": 7}}', encoding="utf-8")

    fake.on_missing = race
    real = type(policies).read_text
    by_path = []

    def read_text(self, *a, **k):
        if self.parent == policies.parent:
            by_path.append(self)
        return real(self, *a, **k)

    monkeypatch.setattr(type(policies), "read_text", read_text)
    s = settings._open()
    assert policies.exists() and s.origin("reader.rate") != "bloccata"
    assert fake.read == [] and by_path == []


def test_a_locked_machine_policies_file_falls_back_to_the_last_good_copy(tmp_path, monkeypatch):
    policies = _machine(tmp_path, monkeypatch)
    fake = FakeWindows(monkeypatch)
    copy = tmp_path / "Local" / "Grillo" / "criteri-macchina.json"
    # Held open (sharing 0) by a standard user before any good read: no copy, so not trusted, and said why.
    fake.busy.add("policies.json")
    s = settings._open()
    assert s.origin("reader.rate") != "bloccata" and "no copy of it" in s.problems["_criteri"]
    assert not copy.exists()
    # A good read keeps a copy in the user's profile; held open again, the copy counts.
    fake.busy.clear()
    assert _locked() and json.loads(copy.read_text(encoding="utf-8")) == {"policies.json": policies.read_text()}
    fake.busy.add("policies.json")
    assert _locked() and fake.read == [policies]  # the copy, not the file
    # The IT removes the policies: they are gone, the copy is not used (and is forgotten).
    fake.busy.clear()
    policies.unlink()
    assert not _locked() and json.loads(copy.read_text(encoding="utf-8")) == {}
    copy.write_text(json.dumps({"policies.json": '{"locked": {"reader.rate": 7}}'}), encoding="utf-8")
    assert not _locked()


def test_a_short_lock_is_waited_out(tmp_path, monkeypatch):
    _machine(tmp_path, monkeypatch)
    fake = FakeWindows(monkeypatch)
    fake.busy.add("policies.json")
    real_sleep = settings.time.sleep

    def sleep(seconds):
        fake.busy.clear()  # the other program closes it
        real_sleep(0)

    monkeypatch.setattr(settings.time, "sleep", sleep)
    assert _locked()


def test_a_locked_byte_range_is_busy(monkeypatch):
    # ReadFile on a range another program locked (LockFileEx) fails with 33: busy, not untrusted.
    import ctypes

    import pytest

    class Kernel:
        class ReadFile:
            argtypes = None

            def __call__(self, *args):
                return 0

        ReadFile = ReadFile()

    monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **k: Kernel(), raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: 33, raising=False)
    with pytest.raises(settings.Busy):
        settings._win_read(1, 100)


def test_after_a_busy_file_the_process_does_not_wait_again(tmp_path, monkeypatch):
    _machine(tmp_path, monkeypatch)
    fake = FakeWindows(monkeypatch)
    fake.busy.add("policies.json")
    settings._open()
    first = fake.opened.count("policies.json")
    assert first > 1 and fake.opened.count("criteri.json") == 1  # waited for the first name only
    fake.opened.clear()
    settings._open()
    assert fake.opened.count("policies.json") == 1  # remembered: one try, no wait
    # Once it reads again, the next busy is waited for again.
    fake.busy.clear()
    assert _locked()
    fake.busy.add("policies.json")
    fake.opened.clear()
    settings._open()
    assert fake.opened.count("policies.json") > 1


def test_an_open_that_does_not_answer_is_busy_and_its_handles_are_closed_later(tmp_path, monkeypatch):
    import threading
    import time

    _machine(tmp_path, monkeypatch)
    fake = FakeWindows(monkeypatch)
    assert _locked()  # the copy
    fake.closed.clear()
    fake.block = threading.Event()
    start = time.monotonic()
    s = settings._open()
    assert time.monotonic() - start < 3 and s.origin("reader.rate") == "bloccata"  # from the copy, in time
    folder = tmp_path / "ProgramData" / "Grillo"
    before = fake.closed.count(folder)  # criteri.json, read meanwhile, closed its own
    assert folder / "policies.json" not in fake.closed  # the thread left behind still holds its handles
    fake.block.set()
    end = time.monotonic() + 5
    while time.monotonic() < end and folder / "policies.json" not in fake.closed:
        time.sleep(0.05)
    time.sleep(0.05)
    assert folder / "policies.json" in fake.closed and fake.closed.count(folder) == before + 1


def test_a_stuck_reader_is_not_started_again(tmp_path, monkeypatch):
    import threading
    import time

    _machine(tmp_path, monkeypatch)
    fake = FakeWindows(monkeypatch)
    assert _locked()  # the copy
    fake.block = threading.Event()
    try:
        settings._open()  # the first reader stays stuck on the open
        stuck = fake.opened.count("policies.json")
        start = time.monotonic()
        for _ in range(3):
            assert settings._open().origin("reader.rate") == "bloccata"  # the copy
        assert time.monotonic() - start < 1 and fake.opened.count("policies.json") == stuck  # no new reader
    finally:
        fake.block.set()
    end = time.monotonic() + 5
    while time.monotonic() < end and any(t.is_alive() for t in settings._stuck.values()):
        time.sleep(0.05)
    fake.block = None
    fake.opened.clear()
    monkeypatch.setattr(settings, "_busy_until", 0.0)
    assert _locked() and fake.opened.count("policies.json") == 1  # once it is free, read again


def test_with_the_memory_of_a_busy_file_a_slow_one_still_gets_its_time(tmp_path, monkeypatch):
    import time

    _machine(tmp_path, monkeypatch)
    fake = FakeWindows(monkeypatch)
    monkeypatch.setattr(settings, "_busy_until", time.monotonic() + 10)  # another file was busy a moment ago
    fake.slow = 1.0  # a slow disk, not a lock
    s = settings._open()
    assert s.origin("reader.rate") == "bloccata" and "_criteri" not in s.problems


def test_only_valid_policies_become_the_copy(tmp_path, monkeypatch):
    policies = _machine(tmp_path, monkeypatch)
    FakeWindows(monkeypatch)
    policies.write_text('{"locked": ', encoding="utf-8")
    s = settings._open()
    assert "_criteri" in s.problems and not (tmp_path / "Local" / "Grillo" / "criteri-macchina.json").exists()
    assert not list((tmp_path / "Local").rglob("*.tmp-*"))


def test_a_byte_lock_on_windows_falls_back_to_the_copy(tmp_path, monkeypatch):
    import subprocess
    import sys

    import pytest

    if sys.platform != "win32":
        pytest.skip("serve Windows")
    policies = _machine(tmp_path, monkeypatch)
    _protect(policies)
    assert _locked()  # a good read: the copy is written
    holder = subprocess.Popen([sys.executable, "-c", LOCK, str(policies)], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "locked"
        assert _locked()  # from the copy, after the wait
        (tmp_path / "Local" / "Grillo" / "criteri-macchina.json").unlink()
        monkeypatch.setattr(settings, "_busy_until", 0.0)
        s = settings._open()
        assert s.origin("reader.rate") != "bloccata" and "locked by another program" in s.problems["_criteri"]
    finally:
        holder.communicate("\n", timeout=30)


# Another process that opens the file sharing reading, as a standard user can, and locks all its bytes.
LOCK = """
import msvcrt, sys
f = open(sys.argv[1], "rb")
msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1 << 20)
print("locked", flush=True)
sys.stdin.readline()
"""


def test_a_locked_machine_policies_file_on_windows(tmp_path, monkeypatch):
    import subprocess
    import sys

    import pytest

    if sys.platform != "win32":
        pytest.skip("serve Windows")
    policies = _machine(tmp_path, monkeypatch)
    _protect(policies)
    assert _locked()  # a good read: the copy is written
    holder = subprocess.Popen([sys.executable, "-c", HOLD, str(policies)], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        assert _locked()  # from the copy, after the wait
        (tmp_path / "Local" / "Grillo" / "criteri-macchina.json").unlink()
        s = settings._open()
        assert s.origin("reader.rate") != "bloccata" and "held open by another program" in s.problems["_criteri"]
    finally:
        holder.communicate("\n", timeout=30)


# Another process that opens the file with sharing 0, as a standard user could, until it reads a line.
HOLD = """
import ctypes, sys
from ctypes import wintypes
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateFileW.restype = wintypes.HANDLE
k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                            wintypes.DWORD, wintypes.HANDLE]
h = k32.CreateFileW(sys.argv[1], 0x80000000, 0, None, 3, 0, None)
assert h not in (None, wintypes.HANDLE(-1).value), ctypes.get_last_error()
print("held", flush=True)
sys.stdin.readline()
"""


def _protect(policies):
    """As an IT makes it: the folder protected, SYSTEM and the Administrators only, Users read; the file inherits."""
    import subprocess

    subprocess.run(["icacls", str(policies.parent), "/inheritance:r", "/grant:r", "*S-1-5-18:(OI)(CI)F",
                    "*S-1-5-32-544:(OI)(CI)F", "*S-1-5-32-545:(OI)(CI)RX"], check=True, capture_output=True)
    subprocess.run(["icacls", str(policies), "/reset"], check=True, capture_output=True)
    for path in (policies.parent, policies):
        subprocess.run(["icacls", str(path), "/setowner", "*S-1-5-32-544"], check=True, capture_output=True)


def test_machine_policies_of_a_user_are_ignored_on_windows(tmp_path, monkeypatch):
    import subprocess
    import sys

    import pytest

    if sys.platform != "win32":
        pytest.skip("serve Windows")
    policies = _machine(tmp_path, monkeypatch)
    _protect(policies)
    assert _locked()
    # claude is an administrator: what it makes elevated belongs to the Administrators group. The owner of the
    # file is set to the user himself, as a standard user's file would be: no simulation.
    user = subprocess.run(["whoami"], capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(["icacls", str(policies), "/setowner", user], check=True, capture_output=True)
    s = settings._open()
    assert s.origin("reader.rate") != "bloccata" and "not to SYSTEM or the Administrators" in s.problems["_criteri"]
    # Back to the Administrators, but Users may now change it.
    subprocess.run(["icacls", str(policies), "/setowner", "*S-1-5-32-544"], check=True, capture_output=True)
    assert _locked()
    subprocess.run(["icacls", str(policies), "/grant", "*S-1-5-32-545:(M)"], check=True, capture_output=True)
    assert not _locked()

def test_the_spelling_settings():
    from grillo.settings import SCHEMA

    expected = {
        "keyboard.repeat_time": ("intero", 500, "tastiera", 200, 5000, ()),
        "keyboard.spell_first_press": ("si_no", False, "tastiera", None, None, ()),
        "keyboard.phonetic_second_press": ("si_no", False, "tastiera", None, None, ()),
        "reader.spelling_alphabet": ("testo", "traditional", "voce_lettore", None, None,
                                     ("traditional", "singers", "footballers", "politicians")),
        "reader.spelling_rate": ("intero", -2, "voce_lettore", -5, 0, ()),
        "reader.spelling_pause": ("intero", 250, "voce_lettore", 0, 1000, ()),
        "reader.capital_beep": ("si_no", False, "voce_lettore", None, None, ()),
    }
    for key, (kind, default, category, minimum, maximum, choices) in expected.items():
        s = SCHEMA[key]
        assert (s.kind, s.default, s.category, s.minimum, s.maximum, s.choices) == (
            kind, default, category, minimum, maximum, choices), key
        assert s.process == "lettore" and s.immediately, key
        assert len(s.choice_names) == len(s.choices), key
    assert SCHEMA["keyboard.repeat_time"].convert(100)[0] == 200
    assert SCHEMA["reader.spelling_rate"].convert(3)[0] == 0


ADMINS, USER = "S-1-5-32-544", "S-1-5-21-1-2-3-1001"


def _machine(tmp_path, monkeypatch, write=True):
    """The real %PROGRAMDATA%\\Grillo layout in tmp_path, with a policies file that locks reader.rate."""
    monkeypatch.setenv("GRILLO_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "ProgramData"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setattr(settings, "_BUSY_SECONDS", 0.3)
    monkeypatch.setattr(settings, "_busy_until", 0.0)
    monkeypatch.setattr(settings, "_busy_file", None)
    monkeypatch.setattr(settings, "_stuck", {})
    for name in ("GRILLO_POLICIES", "GRILLO_CRITERI"):
        monkeypatch.delenv(name, raising=False)
    for spec in settings.SCHEMA.values():
        for name in spec.env:
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(settings, "_untrusted_logged", set())
    policies = tmp_path / "ProgramData" / "Grillo" / "policies.json"
    if write:
        policies.parent.mkdir(parents=True)
        policies.write_text('{"locked": {"reader.rate": 7}}', encoding="utf-8")
    return policies


class FakeWindows:
    """The handle functions of settings over the files of tmp_path: owners and ACEs by name, the reads recorded."""

    def __init__(self, monkeypatch):
        self.owners: dict[str, str] = {}
        self.aces: dict[str, list] = {}
        self.read: list = []
        self.on_missing = None
        self.busy: set[str] = set()
        self.opened: list[str] = []
        self.closed: list = []
        self.block = None
        self.slow = 0.0
        monkeypatch.setattr(settings, "_WINDOWS", True)
        monkeypatch.setattr(settings, "_win_open", self.open)
        monkeypatch.setattr(settings, "_win_info", self.info)
        monkeypatch.setattr(settings, "_win_security", lambda h: (self.owners.get(h.name, ADMINS),
                                                                 self.aces.get(h.name, [])))
        monkeypatch.setattr(settings, "_win_read", self.read_handle)
        monkeypatch.setattr(settings, "_win_close", self.closed.append)

    def open(self, path, directory):
        self.opened.append(path.name)
        if self.block is not None and path.name == "policies.json":
            self.block.wait(10)  # an open that does not answer (an opportunistic lock of someone else)
        if self.slow and path.name == "policies.json":
            import time

            time.sleep(self.slow)
        if path.name in self.busy:
            raise settings.Busy(f"{path} is held open by another program")
        if not path.exists():
            if self.on_missing:
                self.on_missing()
            return None
        return path

    def info(self, handle):
        return (0x10 if handle.is_dir() else 0x20), 1, (0 if handle.is_dir() else handle.stat().st_size)

    def read_handle(self, handle, size):
        self.read.append(handle)
        return handle.read_bytes()


def _locked(**kw) -> bool:
    return settings._open().origin("reader.rate") == "bloccata"


def test_machine_policies_only_if_an_administrator_owns_them(tmp_path, monkeypatch, caplog):
    import logging

    _machine(tmp_path, monkeypatch)
    fake = FakeWindows(monkeypatch)
    assert _locked()
    # Made by a standard user (ProgramData lets him make Grillo when it is not there): ignored, said, logged once.
    fake.owners["policies.json"] = USER
    with caplog.at_level(logging.WARNING, logger="grillo.settings"):
        s = settings._open()
        assert s.origin("reader.rate") != "bloccata" and "not to SYSTEM or the Administrators" in s.problems["_criteri"]
        assert not _locked()
    assert len([r for r in caplog.records if "ignored" in r.getMessage()]) == 1
    fake.owners["policies.json"] = "S-1-5-18"
    fake.owners["Grillo"] = USER  # an admin's file in a user's folder: the user can replace it
    assert not _locked()
    fake.owners["Grillo"] = ADMINS
    assert _locked()


def test_machine_policies_follow_the_rule_of_the_installer(tmp_path, monkeypatch):
    _machine(tmp_path, monkeypatch)
    fake = FakeWindows(monkeypatch)
    # Users may add files to the folder (a Grillo made by hand in ProgramData): they cannot replace the admin's one.
    fake.aces["Grillo"] = [(0, 0, 0x6, "S-1-5-32-545"), (0, 0x3, 0x1F01FF, ADMINS)]
    assert _locked()
    fake.aces["Grillo"] = [(0, 0, 0x40, "S-1-5-32-545")]  # DeleteChild: they could
    assert not _locked()
    fake.aces["Grillo"] = []
    fake.aces["policies.json"] = [(0, 0, 0x2, "S-1-5-11")]  # Authenticated Users may write it
    assert not _locked()
    fake.aces["policies.json"] = [(1, 0, 0x2, "S-1-5-11"), (0, 0x8, 0x2, "S-1-5-11")]  # denied, inherit-only
    assert _locked()
    fake.aces["policies.json"] = None  # no DACL: anyone
    assert not _locked()


def test_machine_policies_made_after_the_check_are_not_read(tmp_path, monkeypatch):
    # The folder is not there when it is opened; a standard user makes it, with his policies, right after.
    policies = _machine(tmp_path, monkeypatch, write=False)
    fake = FakeWindows(monkeypatch)

    def race():
        policies.parent.mkdir(parents=True, exist_ok=True)
        policies.write_text('{"locked": {"reader.rate": 7}}', encoding="utf-8")

    fake.on_missing = race
    real = type(policies).read_text
    by_path = []

    def read_text(self, *a, **k):
        if self.parent == policies.parent:
            by_path.append(self)
        return real(self, *a, **k)

    monkeypatch.setattr(type(policies), "read_text", read_text)
    s = settings._open()
    assert policies.exists() and s.origin("reader.rate") != "bloccata"
    assert fake.read == [] and by_path == []


def test_a_locked_machine_policies_file_falls_back_to_the_last_good_copy(tmp_path, monkeypatch):
    policies = _machine(tmp_path, monkeypatch)
    fake = FakeWindows(monkeypatch)
    copy = tmp_path / "Local" / "Grillo" / "criteri-macchina.json"
    # Held open (sharing 0) by a standard user before any good read: no copy, so not trusted, and said why.
    fake.busy.add("policies.json")
    s = settings._open()
    assert s.origin("reader.rate") != "bloccata" and "no copy of it" in s.problems["_criteri"]
    assert not copy.exists()
    # A good read keeps a copy in the user's profile; held open again, the copy counts.
    fake.busy.clear()
    assert _locked() and json.loads(copy.read_text(encoding="utf-8")) == {"policies.json": policies.read_text()}
    fake.busy.add("policies.json")
    assert _locked() and fake.read == [policies]  # the copy, not the file
    # The IT removes the policies: they are gone, the copy is not used (and is forgotten).
    fake.busy.clear()
    policies.unlink()
    assert not _locked() and json.loads(copy.read_text(encoding="utf-8")) == {}
    copy.write_text(json.dumps({"policies.json": '{"locked": {"reader.rate": 7}}'}), encoding="utf-8")
    assert not _locked()


def test_a_short_lock_is_waited_out(tmp_path, monkeypatch):
    _machine(tmp_path, monkeypatch)
    fake = FakeWindows(monkeypatch)
    fake.busy.add("policies.json")
    real_sleep = settings.time.sleep

    def sleep(seconds):
        fake.busy.clear()  # the other program closes it
        real_sleep(0)

    monkeypatch.setattr(settings.time, "sleep", sleep)
    assert _locked()


def test_a_locked_byte_range_is_busy(monkeypatch):
    # ReadFile on a range another program locked (LockFileEx) fails with 33: busy, not untrusted.
    import ctypes

    import pytest

    class Kernel:
        class ReadFile:
            argtypes = None

            def __call__(self, *args):
                return 0

        ReadFile = ReadFile()

    monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **k: Kernel(), raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: 33, raising=False)
    with pytest.raises(settings.Busy):
        settings._win_read(1, 100)


def test_after_a_busy_file_the_process_does_not_wait_again(tmp_path, monkeypatch):
    _machine(tmp_path, monkeypatch)
    fake = FakeWindows(monkeypatch)
    fake.busy.add("policies.json")
    settings._open()
    first = fake.opened.count("policies.json")
    assert first > 1 and fake.opened.count("criteri.json") == 1  # waited for the first name only
    fake.opened.clear()
    settings._open()
    assert fake.opened.count("policies.json") == 1  # remembered: one try, no wait
    # Once it reads again, the next busy is waited for again.
    fake.busy.clear()
    assert _locked()
    fake.busy.add("policies.json")
    fake.opened.clear()
    settings._open()
    assert fake.opened.count("policies.json") > 1


def test_an_open_that_does_not_answer_is_busy_and_its_handles_are_closed_later(tmp_path, monkeypatch):
    import threading
    import time

    _machine(tmp_path, monkeypatch)
    fake = FakeWindows(monkeypatch)
    assert _locked()  # the copy
    fake.closed.clear()
    fake.block = threading.Event()
    start = time.monotonic()
    s = settings._open()
    assert time.monotonic() - start < 3 and s.origin("reader.rate") == "bloccata"  # from the copy, in time
    folder = tmp_path / "ProgramData" / "Grillo"
    before = fake.closed.count(folder)  # criteri.json, read meanwhile, closed its own
    assert folder / "policies.json" not in fake.closed  # the thread left behind still holds its handles
    fake.block.set()
    end = time.monotonic() + 5
    while time.monotonic() < end and folder / "policies.json" not in fake.closed:
        time.sleep(0.05)
    time.sleep(0.05)
    assert folder / "policies.json" in fake.closed and fake.closed.count(folder) == before + 1


def test_a_stuck_reader_is_not_started_again(tmp_path, monkeypatch):
    import threading
    import time

    _machine(tmp_path, monkeypatch)
    fake = FakeWindows(monkeypatch)
    assert _locked()  # the copy
    fake.block = threading.Event()
    try:
        settings._open()  # the first reader stays stuck on the open
        stuck = fake.opened.count("policies.json")
        start = time.monotonic()
        for _ in range(3):
            assert settings._open().origin("reader.rate") == "bloccata"  # the copy
        assert time.monotonic() - start < 1 and fake.opened.count("policies.json") == stuck  # no new reader
    finally:
        fake.block.set()
    end = time.monotonic() + 5
    while time.monotonic() < end and any(t.is_alive() for t in settings._stuck.values()):
        time.sleep(0.05)
    fake.block = None
    fake.opened.clear()
    monkeypatch.setattr(settings, "_busy_until", 0.0)
    assert _locked() and fake.opened.count("policies.json") == 1  # once it is free, read again


def test_with_the_memory_of_a_busy_file_a_slow_one_still_gets_its_time(tmp_path, monkeypatch):
    import time

    _machine(tmp_path, monkeypatch)
    fake = FakeWindows(monkeypatch)
    monkeypatch.setattr(settings, "_busy_until", time.monotonic() + 10)  # another file was busy a moment ago
    fake.slow = 1.0  # a slow disk, not a lock
    s = settings._open()
    assert s.origin("reader.rate") == "bloccata" and "_criteri" not in s.problems


def test_only_valid_policies_become_the_copy(tmp_path, monkeypatch):
    policies = _machine(tmp_path, monkeypatch)
    FakeWindows(monkeypatch)
    policies.write_text('{"locked": ', encoding="utf-8")
    s = settings._open()
    assert "_criteri" in s.problems and not (tmp_path / "Local" / "Grillo" / "criteri-macchina.json").exists()
    assert not list((tmp_path / "Local").rglob("*.tmp-*"))


def test_a_byte_lock_on_windows_falls_back_to_the_copy(tmp_path, monkeypatch):
    import subprocess
    import sys

    import pytest

    if sys.platform != "win32":
        pytest.skip("serve Windows")
    policies = _machine(tmp_path, monkeypatch)
    _protect(policies)
    assert _locked()  # a good read: the copy is written
    holder = subprocess.Popen([sys.executable, "-c", LOCK, str(policies)], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "locked"
        assert _locked()  # from the copy, after the wait
        (tmp_path / "Local" / "Grillo" / "criteri-macchina.json").unlink()
        monkeypatch.setattr(settings, "_busy_until", 0.0)
        s = settings._open()
        assert s.origin("reader.rate") != "bloccata" and "locked by another program" in s.problems["_criteri"]
    finally:
        holder.communicate("\n", timeout=30)


# Another process that opens the file sharing reading, as a standard user can, and locks all its bytes.
LOCK = """
import msvcrt, sys
f = open(sys.argv[1], "rb")
msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1 << 20)
print("locked", flush=True)
sys.stdin.readline()
"""


def test_a_locked_machine_policies_file_on_windows(tmp_path, monkeypatch):
    import subprocess
    import sys

    import pytest

    if sys.platform != "win32":
        pytest.skip("serve Windows")
    policies = _machine(tmp_path, monkeypatch)
    _protect(policies)
    assert _locked()  # a good read: the copy is written
    holder = subprocess.Popen([sys.executable, "-c", HOLD, str(policies)], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        assert _locked()  # from the copy, after the wait
        (tmp_path / "Local" / "Grillo" / "criteri-macchina.json").unlink()
        s = settings._open()
        assert s.origin("reader.rate") != "bloccata" and "held open by another program" in s.problems["_criteri"]
    finally:
        holder.communicate("\n", timeout=30)


# Another process that opens the file with sharing 0, as a standard user could, until it reads a line.
HOLD = """
import ctypes, sys
from ctypes import wintypes
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateFileW.restype = wintypes.HANDLE
k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                            wintypes.DWORD, wintypes.HANDLE]
h = k32.CreateFileW(sys.argv[1], 0x80000000, 0, None, 3, 0, None)
assert h not in (None, wintypes.HANDLE(-1).value), ctypes.get_last_error()
print("held", flush=True)
sys.stdin.readline()
"""


def _protect(policies):
    """As an IT makes it: the folder protected, SYSTEM and the Administrators only, Users read; the file inherits."""
    import subprocess

    subprocess.run(["icacls", str(policies.parent), "/inheritance:r", "/grant:r", "*S-1-5-18:(OI)(CI)F",
                    "*S-1-5-32-544:(OI)(CI)F", "*S-1-5-32-545:(OI)(CI)RX"], check=True, capture_output=True)
    subprocess.run(["icacls", str(policies), "/reset"], check=True, capture_output=True)
    for path in (policies.parent, policies):
        subprocess.run(["icacls", str(path), "/setowner", "*S-1-5-32-544"], check=True, capture_output=True)


def test_machine_policies_of_a_user_are_ignored_on_windows(tmp_path, monkeypatch):
    import subprocess
    import sys

    import pytest

    if sys.platform != "win32":
        pytest.skip("serve Windows")
    policies = _machine(tmp_path, monkeypatch)
    _protect(policies)
    assert _locked()
    # claude is an administrator: what it makes elevated belongs to the Administrators group. The owner of the
    # file is set to the user himself, as a standard user's file would be: no simulation.
    user = subprocess.run(["whoami"], capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(["icacls", str(policies), "/setowner", user], check=True, capture_output=True)
    s = settings._open()
    assert s.origin("reader.rate") != "bloccata" and "not to SYSTEM or the Administrators" in s.problems["_criteri"]
    # Back to the Administrators, but Users may now change it.
    subprocess.run(["icacls", str(policies), "/setowner", "*S-1-5-32-544"], check=True, capture_output=True)
    assert _locked()
    subprocess.run(["icacls", str(policies), "/grant", "*S-1-5-32-545:(M)"], check=True, capture_output=True)
    assert not _locked()


def test_a_criteri_json_added_by_a_user_does_not_override_the_it_policies(tmp_path, monkeypatch):
    # The defect found on main: %PROGRAMDATA%\Grillo made by hand by an administrator inherits from ProgramData
    # the right of Users to add files. A standard user cannot touch the IT's policies.json, but adds a criteri.json,
    # which wins where the two disagree: his file must not count.
    policies = _machine(tmp_path, monkeypatch)
    fake = FakeWindows(monkeypatch)
    fake.aces["Grillo"] = [(0, 0x2, 0x116, "S-1-5-32-545"), (0, 0xB, 0x1F01FF, "S-1-3-0")]  # WD,AD,WEA,WA (CI); CREATOR OWNER (IO)
    (policies.parent / "criteri.json").write_text('{"locked": {"reader.rate": 3}}', encoding="utf-8")
    fake.owners["criteri.json"] = USER
    s = settings._open()
    assert s.origin("reader.rate") == "bloccata" and s.value("reader.rate") == 7
    assert "not to SYSTEM or the Administrators" in s.problems["_criteri"]
    fake.owners["criteri.json"] = ADMINS  # the IT's own criteri.json still wins, as before
    s = settings._open()
    assert s.value("reader.rate") == 3
