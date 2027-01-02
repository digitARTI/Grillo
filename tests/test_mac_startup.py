# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader's start and exit on macOS (grillo/mac/startup.py and reader_start.main): the permissions, VoiceOver, the Caps
Lock remap, the guardian and its beat, and Grillo+F5 that hands the Mac to VoiceOver and back. Nothing real is
touched: safety, the guardian and the permissions are fakes."""

import sys
import threading
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")

from conftest import _FakeVoice  # noqa: E402


@pytest.fixture
def fakes(monkeypatch, tmp_path, settings_tmp):
    """startup with its doors to the system replaced: what it asked is in calls (in order), what it said in said."""
    from grillo.mac import startup

    calls = []
    state = {"accessibility": True, "input": True, "voiceover": False}

    def remap(on):
        calls.append(("remap", on))

    def voiceover(on):
        calls.append(("voiceover", on))
        state["voiceover"] = on

    monkeypatch.setattr(startup.safety, "remap_caps_lock", remap)
    monkeypatch.setattr(startup.safety, "voiceover_running", lambda: state["voiceover"])
    monkeypatch.setattr(startup.safety, "voiceover", voiceover)
    monkeypatch.setattr(startup.guardian, "start", lambda hb: calls.append(("start", hb)))
    monkeypatch.setattr(startup.guardian, "beat", lambda hb: calls.append(("beat", hb)))
    monkeypatch.setattr(startup.guardian, "bye", lambda hb: calls.append(("bye", hb)))
    monkeypatch.setattr(startup.permissions, "accessibility", lambda ask=False: state["accessibility"])
    monkeypatch.setattr(startup.permissions, "input_monitoring", lambda ask=False: state["input"])
    monkeypatch.setattr(startup.permissions, "open_pane", lambda which: calls.append(("pane", which)))
    said = []
    heartbeat = tmp_path / "reader.heartbeat"
    sessions = []

    def begin(**options):
        s = startup.begin(said.append, heartbeat=heartbeat, **options)
        sessions.append(s)
        return s

    yield startup, begin, calls, state, said, heartbeat
    for s in sessions:
        s.end()


def test_missing_permissions_are_said_and_the_pane_opens(fakes):
    from grillo.i18n import _

    startup, begin, calls, state, said, heartbeat = fakes
    state["accessibility"] = False
    begin()
    assert ("pane", "accessibility") in calls
    assert said == [_("Grillo cannot read the windows yet: in System Settings, Privacy and security, Accessibility, "
                      "turn on the program you started Grillo from, then start Grillo again.")]


def test_missing_input_monitoring_is_said_and_its_pane_opens(fakes):
    from grillo.i18n import _

    startup, begin, calls, state, said, heartbeat = fakes
    state["input"] = False
    begin()
    assert ("pane", "input") in calls and ("pane", "accessibility") not in calls
    assert said == [_("Grillo cannot hear the keys yet: in System Settings, Privacy and security, Input monitoring, "
                      "turn on the program you started Grillo from, then start Grillo again.")]


def test_voiceover_on_is_turned_off_and_said(fakes):
    from grillo.i18n import _

    startup, begin, calls, state, said, heartbeat = fakes
    state["voiceover"] = True
    session = begin()
    assert ("voiceover", False) in calls
    assert said == [_("VoiceOver was on: Grillo has turned it off. Grillo plus F5 hands the Mac back to VoiceOver.")]
    session.end()
    # It was on when Grillo started: it is on again when Grillo leaves.
    assert [c for c in calls if c[0] == "voiceover"][-1] == ("voiceover", True)


def test_the_core_says_when_its_greeting_is_over(monkeypatch, settings_tmp):
    """The supervisor opens the first-run guide then: a window opened before would cut the words about VoiceOver."""
    reader = pytest.importorskip("grillo.reader_start")
    from types import SimpleNamespace

    from grillo import core

    order, closed = [], threading.Event()

    class Voice:
        looks = 0

        def say(self, text, **k):
            order.append(text)

        def speak(self):
            self.looks += 1
            order.append("speaking" if self.looks < 3 else "silent")
            return self.looks < 3

    class Reader:
        def __init__(self, *a, **k):
            self.closed, self.voice, self.with_voiceover = closed, Voice(), False
            self.keys = SimpleNamespace(ok=True, grillo_name="Caps Lock")
            self.receivers = SimpleNamespace(close=lambda: None)

        def ready_flag(self, seconds):
            return True

        def _turn_off_touchpad(self):
            pass

    class Core:
        def __init__(self, reader, session=None):
            pass

        def ready_flag(self):
            order.append("ready")

        def greeted(self):
            order.append("greeted")

    rounds = iter([False] * 5 + [True])
    monkeypatch.setattr(core, "Core", Core)
    monkeypatch.setattr(reader, "Reader", Reader)
    monkeypatch.setattr(reader, "warm_vision", lambda: None)
    monkeypatch.setattr(reader, "_other_readers", lambda: [])
    monkeypatch.setattr(reader, "_wait_closed", lambda c, seconds: next(rounds))
    reader._serve(True, ["about VoiceOver"])
    assert order[0] == "ready" and order[1].endswith("about VoiceOver")
    assert order[2:] == ["speaking", "speaking", "silent", "greeted"]   # once


VOICEOVER_WAS_ON = "VoiceOver was on: Grillo has turned it off. Grillo plus F5 hands the Mac back to VoiceOver."


def test_restarted_core_keeps_the_state_of_the_start(fakes, monkeypatch):
    """The core fell, its guardian turned VoiceOver on: the new core turns it off again, but does not take it for the
    state of the start, nor says it was on."""
    from grillo.i18n import _

    startup, begin, calls, state, said, heartbeat = fakes
    monkeypatch.setenv("GRILLO_RESTARTED", "1")
    state["voiceover"] = True
    session = begin(voiceover_at_start=False)
    assert ("voiceover", False) in calls
    assert session.voiceover_was_on is False
    assert _(VOICEOVER_WAS_ON) not in said


@pytest.mark.parametrize("restarted, told", [(True, False), (False, True)])
def test_voiceover_on_at_start_is_said_only_at_the_first_start(fakes, monkeypatch, restarted, told):
    from grillo.i18n import _

    startup, begin, calls, state, said, heartbeat = fakes
    if restarted:
        monkeypatch.setenv("GRILLO_RESTARTED", "1")
    else:
        monkeypatch.delenv("GRILLO_RESTARTED", raising=False)
    state["voiceover"] = True
    session = begin(voiceover_at_start=True)
    assert session.voiceover_was_on is True and ("voiceover", False) in calls
    assert (_(VOICEOVER_WAS_ON) in said) is told


def test_end_after_restart_puts_voiceover_as_at_start(fakes, monkeypatch):
    startup, begin, calls, state, said, heartbeat = fakes
    monkeypatch.setenv("GRILLO_RESTARTED", "1")
    state["voiceover"] = True  # turned on by the guardian of the core that fell
    begin(voiceover_at_start=False).end()
    assert [c for c in calls if c[0] == "voiceover"] == [("voiceover", False)]  # off at the start: off at the end


def test_handed_over_core_leaves_voiceover_on(fakes, monkeypatch):
    """The core fell while the Mac was in VoiceOver's hands (Grillo+F5): the new one does not take it away."""
    startup, begin, calls, state, said, heartbeat = fakes
    monkeypatch.setenv("GRILLO_RESTARTED", "1")
    state["voiceover"] = True
    session = begin(voiceover_at_start=False, handed_over=True)
    assert ("voiceover", False) not in calls and state["voiceover"]
    assert ("remap", True) in calls  # the Grillo key still works: Grillo+F5 brings Grillo back
    session.end()
    assert not [c for c in calls if c[0] == "voiceover"]


