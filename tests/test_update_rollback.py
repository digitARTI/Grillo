# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""An update that does not work goes back by itself, and says it: with a full disk too (nothing is filled: the writes
fail as they do there), without calling it a success, and without taking a reader turned off for a broken one."""

import errno
import io
import json
import threading
from types import SimpleNamespace

import pytest

from grillo import aggiorna, supervisor, updater

NEW, OLD = "9.9.9", "9.9.8"
GOING_BACK = "The update does not work: I am going back to the previous version. I am restarting."
NOT_BACK = "I could not go back to the previous version. If the disk is full, free some space and restart Grillo."
UPDATED = f"Grillo is updated to version {NEW}."


@pytest.fixture(autouse=True)
def english(monkeypatch):
    for module in (aggiorna, updater, supervisor):
        monkeypatch.setattr(module, "_", lambda text: text)


@pytest.fixture
def root(tmp_path):
    """An install with NEW on trial, as applica() of any version leaves it."""
    for folder, version in (("grillo", NEW), ("grillo.vecchia", OLD)):
        (tmp_path / folder / "__pycache__").mkdir(parents=True)
        (tmp_path / folder / "version.py").write_text(version, encoding="utf-8")
        (tmp_path / folder / "__pycache__" / "version.pyc").write_bytes(b"x" * 100)
    state = tmp_path / "aggiornamenti"
    (state / "scarico").mkdir(parents=True)
    (state / "scarico" / f"grillo-{NEW}.zip").write_bytes(b"x" * 100)
    (state / "in_prova.json").write_text(json.dumps({"versione": NEW, "avvii": 0}), encoding="utf-8")
    (state / "stato.json").write_text(json.dumps({"ultima": NEW}), encoding="utf-8")
    return tmp_path


def installed(root):
    return (root / "grillo" / "version.py").read_text(encoding="utf-8")


class FullDisk:
    """The writes under root fail with ENOSPC. in_place: a file already there can be written again without growing (as
    on NTFS). freed: what is deleted gives room to the new files. Renames and deletions always work."""

    def __init__(self, root, in_place: bool, freed: bool):
        self.root, self.in_place, self.freed = root, in_place, freed
        self.at_first = self._used()
        self.open = io.open

    def _used(self):
        return sum(f.stat().st_size for f in self.root.rglob("*") if f.is_file())

    def __call__(self, file, mode="r", *args, **kwargs):
        if isinstance(file, int) or not str(file).startswith(str(self.root)) or not set(mode) & set("wax+"):
            return self.open(file, mode, *args, **kwargs)
        room = self.freed and self._used() < self.at_first
        if "r" in mode and self.in_place or room:
            real = self.open(file, mode, *args, **kwargs)
            if room:
                return real
            size, write = len((self.open(file, "rb")).read()), real.write

            def same_size(data):
                if real.tell() + len(data) > size:
                    raise OSError(errno.ENOSPC, "No space left on device")
                return write(data)
            return _Wrapped(real, same_size)
        if "w" in mode:
            self.open(file, mode, *args, **kwargs).close()  # the name is made, the contents do not fit
        raise OSError(errno.ENOSPC, "No space left on device")


class _Wrapped:
    def __init__(self, real, write):
        self._real, self.write = real, write

    def __getattr__(self, name):
        return getattr(self._real, name)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._real.close()


def fill(monkeypatch, root, in_place=False, freed=False):
    disk = FullDisk(root, in_place, freed)
    monkeypatch.setattr("builtins.open", disk)
    monkeypatch.setattr(io, "open", disk)  # Path.write_text and Path.open


# --- a full disk -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("in_place, freed", [(True, False), (False, True)])
def test_with_a_full_disk_the_starts_are_counted_and_the_old_version_comes_back(root, monkeypatch, in_place, freed):
    fill(monkeypatch, root, in_place, freed)
    said = [aggiorna.all_avvio(root) for _n in range(aggiorna.START_TRIES + 1)]
    assert said == [None] * aggiorna.START_TRIES + ["The update did not start: I put the previous version back."]
    assert installed(root) == OLD and not aggiorna.on_trial(root)


def test_if_the_starts_cannot_be_counted_it_is_said_at_every_start(root, monkeypatch):
    fill(monkeypatch, root)
    for _n in range(4):
        assert "on the disk" in (aggiorna.all_avvio(root) or "")
    assert installed(root) == NEW and aggiorna.on_trial(root)  # a full disk alone does not undo a good update


@pytest.mark.parametrize("in_place, freed", [(True, False), (False, True)])
def test_with_a_full_disk_a_version_that_keeps_falling_goes_back(root, monkeypatch, in_place, freed):
    fill(monkeypatch, root, in_place, freed)
    said, restarted = [], []
    make_updater(root, monkeypatch, said, restarted).fail()
    assert said == [GOING_BACK] and restarted == [1]
    assert aggiorna.all_avvio(root) == "The update did not start: I put the previous version back."
    assert installed(root) == OLD


def test_if_it_cannot_go_back_it_says_so_and_does_not_restart(root, monkeypatch):
    fill(monkeypatch, root)
    said, restarted = [], []
    make_updater(root, monkeypatch, said, restarted).fail()
    assert said == [NOT_BACK] and not restarted


@pytest.mark.parametrize("freed", [True, False])
def test_with_a_full_disk_the_menu_goes_back_or_says_it_cannot(root, monkeypatch, freed):
    aggiorna.mark_succeeded(root)  # a good update: nothing on trial, in_prova.json is made now
    fill(monkeypatch, root, freed=freed)
    said, restarted = [], []
    make_updater(root, monkeypatch, said, restarted).back()
    if freed:
        assert restarted == [1] and aggiorna.all_avvio(root) == "I put the previous version back."
        assert installed(root) == OLD
    else:
        assert said == [NOT_BACK] and not restarted


def test_the_old_version_is_back_and_said_even_if_the_state_cannot_be_written(root, monkeypatch):
    trial = root / "aggiornamenti" / "in_prova.json"
    trial.write_text(json.dumps({"versione": NEW, "avvii": 0, "fallita": True}), encoding="utf-8")
    fill(monkeypatch, root)
    assert aggiorna.all_avvio(root) == "The update did not start: I put the previous version back."
    assert installed(root) == OLD and not trial.exists()


def full_for_renames(monkeypatch, root, freed):
    """APFS: with no room at all a rename fails too, until something is deleted."""
    rename = aggiorna.os.replace

    def replace(since, a):
        if not (freed and not list(root.rglob("*.pyc"))):
            raise OSError(errno.ENOSPC, "No space left on device")
        rename(since, a)
    monkeypatch.setattr(aggiorna.os, "replace", replace)


def test_where_a_rename_needs_room_it_is_made(root, monkeypatch):
    aggiorna.mark_failed(root)
    full_for_renames(monkeypatch, root, freed=True)
    assert aggiorna.all_avvio(root) == "The update did not start: I put the previous version back."
    assert installed(root) == OLD and not (root / "grillo.guasta").exists()


def test_if_the_folders_cannot_be_renamed_it_says_so_and_does_not_restart_for_ever(root, monkeypatch):
    aggiorna.mark_failed(root)
    full_for_renames(monkeypatch, root, freed=False)
    assert aggiorna.all_avvio(root) == NOT_BACK
    assert installed(root) == NEW and aggiorna.on_trial(root)  # with some room, the next start goes back
    said, restarted = [], []
    make_updater(root, monkeypatch, said, restarted).fail()  # the start that follows
    assert said == [NOT_BACK] and not restarted


def test_if_only_the_second_rename_fails_grillo_is_still_there(root, monkeypatch):
    aggiorna.mark_failed(root)
    rename = aggiorna.os.replace

    def replace(since, a):
        if since.name == "grillo.vecchia":
            raise OSError(errno.ENOSPC, "No space left on device")
        rename(since, a)
    monkeypatch.setattr(aggiorna.os, "replace", replace)
    assert aggiorna.all_avvio(root) == NOT_BACK
    assert installed(root) == NEW


def test_a_version_before_this_one_reads_what_is_written_in_place(root, monkeypatch):
    fill(monkeypatch, root, in_place=True)
    assert aggiorna.mark_failed(root)
    info = json.loads((root / "aggiornamenti" / "in_prova.json").read_bytes())  # as its _read()
    assert info["versione"] == NEW
    assert info.get("fallita") or info["avvii"] + 1 > 2  # its rule for going back, with its START_TRIES


def test_with_room_the_files_are_as_before(root):
    assert aggiorna.all_avvio(root) is None
    state = root / "aggiornamenti"
    assert (state / "in_prova.json").read_text(encoding="utf-8") == json.dumps({"versione": NEW, "avvii": 1})
    assert (state / "scarico" / f"grillo-{NEW}.zip").exists() and not (state / "in_prova.tmp").exists()
    assert (root / "grillo.vecchia" / "__pycache__").is_dir()


def make_updater(root, monkeypatch, said, restarted):
    monkeypatch.setattr(updater, "RESTART_WAIT", 0.0)
    return updater.Updater(said.append, lambda: False, lambda: restarted.append(1), threading.Event(), lambda: True, root)


# --- the supervisor ------------------------------------------------------------------------------------------

class Process:
    """A child: code None while it runs."""
    pid = 4321

    def __init__(self, code=None):
        self.code = code

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        self.code = 0 if self.code is None else self.code
        return self.code

    kill = wait


@pytest.fixture
def make(root, monkeypatch):
    """A supervisor of the install in root, whose children are the Process given by code(who)."""
    monkeypatch.setattr(aggiorna, "_root", lambda: root)
    monkeypatch.setattr(supervisor, "reset_touchpad", lambda: None)
    monkeypatch.setattr(supervisor, "CORE_WAIT", 3.0)

    def build(code=lambda who: None, notice=""):
        monkeypatch.setenv("GRILLO_NOTICE", notice)
        s = supervisor.Supervisor(processes=["nucleo", "interfaccia"])
        for name in ("_tell_windows", "_start_models", "_settings_from_start_menu", "_settings_from_signal",
                     "_voiceover_after_give_up", "_send_pid", "close"):
            monkeypatch.setattr(s, name, lambda *a, **k: None)
        monkeypatch.setattr(s, "_tell_windows_soon", lambda who: None)
        monkeypatch.setattr(s, "_wait_for_guardian", lambda *a, **k: None)
        monkeypatch.setattr(s, "reporter", SimpleNamespace(look=lambda: None))
        monkeypatch.setattr(s.updater, "loop", lambda: None)
        s.said, s.restarted = [], []
        monkeypatch.setattr(s, "_say", s.said.append)
        s.updater.say = s.said.append

        def start(who, restarting=False):
            f = s.children[who]
            f.process = Process(code(who))
            f.starts.append(supervisor.time.monotonic())
            if who == "nucleo" and f.process.code is None:
                s.core_ready.set()
        monkeypatch.setattr(s, "start", start)
        return s
    yield build


def run(s, monkeypatch, seconds=1.0):
    """run() until the restart asked by the updater, or for some seconds after the notice's turn."""
    def relaunch():
        s.restarted.append(1)
        s.exit.set()
    s.updater.relaunch = relaunch
    stop = threading.Timer(supervisor.CORE_WAIT + seconds, s.exit.set)
    stop.start()
    try:
        s.run()
    finally:
        stop.cancel()


