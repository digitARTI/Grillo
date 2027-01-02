# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo+Shift+G in the reader: the chart explorer with a fake module that gives two charts (Reader.for_tests)."""

import sys
from types import SimpleNamespace

import time

import pytest

from grillo.chart import Chart, Series

VK_ESC, VK_LEFT, VK_TAB, VK_C, VK_R = 0x1B, 0x25, 0x09, ord("C"), ord("R")


def _charts(values=(10.0, 20.0, 30.0)):
    cpu = Chart("CPU", "misurato", False, 1.0, [Series("CPU", "%", list(values), 100.0)])
    memory = Chart("Memoria", "misurato", False, 1.0, [Series("Memoria", "%", [50.0, 50.0, 50.0], 100.0)])
    return [cpu, memory]


def _monitor():
    """The module of the system's own monitor: Task Manager, or Activity Monitor on the Mac."""
    from grillo.app_modules import activity_monitor, taskmgr

    return activity_monitor if sys.platform == "darwin" else taskmgr


class FakeModule:
    def __init__(self, found):
        self.found = found
        self.asked = []

    def charts_here(self, d, window):
        self.asked.append((d, window))
        return self.found


@pytest.fixture
def reader():
    return pytest.importorskip("grillo.reader")


@pytest.fixture
def chart_reader(fake_reader, reader, monkeypatch):
    """The reader with Task Manager (window 7) in front, a module that gives two charts, no meter."""
    l = fake_reader
    window = [7]
    monkeypatch.setattr(reader, "_foreground", lambda: window[0])
    l.keys = SimpleNamespace(capture=None, _down=set())
    module = FakeModule((_charts(), _charts(), 0))
    chosen = []
    l.app_modules.for_device = lambda d, w: chosen.append((d, w)) or module
    l._meter_tick = lambda: None
    copied = []
    monkeypatch.setattr(reader, "_to_clipboard", lambda text: copied.append(text) or True)
    return SimpleNamespace(l=l, window=window, module=module, copied=copied, chosen=chosen, reader=reader,
                           monkeypatch=monkeypatch)


def _press(l, vk, ch=""):
    l.voice.spoken.clear()
    l._capture(vk, ch, 0.0)
    return l.voice.spoken


def test_no_chart_here(chart_reader, language):
    from grillo.i18n import _

    c = chart_reader
    c.module.found = None
    c.l.explore_chart()
    assert c.l.voice.spoken == [_("I can't find a chart here")]
    assert c.l.keys.capture is None
    if language == "it":
        assert c.l.voice.spoken == ["Non trovo un grafico qui"]


class FakeMeter:
    def __init__(self, data):
        self.data = data

    def keys(self):
        return set(self.data)

    def history(self, key):
        return list(self.data.get(key, []))


def test_no_data_yet(chart_reader, language):
    from grillo.i18n import _

    c = chart_reader
    c.l._meter = FakeMeter({"memory_gb": [4.0]})  # one sample only: the rates have just their baseline
    empty = [Chart("CPU", "misurato", False, 1.0, [Series("CPU", "%", [None, None], 100.0)]),
             Chart("Memoria", "misurato", False, 1.0, [Series("Memoria", "%", [], 100.0)])]
    c.module.found = (empty, empty, 0)
    c.l.explore_chart()
    assert c.l.voice.spoken == [_("No data yet, try again in a second")]
    assert c.l.keys.capture is None
    if language == "it":
        assert c.l.voice.spoken == ["Nessun dato ancora, riprova tra un secondo"]


def test_enter_says_summary_and_now(chart_reader):
    from grillo import chart

    c = chart_reader
    c.l._last_element = {"nome": "CPU"}
    c.l.explore_chart()
    charts = _charts()
    assert c.l.voice.spoken == [chart.summary_phrase(charts[0], 0), chart.point_phrase(charts[0], 0, 2)]
    assert c.l.keys.capture is not None and c.l._typing_for == "grafico"
    assert c.module.asked == [({"nome": "CPU"}, 7)]