def test_end_of_a_restart_leaves_voiceover_to_the_new_core(fakes):
    """A deliberate restart (a reader setting, Finish in the guide): turning VoiceOver on here would give two voices
    until the new core turns it off again. Caps Lock is still put back: the new core may not want it any more."""
    startup, begin, calls, state, said, heartbeat = fakes
    state["voiceover"] = True
    session = begin(voiceover_at_start=True)
    assert ("voiceover", False) in calls
    session.restarting = True
    session.end()
    assert ("voiceover", True) not in calls and not state["voiceover"]
    bye = calls.index(("bye", heartbeat))
    assert ("remap", False) in calls[:bye]


def test_the_final_end_still_puts_voiceover_back(fakes):
    startup, begin, calls, state, said, heartbeat = fakes
    state["voiceover"] = True
    session = begin(voiceover_at_start=True)
    assert session.restarting is False
    session.end()
    assert ("voiceover", True) in calls


@pytest.mark.parametrize("msg, restarting", [({"t": "esci"}, False), ({"t": "esci", "riavvio": True}, True)])
def test_exit_for_a_restart_reaches_the_reader_and_the_session(monkeypatch, msg, restarting):
    import queue
    from types import SimpleNamespace

    from grillo import core, reader

    c = core.Core.__new__(core.Core)
    c.l = SimpleNamespace(_q=queue.Queue(), closing=threading.Event(), voice=None)
    c.l.closing.set()
    c.session = SimpleNamespace()
    c._message(msg, b"")
    assert c.l._q.get_nowait() == ("esci",)
    assert getattr(c.l, "restarting", False) is restarting
    assert getattr(c.session, "restarting", False) is restarting
    assert reader.Reader.restarting is False  # the default, also for a reader built without __init__


