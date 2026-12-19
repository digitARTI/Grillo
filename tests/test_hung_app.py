# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""A program that does not answer: the reader says so once, stops waiting for it, and reads again when it is back."""

import sys
import threading
import time
from types import SimpleNamespace as NS

import pytest

pytestmark = pytest.mark.skipif(sys.platform not in ("win32", "darwin"), reason="Windows or macOS")

from grillo import events as shared  # noqa: E402
from grillo import reader  # noqa: E402

OK = {"nome": "OK", "tipo": 50000, "rid": (1,), "hwnd": 5, "pid": 4, "rect": (0, 0, 9, 9)}


# --- who asks -------------------------------------------------------------------------------------------

def test_the_asker_remembers_that_the_last_question_had_no_answer():
    asker, stuck = shared._Asker("prova"), threading.Event()
    assert not asker.late
    asker.ask(lambda: stuck.wait(10), 0.05)
    assert asker.late
    asker.ask(lambda: None, 1.0)                 # "nothing" is an answer
    assert not asker.late
    stuck.set()


def test_a_question_that_fails_after_a_long_wait_counts_as_without_an_answer(monkeypatch):
    """UI Automation gives up by itself after CONNECTION_WAIT, before the asker does."""
    monkeypatch.setattr(shared, "CONNECTION_WAIT", 100)
    asker = shared._Asker("prova")
    asker.ask(lambda: time.sleep(0.12), 1.0)
    assert asker.late
    with pytest.raises(ValueError):
        asker.ask(lambda: (_ for _ in ()).throw(ValueError()), 1.0)
    assert not asker.late                        # an error at once is an answer
    assert asker.ask(lambda: time.sleep(0.12) or 5, 1.0) == 5 and not asker.late


def test_a_question_waiting_behind_one_that_is_stuck_is_still_asked():
    asker, stuck = shared._Asker("prova"), threading.Event()
    first = threading.Thread(target=lambda: asker.ask(lambda: stuck.wait(10), 0.2))
    first.start()
    time.sleep(0.05)
    assert asker.ask(lambda: "eccomi", 2.0) == "eccomi"      # another thread's question was holding the queue
    assert not asker.late
    first.join()
    stuck.set()


def test_summarizing_a_slow_program_does_not_hold_the_focus_question(monkeypatch):
    module, release = reader.events, threading.Event()       # the events of this system
    monkeypatch.setattr(module, "_asker", shared._Asker("prova"))
    monkeypatch.setattr(module, "_document_text_here", lambda limit: release.wait(10) and "", raising=False)
    monkeypatch.setattr(module, "_focus_now_here", lambda: dict(OK))
    t = threading.Thread(target=module.document_text, daemon=True)
    t.start()
    time.sleep(0.05)
    started = time.perf_counter()
    assert module.focus_now() == OK and time.perf_counter() - started < 1 and not module.stalled()
    release.set()


def test_a_question_inside_a_question_does_not_wait_for_itself():
    asker = shared._Asker("prova")
    assert asker.ask(lambda: asker.ask(lambda: 3, 0.5), 1.0) == 3 and not asker.late


# --- what the reader says ---------------------------------------------------------------------------------

@pytest.fixture
def looking(monkeypatch):
    """A stand-in reader in front of window 7, whose program answers with `answer`."""
    state = NS(stalled=False, hung=False, window=7)
    monkeypatch.setattr(reader, "_foreground", lambda: state.window)
    monkeypatch.setattr(reader, "_title", lambda hwnd: {7: "Contabilità", 8: ""}[hwnd])
    monkeypatch.setattr(reader.key_guard, "protection", lambda window: None)
    monkeypatch.setattr(reader.events, "stalled", lambda: state.stalled or state.hung, raising=False)
    monkeypatch.setattr(reader.events, "hung", lambda: state.hung, raising=False)
    said = []
    r = NS(module=NS(menu_open=lambda last: False, on_focus=lambda d, w: False), with_voiceover=False, web=None,
           _menu_up=False, _under_menu=None, _last_element=dict(OK), _window=7, _mute_since=0.0, _verify=0.0,
           _stalled=0, _late_since=(0, 0.0), _deferred=None, _key_at=0.0, _protected=0, _vk=0, said=said, state=state, answer=None,
           voice=NS(say=lambda text, **k: said.append(text)), _leave_page=lambda w: None)
    r._focus_now = lambda: r.answer and dict(r.answer)
    r._value_late = lambda d: False
    r._moved_part = lambda d: reader.Reader._moved_part(r, d)
    r._focus = lambda d, now: said.append(d["nome"])
    r.look = lambda: reader.Reader._look_again(r)
    return r