def test_one_chart_with_data_is_enough(chart_reader):
    c = chart_reader
    empty = Chart("GPU", "misurato", False, 1.0, [Series("GPU", "%", [], 100.0)])
    c.module.found = ([empty, _charts()[0]], [empty, _charts()[0]], 0)
    c.l.explore_chart()
    assert c.l.keys.capture is not None and c.l._typing_for == "grafico"


def test_keys_go_to_explorer(chart_reader):
    from grillo import chart

    c = chart_reader
    c.l.explore_chart()
    charts = _charts()
    assert _press(c.l, VK_LEFT) == [chart.point_phrase(charts[0], 0, 1)]
    assert _press(c.l, VK_TAB) == [chart.summary_phrase(charts[1], 0)]
    c.l.keys._down = {0xA0}  # left Shift held: Shift+Tab goes back
    assert _press(c.l, VK_TAB) == [chart.summary_phrase(charts[0], 0)]


def test_refresh_asks_the_module_again(chart_reader):
    from grillo import chart

    c = chart_reader
    c.l.explore_chart()
    fresh = _charts((10.0, 20.0, 30.0, 40.0))
    c.module.found = (fresh, fresh, 0)
    assert _press(c.l, VK_R) == [chart.point_phrase(fresh[0], 0, 3)]
    assert len(c.module.asked) == 2


def test_window_change_closes(chart_reader, language):
    from grillo.i18n import _

    c = chart_reader
    c.l.explore_chart()
    c.window[0] = 8
    assert _press(c.l, VK_LEFT) == [_("The window has changed: exploration closed")]
    assert c.l.keys.capture is None and c.l._chart is None
    if language == "it":
        assert c.l.voice.spoken == ["La finestra è cambiata: esplorazione chiusa"]


def test_escape_releases_capture(chart_reader):
    from grillo.i18n import _

    c = chart_reader
    c.l.explore_chart()
    assert _press(c.l, VK_ESC) == [_("Chart exploration closed")]
    assert c.l.keys.capture is None and c.l._chart is None


def test_copy_goes_to_clipboard(chart_reader):
    from grillo import chart
    from grillo.i18n import _

    c = chart_reader
    c.l.explore_chart()
    assert _press(c.l, VK_C, "c") == [_("Data copied")]
    assert c.copied == [chart.as_text(_charts()[0])]


def test_phrases_go_on_the_braille_bar(chart_reader):
    c = chart_reader
    c.l.explore_chart()
    shown = []
    c.l.braille.message = lambda text, *a, **k: shown.append(text)
    c.l.braille.reading = lambda text, *a, **k: shown.append(text)
    say = c.l.voice.say

    def say_with_echo(text, *a, **k):  # as Reader.__init__ wraps the voice (for_tests does not)
        say(text, *a, **k)
        if c.l._eco is not None:
            c.l._eco.append(str(text))

    c.l.voice.say = say_with_echo
    spoken = _press(c.l, VK_LEFT)
    assert shown == spoken


def test_the_meter_follows_the_foreground(fake_reader, reader, monkeypatch):
    l = fake_reader
    window = [7]
    monkeypatch.setattr(reader, "_foreground", lambda: window[0])
    from grillo.app_modules import programs

    monitor = _monitor()
    monkeypatch.setattr(programs, "for_window", lambda hwnd: monitor.PROGRAM if hwnd == 7 else "notepad")

    monkeypatch.setattr(monitor, "alive", lambda: True)
    ticks = []
    l._meter_control = SimpleNamespace(tick=lambda *a: ticks.append(a))
    l._meter_turn(100.0)
    assert [t[:3] for t in ticks] == [(monitor.PROGRAM, True, False)]
    l._meter_turn(101.0)  # same window, before 10 seconds: nothing
    assert len(ticks) == 1
    window[0] = 9
    l._meter_turn(102.0)  # another window in front
    assert ticks[-1][:3] == ("notepad", True, False)
    l._meter_turn(112.5)  # every 10 seconds
    assert len(ticks) == 3


