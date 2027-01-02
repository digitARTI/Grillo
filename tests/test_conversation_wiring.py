# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The hands-free conversation inside Grillo (__main__.Grillo and its port, assistant.py, core.py), with a fake
microphone, a fake Whisper and a fake brain. Nothing here opens a real microphone or loads a model."""

import queue
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

import grillo.__main__ as main
from grillo.i18n import _


# Utterances as the open microphone gives them: pre-roll and the quiet that ended them around about a second of speech.
SPEECH = np.zeros(32000, np.float32)
OTHER = np.zeros(36000, np.float32)


def until(cond, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.005)
    return cond()


class FakeBrain:
    def __init__(self, api, confirm, on_tool, on_text):
        self.confirm = confirm
        self.asked: list[str] = []
        self.answer = lambda text: "Risposta a " + text
        self.cancelled = 0
        self.go = threading.Event()
        self.go.set()
        self._stop = threading.Event()

    def ask(self, text):
        self.asked.append(text)
        self._stop.clear()
        self.go.wait(5)
        if self._stop.is_set():
            return "Va bene, mi fermo."
        return self.answer(text)

    def cancel(self):
        self.cancelled += 1
        self._stop.set()
        self.go.set()

    def reset(self):
        pass


class FakeSpeaker:
    def __init__(self, on_level=None, output=None):
        self.said: list[str] = []
        self.stopped = 0

    def say(self, text):
        self.said.append(text)

    def stop(self):
        self.stopped += 1

    def prefetch(self, text):
        pass


class FakeRecorder:
    def __init__(self, on_level=None):
        self.started = 0
        self.stopped = 0

    def start(self):
        self.started += 1

    def stop(self):
        self.stopped += 1
        return np.zeros(16000, np.float32)


class FakeTranscriber:
    def __init__(self):
        self.texts: dict[int, str] = {}
        self.hold = threading.Event()
        self.hold.set()

    def __call__(self, audio):
        self.hold.wait(5)
        return self.texts.get(len(audio), "che ore sono")


class FakeMic:
    def __init__(self, on_start, on_utterance, on_failure, *, on_level=None, on_silent=None, fail=False):
        self.on_start, self.on_utterance, self.on_failure = on_start, on_utterance, on_failure
        self.on_silent = on_silent
        self.fail = fail
        self.running = False
        self.muted = False
        self.starts = 0

    def start(self):
        if self.fail:
            raise OSError("no microphone")
        self.starts += 1
        self.running = True

    def stop(self):
        self.running = False


class FakeOverlay:
    hint = "suggerimento"

    def __init__(self):
        self.states: list[tuple] = []
        self.notices: list[str] = []
        self.sounds: list[str] = []
        self.confirms: list[str] = []

    def state(self, s, msg="", icon=""):
        self.states.append((s, msg, icon))

    def notice(self, msg):
        self.notices.append(msg)

    def text(self, role, msg):
        pass

    def level(self, v):
        pass

    def sound(self, name):
        self.sounds.append(name)

    def confirm(self, what, seconds=30, n=0, aloud=""):
        self.confirms.append(what)
        self.asked = n

    def step_aside(self, x, y):
        pass

    def said(self):
        return [m for _s, m, _i in self.states if m] + self.notices


@pytest.fixture
def grillo(monkeypatch, settings_tmp):
    monkeypatch.setattr(main, "provider", SimpleNamespace(verify=lambda: None))
    monkeypatch.setattr(main, "llm", SimpleNamespace(client=lambda: None, Brain=FakeBrain))
    monkeypatch.setattr(main, "tools", SimpleNamespace(on_timer=None))
    monkeypatch.setattr(main, "screen", SimpleNamespace(before_mouse=[]))
    monkeypatch.setattr(main, "Recorder", FakeRecorder)
    monkeypatch.setattr(main, "Transcriber", FakeTranscriber)
    monkeypatch.setattr(main, "Speaker", FakeSpeaker)
    mics: list[FakeMic] = []
    options = {"fail": False}

    def factory(on_start, on_utterance, on_failure, *, on_level=None, on_silent=None):
        mics.append(FakeMic(on_start, on_utterance, on_failure, on_level=on_level, on_silent=on_silent,
                            fail=options["fail"]))
        return mics[-1]

    def make(conversation=True, core=None, **values):
        settings_tmp.set("assistant.conversation", conversation)
        for key, value in values.items():
            settings_tmp.set("assistant." + key, value)
        g = main.Grillo(overlay=FakeOverlay(), port="off")
        g.open_mic_factory = factory
        g.mics, g.mic_options = mics, options
        if core is not None:
            g.core_voice = core
        return g

    return make


def _opened(g):
    """Grillo+V, and waits until the conversation said it is open (the press is done on a thread of its own)."""
    msg = _("Conversation open: I'm listening.")
    before = g.overlay.said().count(msg)
    g.handle({"t": "talk", "s": "down"})
    assert until(lambda: g.overlay.said().count(msg) > before and g.conversation.is_open)
    return g.mics[-1]


def test_with_conversation_off_v_is_held_as_today(grillo):
    g = grillo(conversation=False)
    g.handle({"t": "talk", "s": "down"})
    assert g._phase == "listening" and g.recorder.started == 1
    g.handle({"t": "talk", "s": "up"})
    assert until(lambda: g.speaker.said == ["Risposta a che ore sono"])
    assert g.conversation is None and g.mics == []
    assert until(lambda: g._phase == "idle")


def test_with_conversation_on_v_down_opens_and_v_down_again_closes(grillo):
    g = grillo()
    mic = _opened(g)
    assert mic.running and g.recorder.started == 0
    assert "ascolto" in g.overlay.sounds
    assert _("Conversation open: I'm listening.") in g.overlay.said()
    g.handle({"t": "talk", "s": "down"})
    assert until(lambda: _("Conversation closed.") in g.overlay.said())
    assert not g.conversation.is_open and not mic.running
    assert g.overlay.sounds == ["ascolto", "fatto"]  # a short sound when it opens, another when it closes


def test_v_up_does_nothing_in_a_conversation(grillo):
    g = grillo()
    mic = _opened(g)
    g.handle({"t": "talk", "s": "up"})
    time.sleep(0.05)
    assert g.conversation.is_open and mic.running and g.recorder.stopped == 0 and g._phase == "idle"


def test_the_setting_is_read_at_each_press(grillo, settings_tmp):
    g = grillo(conversation=False)
    settings_tmp.set("assistant.conversation", True)
    _opened(g)
    settings_tmp.set("assistant.conversation", False)
    g.handle({"t": "talk", "s": "down"})  # turned off with a conversation open: the press closes it
    assert until(lambda: not g.conversation.is_open)
    assert g.recorder.started == 0


def test_turning_the_setting_off_closes_an_open_conversation(grillo, settings_tmp):
    g = grillo()
    mic = _opened(g)
    settings_tmp.set("assistant.conversation", False)
    g.conversation_setting_changed()
    assert until(lambda: not g.conversation.is_open) and not mic.running


def test_an_utterance_is_transcribed_asked_and_said(grillo):
    g = grillo()
    mic = _opened(g)
    mic.on_utterance(SPEECH)
    assert until(lambda: g.speaker.said == ["Risposta a che ore sono"])
    assert g.brain.asked == ["che ore sono"]
    assert g._last == "Risposta a che ore sono"
    assert until(lambda: g._phase == "idle" and not g.conversation.brain_busy)


def test_utterances_are_transcribed_in_order_off_the_microphone_thread(grillo):
    g = grillo()
    mic = _opened(g)
    g.transcribe.texts = {len(SPEECH): "basta", len(OTHER): "che ore sono"}
    g.transcribe.hold.clear()
    started = time.monotonic()
    mic.on_utterance(OTHER)  # returns at once: Whisper is held
    mic.on_utterance(SPEECH)
    assert time.monotonic() - started < 0.5
    g.transcribe.hold.set()
    assert until(lambda: not g.conversation.is_open)
    assert until(lambda: g.brain.asked == ["che ore sono"])  # the first one first, then «basta» closed it


def test_a_transcription_of_a_closed_and_reopened_conversation_is_dropped(grillo):
    g = grillo()
    mic = _opened(g)
    g.transcribe.hold.clear()
    mic.on_utterance(SPEECH)
    g.handle({"t": "talk", "s": "down"})
    assert until(lambda: not g.conversation.is_open)
    _opened(g)
    g.transcribe.hold.set()
    time.sleep(0.2)
    assert g.brain.asked == []


def test_an_answer_after_the_conversation_closed_is_still_said(grillo):
    g = grillo()
    mic = _opened(g)
    g.brain.go.clear()
    mic.on_utterance(SPEECH)
    assert until(lambda: g.brain.asked == ["che ore sono"])
    g.handle({"t": "talk", "s": "down"})
    assert until(lambda: not g.conversation.is_open)
    g.brain.go.set()
    assert until(lambda: g.speaker.said == ["Risposta a che ore sono"])


@pytest.mark.parametrize("how", ["esc", "fermati"])
def test_a_cancelled_request_ends_the_job_once(grillo, how):
    g = grillo(conversation_silence=15)
    mic = _opened(g)
    g.brain.go.clear()
    mic.on_utterance(SPEECH)
    assert until(lambda: g.conversation.brain_busy and g.brain.asked)
    if how == "esc":
        g.handle({"t": "cancel"})
    else:
        g.transcribe.texts = {len(OTHER): "fermati"}
        mic.on_utterance(OTHER)
    assert until(lambda: not g.conversation.brain_busy)
    assert g.brain.cancelled == 1
    assert until(lambda: g.speaker.said == ["Va bene, mi fermo."])
    assert until(lambda: g._phase == "idle")


def test_a_brain_that_fails_frees_the_conversation(grillo):
    g = grillo()
    mic = _opened(g)

    def broken(text):
        raise ConnectionError("rete")

    g.brain.answer = broken
    mic.on_utterance(SPEECH)
    msg = _("My brain is not answering, try again in a moment")
    assert until(lambda: msg in g.overlay.said())
    assert until(lambda: not g.conversation.brain_busy and g._phase == "idle")
    assert g.overlay.said().count(msg) == 1


def test_a_request_while_grillo_is_busy_waits(grillo):
    g = grillo()
    mic = _opened(g)
    g.brain.go.clear()
    g.handle({"t": "typed", "msg": "scritto"})
    assert until(lambda: g.brain.asked == ["scritto"])
    mic.on_utterance(SPEECH)
    assert until(lambda: _("Wait until I have finished.") in g.overlay.said())
    assert not g.conversation.brain_busy
    g.brain.go.set()


def test_a_reader_command_goes_to_the_core(grillo):
    g = grillo()
    routed = []
    g.route = lambda text: routed.append(text) or True
    mic = _opened(g)
    mic.on_utterance(SPEECH)
    assert until(lambda: routed == ["che ore sono"])
    time.sleep(0.05)
    assert g.brain.asked == []


def test_a_confirmation_mutes_the_microphone(grillo, monkeypatch):
    monkeypatch.setattr(main, "CONFIG", SimpleNamespace(confirm_wait=5))
    g = grillo()
    mic = _opened(g)
    out = []
    t = threading.Thread(target=lambda: out.append(g._confirm("cancello il file")), daemon=True)
    t.start()
    assert until(lambda: mic.muted and g._awaiting_confirm)
    g.handle({"t": "confirm", "v": True})
    t.join(3)
    assert out == [True] and until(lambda: not mic.muted)


def test_without_the_core_the_microphone_is_muted_while_grillo_speaks(grillo):
    g = grillo()
    mic = _opened(g)
    seen = []
    g.speaker.say = lambda text: seen.append(mic.muted)
    mic.on_utterance(SPEECH)
    assert until(lambda: seen == [True])
    assert until(lambda: not mic.muted and g._phase == "idle")


def test_with_the_core_its_voice_mutes_the_microphone(grillo):
    sent = []
    g = grillo(core=lambda on: sent.append(on) or True)
    mic = _opened(g)
    assert sent == [True]
    seen = []
    g.speaker.say = lambda text: seen.append(mic.muted)
    mic.on_utterance(SPEECH)
    assert until(lambda: seen == [True])  # its own answer mutes it, even before the core says its voice plays
    assert until(lambda: not mic.muted and g._phase == "idle")
    g.core_voice_changed(True)
    assert mic.muted
    g.core_voice_changed(False)
    assert until(lambda: not mic.muted)
    g.handle({"t": "talk", "s": "down"})
    assert until(lambda: sent == [True, False])


def test_with_headphones_speaking_stops_grillo(grillo):
    g = grillo(headphones=True)
    mic = _opened(g)
    g.core_voice_changed(True)
    assert not mic.muted
    mic.on_start()
    assert g.speaker.stopped >= 1


def test_a_microphone_that_fails_closes_the_conversation(grillo):
    g = grillo()
    mic = _opened(g)
    mic.on_failure("device lost")
    assert until(lambda: _("The microphone stopped: conversation closed.") in g.overlay.said())
    assert not g.conversation.is_open and not mic.running


def test_a_microphone_that_does_not_open_leaves_it_closed(grillo):
    g = grillo()
    g.mic_options["fail"] = True
    g.handle({"t": "talk", "s": "down"})
    assert until(lambda: _("I can't open the microphone.") in g.overlay.said())
    assert not g.conversation.is_open


def test_silence_closes_the_conversation(grillo, monkeypatch):
    g = grillo(conversation_silence=15)
    _opened(g)
    clock = [time.monotonic() + 100]
    g.conversation._clock = lambda: clock[0]
    assert until(lambda: _("Conversation closed after a silence.") in g.overlay.said(), seconds=3)
    assert not g.conversation.is_open


def test_the_settings_exist_with_their_defaults():
    from grillo import settings

    s = settings.SCHEMA
    assert (s["assistant.conversation"].kind, s["assistant.conversation"].default) == ("si_no", False)
    silence = s["assistant.conversation_silence"]
    assert (silence.kind, silence.default, silence.minimum, silence.maximum) == ("intero", 60, 15, 600)
    assert (s["assistant.headphones"].kind, s["assistant.headphones"].default) == ("si_no", False)
    for key in ("assistant.conversation", "assistant.conversation_silence", "assistant.headphones"):
        assert s[key].category == "voce_assistente" and s[key].immediately
    assert s["assistant.conversation"].label_text() == "Grillo+V apre una conversazione"


# --- the messages between the assistant and the core -----------------------------------------------------------

def _voice():
    """The real Speaker's speak() and assistant_speaks() on its state alone: the reader's audio (_audio and the
    queue of what is being synthesized) and the assistant's (_ass)."""
    import collections

    from grillo import speech

    v = SimpleNamespace(_lock=threading.Lock(), _audio=np.zeros(0, np.int16), _ass=collections.deque(),
                        _queue=queue.Queue())
    v.speak = speech.Speaker.speak.__get__(v)
    v.assistant_speaks = speech.Speaker.assistant_speaks.__get__(v)
    return v