@pytest.mark.parametrize("restarting, said", [(False, "Grillo closed"), (True, None)])
def test_a_core_closed_for_a_restart_does_not_say_grillo_closed(restarting, said):
    from types import SimpleNamespace

    from grillo import reader
    from grillo.i18n import _

    spoken = []
    r = reader.Reader.__new__(reader.Reader)
    r.channel = object()
    r.closing, r.closed = threading.Event(), threading.Event()
    r.receivers = SimpleNamespace(close=lambda: None)
    r._turn_off_touchpad = lambda: None
    r._meter, r.bars = None, None
    r.voice = SimpleNamespace(say=lambda text, **k: spoken.append(text), wait_for=lambda seconds: None)
    r.keys = SimpleNamespace(close=lambda: None)
    r.restarting = restarting
    r.close(from_outside=True)
    assert r.closed.is_set()
    assert spoken == ([_(said)] if said else [])


def test_ready_carries_the_guardian_pid(monkeypatch):
    from types import SimpleNamespace

    from grillo import core, elevation

    monkeypatch.setattr(elevation, "has_ui_access", lambda: False)
    sent = []
    c = core.Core.__new__(core.Core)
    c.col = SimpleNamespace(send=sent.append)
    c.session = SimpleNamespace(guard=SimpleNamespace(pid=4321))
    c.ready_flag()
    c.session.guard = None  # no guardian (a permission missing, or it did not start)
    c.ready_flag()
    assert [m["guardiano"] for m in sent] == [4321, 0]
    assert all(m["t"] == "pronto" and m["a"] == "supervisore" for m in sent)


@pytest.mark.parametrize("environ, expected", [
    ({"GRILLO_VOICEOVER_AT_START": "1", "GRILLO_HANDED_OVER": "1"}, (True, True)),
    ({"GRILLO_VOICEOVER_AT_START": "0"}, (False, False)),
])
def test_the_core_takes_the_state_of_the_start_from_the_supervisor(monkeypatch, settings_tmp, environ, expected):
    reader = pytest.importorskip("grillo.reader_start")
    from grillo import core
    from grillo.mac import startup

    seen, readers = [], []

    class Session:
        alive = None

        def end(self):
            pass

    def begin(say, voiceover_at_start=None, handed_over=False):
        seen.append((voiceover_at_start, handed_over))
        return Session()

    class Reader:
        def __init__(self, *a, **k):
            self.with_voiceover = self.display_left = False
            self.closed = threading.Event()
            self.closed.set()
            readers.append(self)

        def _release_bar(self):
            self.display_left = True

    class Core:
        def __init__(self, reader, session=None):
            self.session = session

        def ready_flag(self):
            pass

    for name in ("GRILLO_VOICEOVER_AT_START", "GRILLO_HANDED_OVER"):
        monkeypatch.delenv(name, raising=False)
    for name, value in environ.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(core, "channel_key_present", lambda: True)
    monkeypatch.setattr(core, "Core", Core)
    monkeypatch.setattr(startup, "begin", begin)
    monkeypatch.setattr(reader, "Reader", Reader)
    monkeypatch.setattr(reader, "_reader_lock", lambda: object())
    reader.main(with_channel=True)
    assert seen == [expected]
    assert readers[0].display_left is expected[1]    # VoiceOver takes the braille display
    assert readers[0].with_voiceover is expected[1]  # handed over: Grillo stays silent until Grillo+F5


def test_the_reader_alone_deduces_the_state_of_the_start(monkeypatch, settings_tmp):
    reader = pytest.importorskip("grillo.reader_start")
    from grillo.mac import startup

    seen = []

    class Session:
        alive = None

        def end(self):
            pass

    class Reader:
        def __init__(self, *a, **k):
            self.closed = threading.Event()
            self.closed.set()

    monkeypatch.setenv("GRILLO_VOICEOVER_AT_START", "1")
    monkeypatch.setenv("GRILLO_HANDED_OVER", "1")
    monkeypatch.setattr(startup, "begin", lambda say, **options: seen.append(options) or Session())
    monkeypatch.setattr(reader, "Reader", Reader)
    monkeypatch.setattr(reader, "_reader_lock", lambda: object())
    reader.main()
    assert seen == [{}]  # without the supervisor's channel the variables are not its own


def test_voiceover_off_stays_off(fakes):
    startup, begin, calls, state, said, heartbeat = fakes
    begin().end()
    assert not [c for c in calls if c[0] == "voiceover"] and said == []


