# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader and long waits (grillo/reader_progress.py): the progress, the end and the focus after it, in voice and
in braille. The looks of the probe are faked: they run on macOS too (Reader.for_tests)."""

from types import SimpleNamespace

import pytest

from grillo import i18n, settings
from grillo.progress import Bar, Look

NEXT = {"nome": "Avanti", "tipo": 50000, "rect": (0, 0, 80, 20), "hwnd": 5, "pid": 9, "rid": (1, 5), "abilitato": True}
FINISH = {**NEXT, "nome": "Fine"}
W, OTHER = 3, 4


class FakeProbe:
    def __init__(self):
        self.asked, self.free = [], True

    def ask(self, windows, front, texts, focus):
        if self.free:
            self.asked.append(SimpleNamespace(windows=list(windows), front=front, texts=texts, focus=focus))
        return self.free


@pytest.fixture
def reader():
    return pytest.importorskip("grillo.reader")


@pytest.fixture
def wait(fake_reader, reader, monkeypatch):
    """The reader with the focus on «Avanti» in window W. look(t, percent, ...): what the probe found at time t."""
    i18n.set_language("it")
    l = fake_reader
    d = SimpleNamespace(l=l, focus=dict(NEXT), front=W, busy=False, shown=[], probe=FakeProbe())
    monkeypatch.setattr("grillo.reader_progress.platform.MAC", False)   # there a button is looked at now and then
    monkeypatch.setattr(reader, "_foreground", lambda: d.front)
    monkeypatch.setattr(l, "_focus_now", lambda: dict(d.focus) if d.focus else None)
    monkeypatch.setattr(l, "_focus_module", lambda e: None)
    monkeypatch.setattr(l.module, "on_focus", lambda e, window: False)
    monkeypatch.setattr(reader.menu, "opened", lambda class_name=None: False)
    monkeypatch.setattr(reader.key_guard, "protection", lambda window: None)
    monkeypatch.setattr(l.braille, "message", lambda text, now, duration=None: d.shown.append(text))
    l.voice.speak = lambda: d.busy
    l.voice.assistant_speaks = lambda: False
    say = l.voice.say

    def heard(text, *a, on_start=None, **k):
        """The real voice tells when the sentence starts to play."""
        say(text, *a, **k)
        if on_start:
            on_start()

    l.voice.say = heard
    l._probe, l._window, l._last_element = d.probe, W, dict(NEXT)

    def look(t, percent, window=W, focused=None, took=0.03, **changes):
        bars = () if percent == "gone" else (Bar((1,), "", percent, 100),)
        one = Look(**{"window": window, "title": "Setup", "front": window == d.front, "alive": True, "answered": True,
                      "bars": bars, **changes})
        l._progress_read([one], focused, took, float(t))

    def settle():
        """What the reader's loop does when its deadlines are over."""
        if l._verify:
            l._verify = 0.0
            l._look_again()
        if l._col_focus:
            l._without_focus()

    def complete():
        for t, percent in ((0, 0), (1, 5), (4, 8), (8, 100), (9, 100)):
            look(t, percent)

    d.look, d.settle, d.complete, d.said = look, settle, complete, l.voice.spoken
    return d


def test_progress_does_not_interrupt(wait):
    for t, percent in ((0, 0), (1, 5), (6, 12)):
        wait.look(t, percent)
    assert wait.said == ["10 per cento"] == wait.shown
    assert wait.l.voice.calls[-1][1]["interrupt"] is False


def test_while_speaking_only_the_newest_waits(wait):
    wait.busy = True
    for t, percent in ((0, 0), (1, 5), (6, 12), (12, 23)):
        wait.look(t, percent)
    assert wait.said == []
    wait.busy = False
    wait.l._progress_turn(13.0)
    assert wait.said == ["20 per cento"]


def test_it_does_not_speak_over_the_assistant(wait):
    wait.l.voice.assistant_speaks = lambda: True
    for t, percent in ((0, 0), (1, 5), (6, 12)):
        wait.look(t, percent)
    assert wait.said == []