def test_the_core_says_when_its_voice_plays_only_when_asked():
    from grillo import core

    sent: queue.Queue = queue.Queue()
    voice = _voice()
    c = core.Core.__new__(core.Core)
    c.col = SimpleNamespace(send=sent.put)
    c.l = SimpleNamespace(voice=voice, closed=threading.Event(), _q=queue.Queue(), closing=threading.Event())
    time.sleep(0.15)
    assert sent.empty()  # not asked: nothing
    c._message({"t": "ascolta_voce", "a": "nucleo", "on": True}, b"")
    assert sent.get(timeout=1) == {"t": "voce_nucleo", "a": "assistente", "on": False}
    voice._audio = np.ones(800, np.int16)  # the reader speaks
    assert sent.get(timeout=1) == {"t": "voce_nucleo", "a": "assistente", "on": True}
    time.sleep(0.15)
    assert sent.empty()  # only the changes
    voice._audio = np.zeros(0, np.int16)
    assert sent.get(timeout=1)["on"] is False
    voice._ass.append([7, np.ones(800, np.int16)])  # an answer of the assistant plays
    assert sent.get(timeout=1) == {"t": "voce_nucleo", "a": "assistente", "on": True}
    voice._ass.clear()
    assert sent.get(timeout=1)["on"] is False
    c._message({"t": "ascolta_voce", "a": "nucleo", "on": False}, b"")
    time.sleep(0.1)
    voice._ass.append([8, None])
    time.sleep(0.15)
    assert sent.empty()
    assert c.l._q.empty()  # nothing on the reader's thread