def test_a_page_with_no_charts_is_no_chart(chart_reader, language):
    from grillo.i18n import _

    c = chart_reader
    c.l._meter = FakeMeter({"cpu": [1.0, 2.0]})
    c.module.found = ([], [], 0)
    c.l.explore_chart()
    assert c.l.voice.spoken == [_("I can't find a chart here")]
    assert c.l.keys.capture is None


def test_a_page_grillo_cannot_measure_says_so(chart_reader, language):
    # the meter works (cpu) but the page's charts (a GPU whose LUID has no match) have no data: not "try again"
    from grillo.i18n import _

    c = chart_reader
    c.l._meter = FakeMeter({"cpu": [1.0, 2.0]})
    gpu = [Chart("3D", "misurato", False, 1.0, [Series("3D", "%", [], 100.0)]),
           Chart("Copy", "misurato", False, 1.0, [Series("Copy", "%", [], 100.0)])]
    c.module.found = (gpu, gpu, 0)
    c.l.explore_chart()
    assert c.l.voice.spoken == [_("Grillo does not measure this chart")]
    assert c.l.keys.capture is not None and c.l._typing_for == "grafico"
    if language == "it":
        assert c.l.voice.spoken == ["Grillo non misura questo grafico"]
    assert _press(c.l, VK_TAB) == [_("Grillo does not measure this chart")]


def test_the_module_is_chosen_by_the_window(chart_reader):
    # the last element may come from another program (a web module claiming by class): the window decides
    c = chart_reader
    c.l._last_element = {"nome": "x", "classe": "Chrome_RenderWidgetHostHWND"}
    c.l.explore_chart()
    assert c.chosen == [(None, 7)]


def test_refresh_without_the_performance_tab_closes(chart_reader, language):
    from grillo.i18n import _

    c = chart_reader
    c.l.explore_chart()
    c.module.found = None
    assert _press(c.l, VK_R) == [_("I can't find a chart here")]
    assert c.l.keys.capture is None and c.l._chart is None


def test_refresh_on_a_page_with_no_charts_closes(chart_reader):
    from grillo.i18n import _

    c = chart_reader
    c.l.explore_chart()
    c.module.found = ([], [], 0)
    assert _press(c.l, VK_R) == [_("I can't find a chart here")]
    assert c.l.keys.capture is None and c.l._chart is None


def test_failed_copy_says_so(chart_reader, language):
    from grillo.i18n import _

    c = chart_reader
    c.monkeypatch.setattr(c.reader, "_to_clipboard", lambda text: False)
    c.l.explore_chart()
    assert _press(c.l, VK_C, "c") == [_("I can't copy the data")]
    assert c.l.keys.capture is not None  # still exploring
    if language == "it":
        assert c.l.voice.spoken == ["Non riesco a copiare i dati"]


class MadeMeter:
    made = []

    def __init__(self, sources=None):
        self.running = False
        self.starts = 0
        MadeMeter.made.append(self)

    def start(self):
        self.running = True
        self.starts += 1

    def stop(self, wait=True):
        self.running = False


@pytest.fixture
def meter_reader(fake_reader, reader, monkeypatch, settings_tmp):
    from grillo import system_meter
    from grillo.app_modules import programs

    monitor = _monitor()
    MadeMeter.made = []
    monkeypatch.setattr(system_meter, "Meter", MadeMeter)
    monkeypatch.setattr(monitor, "alive", lambda: True)
    window = [9]
    monkeypatch.setattr(reader, "_foreground", lambda: window[0])
    monkeypatch.setattr(programs, "for_window", lambda hwnd: monitor.PROGRAM if hwnd == 7 else "notepad")
    module = next(m for m in fake_reader.app_modules.app_modules if isinstance(m, monitor.MonitorModule))
    return SimpleNamespace(l=fake_reader, window=window, module=module, settings=settings_tmp)