@pytest.mark.parametrize("falls", ["nucleo", "interfaccia"])
def test_an_update_that_is_going_back_is_not_called_a_success(make, monkeypatch, falls):
    """The wait for the reader ends before Grillo restarts: the notice had its turn in those seconds."""
    monkeypatch.setattr(updater, "RESTART_WAIT", 3.0)
    monkeypatch.setattr(supervisor, "CORE_WAIT", 2.5)
    s = make(lambda who: 3 if who == falls else None, notice=UPDATED)
    if falls == "interfaccia":  # it gives up at once, before the notice
        now = supervisor.time.monotonic()
        s.children[falls].starts = [now] * (supervisor.RESTARTS + 1)
        start = s.start

        def start_and_look(who, restarting=False):
            start(who, restarting)
            if who == falls:
                s._look()
        monkeypatch.setattr(s, "start", start_and_look)
    run(s, monkeypatch, 4.0)
    assert GOING_BACK in s.said and s.restarted
    assert UPDATED not in s.said


def test_a_good_update_is_announced(make, monkeypatch):
    s = make(notice=UPDATED)
    threading.Timer(0.7, s.exit.set).start()
    run(s, monkeypatch)
    assert s.said == [UPDATED]


def test_that_the_old_version_is_back_is_said_even_if_the_reader_gave_up(make, monkeypatch, root):
    back = "I put the previous version back."
    (root / "aggiornamenti" / "in_prova.json").unlink()
    supervisor.aggiorna.shutil.rmtree(root / "grillo.vecchia")
    s = make(lambda who: 3 if who == "nucleo" else None, notice=back)
    run(s, monkeypatch)
    assert back in s.said