def test_a_program_that_does_not_answer_is_said_once(looking):
    looking.state.hung = True
    looking.look()
    looking.look()
    assert looking.said == ["Contabilità non risponde"]


def test_a_window_without_a_title_is_said_too(looking):
    looking.state.hung, looking.state.window = True, 8
    looking.look()
    assert looking.said == ["Il programma non risponde"]


def test_a_hung_program_is_looked_at_until_it_is_back(looking, monkeypatch):
    monkeypatch.setattr(reader, "NO_ANSWER", 0.0)
    looking.state.hung = True
    looking.look()
    assert looking._verify >= time.perf_counter() + reader.HUNG_LOOK / 2


def test_a_late_answer_is_not_asked_for_for_ever(looking, monkeypatch):
    """Not hung for Windows: every look costs the whole wait, so after NO_ANSWER it waits for a key or an event."""
    monkeypatch.setattr(reader, "NO_ANSWER", 0.0)
    looking.state.stalled = True
    looking.look()
    assert looking.said == ["Contabilità non risponde"] and looking._verify == 0.0


def test_one_slow_question_is_not_yet_a_program_that_does_not_answer(looking):
    looking.state.stalled = True                              # an application that is starting
    looking.look()
    assert looking.said == [] and looking._verify > 0


def test_no_focus_is_not_the_same_as_no_answer(looking):
    """A program without a focus that answers at once, then one slow question: not yet a program that is stuck."""
    looking._mute_since = time.perf_counter() - 60
    looking.state.stalled = True
    looking.look()
    assert looking.said == [] and looking._verify > 0


def test_the_wait_starts_again_in_another_window(looking):
    looking.state.stalled, looking.state.window = True, 8
    looking._late_since = (7, time.perf_counter() - 60)
    looking.look()
    assert looking.said == [] and looking._verify > 0


def test_the_wait_counts_from_the_start_of_the_question(looking, monkeypatch):
    monkeypatch.setattr(reader, "NO_ANSWER", 0.1)
    looking.state.stalled = True
    looking._focus_now = lambda: time.sleep(0.12)
    looking.look()
    assert looking.said == ["Contabilità non risponde"] and looking._verify > time.perf_counter()


def test_when_the_program_is_back_the_focus_is_said_again(looking):
    looking.state.hung = True
    looking.look()
    looking.state.hung, looking.answer = False, dict(OK)      # the same element as before
    looking.look()
    assert looking.said == ["Contabilità non risponde", "OK"]
    looking.answer, looking.state.hung = None, True
    looking.look()
    assert looking.said[-1] == "Contabilità non risponde"     # hung again: said again


def test_the_copy_windows_puts_over_a_hung_window_is_the_same_program(looking, monkeypatch):
    """After some seconds Windows hides the window behind a copy of its own, «Title (Not Responding)»."""
    monkeypatch.setattr(reader.events, "behind_ghost", lambda hwnd: 7 if hwnd == 70 else hwnd, raising=False)
    looking.state.hung = True
    looking.look()
    looking.state.window = 70
    looking.look()
    assert looking.said == ["Contabilità non risponde"]
    looking.state.window, looking.state.hung, looking.answer = 7, False, dict(OK)
    looking.look()
    assert looking.said == ["Contabilità non risponde", "OK"]


def test_an_application_still_starting_is_not_called_hung(looking):
    looking.look()                                            # no focus yet, but it answers
    assert looking.said == [] and looking._verify > 0


# --- the questions on Windows -------------------------------------------------------------------------------

windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