def test_the_core_stops_watching_when_it_exits():
    from grillo import core

    sent: queue.Queue = queue.Queue()
    c = core.Core.__new__(core.Core)
    c.col = SimpleNamespace(send=sent.put)
    c.l = SimpleNamespace(voice=_voice(), closed=threading.Event(), _q=queue.Queue(), closing=threading.Event())
    c.l.closing.set()
    c._message({"t": "ascolta_voce", "a": "nucleo", "on": True}, b"")
    watcher = c._voice_watcher
    assert sent.get(timeout=1)["on"] is False
    c._message({"t": "esci"}, b"")
    watcher.join(1)
    assert not watcher.is_alive()


def test_the_assistant_passes_the_core_voice_on():
    from grillo import assistant

    seen = []
    g = SimpleNamespace(core_voice_changed=seen.append)
    assistant.core_voice_message(g, {"t": "voce_nucleo", "on": True})
    assistant.core_voice_message(None, {"t": "voce_nucleo", "on": False})
    assert seen == [True]


def test_an_answer_playing_in_the_core_mutes_the_microphone(grillo):
    """End to end on the assistant's side: the core's watcher sees the answer (_ass), voce_nucleo reaches Grillo,
    and the microphone is muted until it ends."""
    from grillo import assistant, core

    voice = _voice()
    c = core.Core.__new__(core.Core)
    c.l = SimpleNamespace(voice=voice, closed=threading.Event(), _q=queue.Queue(), closing=threading.Event())
    holder = {}
    c.col = SimpleNamespace(send=lambda msg: assistant.core_voice_message(holder.get("g"), msg))
    g = grillo(core=lambda on: c._message({"t": "ascolta_voce", "a": "nucleo", "on": on}, b"") or True)
    holder["g"] = g
    mic = _opened(g)
    assert not mic.muted
    voice._ass.append([3, np.ones(800, np.int16)])
    assert until(lambda: mic.muted)
    voice._ass.clear()
    assert until(lambda: not mic.muted)
    g.handle({"t": "talk", "s": "down"})
    assert until(lambda: c._voice_watcher is None)