def test_that_it_could_not_go_back_is_said_at_the_start(make, monkeypatch, root):
    aggiorna.mark_failed(root)  # by the Grillo before: this start did not manage to go back
    s = make(notice=NOT_BACK)
    threading.Timer(0.7, s.exit.set).start()
    run(s, monkeypatch)
    assert s.said == [NOT_BACK]


def test_an_update_is_announced_to_who_turned_the_reader_off(make, monkeypatch):
    s = make(notice=UPDATED)
    s.start("nucleo")
    s.stop("nucleo")
    assert s._notice_holds()


@pytest.mark.parametrize("who", ["nucleo", "interfaccia"])
def test_what_is_turned_off_on_purpose_is_not_a_broken_update(make, root, who):
    s = make()
    for name in s.processes:
        s.start(name)
    assert s._healthy()
    s.stop(who)
    assert s._healthy()


def test_a_reader_turned_off_while_it_was_still_starting_is_not_a_broken_update(make):
    s = make()
    s.start("nucleo")
    s.core_ready.clear()
    assert not s._healthy()  # two minutes and never ready: broken
    s.stop("nucleo")
    assert s._healthy()


def fall(s, who="nucleo"):
    while not s.children[who].give_up:
        s.children[who].process.code = 3
        s._look()


def test_a_reader_that_falls_counts_even_if_it_is_turned_off_afterwards(make, monkeypatch):
    s = make()
    monkeypatch.setattr(s.updater, "fail", lambda: None)
    s.start("nucleo")
    fall(s)
    assert not s._healthy()
    s.stop("nucleo")
    assert not s._healthy()