def test_begin_remaps_and_starts_the_guardian(fakes):
    startup, begin, calls, state, said, heartbeat = fakes
    begin()
    assert ("remap", True) in calls and ("start", heartbeat) in calls
    assert calls.index(("start", heartbeat)) < calls.index(("remap", True))  # the guardian is there first
    time.sleep(2.5)
    assert len([c for c in calls if c == ("beat", heartbeat)]) >= 2


@pytest.mark.parametrize("key", ["insert", "applications", "scrolllock"])
def test_without_caps_lock_as_the_grillo_key_there_is_no_remap(fakes, key):
    from grillo import settings

    startup, begin, calls, state, said, heartbeat = fakes
    settings.SETTINGS.set("keyboard.grillo_key", key)
    begin().end()
    assert not [c for c in calls if c[0] == "remap"]


@pytest.mark.parametrize("missing", ["guardian", "accessibility"])
def test_a_core_that_changes_nothing_still_puts_voiceover_back_as_at_start(fakes, monkeypatch, missing):
    """A restarted core without its guardian (or a permission) changes nothing, but its final end still follows the
    state the supervisor gave: VoiceOver was on when Grillo started, so it comes back on."""
    startup, begin, calls, state, said, heartbeat = fakes
    monkeypatch.setenv("GRILLO_RESTARTED", "1")
    state["voiceover"] = False  # turned off by the core before, which closed to restart

    def start(hb):
        raise OSError("no guardian")

    if missing == "guardian":
        monkeypatch.setattr(startup.guardian, "start", start)
    else:
        state["accessibility"] = False
    session = begin(voiceover_at_start=True)
    assert not [c for c in calls if c[0] in ("voiceover", "remap")]
    session.end()
    assert [c for c in calls if c[0] == "voiceover"] == [("voiceover", True)]


def test_on_the_mac_the_grillo_key_is_caps_lock_by_default(settings_tmp):
    from grillo.settings import read

    assert read("keyboard.grillo_key") == "capslock"


def test_without_the_guardian_nothing_risky_is_changed(fakes, monkeypatch):
    from grillo.i18n import _

    startup, begin, calls, state, said, heartbeat = fakes
    state["voiceover"] = True

    def start(hb):
        raise OSError("no guardian")

    monkeypatch.setattr(startup.guardian, "start", start)
    session = begin()
    assert not [c for c in calls if c[0] in ("voiceover", "remap")]  # VoiceOver stays on, Caps Lock as it was
    assert said == [_("The safety net of Grillo did not start: VoiceOver stays on, and two voices will overlap."),
                    NO_GRILLO_KEY()]
    session.end()
    assert not [c for c in calls if c[0] in ("voiceover", "remap")]


def NO_GRILLO_KEY():
    from grillo.i18n import _

    return _("Caps Lock could not become the Grillo key, so the Grillo commands will not work. To close Grillo, "
             "press Control C where you started it.")


def test_without_the_guardian_voiceover_off_is_not_said_to_stay_on(fakes, monkeypatch):
    from grillo import settings
    from grillo.i18n import _

    startup, begin, calls, state, said, heartbeat = fakes
    settings.SETTINGS.set("keyboard.grillo_key", "insert")  # Caps Lock is not needed: nothing said of it

    def start(hb):
        raise OSError("no guardian")

    monkeypatch.setattr(startup.guardian, "start", start)
    begin()
    assert said == [_("The safety net of Grillo did not start.")]


def test_a_failed_remap_says_the_grillo_key_will_not_work(fakes, monkeypatch):
    startup, begin, calls, state, said, heartbeat = fakes

    def remap(on):
        raise ValueError("hidutil: key mappings not understood")

    monkeypatch.setattr(startup.safety, "remap_caps_lock", remap)
    begin()
    assert said == [NO_GRILLO_KEY()]


@pytest.mark.parametrize("missing", ["accessibility", "input"])
@pytest.mark.parametrize("voiceover_on", [True, False])
def test_a_missing_permission_changes_nothing(fakes, missing, voiceover_on):
    """Without a permission Grillo cannot read or cannot hear the keys: VoiceOver is the user's only voice, and Caps
    Lock stays Caps Lock."""
    from grillo.i18n import _

    startup, begin, calls, state, said, heartbeat = fakes
    state[missing], state["voiceover"] = False, voiceover_on
    begin().end()
    assert not [c for c in calls if c[0] in ("voiceover", "remap")]
    assert len(said) == (2 if voiceover_on else 1)
    assert (said[-1] == _("VoiceOver stays on.")) is voiceover_on