def test_grillo_v_does_not_wait_for_the_microphone_to_open(grillo):
    g = grillo()
    go = threading.Event()
    started = time.monotonic()

    def factory(on_start, on_utterance, on_failure, *, on_level=None, on_silent=None):
        mic = FakeMic(on_start, on_utterance, on_failure)
        real = mic.start
        mic.start = lambda: (go.wait(5), real())
        g.mics.append(mic)
        return mic

    g.open_mic_factory = factory
    g.handle({"t": "talk", "s": "down"})
    g.handle({"t": "talk", "s": "down"})  # a second press while it opens: it closes once open, in order
    assert time.monotonic() - started < 0.5
    go.set()
    assert until(lambda: _("Conversation closed.") in g.overlay.said())
    assert not g.conversation.is_open and not g.mics[-1].running


def test_a_core_that_starts_again_is_asked_again(grillo):
    from grillo import assistant

    sent = []
    g = grillo(core=lambda on: sent.append(on) or True)
    mic = _opened(g)
    g.core_voice_changed(True)
    assert mic.muted
    core = assistant.core_seen(g, None, {"nucleo": 100, "assistente": 200})
    core = assistant.core_seen(g, core, {"nucleo": 100, "assistente": 200})  # the same core: nothing
    assert sent == [True, True] and until(lambda: mic.muted is False)
    g.core_voice_changed(True)
    core = assistant.core_seen(g, core, {"assistente": 200})  # gone: its voice no longer counts
    assert core is None and until(lambda: not mic.muted)
    assert sent == [True, True]
    assert assistant.core_seen(g, core, {"nucleo": 101}) == 101  # back: asked again
    assert sent == [True, True, True]