def test_a_key_drops_the_waiting_progress(wait):
    wait.busy = True
    for t, percent in ((0, 0), (1, 5), (6, 12)):
        wait.look(t, percent)
    wait.l._key(0x09, "", 6.5)
    wait.busy = False
    wait.l._progress_turn(13.0)
    assert wait.said == []


def test_the_outcome_comes_before_the_focus(wait):
    wait.complete()
    wait.focus = dict(FINISH)
    wait.settle()
    assert wait.said == ["Completato. Fine, pulsante"]
    assert "Completato" in wait.shown


def test_the_outcome_alone_if_the_focus_stays(wait):
    wait.complete()
    wait.settle()
    assert wait.said == ["Completato"]


def test_the_outcome_does_not_cut_what_is_being_said(wait):
    wait.busy = True
    wait.complete()
    assert wait.said == []
    wait.busy = False
    wait.l._progress_turn(10.0)
    wait.settle()
    assert wait.said == ["Completato"] and wait.l.voice.calls[-1][1]["interrupt"] is False


def test_the_outcome_takes_the_place_of_the_waiting_progress(wait):
    wait.busy = True
    for t, percent in ((0, 0), (1, 5), (6, 42), (8, 100), (9, 100)):
        wait.look(t, percent)
    wait.busy = False
    wait.l._progress_turn(13.0)
    wait.settle()
    assert wait.said == ["Completato"]


def test_the_outcome_the_program_has_just_announced_is_not_repeated(wait, reader):
    wait.l._announced["Completato"] = (8.5, "announcement")
    wait.complete()
    wait.settle()
    assert wait.said == []


def test_the_outcome_in_the_background_does_not_look_at_the_focus(wait):
    wait.look(0, 0)
    wait.look(1, 5)
    wait.front = OTHER
    for t, percent in ((4, 30), (8, 100), (9, 100)):
        wait.look(t, percent)
    assert wait.said == ["Setup: Completato"] and wait.l._verify == 0.0


def test_only_the_end(wait):
    settings.SETTINGS.set("reader.progress", "end")
    for t, percent in ((0, 0), (1, 5), (6, 42), (8, 100), (9, 100)):
        wait.look(t, percent)
    wait.settle()
    assert wait.said == ["Completato"]


def test_off(wait):
    settings.SETTINGS.set("reader.progress", "off")
    wait.l._progress_turn(1.0)
    assert wait.probe.asked == []
    wait.complete()
    assert wait.said == []


def test_the_window_in_front_is_searched_at_once_then_now_and_then(wait):
    for t in range(1, 8):
        wait.l._progress_turn(float(t))
        wait.look(t, "gone")
    assert len(wait.probe.asked) == 2    # at 1 and at 6
    wait.front = OTHER
    wait.l._progress_turn(8.0)
    assert wait.probe.asked[-1].windows == [OTHER]


def test_a_followed_window_is_read_every_second(wait):
    for t in range(1, 5):
        wait.l._progress_turn(float(t))
        wait.look(t, t * 2)
    assert len(wait.probe.asked) >= 3


def test_a_burst_of_values_asks_once(wait, reader, monkeypatch):
    wait.l._progress_turn(1.0)
    wait.look(1, "gone")
    monkeypatch.setattr("grillo.reader_progress._root", lambda hwnd: W)
    monkeypatch.setattr("grillo.reader_progress._is_bar", lambda hwnd: False)
    for _i in range(500):
        wait.l._progress_changed(0x800E, 77)
    for t in (2.0, 2.2, 2.4):
        wait.l._progress_turn(t)
    assert len(wait.probe.asked) == 2


def test_a_value_in_another_window_asks_nothing(wait, monkeypatch):
    wait.l._progress_turn(1.0)
    wait.look(1, "gone")
    monkeypatch.setattr("grillo.reader_progress._root", lambda hwnd: 99)
    wait.l._progress_changed(0x800E, 77)
    wait.l._progress_turn(2.0)
    assert len(wait.probe.asked) == 1


def test_the_search_slows_down_when_it_is_slow(wait):
    wait.l._progress_turn(1.0)
    wait.look(1, "gone", took=0.3)
    for t in range(2, 33):
        wait.l._progress_turn(float(t))
    assert len(wait.probe.asked) == 2    # at 1 and at 31