def test_the_beat_starts_before_the_slow_steps(fakes, monkeypatch):
    """Turning VoiceOver off can take seconds: the guardian, already watching, must hear the beat meanwhile."""
    startup, begin, calls, state, said, heartbeat = fakes
    state["voiceover"] = True
    monkeypatch.setattr(startup, "BEAT_EVERY", 0.2)
    beaten = []

    def slow_voiceover(on):
        end = time.monotonic() + 3
        while ("beat", heartbeat) not in calls and time.monotonic() < end:
            time.sleep(0.05)
        beaten.append(("beat", heartbeat) in calls)
        state["voiceover"] = on

    monkeypatch.setattr(startup.safety, "voiceover", slow_voiceover)
    begin()
    assert beaten == [True]


def test_a_stale_reader_gets_no_beat(fakes):
    startup, begin, calls, state, said, heartbeat = fakes
    session = begin()
    alive = [True]
    session.alive = lambda: alive[0]
    time.sleep(1.3)
    assert ("beat", heartbeat) in calls
    alive[0] = False  # the reader's thread is stuck: the guardian must see the heartbeat grow old
    time.sleep(0.2)
    before = len(calls)
    time.sleep(2.2)
    assert ("beat", heartbeat) not in calls[before:]


def test_the_reader_is_alive_while_its_thread_turns(monkeypatch):
    from grillo.mac import startup

    class Reader:
        last_alive = time.monotonic()

    alive = startup.alive(Reader)
    assert alive()
    Reader.last_alive = time.monotonic() - startup.ALIVE_WITHIN - 1
    assert not alive()


def test_end_puts_everything_back_then_says_bye_and_beats_no_more(fakes):
    startup, begin, calls, state, said, heartbeat = fakes
    state["voiceover"] = True
    session = begin()
    time.sleep(1.2)
    session.end()
    time.sleep(1.5)
    bye = calls.index(("bye", heartbeat))
    assert ("beat", heartbeat) not in calls[bye:]
    assert ("remap", False) in calls[:bye] and ("voiceover", True) in calls[:bye]  # until then the guardian is there
    session.end()  # twice: nothing more
    assert calls.count(("bye", heartbeat)) == 1


def test_main_begins_before_the_reader_and_ends_after(monkeypatch, settings_tmp):
    reader = pytest.importorskip("grillo.reader_start")
    from grillo.mac import startup

    order = []

    class Session:
        alive = None

        def end(self):
            order.append("end")
            assert self.alive is not None  # the beat follows the reader's thread once the reader is there

    def begin(say):
        order.append("begin")
        return Session()

    class Reader:
        def __init__(self, *a, **k):
            order.append("reader")
            self.closed = threading.Event()
            self.closed.set()  # "esci" while it was getting ready

    monkeypatch.setattr(startup, "begin", begin)
    monkeypatch.setattr(reader, "Reader", Reader)
    monkeypatch.setattr(reader, "_reader_lock", lambda: object())
    monkeypatch.setattr(reader.receivers, "remove_registration", lambda: order.append("receivers"))
    monkeypatch.setattr(reader.touchpad, "reset_if_needed", lambda: order.append("touchpad"))
    reader.main()
    assert order == ["begin", "reader", "end"]  # and nothing of NVDA, JAWS or the Windows touchpad


@pytest.mark.parametrize("value, expected", [("1", True), ("", False), (None, False)])
def test_grillo_also_injected_lets_the_live_tests_drive_the_reader(monkeypatch, settings_tmp, value, expected):
    reader = pytest.importorskip("grillo.reader_start")
    from grillo.mac import startup

    seen = []

    class Session:
        alive = None

        def end(self):
            pass

    class Reader:
        def __init__(self, *a, also_injected=False, **k):
            seen.append(also_injected)
            self.closed = threading.Event()
            self.closed.set()

    if value is None:
        monkeypatch.delenv("GRILLO_ALSO_INJECTED", raising=False)
    else:
        monkeypatch.setenv("GRILLO_ALSO_INJECTED", value)
    monkeypatch.setattr(startup, "begin", lambda say: Session())
    monkeypatch.setattr(reader, "Reader", Reader)
    monkeypatch.setattr(reader, "_reader_lock", lambda: object())
    reader.main()
    assert seen == [expected]  # only the live tests set it: they post keys, which the reader ignores otherwise


def test_on_the_mac_the_wait_turns_the_run_loop(monkeypatch):
    reader = pytest.importorskip("grillo.reader_start")
    import Foundation

    turned = []

    class Loop:
        def runUntilDate_(self, date):
            turned.append(date)  # returns at once, as a run loop with nothing to run does

    class NSRunLoop:
        @staticmethod
        def currentRunLoop():
            return Loop()

    monkeypatch.setattr(Foundation, "NSRunLoop", NSRunLoop)
    closed = threading.Event()
    start = time.monotonic()
    assert reader._wait_closed(closed, 0.2) is False
    assert turned and time.monotonic() - start >= 0.15  # it does not spin when the loop has nothing to run
    closed.set()
    assert reader._wait_closed(closed, 0.2) is True