def test_a_conversation_opened_during_a_confirmation_does_not_listen(grillo, monkeypatch):
    monkeypatch.setattr(main, "CONFIG", SimpleNamespace(confirm_wait=5))
    g = grillo()
    out = []
    t = threading.Thread(target=lambda: out.append(g._confirm("cancello il file")), daemon=True)
    t.start()
    assert until(lambda: g._awaiting_confirm)
    mic = _opened(g)
    assert mic.muted
    g.handle({"t": "confirm", "v": False})
    t.join(3)
    assert out == [False] and until(lambda: not mic.muted)


def test_grillo_v_as_a_confirmation_ends_does_not_leave_it_confirming(grillo, monkeypatch):
    """The confirmation ends exactly while Grillo+V makes the new conversation, between reading that a confirmation
    is pending and publishing the conversation: the new one must still hear that it ended."""
    monkeypatch.setattr(main, "CONFIG", SimpleNamespace(confirm_wait=5))
    g = grillo()
    out = []
    confirm = threading.Thread(target=lambda: out.append(g._confirm("cancello il file")), daemon=True)
    confirm.start()
    assert until(lambda: g._awaiting_confirm)
    state = {"awaiting": True, "hooked": False}

    class Racing(main.Grillo):
        @property
        def _awaiting_confirm(self):
            value = state["awaiting"]  # read: still pending
            if threading.current_thread().name == "conversazione-tasto" and not state["hooked"]:
                state["hooked"] = True
                g.handle({"t": "confirm", "v": False})  # and right after, the confirmation ends
                confirm.join(0.3)
            return value

        @_awaiting_confirm.setter
        def _awaiting_confirm(self, value):
            state["awaiting"] = value

    g.__class__ = Racing
    g.handle({"t": "talk", "s": "down"})
    confirm.join(3)
    assert out == [False] and state["hooked"]
    assert until(lambda: g.conversation is not None and g.conversation.is_open)
    mic = g.mics[-1]
    assert until(lambda: not mic.muted)
    mic.on_utterance(SPEECH)  # it listens: the sentence is asked
    assert until(lambda: g.brain.asked == ["che ore sono"])