def test_the_meter_is_made_only_when_first_needed(meter_reader):
    m = meter_reader
    m.l._meter_tick()  # Notepad in front, "always" off: nothing is made
    assert MadeMeter.made == [] and m.l._meter is None and m.l._meter_control is None
    assert m.module.meter is None
    m.window[0] = 7  # Task Manager in front
    m.l._meter_tick()
    assert len(MadeMeter.made) == 1 and m.l._meter is MadeMeter.made[0]
    assert m.module.meter is m.l._meter  # the Task Manager module reads this meter
    assert m.l._meter.starts == 1
    m.l._meter_tick()
    assert len(MadeMeter.made) == 1 and m.l._meter.starts == 1  # made once, started once


def test_the_meter_always_is_made_without_task_manager(meter_reader):
    m = meter_reader
    m.settings.set("reader.chart_meter_always", True)
    m.l._meter_tick()
    assert len(MadeMeter.made) == 1 and m.l._meter.running
    assert m.module.meter is m.l._meter


# --- an assistant's question while the keys are the reader's ------------------------------------

VK_Y, VK_N = ord("Y"), ord("N")


@pytest.fixture
def asked(chart_reader):
    """The chart reader with a queue of its own: what the keys' capture puts there is run by type()."""
    c = chart_reader
    c.l.channel = SimpleNamespace(send=c.l.sent.append)

    def question(text="Spengo il PC"):
        c.l._channel({"t": "conferma", "testo": text})
        c.l._confirm_asked -= 1.0  # the question has been heard

    def press(vk):
        c.l.voice.spoken.clear()
        c.l.keys.capture(vk, "")
        job = c.l._q.get_nowait()
        getattr(c.l, c.reader._JOBS[job[0]])(*job[1:])
        return c.l.voice.spoken

    c.question, c.press = question, press
    return c


@pytest.mark.parametrize("answer", ["key", "channel"])
def test_the_exploration_goes_on_after_a_question(asked, answer):
    from grillo import chart

    c = asked
    c.l.explore_chart()
    c.question("Cancello il file")
    c.question()  # another question in its place: the keys still go back to the chart
    if answer == "key":
        c.press(VK_N)
    else:
        c.l._channel({"t": "conferma_chiusa", "scaduta": True})
    assert c.l._confirm_asked is None
    assert c.press(VK_LEFT) == [chart.point_phrase(_charts()[0], 0, 1)]


def test_after_a_question_the_keys_go_back_to_the_app(asked):
    c = asked
    c.question()
    c.press(VK_Y)
    assert c.l.keys.capture is None and c.l.sent[-1]["v"] is True


@pytest.mark.parametrize("command", ["explore_chart", "find", "ask", "label", "review"])
def test_a_question_keeps_its_keys(asked, command, language):
    from grillo.i18n import _

    c = asked
    c.question()
    c.l.voice.spoken.clear()
    getattr(c.l, command)()
    assert c.l.voice.spoken == [_("A question is waiting: answer it first, then try again")]
    assert c.l._chart is None
    c.press(VK_Y)
    assert c.l.sent[-1]["v"] is True and c.l.keys.capture is None


def test_a_mode_that_ends_during_a_question_does_not_come_back(asked):
    """Esc typed in the chart just before the question is taken from the queue after it."""
    c = asked
    c.l.explore_chart()
    c.question()
    c.l._capture(VK_ESC, "", 0.0)
    assert c.l._chart is None
    c.press(VK_Y)  # the question still has the keys
    assert c.l.sent[-1]["v"] is True and c.l.keys.capture is None


def test_a_name_proposed_during_a_question_waits_for_the_answer(asked):
    c = asked
    c.question()
    c.l._proposed_name(c.l._open_request, {"nome": ""}, "Invia")
    c.press(VK_Y)
    assert c.l.sent[-1]["v"] is True
    assert c.press(VK_ESC) and c.l.keys.capture is None  # now the keys are for the name