def test_on_the_mac_voiceover_is_the_other_reader(monkeypatch):
    reader = pytest.importorskip("grillo.reader_start")
    import psutil

    class P:
        def __init__(self, name):
            self.info = {"name": name}

    monkeypatch.setattr(psutil, "process_iter", lambda attrs: [P("VoiceOver"), P("Finder")])
    assert reader._other_readers() == ["VoiceOver"]


class _Voice(_FakeVoice):
    def __init__(self):
        super().__init__()
        self.pronunciation = object()
        self._ready = threading.Event()
        self._ready.set()

    def mark(self, now, event=None):
        pass

    def wait_for(self, seconds):
        pass


class _Engine:
    front = 0  # the process of the app in front (Signals)
    made = []

    def __init__(self, *callbacks, **options):
        self.callbacks = callbacks
        self.ready_flag = threading.Event()
        self.ready_flag.set()
        self._down = set()
        self.capture = None
        self.closed = False
        _Engine.made.append(self)

    def close(self):
        self.closed = True


def _until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        time.sleep(0.02)
    return condition()


def test_hand_to_voiceover_and_back(monkeypatch, settings_tmp):
    reader = pytest.importorskip("grillo.reader")
    from grillo import platform
    from grillo.keys import VK
    from grillo.mac import safety

    class Keys(_Engine):
        pass

    class Signals(_Engine):
        pass

    class Announcements(_Engine):
        pass

    switched = []
    monkeypatch.setattr(safety, "voiceover", switched.append)
    monkeypatch.setattr(reader, "Keys", Keys)
    monkeypatch.setattr(platform.events, "Signals", Signals)
    monkeypatch.setattr(platform.events, "Announcements", Announcements)
    monkeypatch.setattr(platform.events, "focus_now", lambda: {"nome": "OK", "tipo": 50000})
    monkeypatch.setattr(reader, "_foreground", lambda: 0)
    voice = _Voice()
    l = reader.Reader(voice=voice, with_receivers=False)
    try:
        assert l.ready_flag(1)
        keys = next(e for e in _Engine.made if isinstance(e, Keys) and e.callbacks[1] == l._on_command)
        signals = next(e for e in _Engine.made if isinstance(e, Signals) and e.callbacks[0] == l._on_signal)
        on_key, on_command = keys.callbacks[0], keys.callbacks[1]
        on_command(False, False, VK["f5"], False)
        assert _until(lambda: switched == [True])
        assert _until(lambda: l.with_voiceover)
        voice.spoken.clear()
        signals.callbacks[0]("focus", time.perf_counter())
        on_key(VK["a"], "a")
        ran = []
        monkeypatch.setattr(l, "read_title", lambda: ran.append("read_title"), raising=False)
        on_command(False, False, VK["t"], False)  # Grillo+T: the title, not now
        l._run_command("read_title", time.perf_counter(), False)  # nor from the braille keys or the channel
        time.sleep(0.5)
        assert voice.spoken == [] and ran == []  # the reader is silent: VoiceOver speaks
        on_command(False, False, VK["f5"], False)
        assert _until(lambda: switched == [True, False])
        assert _until(lambda: voice.spoken != [])  # Grillo speaks again
        signals.callbacks[0]("focus", time.perf_counter())
        assert _until(lambda: "OK, pulsante" in voice.spoken)
    finally:
        l.close()
        assert l.closed.wait(3)


def test_hand_to_voiceover_does_not_hold_the_reader(monkeypatch, settings_tmp):
    """VoiceOver can take seconds to start or stop: the switch runs off the reader's thread, which keeps turning (and
    so the guardian keeps hearing the beat, see startup.alive)."""
    reader = pytest.importorskip("grillo.reader")
    from grillo import platform
    from grillo.keys import VK
    from grillo.mac import safety

    class Keys(_Engine):
        pass

    released = threading.Event()
    switched = []

    def slow(on):
        released.wait(10)
        switched.append(on)

    monkeypatch.setattr(safety, "voiceover", slow)
    monkeypatch.setattr(reader, "Keys", Keys)
    monkeypatch.setattr(platform.events, "Signals", _Engine)
    monkeypatch.setattr(platform.events, "Announcements", _Engine)
    monkeypatch.setattr(platform.events, "focus_now", lambda: {"nome": "OK", "tipo": 50000})
    monkeypatch.setattr(reader, "_foreground", lambda: 0)
    l = reader.Reader(voice=_Voice(), with_receivers=False)
    try:
        assert l.ready_flag(1)
        keys = next(e for e in _Engine.made if isinstance(e, Keys) and e.callbacks[1] == l._on_command)
        keys.callbacks[1](False, False, VK["f5"], False)
        time.sleep(0.3)  # the switch has started, and waits
        ran = []
        monkeypatch.setitem(reader._JOBS, "prova", "_probe")
        l._probe = lambda: ran.append(time.monotonic())
        l._q.put(("prova",))
        assert _until(lambda: ran)  # the reader's thread turns while VoiceOver starts
        assert not l.with_voiceover  # not yet: VoiceOver is not there
        released.set()
        assert _until(lambda: switched == [True] and l.with_voiceover)
    finally:
        released.set()
        l.close()
        assert l.closed.wait(3)