def test_the_microphone_stays_muted_a_little_after_the_voice_ends(grillo):
    g = grillo()
    mic = _opened(g)
    g.core_voice_changed(True)
    assert mic.muted
    g.core_voice_changed(False)
    time.sleep(main.VOICE_HOLD_OFF / 2)
    assert mic.muted  # what still comes out of the speakers is not heard
    g.core_voice_changed(True)   # a voice starts again within the hold-off: it stays muted
    time.sleep(main.VOICE_HOLD_OFF + 0.1)
    assert mic.muted
    g.core_voice_changed(False)
    assert until(lambda: not mic.muted)


def _utterance(speech_frames: int, quiet_before: int = 0):
    """What the open microphone hands over: an Endpointer's utterance of so many speech frames."""
    from grillo.endpointer import FRAME, Endpointer

    e = Endpointer(lambda f: float(f[0]))
    probs = [0.1] * quiet_before + [0.9] * speech_frames + [0.1] * 22
    events = [e.feed(np.full(FRAME, p, np.float32)) for p in probs]
    return events[-1][1]


def test_a_short_reply_is_heard_and_a_click_is_not(grillo):
    g = grillo()
    mic = _opened(g)
    asked = []
    g.transcribe = lambda audio: asked.append(len(audio)) or "sì"
    yes = _utterance(5)                 # «sì» at once after the unmute: 0.16 s of voice, empty pre-roll
    click = _utterance(3)               # the shortest that starts a sentence: 0.096 s
    click.speech_seconds = 2 * 512 / 16000  # and less: 0.064 s
    assert click.speech_seconds < main.MIN_SPEECH <= yes.speech_seconds
    mic.on_utterance(click)
    mic.on_utterance(yes)
    assert until(lambda: asked == [len(yes)])
    assert until(lambda: g.brain.asked == ["sì"])