def test_a_refused_question_is_asked_again(wait):
    wait.probe.free = False
    wait.l._progress_turn(1.0)
    wait.probe.free = True
    wait.l._progress_turn(2.0)
    assert len(wait.probe.asked) == 1


def test_everywhere_but_on_the_secure_desktop(fake_reader, reader, monkeypatch):
    import grillo.reader_progress as rp

    made = []
    monkeypatch.setattr(rp, "_make_probe", lambda done: made.append(done) or FakeProbe())
    fake_reader.signals = SimpleNamespace()
    for secure, expected in ((True, 0), (False, 1)):
        fake_reader.secure = secure
        fake_reader._progress_start()
        assert len(made) == expected
    assert fake_reader.signals.on_change == fake_reader._progress_changed


# --- the focus after the wait, and a button that changes by itself ---------------------------------------------

def test_on_the_mac_a_button_is_looked_at_now_and_then(wait, monkeypatch):
    """macOS does not say that a button has changed its name or has been turned off."""
    import grillo.reader_progress as rp

    monkeypatch.setattr(rp.platform, "MAC", True)
    for t in (10.0, 11.0, 12.0, 13.0):
        wait.l._progress_turn(t)
    assert [a.focus for a in wait.probe.asked if a.focus] == [True, True]
    wait.l._last_element = {**NEXT, "tipo": 50004}
    wait.probe.asked.clear()
    for t in (20.0, 21.0, 22.0):
        wait.l._progress_turn(t)
    assert not any(a.focus for a in wait.probe.asked)


STATE, NAME = 0x800A, 0x800C
WINDOW_ONLY = {"nome": "Setup", "tipo": 50032, "rect": (0, 0, 400, 300), "hwnd": W, "pid": 9, "abilitato": True}


@pytest.fixture
def probed(wait, reader):
    """turn(t): one turn of the reader; the probe answers with the element d.focus has then, and the reader's
    deadlines pass."""
    clock = SimpleNamespace(now=0.0)

    def turn(t, percent="gone", late_key=False):
        clock.now = float(t)
        n = len(wait.probe.asked)
        wait.l._progress_turn(float(t))
        if len(wait.probe.asked) > n:
            if late_key:
                wait.l._input_at = t + 0.05
            asked = wait.probe.asked[-1].focus
            wait.look(t + 0.1, percent, focused=dict(wait.focus) if asked else None)
        wait.settle()

    wait.turn = turn
    return wait


def test_a_button_renamed_without_a_key(probed):
    settings.SETTINGS.set("reader.progress", "off")
    probed.turn(1)
    probed.focus = dict(FINISH)
    probed.l._progress_changed(NAME, NEXT["hwnd"])
    probed.turn(2)
    assert probed.said == ["Fine, pulsante"]


def test_a_button_disabled_without_a_key(probed):
    probed.focus = {**NEXT, "abilitato": False}
    probed.l._progress_changed(STATE, NEXT["hwnd"])
    for t in (1, 2, 3):
        probed.turn(t)
    assert probed.said == ["non disponibile"]


def test_a_change_elsewhere_does_not_look_at_the_focus(probed):
    probed.l._progress_changed(NAME, 99)
    probed.turn(1)
    assert not any(a.focus for a in probed.probe.asked)


def test_a_change_of_what_is_not_a_button_is_left_alone(probed):
    probed.l._last_element = {**NEXT, "tipo": 50004}
    probed.l._progress_changed(NAME, NEXT["hwnd"])
    probed.turn(1)
    assert not any(a.focus for a in probed.probe.asked)


def test_the_same_focus_is_not_said_again(probed):
    probed.l._progress_changed(STATE, NEXT["hwnd"])
    probed.turn(1)
    assert probed.said == []


def test_a_counter_in_the_name_is_quiet(probed):
    probed.l._last_element = {**NEXT, "nome": "Chiamata 00:12"}
    probed.focus = {**NEXT, "nome": "Chiamata 00:13"}
    probed.l._progress_changed(NAME, NEXT["hwnd"])
    probed.turn(1)
    assert probed.said == []