def test_hand_over_is_told_to_the_supervisor(monkeypatch, settings_tmp):
    """Each Grillo+F5 that worked is told to the supervisor, which passes it to a core started after a fall; one that
    failed is not."""
    reader = pytest.importorskip("grillo.reader")
    from grillo import platform
    from grillo.keys import VK
    from grillo.mac import safety

    class Keys(_Engine):
        pass

    switched, failing = [], [False]

    def voiceover(on):
        if failing[0]:
            raise OSError("VoiceOver did not answer")
        switched.append(on)

    monkeypatch.setattr(safety, "voiceover", voiceover)
    monkeypatch.setattr(reader, "Keys", Keys)
    monkeypatch.setattr(platform.events, "Signals", _Engine)
    monkeypatch.setattr(platform.events, "Announcements", _Engine)
    monkeypatch.setattr(platform.events, "focus_now", lambda: {"nome": "OK", "tipo": 50000})
    monkeypatch.setattr(reader, "_foreground", lambda: 0)
    l = reader.Reader(voice=_Voice(), with_receivers=False)
    sent = []
    try:
        assert l.ready_flag(1)
        l.channel = type("Channel", (), {"send": staticmethod(sent.append)})()
        f5 = next(e for e in _Engine.made if isinstance(e, Keys) and e.callbacks[1] == l._on_command).callbacks[1]
        told = lambda: [m for m in sent if m.get("t") == "consegnato"]  # noqa: E731
        f5(False, False, VK["f5"], False)
        assert _until(lambda: told() == [{"t": "consegnato", "a": "supervisore", "v": True}])
        f5(False, False, VK["f5"], False)
        assert _until(lambda: len(told()) == 2) and told()[1]["v"] is False
        failing[0] = True
        f5(False, False, VK["f5"], False)
        assert _until(lambda: not l._voiceover_switch.is_alive())
        time.sleep(0.3)
        assert len(told()) == 2
    finally:
        l.channel = None
        l.close()
        assert l.closed.wait(3)


def test_grillo_also_injected_is_read_only_on_the_mac(monkeypatch, settings_tmp):
    reader = pytest.importorskip("grillo.reader_start")
    from grillo import platform

    seen = []

    class Reader:
        def __init__(self, *a, also_injected=False, **k):
            seen.append(also_injected)
            self.closed = threading.Event()
            self.closed.set()

    monkeypatch.setenv("GRILLO_ALSO_INJECTED", "1")
    monkeypatch.setattr(platform, "MAC", False)
    monkeypatch.setattr(reader, "Reader", Reader)
    monkeypatch.setattr(reader.receivers, "remove_registration", lambda: None)
    monkeypatch.setattr(reader.touchpad, "reset_if_needed", lambda: None)
    reader._serve(False, [])
    assert seen == [False]  # on Windows the reader never takes the keys a program posts


@pytest.mark.parametrize("error", [OSError, KeyboardInterrupt])
def test_a_step_that_fails_on_exit_leaves_the_guardian_at_work(fakes, monkeypatch, error):
    """No bye: when the process has gone the guardian puts back what is missing. The other steps are done anyway."""
    startup, begin, calls, state, said, heartbeat = fakes
    state["voiceover"] = True
    session = begin()

    def remap(on):
        raise error()

    monkeypatch.setattr(startup.safety, "remap_caps_lock", remap)
    session.end()
    assert calls[-1] == ("voiceover", True) and ("bye", heartbeat) not in calls


def test_the_beat_goes_on_while_everything_is_put_back(fakes, monkeypatch):
    """The steps of the exit can be slow, and the reader's thread has ended: without a beat the guardian would judge
    the reader hung and turn VoiceOver on for who did not have it."""
    startup, begin, calls, state, said, heartbeat = fakes
    monkeypatch.setattr(startup, "BEAT_EVERY", 0.1)
    session = begin()
    session.alive = lambda: False

    def slow(on):
        calls.append("slow")
        time.sleep(0.5)

    monkeypatch.setattr(startup.safety, "remap_caps_lock", slow)
    session.end()
    assert ("beat", heartbeat) in calls[calls.index("slow"):]