def test_the_reader_voice_does_not_keep_the_conversation_open(grillo):
    g = grillo(conversation_silence=15)
    _opened(g)
    clock = [time.monotonic()]
    g.conversation._clock = lambda: clock[0]
    g.conversation._last = clock[0]
    clock[0] += 14
    g.core_voice_changed(True)   # the reader speaks while the person works
    g.core_voice_changed(False)
    clock[0] += 2
    assert until(lambda: _("Conversation closed after a silence.") in g.overlay.said(), seconds=3)


def test_the_end_of_grillo_answer_restarts_the_silence(grillo):
    g = grillo(conversation_silence=15)
    mic = _opened(g)
    clock = [time.monotonic()]
    g.conversation._clock = lambda: clock[0]
    g.conversation._last = clock[0]

    def speak(text):
        clock[0] += 14   # a long answer
    g.speaker.say = speak
    mic.on_utterance(SPEECH)
    assert until(lambda: g._phase == "idle" and not g.conversation.brain_busy)
    clock[0] += 5
    time.sleep(1.2)
    assert g.conversation.is_open  # 15 s from the end of the answer, not from the request


def test_an_open_conversation_keeps_the_assistant_busy():
    from grillo import assistant

    sent = []
    ui = assistant.Remote(SimpleNamespace(send=sent.append), threading.Event())
    busy = lambda: [m["v"] for m in sent if m["t"] == "occupato"]  # noqa: E731
    ui.conversation_open(True)
    ui.state("thinking")
    ui.state("idle")
    assert busy() == [True]  # still busy: the conversation is open
    ui.conversation_open(False)
    assert busy() == [True, False]


def test_the_port_tells_the_overlay_when_a_conversation_is_open(grillo):
    g = grillo()
    seen = []
    g.overlay.conversation_open = seen.append
    _opened(g)
    assert seen == [True]
    g.handle({"t": "talk", "s": "down"})
    assert until(lambda: seen == [True, False])


def test_closing_grillo_closes_the_conversation_and_says_so(grillo):
    g = grillo()
    mic = _opened(g)
    g.close_conversation()
    assert not g.conversation.is_open and not mic.running
    assert _("Conversation closed.") in g.overlay.said()


def test_an_old_conversation_closing_late_leaves_the_new_one_alone(grillo):
    sent = []
    g = grillo(core=lambda on: sent.append(on) or True)
    seen = []
    g.overlay.conversation_open = seen.append
    _opened(g)
    old = g.conversation._port
    g.conversation.toggle()          # closed: the core is told, and it is no longer busy
    assert sent == [True, False] and seen == [True, False]
    _opened(g)                       # a new one
    assert sent == [True, False, True] and seen == [True, False, True]
    old.close_mic()                  # the old close arriving late: nothing for the new one
    assert sent == [True, False, True] and seen == [True, False, True]


def test_the_console_says_listening_only_when_held(grillo, monkeypatch, capsys):
    g = grillo()
    monkeypatch.setattr(main.sys, "stdin", iter(["", ""]))
    main.console(g)
    out = capsys.readouterr().out
    assert _("Listening... (Enter to finish)") not in out
    assert until(lambda: _("Conversation closed.") in g.overlay.said())


# --- the time to answer a confirmation ---------------------------------------------------------

def _asking(g, what="cancello il file"):
    """g._confirm(what) on a thread of its own; returns (out, thread) once it waits for the answer."""
    out = []
    before = len(g.overlay.confirms)
    t = threading.Thread(target=lambda: out.append(g._confirm(what)), daemon=True)
    t.start()
    assert until(lambda: len(g.overlay.confirms) > before and g._awaiting_confirm)
    return out, t


@pytest.fixture
def whole(grillo, monkeypatch):
    """The assistant with the core, which reads the question aloud; one second to answer."""
    monkeypatch.setattr(main, "CONFIG", SimpleNamespace(confirm_wait=1))
    g = grillo()
    g.overlay.closed = []
    g.overlay.confirm_done = lambda ok, expired=False: g.overlay.closed.append((ok, expired))
    return g


