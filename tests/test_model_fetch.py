# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The models and voices asked for, downloaded in the background (grillo/model_fetch.py), and how the supervisor
uses them. No network: the downloads are fakes that only say what they were asked for."""

import json
import threading
import time
from types import SimpleNamespace

import pytest

from grillo import download_voices, install_mode, model_fetch, model_files
from grillo.i18n import _
from grillo.model_download import DownloadError, NoRoom

PAOLA, SERENA, UGO = "it_IT-paola-medium", "it_IT-serena-medium", "it_IT-ugo-medium"
DEFAULTS = {"general.start_assistant": False, "listening.whisper": "small", "decider.engine": "local",
            "smart.classifier": True, "assistant.voice_engine": "reader", "assistant.voice_piper": "",
            "reader.engine": "onecore", "reader.voice_piper": "", "reader.voice_by_language": False, "reader.voice_by_language_download": True, "updates.mode": "ask", "general.start_reader": True,
            "general.first_start_done": True}
MENU = _("Download the missing models")


def settings(**values):
    """A read() over the defaults of a new Windows install, with values changed ("general__start_assistant")."""
    chosen = {**DEFAULTS, **{k.replace("__", "."): v for k, v in values.items()}}
    return chosen.__getitem__


@pytest.fixture
def disk(tmp_path, monkeypatch):
    """What is on the disk, faked: the items present ("whisper", "piper:<voice>"); the data folder in tmp_path."""
    state = SimpleNamespace(present=set(), downloads=[], data=tmp_path)
    monkeypatch.setattr(install_mode, "data_dir", lambda root=None: tmp_path)
    monkeypatch.setattr(model_files, "find", lambda group: tmp_path if group in state.present else None)
    monkeypatch.setattr(download_voices, "present", lambda voice, where: "piper:" + voice["nome"] in state.present)
    monkeypatch.setattr(download_voices, "folder", lambda: tmp_path / "piper")

    def download(item, stopped):
        state.downloads.append(item)
        state.present.add(item)
        return True

    state.download = download
    return state


def fetcher(disk, read=None, download=None, on_ready=None):
    spoken, stopped = [], threading.Event()
    f = model_fetch.Fetcher(spoken.append, stopped, read or settings(), on_ready or (lambda item: None),
                            download=download or disk.download)
    f.spoken, f.stop = spoken, stopped
    return f


def run(f, until, timeout=5.0):
    """f.loop() in a thread until until() is true (or timeout), then Grillo closes."""
    t = threading.Thread(target=f.loop, daemon=True)
    t.start()
    end = time.monotonic() + timeout
    while not until() and time.monotonic() < end:
        time.sleep(0.01)
    ok = until()
    f.stop.set()
    t.join(5)
    assert not t.is_alive(), "the loop must end at once when Grillo closes"
    assert ok, "the condition never came true"


# --- what the settings need -------------------------------------------------------------------------------------

@pytest.mark.parametrize("values, expected", [
    ({}, []),                                                                        # a new install: nothing
    ({"general__start_assistant": True}, ["whisper", "decisore", "classificatore"]),  # the reader's voice
    ({"general__start_assistant": True, "listening__whisper": "base"}, ["decisore", "classificatore"]),
    ({"general__start_assistant": True, "decider__engine": "jev"}, ["whisper", "classificatore"]),
    ({"general__start_assistant": True, "smart__classifier": False}, ["whisper", "decisore"]),
    ({"general__start_assistant": True, "assistant__voice_engine": "kokoro"},
     ["whisper", "decisore", "classificatore", "kokoro"]),
    ({"general__start_assistant": True, "assistant__voice_engine": "kokoro", "assistant__voice_piper": UGO},
     ["whisper", "decisore", "classificatore", "kokoro", "piper:" + UGO]),
    ({"general__start_assistant": True, "assistant__voice_engine": "piper"},
     ["whisper", "decisore", "classificatore", "piper:" + PAOLA]),
    ({"general__start_assistant": True, "assistant__voice_engine": "piper", "assistant__voice_piper": SERENA},
     ["whisper", "decisore", "classificatore", "piper:" + SERENA]),
    ({"assistant__voice_engine": "kokoro", "assistant__voice_piper": UGO}, []),       # the assistant is off
    ({"reader__engine": "piper"}, ["piper:" + PAOLA]),                                  # with the assistant off too
    ({"reader__engine": "piper", "reader__voice_piper": UGO}, ["piper:" + UGO]),
    ({"reader__engine": "piper", "assistant__voice_piper": SERENA}, ["piper:" + SERENA]),  # as the reader reads it
    ({"general__start_assistant": True, "assistant__voice_engine": "piper", "reader__engine": "piper"},
     ["whisper", "decisore", "classificatore", "piper:" + PAOLA]),                      # once
    ({"reader__engine": "piper", "reader__voice_piper": "my-own-voice"}, []),           # not in the catalog
])
def test_wanted(values, expected):
    assert model_fetch.wanted(settings(**values), PAOLA) == expected


def test_missing_and_megabytes(disk):
    disk.present.add("whisper")
    assert model_fetch.missing(["whisper", "decisore", "piper:" + PAOLA]) == ["decisore", "piper:" + PAOLA]
    paola = download_voices.from_catalog(PAOLA)
    assert model_fetch.megabytes(["decisore", "piper:" + PAOLA]) == round(
        (model_files.size("decisore") + sum(paola["dimensione"].values())) / 1e6)


@pytest.mark.parametrize("content", [
    b"", b"not json", b"[]", b'{"versione": 2, "elementi": ["whisper"]}', b'{"versione": 1, "elementi": "whisper"}',
    b'{"versione": 1}', b"\xff\xfe", b'{"versione": 1, "elementi": ["' + b"x" * 5000 + b'"]}',
])
def test_a_broken_or_foreign_request_is_empty(disk, content):
    (disk.data / "modelli").mkdir()
    (disk.data / "modelli" / model_fetch.REQUEST).write_bytes(content)
    assert model_fetch.requested() == []


def test_only_known_items_are_requested(disk):
    (disk.data / "modelli").mkdir()
    (disk.data / "modelli" / model_fetch.REQUEST).write_text(json.dumps(
        {"versione": 1, "elementi": ["whisper", "../../x", 3, "piper:nobody", "piper:" + UGO, "kokoro", "whisper"]}))
    assert model_fetch.requested() == ["whisper", "piper:" + UGO, "kokoro"]
    assert model_fetch.requested() == model_fetch.requested()  # reading it changes nothing


# --- the loop -----------------------------------------------------------------------------------------------------

def test_nothing_is_downloaded_without_a_request(disk):
    f = fetcher(disk, settings(general__start_assistant=True))
    run(f, lambda: f.spoken)
    time.sleep(0.1)
    assert disk.downloads == [] and model_fetch.requested() == []
    assert len(f.spoken) == 1 and MENU in f.spoken[0]


def test_nothing_is_said_when_nothing_is_missing(disk):
    disk.present.update({"whisper", "decisore", "classificatore"})
    f = fetcher(disk, settings(general__start_assistant=True))
    f.request(["whisper"])  # all present: not even a request
    t0 = time.monotonic()
    run(f, lambda: time.monotonic() - t0 > 0.3)
    assert f.spoken == [] and disk.downloads == [] and not (disk.data / "modelli" / model_fetch.REQUEST).exists()


def test_a_request_survives_a_restart(disk):
    first = fetcher(disk)
    first.request(["whisper", "piper:" + UGO])
    assert model_fetch.requested() == ["whisper", "piper:" + UGO]   # Grillo closes before downloading
    then = fetcher(disk, settings(general__start_assistant=True, smart__classifier=False, decider__engine="jev"))
    run(then, lambda: model_fetch.requested() == [] and len(then.spoken) == 2)
    assert disk.downloads == ["whisper", "piper:" + UGO]
    mb = model_fetch.megabytes(["whisper", "piper:" + UGO])
    assert then.spoken == [
        _("I am downloading what your settings need, about {mb} megabytes. You can keep working: I will tell you "
          "when it is ready.").format(mb=mb),
        _("The download is finished: everything is ready.")]
    assert not (disk.data / "modelli" / model_fetch.REQUEST).exists()


def test_a_request_while_downloading_adds_to_it(disk):
    go = threading.Event()

    def download(item, stopped):
        if item == "whisper":
            f.request(["kokoro"])
            go.set()
        return disk.download(item, stopped)

    f = fetcher(disk, download=download)
    f.request(["whisper"])
    run(f, lambda: len(f.spoken) == 2)
    assert disk.downloads == ["whisper", "kokoro"] and len(f.spoken) == 2   # one start, one end


def test_turning_the_assistant_off_stops_and_forgets(disk):
    started = threading.Event()
    attempts = []

    def download(item, stopped):
        attempts.append(item)
        if item == "whisper":
            started.set()
            while not stopped():
                time.sleep(0.01)
            return False
        return disk.download(item, stopped)

    f = fetcher(disk, download=download)
    f.request(["whisper", "decisore", "piper:" + UGO])
    t = threading.Thread(target=f.loop, daemon=True)
    t.start()
    assert started.wait(5)
    f.limit(model_fetch.wanted(settings(reader__engine="piper", reader__voice_piper=UGO), PAOLA))
    end = time.monotonic() + 5
    while "piper:" + UGO not in disk.present and time.monotonic() < end:
        time.sleep(0.01)
    f.stop.set()
    t.join(5)
    assert attempts == ["whisper", "piper:" + UGO]   # the reader's voice stays asked for
    assert model_fetch.requested() == []


def test_without_network_it_tries_again_and_says_it_once(disk):
    pauses = []

    def download(item, stopped):
        raise DownloadError("No network.")

    f = fetcher(disk, download=download)
    f._pause = lambda seconds: pauses.append(seconds) or (len(pauses) >= 5 and f.stop.set())
    f.request(["whisper"])
    run(f, lambda: len(pauses) >= 5)
    assert pauses == [60, 300, 900, 3600, 3600]
    assert f.spoken[1:] == ["No network. " + _("I will keep trying by myself.")]
    assert model_fetch.requested() == ["whisper"]   # for the next start


def test_a_new_request_ends_the_wait_at_once(disk):
    calls = []

    def download(item, stopped):
        calls.append(item)
        if len(calls) == 1:
            raise DownloadError("No network.")
        return disk.download(item, stopped)

    f = fetcher(disk, download=download)
    f.request(["whisper"])
    t = threading.Thread(target=f.loop, daemon=True)
    t.start()
    end = time.monotonic() + 5
    while not calls and time.monotonic() < end:
        time.sleep(0.01)
    time.sleep(0.1)          # waiting a minute now
    f.request(["kokoro"])
    while "kokoro" not in disk.present and time.monotonic() < end:
        time.sleep(0.01)
    f.stop.set()
    t.join(5)
    assert disk.downloads == ["whisper", "kokoro"] and not t.is_alive()


def test_no_room_is_said_once_and_waits_for_the_next_start(disk):
    calls, pauses = [], []

    def full(item, stopped):
        calls.append(item)
        raise NoRoom("No room.")

    f = fetcher(disk, download=full)
    f._pause = pauses.append
    f.request(["whisper"])
    run(f, lambda: len(f.spoken) == 2)
    time.sleep(0.2)
    assert calls == ["whisper"] and pauses == []
    assert f.spoken[1] == "No room. " + _("I will try again when Grillo starts again.")
    then = fetcher(disk)   # the next start
    run(then, lambda: disk.downloads == ["whisper"] and len(then.spoken) == 2)


def test_one_error_per_session(disk):
    def download(item, stopped):
        raise (NoRoom("No room.") if item == "kokoro" else DownloadError("No network."))

    attempts = []
    f = fetcher(disk, download=lambda item, stopped: attempts.append(item) or download(item, stopped))
    f._pause = lambda seconds: f.stop.set()
    f.request(["kokoro"])
    run(f, lambda: len(f.spoken) == 2)
    f.stop.clear()
    f.request(["whisper"])   # another try in the same session: it fails too, then the wait
    run(f, lambda: f.stop.is_set())
    assert attempts == ["kokoro", "whisper"]
    assert disk.downloads == [] and "No network." not in " ".join(f.spoken)
    no_room = "No room. " + _("I will try again when Grillo starts again.")
    assert [s for s in f.spoken if s.startswith("No room.")] == [no_room]


def test_one_that_fails_does_not_block_the_others(disk):
    attempts, pauses = [], []

    def download(item, stopped):
        attempts.append(item)
        if item == "whisper" and attempts.count("whisper") < 3:
            raise DownloadError("A downloaded model fails the check.")
        return disk.download(item, stopped)

    f = fetcher(disk, download=download)
    f._pause = pauses.append
    f.request(["whisper", "decisore", "kokoro"])
    run(f, lambda: "whisper" in disk.present)
    assert attempts == ["whisper", "decisore", "kokoro", "whisper", "whisper"] and pauses == [60, 300]
    assert len([s for s in f.spoken if "fails the check" in s]) == 1


def test_any_error_is_a_download_error(disk, caplog):
    calls = []

    def download(item, stopped):
        calls.append(item)
        if len(calls) == 1:
            raise ValueError("a bug")
        return disk.download(item, stopped)

    f = fetcher(disk, download=download)
    f._pause = lambda seconds: None
    f.request(["whisper"])
    run(f, lambda: disk.downloads == ["whisper"] and len(f.spoken) == 3)   # the thread goes on
    assert f.spoken[1] == (_("Something went wrong while downloading the models.") + " "
                           + _("I will keep trying by myself."))
    assert "a bug" in caplog.text


def test_a_new_request_starts_the_waits_again(disk):
    pauses = []

    def download(item, stopped):
        raise DownloadError("No network.")

    f = fetcher(disk, download=download)

    def pause(seconds):
        pauses.append(seconds)
        if len(pauses) == 2:
            f.request(["kokoro"])
        if len(pauses) == 4:
            f.stop.set()

    f._pause = pause
    f.request(["whisper"])
    run(f, lambda: len(pauses) >= 4)
    assert pauses == [60, 300, 60, 300]


def test_asking_again_for_what_waits_starts_the_waits_again(disk):
    pauses = []

    def download(item, stopped):
        raise DownloadError("No network.")

    f = fetcher(disk, download=download)

    def pause(seconds):
        pauses.append(seconds)
        if len(pauses) == 2:
            f.request(["whisper"])   # the menu item, for what is already asked for
        if len(pauses) == 4:
            f.stop.set()

    f._pause = pause
    f.request(["whisper"])
    run(f, lambda: len(pauses) >= 4)
    assert pauses == [60, 300, 60, 300]


def test_asking_again_for_what_waits_ends_the_wait_at_once(disk):
    calls = []

    def download(item, stopped):
        calls.append(item)
        if len(calls) == 1:
            raise DownloadError("No network.")
        return disk.download(item, stopped)

    f = fetcher(disk, download=download)
    f.request(["whisper"])
    t = threading.Thread(target=f.loop, daemon=True)
    t.start()
    end = time.monotonic() + 5
    while not calls and time.monotonic() < end:
        time.sleep(0.01)
    time.sleep(0.1)          # waiting a minute now
    f.request(["whisper"])
    while "whisper" not in disk.present and time.monotonic() < end:
        time.sleep(0.01)
    f.stop.set()
    t.join(5)
    assert disk.downloads == ["whisper"] and not t.is_alive()


def test_a_request_during_a_download_with_no_room_is_not_lost(disk):
    def download(item, stopped):
        if item == "kokoro":
            f.request(["piper:" + UGO])
            raise NoRoom("No room.")
        return disk.download(item, stopped)

    f = fetcher(disk, download=download)
    f.request(["kokoro"])
    run(f, lambda: disk.downloads == ["piper:" + UGO])


def test_whisper_ready_starts_the_assistant_before_the_rest(disk):
    events = []

    def download(item, stopped):
        events.append(("download", item))
        return disk.download(item, stopped)

    f = fetcher(disk, download=download, on_ready=lambda item: events.append(("ready", item)))
    f.request(["piper:" + PAOLA, "classificatore", "decisore", "whisper"])
    run(f, lambda: len(events) == 8)
    assert events == [("download", "whisper"), ("ready", "whisper"), ("download", "decisore"), ("ready", "decisore"),
                      ("download", "classificatore"), ("ready", "classificatore"),
                      ("download", "piper:" + PAOLA), ("ready", "piper:" + PAOLA)]


def test_updates_off_does_not_stop_a_request(disk):
    f = fetcher(disk, settings(updates__mode="off"))
    f.request(["whisper"])
    run(f, lambda: disk.downloads == ["whisper"])


def test_the_real_download_puts_the_groups_in_the_data_folder(disk, monkeypatch):
    seen = []
    monkeypatch.setattr(model_fetch, "download_group",
                        lambda group, folder, stopped: seen.append((group, folder)) or True)
    voices = []
    monkeypatch.setattr(download_voices, "download", lambda voice, stopped=None: voices.append(voice["nome"]))
    assert model_fetch.fetch("decisore", lambda: False) and model_fetch.fetch("piper:" + UGO, lambda: False)
    assert seen == [("decisore", disk.data / "modelli")] and voices == [UGO]


@pytest.mark.parametrize("raised, expected", [
    (download_voices.NoRoomForVoice("No room."), NoRoom), (download_voices.TaskRefused("Refused."), model_fetch.Refused)])
def test_a_voice_s_full_disk_and_the_task_s_refusal_keep_their_kind(disk, monkeypatch, raised, expected):
    def broken(voice, stopped=None):
        raise raised

    monkeypatch.setattr(download_voices, "download", broken)
    with pytest.raises(expected, match=str(raised)):
        model_fetch.fetch("piper:" + UGO, lambda: False)


def test_a_refused_voice_is_not_downloaded_again_in_this_session(disk):
    """All-users install: the system task said no. Each try would download the 63 MB again: it is said once, with its
    reason, the others go on, and nothing waits to try it again; the menu item (asking again) tries it."""
    attempts, pauses = [], []

    def download(item, stopped):
        attempts.append(item)
        if item.startswith("piper:"):
            raise model_fetch.Refused("The task said no.")
        return disk.download(item, stopped)

    f = fetcher(disk, download=download)
    f._pause = pauses.append
    f.request(["piper:" + UGO, "whisper"])
    run(f, lambda: len(f.spoken) == 2)
    time.sleep(0.2)
    assert attempts == ["whisper", "piper:" + UGO] and pauses == []
    assert f.spoken[1:] == ["The task said no."]
    assert f.pending() == ["piper:" + UGO] == model_fetch.requested()   # for the next start
    f.stop.clear()
    f.request(["piper:" + UGO])   # asked again
    run(f, lambda: attempts.count("piper:" + UGO) == 2)
    time.sleep(0.1)
    assert f.spoken[1:] == ["The task said no."] and pauses == []


def test_a_voice_that_fails_is_a_download_error(disk, monkeypatch):
    def broken(voice, stopped=None):
        raise download_voices.VoiceError("Bad voice.")

    monkeypatch.setattr(download_voices, "download", broken)
    with pytest.raises(DownloadError, match="Bad voice."):
        model_fetch.fetch("piper:" + UGO, lambda: False)
    assert model_fetch.fetch("piper:" + UGO, lambda: True) is False   # stopped: not an error


def test_the_true_reason_of_a_failed_voice_is_logged(disk, monkeypatch, caplog):
    """The spoken sentence says only "check the connection": the log keeps what really happened."""
    def broken(voice, stopped=None):
        try:
            raise ConnectionRefusedError(10061, "refused")
        except OSError as e:
            raise download_voices.VoiceError("Cannot download the voice.") from e

    monkeypatch.setattr(download_voices, "download", broken)
    with caplog.at_level("INFO", logger="grillo.model_fetch"), pytest.raises(DownloadError):
        model_fetch.fetch("piper:" + UGO, lambda: False)
    assert "piper:" + UGO in caplog.text and "ConnectionRefusedError" in caplog.text and "10061" in caplog.text


def test_a_request_for_the_next_start_joins_the_one_there(disk):
    """The settings window without Grillo (--settings): the same file, read by the Fetcher at the next start."""
    model_fetch._save(["whisper"])
    model_fetch.ask_at_start(["kokoro", "piper:" + UGO, "whisper", "nonsense"])
    assert model_fetch.requested() == ["whisper", "kokoro", "piper:" + UGO]
    f = fetcher(disk, read=settings(general__start_assistant=True, assistant__voice_engine="kokoro",
                                    reader__engine="piper", reader__voice_piper=UGO))
    run(f, lambda: len(disk.downloads) == 3)
    assert disk.downloads == ["whisper", "kokoro", "piper:" + UGO] and model_fetch.requested() == []


# --- the supervisor -------------------------------------------------------------------------------------------------

@pytest.fixture
def supervisor_(monkeypatch, disk):
    from grillo import supervisor

    monkeypatch.setattr(supervisor.sys, "platform", "win32")
    values = dict(DEFAULTS)
    monkeypatch.setattr(supervisor, "read", values.__getitem__)
    monkeypatch.setattr(supervisor.settings.SETTINGS, "reload", lambda: None)
    origins = {}
    monkeypatch.setattr(supervisor.settings.SETTINGS, "origin", lambda key: origins.get(key, "utente"))
    s = supervisor.Supervisor.__new__(supervisor.Supervisor)
    s.origins = origins
    s.exit, s.busy, s.restarted = threading.Event(), False, []
    s.fetcher = SimpleNamespace(asked=[], kept=[], pending=lambda: [],
                                request=lambda items: s.fetcher.asked.append(items),
                                limit=lambda items: s.fetcher.kept.append(items), told=[],
                                tell_what_is_missing=lambda: s.fetcher.told.append(True),
                                wanted=lambda: model_fetch.wanted(values.__getitem__, PAOLA))
    s.restart = lambda who, **k: s.restarted.append(who)
    s.values = values
    return s


@pytest.mark.parametrize("asked", [True, False])
def test_the_installers_request_comes_before_the_loop(supervisor_, asked):
    s = supervisor_
    s.values["general.start_assistant"] = True
    s.download_asked = asked
    order = []
    s.fetcher.request = lambda items: order.append(("request", items))
    s.fetcher.limit = lambda items: order.append(("limit", items))
    s.fetcher.loop = lambda: order.append(("loop",))
    s._start_models()
    deadline = time.monotonic() + 5
    while ("loop",) not in order and time.monotonic() < deadline:
        time.sleep(0.01)
    assistant = ["whisper", "decisore", "classificatore"]
    assert order == [("limit", assistant)] + ([("request", assistant)] if asked else []) + [("loop",)]


@pytest.mark.parametrize("asked", [True, False])
def test_a_request_kept_from_before_follows_the_settings_of_now(supervisor_, disk, asked):
    """richiesta.json asks for the assistant and Kokoro, but the assistant was turned off while Grillo was closed (or
    a reinstall without boxes, or a policy): at the start nothing is announced nor downloaded, and the file goes."""
    s = supervisor_
    s.download_asked = asked
    model_fetch._save(["whisper", "decisore", "classificatore", "kokoro"])
    f = fetcher(disk, read=s.values.__getitem__)
    f.loop = lambda: None
    s.fetcher = f
    s._start_models()
    assert f.pending() == [] and model_fetch.requested() == []
    assert not (disk.data / "modelli" / model_fetch.REQUEST).exists()
    f.tell_what_is_missing()
    assert f._next() == (None, None, "")   # what the loop does first: nothing to download, nothing to say
    assert f.spoken == [] and disk.downloads == []


def test_a_request_kept_from_before_keeps_what_the_settings_use(supervisor_, disk):
    s = supervisor_
    s.download_asked = False
    s.values.update({"general.start_assistant": True, "assistant.voice_engine": "reader"})
    model_fetch._save(["whisper", "decisore", "classificatore", "kokoro"])
    f = fetcher(disk, read=s.values.__getitem__)
    f.loop = lambda: None
    s.fetcher = f
    s._start_models()
    assert f.pending() == ["whisper", "decisore", "classificatore"] == model_fetch.requested()


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_a_change_of_the_settings_asks_on_both_systems(supervisor_, monkeypatch, platform):
    from grillo import supervisor

    monkeypatch.setattr(supervisor.sys, "platform", platform)
    s = supervisor_
    s.secure_notified = False
    started = threading.Event()
    s._models_wanted = lambda keys: started.set()
    s._settings_changed({"general.start_assistant"})
    assert started.wait(5)


def test_on_the_mac_the_loop_starts_too(supervisor_, monkeypatch):
    from grillo import supervisor

    monkeypatch.setattr(supervisor.sys, "platform", "darwin")
    s, started = supervisor_, threading.Event()
    s.download_asked = False
    s.fetcher.loop = started.set
    s._start_models()
    assert started.wait(5) and s.fetcher.asked == []


@pytest.mark.parametrize("done", [True, False])
def test_on_the_mac_nothing_is_said_missing_before_the_guide(disk, monkeypatch, done):
    """There the assistant is on from the start, and the guide asks for its models: until it is done the sentence
    would only talk over it."""
    monkeypatch.setattr(model_fetch.sys, "platform", "darwin")
    f = fetcher(disk, read=settings(general__start_assistant=True, general__first_start_done=done))
    looked = []
    f._next = lambda: looked.append(True) or (None, None, "")
    run(f, lambda: looked)
    assert bool(f.spoken) is done and disk.downloads == []


def _starts(disk, times, **values):
    """What is said by a Grillo that starts times times with these settings."""
    spoken = []
    for _n in range(times):
        f = fetcher(disk, read=settings(**values))
        f.tell_what_is_missing()
        spoken += f.spoken
    return spoken


def test_on_the_mac_what_is_missing_is_said_once(disk, monkeypatch):
    """There the defaults want a Piper voice and models that whoever already has Grillo may never have had."""
    monkeypatch.setattr(model_fetch.sys, "platform", "darwin")
    everything = dict(general__start_assistant=True, reader__engine="piper")
    assert len(_starts(disk, 3, **everything)) == 1
    disk.present |= {"whisper"}   # one less: nothing new to say
    assert _starts(disk, 2, **everything) == []
    assert len(_starts(disk, 2, **everything, assistant__voice_engine="kokoro")) == 1   # one more: another set


def test_on_the_mac_what_comes_to_miss_again_is_said_again(disk, monkeypatch):
    monkeypatch.setattr(model_fetch.sys, "platform", "darwin")
    assert len(_starts(disk, 2, reader__engine="piper")) == 1
    disk.present |= {"piper:" + PAOLA}
    assert _starts(disk, 1, reader__engine="piper") == []
    disk.present.clear()
    assert len(_starts(disk, 2, reader__engine="piper")) == 1


def test_on_the_mac_the_models_of_an_assistant_that_is_off_are_not_named(disk, monkeypatch):
    monkeypatch.setattr(model_fetch.sys, "platform", "darwin")
    assert _starts(disk, 1, reader__engine="apple", assistant__voice_engine="kokoro") == []


@pytest.mark.parametrize("content", [b"", b"[1, 2]", b"{}", b"\xff", b'{"versione": 1, "elementi": 3}'])
def test_on_the_mac_a_broken_memory_of_what_was_said_says_it_again(disk, monkeypatch, content):
    monkeypatch.setattr(model_fetch.sys, "platform", "darwin")
    (disk.data / "modelli").mkdir(exist_ok=True)
    (disk.data / "modelli" / model_fetch.TOLD).write_bytes(content)
    assert len(_starts(disk, 2, reader__engine="piper")) == 1


def test_on_windows_what_is_missing_is_said_at_every_start(disk, monkeypatch):
    monkeypatch.setattr(model_fetch.sys, "platform", "win32")
    assert len(_starts(disk, 3, reader__engine="piper")) == 3
    assert not (disk.data / "modelli").exists()


def test_the_daily_check_hears_the_voices_of_the_settings(supervisor_):
    s = supervisor_
    assert s._wanted_voices() == set()
    s.values.update({"reader.engine": "piper", "general.start_assistant": True, "assistant.voice_engine": "kokoro",
                     "assistant.voice_piper": UGO})
    assert s._wanted_voices() == {UGO}
    s.values["reader.voice_piper"] = SERENA
    assert s._wanted_voices() == {UGO, SERENA}


def test_a_change_of_the_five_keys_asks_for_what_is_missing(supervisor_):
    s = supervisor_
    s.values["general.start_assistant"] = True
    s._models_wanted({"general.start_assistant"})
    assert s.fetcher.asked == [["whisper", "decisore", "classificatore"]]
    assert s.fetcher.kept == [["whisper", "decisore", "classificatore"]]   # what the settings use stays asked for


def test_turning_the_assistant_off_keeps_only_the_readers_voice(supervisor_):
    s = supervisor_
    s.values.update({"reader.engine": "piper", "reader.voice_piper": UGO})
    s._models_wanted({"general.start_assistant"})
    assert s.fetcher.kept == [["piper:" + UGO]] and s.fetcher.asked == [[]]


def test_only_what_the_changed_keys_bring_is_asked_for(supervisor_):
    s = supervisor_
    s.values.update({"general.start_assistant": True, "reader.engine": "piper", "reader.voice_piper": UGO})
    s._models_wanted({"reader.voice_piper"})    # the assistant's models were never asked for
    s.values.update({"assistant.voice_engine": "kokoro", "assistant.voice_piper": SERENA})
    s._models_wanted({"assistant.voice_engine", "reader.rate"})
    s._models_wanted({"general.start_assistant"})
    assert s.fetcher.asked == [["piper:" + UGO], ["kokoro", "piper:" + SERENA],
                               ["whisper", "decisore", "classificatore", "kokoro", "piper:" + SERENA, "piper:" + UGO]]
    assert s.fetcher.told == []
    every = ["whisper", "decisore", "classificatore", "kokoro", "piper:" + SERENA, "piper:" + UGO]
    assert s.fetcher.kept == [["whisper", "decisore", "classificatore", "piper:" + UGO], every, every]


def test_leaving_kokoro_stops_its_download(supervisor_, disk):
    """The assistant's voice changed from Kokoro to the reader's while Kokoro is being downloaded: its 354 MB stop
    and it is no longer asked for; what the assistant still uses stays."""
    s = supervisor_
    s.values.update({"general.start_assistant": True, "assistant.voice_engine": "kokoro"})
    started, ended = threading.Event(), []

    def slow(item, stopped):
        if item != "kokoro":
            return disk.download(item, stopped)
        started.set()
        while not stopped():
            time.sleep(0.01)
        ended.append(item)
        return False

    disk.present.update({"whisper", "decisore", "classificatore"})
    s.fetcher = f = fetcher(disk, read=s.values.__getitem__, download=slow)
    f.request(["kokoro"])
    t = threading.Thread(target=f.loop, daemon=True)
    t.start()
    assert started.wait(5)
    s.values["assistant.voice_engine"] = "reader"
    s._models_wanted({"assistant.voice_engine"})
    deadline = time.monotonic() + 5
    while not ended and time.monotonic() < deadline:
        time.sleep(0.01)
    f.stop.set()
    t.join(5)
    assert ended == ["kokoro"] and f.pending() == [] and model_fetch.requested() == []


def test_the_assistants_voice_asks_nothing_with_the_assistant_off(supervisor_):
    s = supervisor_
    s.values["assistant.voice_engine"] = "kokoro"
    s._models_wanted({"assistant.voice_engine"})
    assert s.fetcher.asked == [[]]


@pytest.mark.parametrize("origin", ["criteri", "bloccata", "ambiente"])
def test_a_policy_is_not_a_request(supervisor_, origin):
    s = supervisor_
    s.values["general.start_assistant"] = True
    s.origins["general.start_assistant"] = origin
    s._models_wanted({"general.start_assistant"})
    assert s.fetcher.asked == [[]] and s.fetcher.told == [True]   # the usual sentence says what is missing


def test_the_menu_item_asks_for_everything_missing(supervisor_, disk):
    s = supervisor_
    s.values.update({"general.start_assistant": True, "reader.engine": "piper"})
    disk.present.add("decisore")
    s._message("interfaccia", {"t": "scarica_modelli"}, b"")
    deadline = time.monotonic() + 5
    while not s.fetcher.asked and time.monotonic() < deadline:
        time.sleep(0.01)
    assert s.fetcher.asked == [["whisper", "classificatore", "piper:" + PAOLA]]


def test_the_menu_item_works_on_the_mac(supervisor_, monkeypatch):
    from grillo import supervisor

    monkeypatch.setattr(supervisor.sys, "platform", "darwin")
    s, asked = supervisor_, threading.Event()
    s._models_asked = asked.set
    s._message("interfaccia", {"t": "scarica_modelli"}, b"")
    assert asked.wait(5)


def test_on_the_mac_the_voice_of_the_other_language_counts(monkeypatch):
    monkeypatch.setattr(model_fetch.sys, "platform", "darwin")
    read = settings(reader__engine="piper", reader__voice_by_language=True)
    other = model_fetch.other_voices(read, PAOLA)
    assert len(other) == 1 and other[0].startswith("piper:en_")
    assert model_fetch.other_voices(settings(reader__engine="apple", reader__voice_by_language=True), PAOLA) == []


def test_other_keys_ask_for_nothing(supervisor_):
    s = supervisor_
    started = []
    s._models_wanted = started.append
    s.secure_notified = False
    s._settings_changed({"listening.whisper", "reader.rate"})
    time.sleep(0.2)
    assert started == []
    s._settings_changed({"reader.voice_piper", "reader.rate"})
    deadline = time.monotonic() + 5
    while not started and time.monotonic() < deadline:
        time.sleep(0.01)
    assert started == [{"reader.voice_piper", "reader.rate"}]


def test_whisper_and_the_last_item_restart_the_assistant(supervisor_):
    s = supervisor_
    s.values.update({"general.start_assistant": True, "assistant.voice_engine": "kokoro"})
    pending = ["decisore", "kokoro"]   # what is left when the item is ready
    s.fetcher.pending = lambda: pending
    s._models_ready("whisper")
    pending.remove("decisore")
    s._models_ready("decisore")   # kokoro is still to come: no restart
    pending.remove("kokoro")
    s._models_ready("kokoro")     # the last one
    deadline = time.monotonic() + 5
    while len(s.restarted) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    time.sleep(0.1)
    assert s.restarted == ["assistente", "assistente"]


@pytest.mark.parametrize("engine, item", [("kokoro", "kokoro"), ("piper", "piper:" + PAOLA)])
def test_the_assistants_voice_restarts_it_while_another_model_keeps_failing(supervisor_, engine, item):
    s = supervisor_
    s.values.update({"general.start_assistant": True, "assistant.voice_engine": engine})
    s.fetcher.pending = lambda: ["classificatore"]   # failing again and again
    s._models_ready(item)
    deadline = time.monotonic() + 5
    while not s.restarted and time.monotonic() < deadline:
        time.sleep(0.01)
    assert s.restarted == ["assistente"]


def test_the_reserve_voice_waits_for_the_last_model(supervisor_):
    """With Kokoro the Piper voice is only in reserve: Kokoro restarts the assistant, the reserve does not again."""
    s = supervisor_
    s.values.update({"general.start_assistant": True, "assistant.voice_engine": "kokoro", "assistant.voice_piper": UGO})
    s.fetcher.pending = lambda: ["classificatore"]
    s._models_ready("piper:" + UGO)
    time.sleep(0.2)
    assert s.restarted == []


def test_the_assistant_restarts_only_when_it_is_not_busy(supervisor_):
    s = supervisor_
    s.values["general.start_assistant"] = True
    s.busy = True
    s._models_ready("whisper")
    time.sleep(0.3)
    assert s.restarted == []
    s.busy = False
    deadline = time.monotonic() + 5
    while not s.restarted and time.monotonic() < deadline:
        time.sleep(0.01)
    assert s.restarted == ["assistente"]


def test_a_readers_voice_restarts_the_reader(supervisor_):
    s = supervisor_
    s.values.update({"reader.engine": "piper", "reader.voice_piper": UGO})
    s._models_ready("piper:" + UGO)
    s._models_ready("piper:" + SERENA)   # not the reader's: nothing
    deadline = time.monotonic() + 5
    while not s.restarted and time.monotonic() < deadline:
        time.sleep(0.01)
    time.sleep(0.1)
    assert s.restarted == ["nucleo"]
    s.values["general.start_reader"] = False   # turned off: a voice does not start it
    s._models_ready("piper:" + UGO)
    time.sleep(0.2)
    assert s.restarted == ["nucleo"]


def test_the_voice_of_the_other_language_does_not_restart_a_reader_with_a_voice_of_its_own(supervisor_, monkeypatch):
    """A Piper voice added by the person is not in the catalog: the first voice to download is not the reader's."""
    monkeypatch.setattr(model_fetch.sys, "platform", "win32")
    s = supervisor_
    s.values.update({"reader.engine": "piper", "reader.voice_piper": "it_IT-mine-medium",
                     "reader.voice_by_language": True})
    other, = model_fetch.for_reader(s.values.get, PAOLA)
    s._models_ready(other)
    time.sleep(0.2)
    assert s.restarted == []