def test_each_run_has_its_own_heartbeat_file(fakes, monkeypatch, tmp_path):
    import os

    from grillo import install_mode

    startup, begin, calls, state, said, heartbeat = fakes
    monkeypatch.setattr(install_mode, "data_dir", lambda: tmp_path)
    old, recent, lock = (tmp_path / n for n in ("reader.heartbeat.1", "reader.heartbeat.2", "reader.lock"))
    for f in (old, recent, lock):
        f.write_text("beat")
    os.utime(old, (1, 1))
    os.utime(lock, (1, 1))
    startup.begin(said.append).end()
    own = next(c[1] for c in calls if c[0] == "start")
    assert own.parent == tmp_path and str(os.getpid()) in own.name
    assert not old.exists() and recent.exists() and lock.exists()  # the files of the guardians that were killed


class _Guard:
    """The guardian's process: code is None while it runs."""

    def __init__(self):
        self.code = None

    def poll(self):
        return self.code

    @property
    def returncode(self):
        return self.code


@pytest.fixture
def guarded(fakes, monkeypatch):
    startup, begin, calls, state, said, heartbeat = fakes
    guards = []

    def start(hb):
        calls.append(("start", hb))
        guards.append(_Guard())
        return guards[-1]

    monkeypatch.setattr(startup.guardian, "start", start)
    monkeypatch.setattr(startup, "BEAT_EVERY", 0.05)
    session = begin()
    calls.clear()
    return startup, session, calls, state, guards, heartbeat


@pytest.mark.parametrize("handed_over", [False, True])
def test_a_guardian_that_stepped_in_is_started_again(guarded, handed_over):
    """The reader had hung, the guardian put everything back and left; the reader turns again."""
    startup, session, calls, state, guards, heartbeat = guarded
    alive = [False]
    session.alive, session.handed_over = lambda: alive[0], lambda: handed_over
    guards[0].code = 0
    time.sleep(0.3)
    assert len(guards) == 1  # the reader is still stuck: VoiceOver stays with the user
    alive[0] = True
    assert _until(lambda: ("remap", True) in calls)
    time.sleep(0.2)
    assert len(guards) == 2 and calls.index(("start", heartbeat)) < calls.index(("remap", True))
    assert (("voiceover", False) in calls) is not handed_over


def test_a_guardian_that_was_killed_is_started_again(guarded):
    startup, session, calls, state, guards, heartbeat = guarded
    guards[0].code = -9
    assert _until(lambda: ("remap", True) in calls)
    time.sleep(0.2)
    assert len(guards) == 2 and ("voiceover", False) not in calls  # it had put nothing back


def test_a_guardian_that_does_not_start_again_is_not_tried_at_every_beat(guarded, monkeypatch):
    startup, session, calls, state, guards, heartbeat = guarded
    tried = []

    def start(hb):
        tried.append(1)
        raise OSError("no guardian")

    monkeypatch.setattr(startup.guardian, "start", start)
    guards[0].code = 0
    time.sleep(0.6)
    assert tried == [1] and ("remap", True) not in calls  # nothing risky without it


def test_without_a_guardian_the_heartbeat_file_goes(guarded):
    startup, session, calls, state, guards, heartbeat = guarded
    session._retry_at = float("inf")
    guards[0].code = -9
    heartbeat.write_text("beat")
    session.end()
    assert not heartbeat.exists()


def test_a_protected_field_is_said(monkeypatch, settings_tmp):
    reader = pytest.importorskip("grillo.reader")
    from grillo import platform
    from grillo.i18n import _

    class Keys(_Engine):
        pass

    monkeypatch.setattr(reader, "Keys", Keys)
    monkeypatch.setattr(platform.events, "Signals", _Engine)
    monkeypatch.setattr(platform.events, "Announcements", _Engine)
    monkeypatch.setattr(platform.events, "focus_now", lambda: None)
    monkeypatch.setattr(reader, "_foreground", lambda: 0)
    voice = _Voice()
    l = reader.Reader(voice=voice, with_receivers=False)
    monkeypatch.setattr("grillo.mac.keys.secure_input", lambda: True)
    monkeypatch.setattr(reader, "SECURE_WAIT", 0.0)  # no password field to wait for here
    text = _("Protected field: macOS keeps the keys for itself. Grillo's commands do not work until you leave it "
             "with Tab.")
    try:
        assert l.ready_flag(1)
        l.keys.on_secure()
        assert _until(lambda: text in voice.spoken)
        voice.spoken.clear()
        l.with_voiceover = True  # VoiceOver says it itself
        l.keys.on_secure()
        time.sleep(0.2)
        l.with_voiceover = False
        assert text not in voice.spoken
    finally:
        l.with_voiceover = False
        l.close()
        assert l.closed.wait(3)