def test_the_time_to_answer_starts_when_the_question_has_been_read(whole):
    out, t = _asking(whole)
    time.sleep(1.3)  # the voice is still reading: the second to answer has not started
    assert out == []
    whole.handle({"t": "conferma_letta", "n": whole.overlay.asked})
    time.sleep(0.5)
    assert out == []
    whole.handle({"t": "confirm", "v": True, "src": "nucleo", "n": whole.overlay.asked})
    t.join(2)
    assert out == [True]


def test_after_the_reading_the_time_ends_and_nothing_is_done(whole):
    out, t = _asking(whole)
    started = time.monotonic()
    whole.handle({"t": "conferma_letta", "n": whole.overlay.asked})
    t.join(3)
    assert out == [False] and whole.overlay.closed == [(False, True)]
    assert 0.8 < time.monotonic() - started < 2


def test_a_core_that_never_says_it_has_read_does_not_wait_forever(whole, monkeypatch):
    monkeypatch.setattr(main, "READING_SPARE", 0.2)
    out, t = _asking(whole, "x")
    t.join(4)
    assert out == [False]


def test_the_answer_to_an_earlier_question_does_not_count(whole):
    out, t = _asking(whole)
    old = whole.overlay.asked
    whole.handle({"t": "confirm", "v": False, "src": "nucleo", "n": old})
    t.join(2)
    out, t = _asking(whole, "spengo il PC")
    whole.handle({"t": "confirm", "v": True, "src": "nucleo", "n": old})  # it was for the file
    time.sleep(0.2)
    assert out == [] and whole.overlay.asked != old
    whole.handle({"t": "confirm", "v": False, "src": "nucleo", "n": whole.overlay.asked})
    t.join(2)
    assert out == [False]


def test_a_microphone_that_gives_only_zeros_is_told(grillo, language):
    g = grillo()
    _opened(g).on_silent()
    msg = _("I hear nothing at all from the microphone: check that it is on and that Grillo may use it.")
    assert msg in g.overlay.said() and g.conversation.is_open
    if language == "it":
        assert msg == "Dal microfono non arriva nessun suono: controlla che sia acceso e che Grillo possa usarlo."


@pytest.fixture
def heard_whole(whole):
    """A question whose yes counts only once it has been read: the core is there."""
    whole.overlay.core_reads = lambda: True
    whole.overlay.shown_again = []
    whole.overlay.confirm_read = lambda what, seconds: whole.overlay.shown_again.append(what)
    return whole


def _asking_aloud(g):
    out = []
    t = threading.Thread(target=lambda: out.append(g._confirm("Esegui: a > b", "Esegui: a maggiore b")), daemon=True)
    t.start()
    assert until(lambda: g.overlay.confirms and g._awaiting_confirm)
    return out, t


@pytest.mark.parametrize("src", ["nucleo", "overlay"])
def test_a_yes_before_the_question_was_read_does_not_count(heard_whole, src):
    g = heard_whole
    out, t = _asking_aloud(g)
    g.handle({"t": "confirm", "v": True, "src": src, "n": g.overlay.asked})
    time.sleep(0.3)
    assert out == [] and g.overlay.shown_again == ["Esegui: a > b"]
    g.handle({"t": "conferma_letta", "n": g.overlay.asked, "ancora": True})   # read from the start: not yet
    g.handle({"t": "confirm", "v": True, "src": src, "n": g.overlay.asked})
    time.sleep(0.3)
    assert out == []
    g.handle({"t": "conferma_letta", "n": g.overlay.asked})
    g.handle({"t": "confirm", "v": True, "src": src, "n": g.overlay.asked})
    t.join(2)
    assert out == [True]


def test_a_no_counts_before_the_question_was_read(heard_whole):
    out, t = _asking_aloud(heard_whole)
    heard_whole.handle({"t": "confirm", "v": False, "src": "nucleo", "n": heard_whole.overlay.asked})
    t.join(2)
    assert out == [False]


def test_without_a_core_the_yes_of_the_screen_counts(heard_whole):
    heard_whole.overlay.core_reads = lambda: False
    out, t = _asking_aloud(heard_whole)
    heard_whole.handle({"t": "confirm", "v": True, "src": "overlay", "n": heard_whole.overlay.asked})
    t.join(2)
    assert out == [True]
