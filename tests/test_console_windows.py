# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the console module inside the Reader: when it applies, writing into the terminal, Windows
Terminal output from notifications, classic console output. They need Windows; elsewhere they are skipped."""

import queue
import sys
from types import SimpleNamespace

import pytest

pytestmark = [pytest.mark.skipif(sys.platform != "win32", reason="serve Windows"),
              pytest.mark.usefixtures("no_thread_left", "stop_consoles")]

TERMINAL = {"nome": "Prompt dei comandi", "tipo": 50020, "classe": "TermControl", "tipo_locale": "terminale",
             "hwnd": 40, "pid": 5, "rect": (0, 0, 800, 600), "abilitato": True}
CLASSIC = {"nome": "Text Area", "tipo": 50030, "classe": "", "tipo_locale": "documento", "hwnd": 41, "pid": 6,
            "rect": (0, 0, 800, 600), "abilitato": True}


@pytest.fixture
def reader():
    from grillo import reader

    return reader


@pytest.fixture
def app_modules():
    from grillo import app_modules

    return app_modules


@pytest.fixture
def console():
    from grillo.app_modules import console

    return console


def _registry(app_modules, class_name=""):
    f = SimpleNamespace(java=None, web=None, _q=queue.Queue())
    return app_modules.Registry.stock(f, window_name=lambda h: "cmd", window_class=lambda h: class_name)


def test_the_terminal_and_the_classic_console_choose_the_console(app_modules):
    assert _registry(app_modules).for_device(dict(TERMINAL), 0).name == "console"
    assert _registry(app_modules, "ConsoleWindowClass").for_device(dict(CLASSIC), 0).name == "console"
    assert _registry(app_modules, "Notepad").for_device(dict(CLASSIC), 0).name == "predefinito"


def test_in_the_terminal_one_writes_and_reads_at_the_cursor(app_modules):
    m = _registry(app_modules).for_device(dict(TERMINAL), 0)
    assert m.can_write(TERMINAL) and m.reads_at_cursor(TERMINAL) and m.follows_bar_cursor(TERMINAL)
    assert not m.follows_bar_cursor(dict(TERMINAL, password=True))
    assert m.reads_at_cursor(CLASSIC) and not m.reads_at_cursor({"tipo": 50000})


def _keyboard(l):
    l._word, l._line, l._read, l._formats, l._vk, l._key_at, l._verify = "", None, None, None, 0, 0.0, 0.0
    return l


def test_in_the_terminal_the_arrow_asks_for_the_read(fake_reader, console, reader):
    l = _keyboard(fake_reader)
    l.module = console.ConsoleModule(l)
    l._last_element = dict(TERMINAL)
    l._key(0x27, "", 1.0)
    assert l._read == (reader.events.CHARACTER, 1.0)


def test_a_key_clears_the_waiting_output(fake_reader, console):
    l = _keyboard(fake_reader)
    l.module = console.ConsoleModule(l)
    l._last_element = dict(TERMINAL)
    l.module.collector.add(["x"], 0.0)
    l._key(0x41, "a", 1.0)
    assert l.module.collector.ready_lines(9.0) is None


def test_on_focus_in_the_terminal_the_cursor_line_is_copied(fake_reader, console, reader, monkeypatch):
    l = _keyboard(fake_reader)
    l._nav = l._spoken_choice = l._tab = l._col_focus = l._deferred = None
    l._window, l._header = 0, ""
    l.module = console.ConsoleModule(l)
    monkeypatch.setattr(reader.events, "line_and_position", lambda: ("C:\\>dir", 7))
    l._focus_module = lambda d: None
    l._last_element, l._last_at = None, 0.0
    l._focus(dict(TERMINAL), 1.0)
    assert l._line == ("C:\\>dir", 7)


# --- Windows Terminal output from notifications ----------------------------------------------------

@pytest.fixture
def with_notifications(fake_reader, reader, console, monkeypatch):
    l = fake_reader
    l._announced, l._spoken_by_apps, l._q, l._console_a = {}, {}, queue.Queue(), -100.0
    l.voice.speak = lambda: False
    l.module = console.ConsoleModule(l)
    monkeypatch.setattr(reader, "front_processes", lambda: {5})
    return l


def test_terminal_output_goes_to_the_module_and_is_not_said_as_a_notice(with_notifications):
    l = with_notifications
    l._notification("ciao\nC:\\>\n", 5, "TerminalTextOutput", 1.0)
    assert l.voice.spoken == [] and l.module.collector.ready_lines(9.0) == ["ciao", "C:\\>"]


def test_the_other_notifications_are_said_as_before(with_notifications, app_modules):
    l = with_notifications
    l._notification("Copiato", 5, "Altro", 1.0)
    assert l.voice.spoken == ["Copiato"]
    l.module = app_modules.Module(l)
    l._notification("ciao\nC:\\>\n", 5, "TerminalTextOutput", 1.0)
    assert l.voice.spoken[-1] == "ciao C:\\>"           # outside the console, as today: text on one line


def test_a_notification_from_a_background_app_is_not_said(with_notifications):
    l = with_notifications
    l._notification("ciao\n", 9, "TerminalTextOutput", 1.0)
    assert l.voice.spoken == [] and l.module.collector.ready_lines(9.0) is None


def test_output_is_said_line_by_line(with_notifications):
    l = with_notifications
    l._console_a = -100.0
    l._output_console(l.module, ["a", "b"], l.module.generation, 1.0)
    assert l.voice.spoken == ["a", "b"]


def test_when_the_output_calms_down_it_goes_to_the_reader_queue(with_notifications):
    l = with_notifications
    l.module.collector.add(["ciao"], 1.0)
    l.module.turn(1.05)
    assert l._q.empty()
    l.module.turn(1.3)
    event = l._q.get_nowait()
    assert event[0] == "output_console" and event[2] == ["ciao"]


# --- classic console output --------------------------------------------------------------------

P = "C:\\Windows\\System32>"


@pytest.fixture
def classic(fake_reader, console):
    """The module with a fake screen and subscription: the tests change `screen` and call turn()."""
    l = fake_reader
    l._q = queue.Queue()
    m = console.ConsoleModule(l)
    m._start = lambda: None                       # no thread: the tests do the turn
    m.screen = ([P], 0)
    m.subscribed, m.removed = [], []
    m._subscribe = lambda hwnd: m.subscribed.append(hwnd) or f"elemento {hwnd}"
    m._remove = lambda: m.removed.append(1)
    m._read_screen = lambda element: m.screen
    return l, m


def test_the_first_read_only_makes_the_copy(classic):
    l, m = classic
    m.on_focus(dict(CLASSIC), 41)
    m.turn(1.0)
    m.screen = ([P + "echo ciao", "ciao", P], 2)
    m.changed(1.1)
    m.turn(1.3)                                   # calm has passed: the new lines go to the collector
    m.turn(1.6)
    event = l._q.get_nowait()
    assert event[0] == "output_console" and event[2] == ["ciao", P] and l._q.empty()


def test_typing_on_the_prompt_sends_nothing(classic):
    l, m = classic
    m.on_focus(dict(CLASSIC), 41)
    m.turn(1.0)
    m.screen = ([P + "e"], 0)
    m.changed(1.1)
    m.turn(1.3)
    m.turn(1.6)
    assert l._q.empty()


def test_the_same_window_does_not_subscribe_twice(classic):
    l, m = classic
    m.on_focus(dict(CLASSIC), 41)
    m.on_focus(dict(CLASSIC), 41)
    m.turn(1.0)
    m.turn(1.1)
    assert m.subscribed == [41]


def test_another_window_removes_the_old_subscription(classic):
    l, m = classic
    m.on_focus(dict(CLASSIC), 41)
    m.turn(1.0)
    m.on_focus(dict(CLASSIC, hwnd=42), 42)
    m.turn(1.1)
    assert m.subscribed == [41, 42] and m.removed == [1]
    m.released()
    m.turn(1.2)
    assert m.removed == [1, 1]


def test_the_terminal_does_not_subscribe(classic):
    l, m = classic
    m.on_focus(dict(TERMINAL), 40)
    m.turn(1.0)
    assert m.subscribed == []


def test_unsubscribing_from_a_closed_console_does_not_stop_the_turn(classic):
    l, m = classic

    def broken():
        raise OSError("elemento non più disponibile")

    m.on_focus(dict(CLASSIC), 41)
    m.turn(1.0)
    m._remove = broken
    m.released()
    m.turn(1.1)                                   # does not raise
    m.on_focus(dict(CLASSIC, hwnd=43), 43)
    m.turn(1.2)
    assert m.subscribed == [41, 43]


def test_on_focus_never_skips_the_announcement(classic):
    l, m = classic
    assert m.on_focus(dict(CLASSIC), 41) is False and m.on_focus(dict(TERMINAL), 40) is False


# --- Windows Terminal: the command recalled with the arrows is not repeated ----------------------------------

def test_the_command_recalled_with_the_arrow_is_not_repeated(with_notifications, console):
    import time

    l = with_notifications
    l.module.key(0x26)                                   # up arrow: the cursor reads the line
    assert l.module.notice("dir C:\\Windows\\Fonts /b", console.OUTPUT_ACTIVITY, time.perf_counter())
    assert l.module.collector.ready_lines(time.perf_counter() + 9) is None


def test_tab_completion_is_said(with_notifications, console):
    import time

    l = with_notifications
    l.module.key(0x09)
    l.module.notice("cd C:\\Windows", console.OUTPUT_ACTIVITY, time.perf_counter())
    assert l.module.collector.ready_lines(time.perf_counter() + 9) == ["cd C:\\Windows"]


def test_after_the_arrow_output_of_several_lines_is_said(with_notifications, console):
    import time

    l = with_notifications
    l.module.key(0x26)
    l.module.notice("uno\ndue\n", console.OUTPUT_ACTIVITY, time.perf_counter())
    assert l.module.collector.ready_lines(time.perf_counter() + 9) == ["uno", "due"]



# --- from the final review: a key also stops output already queued, and it does not pile up ---------------------

class SpeakingVoice:
    def __init__(self):
        self.spoken, self.silenced, self.still_speaking = [], 0, False

    def say(self, text, **k):
        self.spoken.append(text)

    def speak(self):
        return self.still_speaking

    def silence_reading(self):
        self.silenced += 1


def test_a_key_also_stops_the_output_already_queued(with_notifications):
    l = with_notifications
    l.module.collector.add(["ciao"], 1.0)
    l.module.turn(1.3)
    event = l._q.get_nowait()
    l.module.key(0x11)                       # Control, after the lines were already queued in the Reader
    getattr(l, "_" + event[0])(*event[1:])
    assert l.voice.spoken == []


def test_output_that_does_not_stop_does_not_pile_up_in_the_voice(with_notifications):
    l = with_notifications
    l.voice = SpeakingVoice()
    l.module.collector.add(["a"], 1.0)
    l.module.turn(1.3)
    event = l._q.get_nowait()
    getattr(l, "_" + event[0])(*event[1:])
    assert l.voice.silenced == 0 and l.voice.spoken == ["a"]
    l.voice.still_speaking = True                 # it is still saying the earlier lines
    l.module.collector.add(["b"], 2.0)
    l.module.turn(2.3)
    event = l._q.get_nowait()
    getattr(l, "_" + event[0])(*event[1:])
    assert l.voice.silenced == 1 and l.voice.spoken[-1] == "b"
