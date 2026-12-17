# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the Reader that never stands still: Windows events read outside the callback, long jobs in the
background, the core going through the queue, the keyboard hook guard, the heartbeat to the supervisor.
They need Windows; elsewhere they are skipped."""

import queue
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from grillo.i18n import _

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


# --- classic Windows events ----------------------------------------------------------------

@pytest.fixture
def events():
    return pytest.importorskip("grillo.events")


def _signals(events, places=10):
    s = events.Signals.__new__(events.Signals)  # without the threads: only the callback is tested
    s._queue, s._lost = queue.Queue(places), 0
    s.on_change = s.on_menu = s.on_choice = s.wants_choice = None
    s.spoken_texts = []
    s.on_signal = lambda kind, t: s.spoken_texts.append(kind)
    return s


def test_the_mouse_that_moves_does_not_even_reach_the_queue(events):
    s = _signals(events)
    s.event(events._POSITION, 1, 0, 0)       # 0: the window; -9 would be the mouse pointer
    s.event(events._POSITION, 1, -9, 0)
    assert s._queue.empty()
    s.event(events._POSITION, 1, events._TEXT_CURSOR, 0)
    assert s._queue.qsize() == 1


def test_with_a_stopped_reader_the_callback_does_not_block(events):
    s = _signals(events, places=2)
    begin = time.perf_counter()
    for _ in range(50):
        s.event(events._FOCUS, 1, 0, 0)
    assert time.perf_counter() - begin < 0.5 and s._queue.qsize() == 2 and s._lost == 48


def test_the_events_read_say_focus_cursor_and_change(events):
    s = _signals(events)
    for kind, object in ((events._FOCUS, 0), (events._POSITION, events._TEXT_CURSOR), (0x800E, 0),
                          (events._TEXT_SELECTION, 0)):
        s._one(kind, 0, object, 0, time.perf_counter())
    assert s.spoken_texts == ["focus", "cursore", "cambio", "cursore"]


def test_only_the_needed_events_are_hooked(events):
    caught = {t for a, b in events.HOOKS for t in range(a, b + 1)}
    useful = ({events._FOREGROUND, events._FOCUS, events._POSITION, events._TEXT_SELECTION} | events._CHANGES
             | {events.IA2_CARET, events.IA2_TEXT_SELECTION})
    assert caught == useful


def test_the_iaccessible2_caret_counts_as_the_classic_one(events):
    # LibreOffice does not send the classic cursor events: only the IAccessible2 ones.
    s = _signals(events)
    for kind in (events.IA2_CARET, events.IA2_TEXT_SELECTION):
        s._one(kind, 0, -4, -1124, time.perf_counter())
    assert s.spoken_texts == ["cursore", "cursore"]


def test_the_last_classic_focus_is_remembered(events, monkeypatch):
    monkeypatch.setattr(events, "last_classic_focus", None)
    s = _signals(events)
    s.event(events._FOCUS, 7, -4, -1124)
    s.event(events._SELECTION, 8, -4, 3)            # not a focus: it does not change
    assert events.last_classic_focus[:3] == (7, -4, -1124)


def test_the_text_of_a_live_area_without_a_name_is_what_it_contains(events):
    children = [SimpleNamespace(CachedName=n) for n in ("Nuovo", " messaggio ", "Nuovo", "")]
    inside = SimpleNamespace(Length=len(children), GetElement=lambda i: children[i])
    empty_one = SimpleNamespace(CachedName="", FindAllBuildCache=lambda scope, cond, cache: inside)
    assert events._text_of(empty_one, None, None) == "Nuovo messaggio"
    assert events._text_of(SimpleNamespace(CachedName=" Salvato "), None, None) == "Salvato"


# --- the Reader's long jobs in the background -----------------------------------------------------

@pytest.fixture
def fake(fake_reader, monkeypatch):
    module = pytest.importorskip("grillo.reader")
    l = fake_reader
    l._q, l._open_request, l._window_generation, l._find, l._typing_for = queue.Queue(), 0, 0, "", "cerca"
    l._found, l._found_index = [], 0
    l.keys = SimpleNamespace(capture=None)
    l.voice.origin = None
    monkeypatch.setattr(module, "user32", SimpleNamespace(GetForegroundWindow=lambda: 42))
    monkeypatch.setattr(module, "_title", lambda hwnd: "Documenti")
    return module, l


def _next(l, wait=5.0):
    ev = l._q.get(timeout=wait)
    getattr(l, sys.modules[type(l).__module__]._JOBS[ev[0]])(*ev[1:])
    return ev


def test_reading_the_whole_window_does_not_stop_the_reader(fake, monkeypatch):
    module, l = fake

    def slow(hwnd):
        time.sleep(0.3)  # a folder with thousands of files
        return [{"nome": f"file {i}", "tipo": 50007} for i in range(5)]

    monkeypatch.setattr(module.events, "descendants", slow)
    monkeypatch.setattr(module, "phrase", lambda d: d["nome"])
    begin = time.perf_counter()
    module.Reader.read_window(l)
    assert time.perf_counter() - begin < 0.2       # the Reader's thread is already free
    assert l.voice.spoken == ["Documenti"]
    assert _next(l)[0] == "finestra_letta"
    assert l.voice.spoken == ["Documenti"] + [f"file {i}" for i in range(5)]


def test_a_window_read_after_another_request_is_not_said(fake, monkeypatch):
    module, l = fake
    monkeypatch.setattr(module.events, "descendants", lambda hwnd: [{"nome": "vecchio", "tipo": 50000}] * 3)
    monkeypatch.setattr(module, "phrase", lambda d: d["nome"])
    module.Reader.read_window(l)
    l._open_request += 1                                # meanwhile the user asked for something else
    _next(l)
    assert l.voice.spoken == ["Documenti"]


def test_the_search_is_done_in_the_background_and_then_said(language, fake, monkeypatch):
    module, l = fake
    found_item = object()

    def find(hwnd, text):
        time.sleep(0.3)
        return [found_item] if text == "salva" else []

    monkeypatch.setattr(module.events, "find", find)
    monkeypatch.setattr(module.events, "describe", lambda el: {"nome": "Salva"})
    monkeypatch.setattr(module, "phrase", lambda d: d["nome"])
    l._find = "salva"
    begin = time.perf_counter()
    module.Reader._capture(l, 0x0D, "", time.perf_counter())
    assert time.perf_counter() - begin < 0.2
    _next(l)
    assert l._nav is found_item and l.voice.spoken[-1] == _("{item}, {number} of {total}").format(item="Salva", number=1, total=1)
    l._find = "niente"
    module.Reader._capture(l, 0x0D, "", time.perf_counter())
    _next(l)
    assert l.voice.spoken[-1] == _("No element with {text}").format(text="niente")
    if language == "it":  # anchor
        assert l.voice.spoken[-1] == "Nessun elemento con niente"
        assert l.voice.spoken[-2] == "Salva, 1 di 1"


# --- the core goes through the Reader's queue ---------------------------------------------------------

@pytest.fixture
def core():
    module = pytest.importorskip("grillo.core")
    closed = []
    l = SimpleNamespace(_q=queue.Queue(), closing=threading.Event(), voice=SimpleNamespace(),
                        close=lambda from_outside=False: closed.append(from_outside))
    n = module.Core.__new__(module.Core)
    n.l = l
    return module, n, closed


def test_the_changed_settings_go_in_the_reader_thread(core):
    module, n, closed = core
    n._message({"t": "impostazioni_cambiate", "chiavi": ["keyboard.echo_words"]}, b"")
    assert n.l._q.get_nowait() == ("impostazioni_cambiate", {"keyboard.echo_words"})


def test_exit_goes_through_the_queue_and_does_not_close_twice(core):
    module, n, closed = core
    threading.Timer(0.05, n.l.closing.set).start()  # the Reader's thread takes "quit"
    n._message({"t": "esci"}, b"")
    assert n.l._q.get_nowait() == ("esci",) and closed == []


def test_exit_closes_from_outside_if_the_reader_is_stopped(core, monkeypatch):
    module, n, closed = core
    monkeypatch.setattr(module, "EXIT_WITHIN", 0.05)
    n._message({"t": "esci"}, b"")
    assert closed == [True]


def test_the_reader_applies_the_changed_settings(fake_reader, settings_tmp):
    settings_tmp.set("keyboard.echo_words", not fake_reader.word_echo)
    fake_reader._settings_changed({"keyboard.echo_words"})
    assert fake_reader.word_echo == settings_tmp.value("keyboard.echo_words")


def test_closing_twice_does_nothing_again(fake_reader):
    fake_reader.closing = threading.Event()
    fake_reader.closing.set()
    fake_reader.close(from_outside=True)  # without receivers or keys: if it got there, it would raise
    assert fake_reader.voice.spoken == []


# --- the keyboard hook guard ------------------------------------------------------------------------

@pytest.fixture
def keys_mod():
    return pytest.importorskip("grillo.keys")


def _fake_keys(keys_mod):
    t = keys_mod.Keys.__new__(keys_mod.Keys)
    t.ok, t.seen_ones, t._reinstalled_at = True, 0, 0.0
    return t


def test_the_hook_is_detached_if_the_keyboard_sends_keys_it_does_not_see(keys_mod):
    t, now = _fake_keys(keys_mod), 1000.0
    assert t.detached(4, 0, now)                 # two keys from the keyboard, none at the hook
    assert not t.detached(4, 4, now)             # the hook saw them
    assert not t.detached(2, 0, now)             # a single key, maybe straddling two checks
    assert not t.detached(0, 0, now)             # nobody is typing
    t._reinstalled_at = now - 2                       # just put back: it waits
    assert not t.detached(4, 0, now)


def _guard(guard, keys_mod, restored):
    g = guard.Guard.__new__(guard.Guard)
    g.raw_count = 0
    g._counts = guard.collections.deque(maxlen=3)
    t = _fake_keys(keys_mod)
    t.restore = lambda: restored.append(1)
    g.keys = t
    return g, t


def _second(g, t, raw_count, seen_ones):
    """A second of keyboard: so many events from raw input and so many seen by the hook, then the check."""
    g.raw_count += raw_count
    t.seen_ones += seen_ones
    return g.check()


def test_the_guard_puts_the_hook_back_while_writing_and_only_once(keys_mod, monkeypatch):
    guard = pytest.importorskip("grillo.key_guard")
    monkeypatch.setattr(guard, "normal_foreground", lambda: True)
    restored = []
    g, t = _guard(guard, keys_mod, restored)
    for _ in range(5):
        assert not _second(g, t, 6, 6)             # typing, and the hook hears everything
    _second(g, t, 6, 0)                            # Windows detaches it: typing continues
    assert _second(g, t, 6, 0) and restored == [1]  # after two seconds, while typing continues
    for _ in range(30):
        _second(g, t, 0, 0)                        # nobody types anymore: nothing to put back
    assert restored == [1]


def test_the_guard_does_not_put_the_hook_back_with_an_administrator_in_front(keys_mod, monkeypatch):
    guard = pytest.importorskip("grillo.key_guard")
    monkeypatch.setattr(guard, "normal_foreground", lambda: False)
    restored = []
    g, t = _guard(guard, keys_mod, restored)
    for _ in range(5):
        _second(g, t, 6, 0)
    assert restored == []


def test_the_foreground_is_checked_without_errors():
    guard = pytest.importorskip("grillo.key_guard")
    assert guard.normal_foreground() in (True, False)


def test_the_hook_is_really_put_back(keys_mod, settings_tmp):
    t = keys_mod.Keys(lambda vk, ch: None, lambda *a: None)
    try:
        assert t.ready_flag.wait(5)
        if not t.ok:
            pytest.skip("senza una scrivania Windows non dà il gancio della tastiera")
        before = t._h
        t.restore()
        end = time.monotonic() + 5
        while t._h == before and time.monotonic() < end:
            time.sleep(0.02)
        assert t._h and t._h != before and t._to_say
    finally:
        t.close()


# --- the heartbeat to the supervisor -------------------------------------------------------------------

@pytest.fixture
def supervisor(monkeypatch):
    module = pytest.importorskip("grillo.supervisor")
    s = module.Supervisor.__new__(module.Supervisor)
    s.exit = threading.Event()
    s._round_at = time.monotonic()
    s.hub = SimpleNamespace(send=lambda who, msg: True)   # "esci" first: this core does not hear it
    killed = []
    f = module.Child("nucleo")
    f.process = SimpleNamespace(poll=lambda: None, kill=lambda: killed.append(1))
    s.children = {"nucleo": f}
    return module, s, f, killed


def test_the_heartbeat_is_recorded(supervisor):
    module, s, f, killed = supervisor
    s._message("nucleo", {"t": "vivo"}, b"")
    assert time.monotonic() - f.heartbeat < 1


def test_the_stopped_reader_stops_to_restart_it(supervisor):
    module, s, f, killed = supervisor
    f.heartbeat = time.monotonic() - module.STUCK_AFTER - 1
    s._look()
    assert killed == [1] and f.heartbeat == 0.0
    s._look()                                     # no heartbeats from the new one: nothing to check
    assert killed == [1]


def test_the_beating_reader_stays(supervisor):
    module, s, f, killed = supervisor
    f.heartbeat = time.monotonic() - 1
    s._look()
    assert killed == []


def test_after_the_pc_is_suspended_the_reader_does_not_stop(supervisor):
    module, s, f, killed = supervisor
    f.heartbeat = time.monotonic() - 3600             # an hour of suspension: old heartbeats for everyone
    s._round_at = time.monotonic() - 3600
    s._look()
    assert killed == [] and time.monotonic() - f.heartbeat < 1



def test_the_iaccessible2_caret_of_an_app_behind_does_not_count(events, monkeypatch):
    # Chrome or Firefox in the background send 0x11B too: they must not make the app in front read.
    s = _signals(events)
    monkeypatch.setattr(events, "_in_foreground_window", lambda hwnd: hwnd == 1)
    s.event(events.IA2_CARET, 2, -4, 5)
    assert s._queue.empty()
    s.event(events.IA2_CARET, 1, -4, 5)
    assert s._queue.qsize() == 1