def test_renames_at_most_every_five_seconds(probed):
    for t, name in ((1, "Uno"), (2, "Due"), (3, "Tre")):
        probed.focus = {**NEXT, "nome": name}
        probed.l._progress_changed(NAME, NEXT["hwnd"])
        probed.turn(t)
    assert probed.said == ["Uno, pulsante"]
    for t in (4, 5, 6, 7):
        probed.turn(t)
    assert probed.said == ["Uno, pulsante", "Tre, pulsante"]   # the last one is not lost


def finish(d):
    for t, percent in ((1, 0), (2, 5), (3, 20), (6, 100), (7, 100), (8, 100)):
        d.l._progress_moved = True   # the event of its value
        d.turn(t, percent)


def test_the_focus_that_moves_after_the_end_is_said(probed):
    settings.SETTINGS.set("reader.progress", "end")
    finish(probed)
    probed.focus = {**NEXT, "nome": "Chiudi", "rid": (9,), "hwnd": 8}
    probed.turn(9)
    assert probed.said == ["Completato", "Chiudi, pulsante"]


def test_no_active_element_after_the_end(probed):
    settings.SETTINGS.set("reader.progress", "end")
    finish(probed)
    probed.l._last_element = probed.focus = dict(WINDOW_ONLY)
    for t in (9, 10, 11, 12):
        probed.turn(t)
    assert probed.said == ["Completato", "Nessun elemento attivo, premi Tab"]


def test_an_element_that_arrives_within_a_second(probed):
    settings.SETTINGS.set("reader.progress", "end")
    finish(probed)
    probed.l._last_element = probed.focus = dict(WINDOW_ONLY)
    probed.turn(9)
    probed.focus = dict(FINISH)
    probed.turn(9.9)
    probed.turn(11)
    assert probed.said == ["Completato", "Fine, pulsante"]


def test_no_active_element_without_a_wait_is_quiet(probed):
    probed.l._last_element = probed.focus = dict(WINDOW_ONLY)
    for t in range(1, 8):
        probed.turn(t)
    assert probed.said == []


def test_a_key_in_the_meantime_wins(probed):
    probed.focus = dict(FINISH)
    probed.l._progress_changed(NAME, NEXT["hwnd"])
    probed.turn(1, late_key=True)
    assert probed.said == []


def test_the_focus_is_not_asked_five_seconds_after_the_end(probed):
    finish(probed)
    probed.probe.asked.clear()
    for t in range(14, 18):
        probed.turn(t)
    assert not any(a.focus for a in probed.probe.asked)


def test_the_focus_changed_with_the_bar_at_the_maximum_waits_for_the_outcome(probed):
    settings.SETTINGS.set("reader.progress", "end")
    for t, percent in ((1, 0), (2, 5), (3, 20)):
        probed.l._progress_moved = True
        probed.turn(t, percent)
    probed.focus = dict(FINISH)      # together with the last value: the end is sure only a second later
    probed.l._progress_changed(NAME, NEXT["hwnd"])
    for t in (6, 7, 8):
        probed.turn(t, 100)
    assert probed.said == ["Completato. Fine, pulsante"]


def test_a_bar_already_found_is_read_at_once_even_after_a_slow_search(wait):
    """Windows's copy dialog: the first search takes almost two seconds, reading the bar again 30 ms."""
    wait.l._progress_turn(1.0)
    wait.look(3, 10, took=1.9)
    wait.l._progress_moved = True
    wait.l._progress_turn(4.0)
    assert len(wait.probe.asked) == 2


# --- the outcome is never lost ---------------------------------------------------------------------------------

def test_the_outcome_waits_outside_the_queue_of_the_voice(wait):
    """In the queue any key would throw it away."""
    wait.busy = True
    wait.complete()
    assert wait.said == []
    wait.l._key(0x28, "", 10.0)
    wait.busy = False
    wait.l._progress_turn(11.0)
    wait.settle()
    assert wait.said == ["Completato"]
    wait.l._progress_turn(12.0)
    assert wait.said == ["Completato"]