def test_a_reader_that_fell_and_was_never_ready_counts_even_if_it_is_turned_off(make):
    s = make(lambda who: 3)
    s.start("nucleo")
    s._look()
    assert len(s.children["nucleo"].starts) == 2 and not s.core_ready.is_set()
    s.stop("nucleo")
    assert not s._healthy()


def test_a_reader_turned_on_again_counts_again(make, monkeypatch):
    s = make()
    monkeypatch.setattr(s.updater, "fail", lambda: None)
    s.start("nucleo")
    s.stop("nucleo")
    s.restart("nucleo")
    assert s._healthy()
    fall(s)
    assert not s._healthy()


def test_an_update_is_kept_when_the_reader_is_turned_off_in_the_first_two_minutes(make, root, monkeypatch):
    s = make()
    monkeypatch.setattr(updater, "SUCCESS_AFTER", 0.0)
    monkeypatch.setattr(updater, "FIRST_CHECK", 0.0)
    monkeypatch.setattr(updater, "RESTART_WAIT", 0.0)
    for name in s.processes:
        s.start(name)
    s.stop("nucleo")
    s.updater.relaunch = lambda: s.restarted.append(1)
    s.updater.check_and_announce = s.exit.set
    updater.Updater.loop(s.updater)
    assert not s.restarted and not s.said
    assert not aggiorna.on_trial(root) and aggiorna.all_avvio(root) is None and installed(root) == NEW