@pytest.fixture
def stuck(monkeypatch):
    """Every question about the focus blocks, as with an app that never answers."""
    release = threading.Event()
    monkeypatch.setattr(shared, "_asker", shared._Asker("prova"))
    monkeypatch.setattr(shared, "_background", shared._Asker("prova dietro"))
    monkeypatch.setattr(shared, "FOCUS_WAIT", 0.1)
    monkeypatch.setattr(shared, "LONG_WAIT", 0.1)
    monkeypatch.setattr(shared, "_col_focus", lambda: release.wait(5))
    monkeypatch.setattr(shared, "hung", lambda: False, raising=False)
    yield shared
    release.set()


@windows
@pytest.mark.parametrize("question, default", [
    (lambda e: e.selection(), None), (lambda e: e.text_at_cursor(e.LINE), None), (lambda e: e.line_and_position(), None),
    (lambda e: e.line_with_selection(), None), (lambda e: e.line_formatting(), []), (lambda e: e.column_header(), ""),
    (lambda e: e.text_from_here(), None), (lambda e: e.document_text(), None), (lambda e: e.more_lines(), False),
])
def test_no_question_about_the_text_holds_the_reader(stuck, question, default):
    started = time.perf_counter()
    assert question(stuck) == default
    assert time.perf_counter() - started < 1 and (stuck._asker.late or stuck._background.late)


@windows
def test_a_hung_program_is_not_asked_at_all(monkeypatch):
    asked = []
    monkeypatch.setattr(shared, "hung", lambda: True, raising=False)
    monkeypatch.setattr(shared, "_asker", NS(ask=lambda fn, wait: asked.append(fn), late=False))
    assert shared.focus_now() is None and shared.text_at_cursor(shared.LINE) is None and shared.selection() is None
    assert shared.descendants(1) == [] and shared.find(1, "x") == [] and shared.status_bar(1) == ""
    assert asked == [] and shared.stalled()


class Pressed:
    """An element whose button opens a dialog: the press does not come back before the dialog is closed.
    asking: what happens when it is asked what it can do."""

    def __init__(self, error, asking=lambda: None):
        self.error, self.asking, self.focused, self.pressed = error, asking, [], []

    def GetCurrentPattern(self, pid):
        self.asking()
        return NS(QueryInterface=lambda ui: NS(Invoke=self._invoke)) if pid == 10000 else None

    def _invoke(self):
        self.pressed.append(1)
        raise self.error

    def SetFocus(self):
        self.focused.append(1)


@windows
def test_a_press_that_does_not_come_back_is_not_followed_by_another_action(monkeypatch):
    pytest.importorskip("comtypes")
    shared.uia()
    monkeypatch.setattr(shared.command_gate, "input_allowed", lambda: True)
    late = Pressed(OSError(shared.UIA_E_TIMEOUT, "timeout"))
    assert shared.activate(late) and not late.focused
    refused = Pressed(OSError(5, "denied"))
    assert shared.activate(refused) and refused.focused       # a press refused at once: the focus, as before


@windows
def test_a_press_never_sent_is_not_said_done(monkeypatch):
    pytest.importorskip("comtypes")
    shared.uia()
    monkeypatch.setattr(shared.command_gate, "input_allowed", lambda: True)
    monkeypatch.setattr(shared, "hung", lambda: False)
    monkeypatch.setattr(shared, "_asker", shared._Asker("prova"))

    def times_out():
        raise OSError(shared.UIA_E_TIMEOUT, "timeout")

    el = Pressed(None, times_out)                             # it does not even say what it can do
    assert shared.activate(el) is False and not el.pressed and not el.focused
    monkeypatch.setattr(shared, "FOCUS_WAIT", 0.1)
    slow = Pressed(OSError(5, "denied"), lambda: time.sleep(0.3))
    assert shared.activate(slow) is False
    time.sleep(0.6)
    assert not slow.pressed and not slow.focused              # nor is it pressed later, when nobody expects it
    monkeypatch.setattr(shared, "_ABANDONED_MAX", 0)
    shared._asker._jobs = None
    assert shared.activate(Pressed(None)) is False            # every thread is stuck: nobody pressed it