@pytest.mark.parametrize("own", ["it_IT-mine-medium", PAOLA])
def test_the_other_language_s_voice_refused_leaves_the_setting_on(settings_tmp, monkeypatch, own):
    """The question of the settings window, without the window (it needs Windows: test_settings_window_windows)."""
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from grillo.ui import settings_window

    monkeypatch.setattr(model_fetch.sys, "platform", "win32")
    monkeypatch.setattr(model_fetch, "_present", lambda item: item == "piper:" + PAOLA)
    settings_tmp.set("reader.engine", "piper")
    settings_tmp.set("reader.voice_piper", own)
    monkeypatch.setattr(settings_window.I, "SETTINGS", settings_tmp)
    asked = []
    monkeypatch.setattr(widgets.QMessageBox, "question",
                        lambda *a: asked.append(a[2]) or widgets.QMessageBox.No)
    chosen = {"reader.voice_by_language": True}

    def value(key):
        return chosen.get(key, settings_tmp.value(key))

    control = SimpleNamespace(property=lambda name: None)
    window = SimpleNamespace(controls=dict.fromkeys(model_fetch.KEYS, control), ui=SimpleNamespace(alone=False),
                             _value=value, _chosen=value, aggiorna=lambda keys: None,
                             advanced=SimpleNamespace(isChecked=lambda: False), _show_advanced=lambda on: None)
    assert settings_window.SettingsWindow._models_to_download(window) == set()  # saved: a voice of the system reads
    assert len(asked) == 1
    assert settings_tmp.value("reader.voice_by_language_download") is False


def test_an_assistant_turned_off_is_not_started_by_a_model(supervisor_):
    s = supervisor_
    s._models_ready("whisper")
    time.sleep(0.2)
    assert s.restarted == []