def test_the_core_says_when_the_question_has_been_read(asked, monkeypatch):
    """The time to answer starts there (Grillo._confirm): and the answer says which question it is for."""
    c = asked
    reading = [True]
    monkeypatch.setattr(c.l.voice, "speak", lambda: reading[0], raising=False)
    monkeypatch.setattr(c.l.voice, "assistant_speaks", lambda: False, raising=False)
    c.l._channel({"t": "conferma", "testo": "Spengo il PC", "n": 4})
    time.sleep(0.6)
    read = {"t": "conferma_letta", "a": "assistente", "n": 4}
    assert read not in c.l.sent
    reading[0] = False
    deadline = time.monotonic() + 3
    while read not in c.l.sent and time.monotonic() < deadline:
        time.sleep(0.02)
    assert read in c.l.sent
    c.l._confirm_asked -= 1.0
    c.press(VK_Y)
    assert c.l.sent[-1] == {"t": "confirm", "a": "assistente", "v": True, "src": "nucleo", "n": 4}


# --- a question that must be heard whole --------------------------------------------------------

@pytest.fixture
def whole_question(asked, monkeypatch):
    """A command to confirm, with a voice that says when it has finished: w.reading, w.generation."""
    c = asked
    w = SimpleNamespace(reading=True, generation=5, c=c, n=8, press=c.press)
    monkeypatch.setattr(c.l.voice, "speak", lambda: w.reading, raising=False)
    monkeypatch.setattr(c.l.voice, "assistant_speaks", lambda: False, raising=False)
    monkeypatch.setattr(c.l.voice, "generation", lambda: w.generation)
    c.l._channel({"t": "conferma", "testo": "Esegui: a > b\nc", "detto": "Esegui: a maggiore b", "n": w.n})
    c.l._confirm_asked -= 1.0
    w.yes = {"t": "confirm", "a": "assistente", "v": True, "src": "nucleo", "n": w.n}
    w.read = {"t": "conferma_letta", "a": "assistente", "n": w.n}
    return w


def test_a_yes_counts_only_after_the_whole_question(whole_question):
    w = whole_question
    assert "a maggiore b" in w.c.l.voice.spoken[-1] and "a > b" not in w.c.l.voice.spoken[-1]
    assert w.press(VK_Y) == [] and w.press(ord("S")) == []   # the reading goes on
    assert w.c.l.sent == [] and w.c.l._confirm_asked is not None
    w.reading = False
    w.press(VK_Y)
    assert w.c.l.sent[-2:] == [w.read, w.yes]


def test_a_yes_pressed_during_the_reading_does_not_count_later(whole_question):
    """The reader was busy, and takes the key from the queue when the question has already ended."""
    w = whole_question
    pressed = time.perf_counter()
    time.sleep(0.5)
    w.reading = False
    time.sleep(0.2)
    w.c.l._confirm_key(VK_Y, pressed)
    assert w.yes not in w.c.l.sent and w.c.l._confirm_asked is not None
    w.press(VK_Y)
    assert w.c.l.sent[-1] == w.yes


@pytest.mark.parametrize("vk", [VK_N, VK_ESC])
def test_a_no_counts_at_once(whole_question, vk):
    whole_question.press(vk)
    assert whole_question.c.l.sent == [{**whole_question.yes, "v": False}]


@pytest.mark.parametrize("cut", ["silenced", "failed"])
def test_a_question_cut_short_is_read_again_from_the_start(whole_question, cut, language):
    w = whole_question
    w.reading = False
    if cut == "silenced":
        w.generation += 1
    else:
        w.c.l.voice.failed = w.generation
    said = w.press(VK_Y)
    assert len(said) == 1 and "a maggiore b" in said[0]
    assert w.c.l.sent == [{**w.read, "ancora": True}]
    w.c.l.voice.failed = None
    w.press(VK_Y)
    assert w.c.l.sent[-1] == w.yes


def test_the_assistant_knows_when_it_was_read_whole(whole_question):
    w = whole_question
    time.sleep(0.5)
    assert w.c.l.sent == []
    w.reading = False
    deadline = time.monotonic() + 3
    while w.read not in w.c.l.sent and time.monotonic() < deadline:
        time.sleep(0.02)
    assert w.c.l.sent == [w.read]


def test_the_bar_shows_the_command_as_it_is(whole_question):
    from grillo.i18n import _

    shown = whole_question.c.l.braille._message.text
    assert f"Esegui: a > b [{_('new line')}] c" in shown