@pytest.mark.parametrize("falls", [1, supervisor.RESTARTS])
@pytest.mark.parametrize("seen", [True, False], ids=["restarted", "not seen yet"])
def test_a_reader_that_was_ready_and_then_fell_counts_even_if_it_is_turned_off(make, falls, seen):
    s = make()
    s.start("nucleo")
    for n in range(falls):
        s.children["nucleo"].process.code = 3
        if seen or n < falls - 1:
            s._look()
    assert s.core_ready.is_set() and not s.children["nucleo"].give_up
    s.stop("nucleo")
    assert not s._healthy()


def test_a_reader_restarted_on_purpose_and_then_turned_off_is_not_a_broken_update(make):
    s = make()
    s.start("nucleo")
    s.restart("nucleo")
    s.stop("nucleo")
    assert s._healthy()


# --- after a start that could not go back ----------------------------------------------------------------------

def test_if_it_could_not_go_back_the_daily_check_goes_on(root, monkeypatch):
    aggiorna.mark_failed(root)
    said, restarted, checks = [], [], []
    u = make_updater(root, monkeypatch, said, restarted)
    for name in ("SUCCESS_AFTER", "FIRST_CHECK", "EVERY"):
        monkeypatch.setattr(updater, name, 0.0)
    u.healthy = lambda: False

    def check():
        checks.append(1)
        if len(checks) == 3:
            u.stopped.set()
    u.check_and_announce = check
    u.loop()
    assert said == [NOT_BACK] and not restarted and len(checks) == 3


def test_a_grillo_that_restarts_to_go_back_checks_nothing(root, monkeypatch):
    said, restarted, checks = [], [], []
    u = make_updater(root, monkeypatch, said, restarted)
    for name in ("SUCCESS_AFTER", "FIRST_CHECK", "EVERY"):
        monkeypatch.setattr(updater, name, 0.0)
    u.healthy, u.relaunch = lambda: False, u.stopped.set  # as Supervisor.relaunch
    u.check_and_announce = lambda: checks.append(1)
    u.loop()
    assert said == [GOING_BACK] and not checks


@pytest.mark.parametrize("before", [True, False], ids=["marked before the start", "cannot be marked"])
def test_that_it_could_not_go_back_is_said_once(root, monkeypatch, before):
    """The reader and the interface that give up, and then the end of the two minutes."""
    if before:
        aggiorna.mark_failed(root)
    else:
        fill(monkeypatch, root)
    said, restarted = [], []
    u = make_updater(root, monkeypatch, said, restarted)
    threads = [threading.Thread(target=u.fail) for _n in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    u.fail()
    assert said == [NOT_BACK] and not restarted


def test_what_was_said_at_the_start_is_not_said_again(make, monkeypatch, root):
    aggiorna.mark_failed(root)
    s = make(notice=NOT_BACK)
    threading.Timer(0.7, s.exit.set).start()
    run(s, monkeypatch)
    s.updater.fail()
    assert s.said == [NOT_BACK]


def test_who_asks_from_the_menu_is_always_answered(root, monkeypatch):
    aggiorna.mark_succeeded(root)
    fill(monkeypatch, root)
    said, restarted = [], []
    u = make_updater(root, monkeypatch, said, restarted)
    u.back()
    u.back()
    assert said == [NOT_BACK, NOT_BACK] and not restarted