def test_an_outcome_silenced_before_it_plays_is_said_again(wait):
    wait.look(0, 0)
    wait.look(1, 5)
    wait.front = OTHER
    starts = []
    say = wait.l.voice.say
    wait.l.voice.say = lambda text, *a, on_start=None, **k: (starts.append(on_start), say(text, *a, **k))[1]   # no start
    for t, percent in ((4, 30), (8, 100), (9, 100)):
        wait.look(t, percent)
    wait.l._progress_turn(10.0)     # a key has emptied the queue: the voice is free and it was never heard
    assert wait.said == ["Setup: Completato"] * 2
    starts[-1]()
    wait.l._progress_turn(11.0)
    assert wait.said == ["Setup: Completato"] * 2


def test_the_focus_does_not_cut_the_outcome(probed):
    settings.SETTINGS.set("reader.progress", "end")
    for t, percent in ((1, 0), (2, 5), (3, 20), (6, 100), (7, 100)):
        probed.l._progress_moved = True
        probed.turn(t, percent)
    probed.busy = True               # it is being said
    probed.focus = dict(FINISH)
    for t in range(8, 16):
        probed.turn(t)
    assert probed.said == ["Completato"]
    probed.busy = False
    probed.turn(16)
    assert probed.said == ["Completato", "Fine, pulsante"]


def test_no_active_element_after_the_window_closes(probed):
    settings.SETTINGS.set("reader.progress", "end")
    for t, percent in ((1, 0), (2, 5), (3, 20), (6, 60)):
        probed.l._progress_moved = True
        probed.turn(t, percent)
    probed.front = probed.l._window = OTHER
    probed.l._last_element = probed.focus = dict(WINDOW_ONLY)
    probed.look(7, "gone", alive=False, front=False)
    for t in (8, 9, 10, 11):
        probed.turn(t)
    assert probed.said == ["Finestra dell'operazione chiusa", "Nessun elemento attivo, premi Tab"]


# --- the cost for the programs ----------------------------------------------------------------------------------

def test_slow_searches_stay_rare_even_while_typing(wait):
    """Every key typed in a large document can send a value event."""
    wait.l._progress_turn(1.0)
    wait.look(1, "gone", took=4.0)
    for t in range(2, 62):
        n = len(wait.probe.asked)
        wait.l._progress_moved = True
        wait.l._progress_turn(float(t))
        if len(wait.probe.asked) > n:
            wait.look(t, "gone", took=4.0)
    assert len(wait.probe.asked) == 3


def test_the_event_of_a_real_bar_is_looked_at_at_once(wait, monkeypatch):
    from grillo import reader_progress
    monkeypatch.setattr(reader_progress, "_root", lambda hwnd: W)
    monkeypatch.setattr(reader_progress, "_is_bar", lambda hwnd: hwnd == 77)
    wait.l._progress_turn(1.0)
    wait.look(1, "gone", took=0.4)
    wait.l._progress_changed(0x800E, 5)
    wait.l._progress_turn(3.0)
    assert len(wait.probe.asked) == 1
    wait.l._progress_changed(0x800E, 77)
    wait.l._progress_turn(4.0)
    assert len(wait.probe.asked) == 2


def test_the_texts_are_asked_every_five_seconds(wait):
    for t in range(1, 22):
        wait.l._progress_moved = True
        wait.l._progress_turn(float(t))
        wait.look(t, t * 2)
    assert 3 <= sum(a.texts for a in wait.probe.asked) <= 5


def test_a_message_on_the_braille_bar_does_not_slow_the_turns(wait):
    """The loop slept until the message went away, four seconds, and the outcome waited with it."""
    wait.l.braille.deadline = lambda: 104.0
    assert wait.l._sleep(100.0) == 1.0
    wait.l.braille.deadline = lambda: 100.25
    assert wait.l._sleep(100.0) == 0.25


def test_nothing_is_said_right_after_a_key(wait, monkeypatch):
    """Ctrl has just silenced the voice, or the key's own sentence is about to start."""
    from grillo import reader_progress
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(reader_progress, "time", SimpleNamespace(perf_counter=lambda: clock.now))
    wait.look(0, 0)
    wait.look(1, 5)
    wait.l._key_at = 99.8
    wait.look(6, 12)
    assert wait.said == []
    clock.now = 101.0
    wait.l._progress_turn(101.0)
    assert wait.said == ["10 per cento"]
