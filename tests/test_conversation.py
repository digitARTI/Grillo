# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The hands-free conversation (grillo/conversation.py): its rules with a fake Port and a fake clock."""

import threading

import pytest

from grillo.conversation import Conversation
from grillo.i18n import _


class FakePort:
    """Records every call; route() says True for the phrases in `commands`."""

    def __init__(self, commands=(), mic_error=None):
        self.calls = []
        self.commands = set(commands)
        self.mic_error = mic_error

    def __getattr__(self, name):
        if name in ("close_mic", "mute", "transcribe", "ask", "cancel", "say", "stop_voice", "announce", "sound"):
            return lambda *args: self.calls.append((name, *args))
        raise AttributeError(name)

    def open_mic(self):
        self.calls.append(("open_mic",))
        if self.mic_error:
            raise self.mic_error

    def route(self, text):
        self.calls.append(("route", text))
        return text in self.commands

    def named(self, name):
        return [c for c in self.calls if c[0] == name]


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def make(headphones=False, silence=60.0, **port_args):
    port, clock = FakePort(**port_args), Clock()
    return Conversation(port, silence_seconds=silence, headphones=headphones, clock=clock), port, clock


def opened(**kwargs):
    conv, port, clock = make(**kwargs)
    conv.toggle()
    port.calls.clear()
    return conv, port, clock


def test_toggle_opens_and_closes():
    conv, port, _clock = make()
    conv.toggle()
    assert conv.is_open
    assert port.calls == [("open_mic",), ("sound", "ascolto"), ("announce", _("Conversation open: I'm listening."))]
    assert _("Conversation open: I'm listening.") == "Conversazione aperta: ti ascolto."
    port.calls.clear()
    conv.toggle()
    assert not conv.is_open
    assert port.calls == [("close_mic",), ("sound", "fatto"), ("announce", _("Conversation closed."))]


def test_basta_closes_the_conversation():
    conv, port, _clock = opened()
    conv.heard("Basta.")
    assert not conv.is_open
    assert port.named("close_mic")
    assert not port.named("ask") and not port.named("route")


def test_grillo_basta_closes_too():
    conv, _port, _clock = opened()
    conv.heard("Grillo, basta!")
    assert not conv.is_open


def test_end_phrase_with_trailing_filler_and_spaces():
    conv, _port, _clock = opened()
    conv.heard("  Ho   finito, grazie. ")
    assert not conv.is_open


def test_basta_inside_a_sentence_does_not_close():
    conv, port, _clock = opened()
    conv.heard("basta con questa pagina, leggimi il titolo")
    assert conv.is_open
    assert port.named("ask") == [("ask", "basta con questa pagina, leggimi il titolo")]


def test_english_end_phrase(language):
    conv, _port, _clock = opened()
    conv.heard("That's all." if language == "en" else "Fine conversazione.")
    assert not conv.is_open


def test_a_request_goes_to_the_brain():
    conv, port, _clock = opened()
    conv.heard("Apri il blocco note")
    assert port.named("route") == [("route", "Apri il blocco note")]
    assert port.named("ask") == [("ask", "Apri il blocco note")]
    assert conv.brain_busy


def test_a_reader_command_does_not():
    conv, port, _clock = opened(commands={"che ore sono"})
    conv.heard("che ore sono")
    assert not port.named("ask")
    assert not conv.brain_busy


def test_a_request_while_the_brain_works_waits():
    conv, port, _clock = opened()
    conv.heard("apri word")
    conv.heard("apri excel")
    assert port.named("ask") == [("ask", "apri word")]
    assert port.named("announce") == [("announce", _("Wait until I have finished."))]
    assert _("Wait until I have finished.") == "Aspetta che abbia finito."


def test_a_reader_command_still_works_while_the_brain_works():
    conv, port, _clock = opened(commands={"che ore sono"})
    conv.heard("apri word")
    conv.heard("che ore sono")
    assert port.named("ask") == [("ask", "apri word")]
    assert not port.named("announce")


def test_fermati_cancels_the_brain():
    conv, port, _clock = opened()
    conv.heard("apri word")
    conv.heard("Fermati!")
    assert port.named("cancel") == [("cancel",)]
    assert port.named("ask") == [("ask", "apri word")]
    assert conv.is_open


def test_fermati_while_idle_only_stops_the_voice():
    conv, port, _clock = opened()
    conv.heard("Grillo, fermati")
    assert port.calls == [("stop_voice",)]
    assert conv.is_open


def test_empty_text_does_nothing():
    conv, port, _clock = opened()
    conv.heard("")
    conv.heard("   ")
    assert port.calls == []


def test_a_result_after_closing_is_still_said():
    conv, port, _clock = make()
    conv.toggle()
    conv.heard("apri word")
    conv.toggle()
    conv.answered("Fatto.")
    assert port.named("say") == [("say", "Fatto.")]
    assert not conv.brain_busy


def test_an_answer_while_the_voice_plays_is_still_said():
    conv, port, _clock = opened()
    conv.voice(True)
    conv.answered("Seconda risposta.")
    assert port.named("say") == [("say", "Seconda risposta.")]


def test_failed_frees_the_brain_and_says_why():
    conv, port, _clock = opened()
    conv.heard("apri word")
    conv.failed("Il servizio non risponde.")
    assert not conv.brain_busy
    assert port.named("announce") == [("announce", "Il servizio non risponde.")]


def test_without_headphones_grillo_speaking_mutes():
    conv, port, _clock = opened(headphones=False)
    conv.voice(True)
    assert port.named("mute") == [("mute", True)]
    conv.voice(False)
    assert port.named("mute") == [("mute", True), ("mute", False)]


def test_with_headphones_speaking_over_stops_the_voice_not_the_brain():
    conv, port, _clock = opened(headphones=True)
    conv.heard("apri word")
    conv.voice(True)
    assert not port.named("mute")
    conv.speech_started()
    assert port.named("stop_voice") == [("stop_voice",)]
    assert not port.named("cancel")
    assert conv.brain_busy


def test_speaking_while_the_voice_is_quiet_stops_nothing():
    conv, port, _clock = opened(headphones=True)
    conv.speech_started()
    assert not port.named("stop_voice")


def test_an_utterance_goes_to_transcription():
    conv, port, _clock = opened()
    conv.utterance(b"audio")
    assert port.named("transcribe") == [("transcribe", b"audio")]


def test_an_utterance_during_a_confirmation_is_dropped():
    conv, port, _clock = opened(headphones=True)
    conv.confirming(True)
    assert port.named("mute") == [("mute", True)]
    conv.utterance(b"audio")
    conv.heard("sì")
    assert not port.named("transcribe")
    assert not port.named("route") and not port.named("ask")
    conv.confirming(False)
    assert port.named("mute") == [("mute", True), ("mute", False)]


def test_voice_ending_during_a_confirmation_keeps_the_mic_muted():
    conv, port, _clock = opened(headphones=False)
    conv.voice(True)
    conv.confirming(True)
    conv.voice(False)
    assert port.named("mute") == [("mute", True)]
    conv.confirming(False)
    assert port.named("mute") == [("mute", True), ("mute", False)]


def test_nothing_is_heard_when_closed():
    conv, port, _clock = make()
    conv.utterance(b"audio")
    conv.heard("apri word")
    assert port.calls == []


def test_silence_closes_after_the_set_seconds():
    conv, port, clock = opened(silence=60)
    clock.now += 59
    conv.tick()
    assert conv.is_open
    clock.now += 1
    conv.tick()
    assert not conv.is_open
    assert port.calls == [("close_mic",), ("sound", "fatto"), ("announce", _("Conversation closed after a silence."))]
    assert _("Conversation closed after a silence.") == "Conversazione chiusa dopo un silenzio."


def test_speech_restarts_the_silence_clock():
    conv, _port, clock = opened(silence=60)
    clock.now += 50
    conv.speech_started()
    clock.now += 50
    conv.tick()
    assert conv.is_open


def test_no_silence_close_while_the_brain_works():
    conv, _port, clock = opened(silence=60)
    conv.heard("apri word")
    clock.now += 300
    conv.tick()
    assert conv.is_open
    conv.answered("Fatto.")
    clock.now += 59
    conv.tick()
    assert conv.is_open
    clock.now += 1
    conv.tick()
    assert not conv.is_open


def test_no_silence_close_while_the_voice_plays_or_a_confirmation_waits():
    conv, _port, clock = opened(silence=60)
    conv.voice(True)
    clock.now += 300
    conv.tick()
    assert conv.is_open
    conv.voice(False)
    conv.confirming(True)
    clock.now += 300
    conv.tick()
    assert conv.is_open
    conv.confirming(False)
    clock.now += 60
    conv.tick()
    assert not conv.is_open


def test_a_microphone_that_does_not_open_says_so():
    conv, port, _clock = make(mic_error=OSError("no device"))
    conv.toggle()
    assert not conv.is_open
    assert port.named("announce") == [("announce", _("I can't open the microphone."))]
    assert _("I can't open the microphone.") == "Non riesco ad aprire il microfono."
    assert not port.named("sound")


def test_a_microphone_that_stops_closes_the_conversation():
    conv, port, _clock = opened()
    conv.mic_failed("device lost")
    assert not conv.is_open
    assert port.calls == [("close_mic",), ("sound", "fatto"), ("announce", _("The microphone stopped: conversation closed."))]
    assert _("The microphone stopped: conversation closed.") == "Il microfono si è fermato: conversazione chiusa."
    port.calls.clear()
    conv.mic_failed("again")
    assert port.calls == []


def test_closing_announces_in_italian():
    conv, port, _clock = opened()
    conv.toggle()
    assert ("announce", "Conversazione chiusa.") in port.calls


@pytest.mark.parametrize("entry", ["ask", "announce"])
def test_a_port_that_calls_back_from_another_thread_does_not_deadlock(entry):
    """The Port is called outside the lock: a Port that waits for another thread entering the Conversation
    does not hang it."""
    conv, port, _clock = opened()
    done = threading.Event()

    def call_back(*_args):
        t = threading.Thread(target=lambda: (conv.answered("ok"), done.set()), daemon=True)
        t.start()
        t.join(timeout=2)

    setattr(port, entry, call_back)
    if entry == "ask":
        conv.heard("apri word")
    else:
        conv.toggle()
    assert done.is_set()


def test_a_press_while_the_microphone_opens_closes_it_once_open():
    conv, port, _clock = make()
    port.open_mic = lambda: (port.calls.append(("open_mic",)), conv.toggle(), conv.toggle())
    conv.toggle()
    assert not conv.is_open
    assert port.calls == [("open_mic",), ("close_mic",), ("announce", _("Conversation closed."))]
    port.open_mic = lambda: port.calls.append(("open_mic",))
    conv.toggle()
    assert conv.is_open


def test_a_microphone_that_fails_while_opening_ends_closed():
    conv, port, _clock = make()
    port.open_mic = lambda: (port.calls.append(("open_mic",)), conv.mic_failed("device lost"), conv.toggle())
    conv.toggle()
    assert not conv.is_open
    assert port.calls == [("open_mic",), ("close_mic",), ("announce", _("I can't open the microphone."))]
    conv.tick()
    assert not conv.is_open


def test_an_ask_that_raises_frees_the_brain(caplog):
    conv, port, _clock = opened()

    def broken(_text):
        raise RuntimeError("channel closed")

    port.ask = broken
    conv.heard("apri word")
    assert not conv.brain_busy
    assert port.named("announce") == [("announce", _("Something went wrong."))]
    assert "Asking the brain failed: RuntimeError" in caplog.text
    assert "apri word" not in caplog.text and "channel closed" not in caplog.text


def test_a_phrase_that_is_only_a_filler_is_dropped():
    conv, port, _clock = opened()
    for noise in ("Grazie.", "Ehm.", "Grillo!", "..."):
        conv.heard(noise)
    assert port.calls == []


def test_a_confirmation_that_starts_while_routing_drops_the_phrase():
    conv, port, _clock = opened()
    conv.heard("apri word")

    def route(text):
        port.calls.append(("route", text))
        conv.confirming(True)
        return False

    port.route = route
    conv.heard("apri excel")
    assert not port.named("announce")
    assert port.named("ask") == [("ask", "apri word")]


def test_ok_alone_is_a_reply_not_a_filler():
    conv, port, _clock = opened()
    conv.heard("Ok.")
    assert port.named("ask") == [("ask", "Ok.")]


class _HookedLock:
    """A lock that, each time it is released after open_mic() returned, lets another thread call into the
    Conversation once: the moment right after the opening's lock section."""

    def __init__(self, port, entry):
        self._lock = threading.Lock()
        self.port, self.entry, self.armed = port, entry, False

    def __enter__(self):
        self._lock.acquire()

    def __exit__(self, *_exc):
        self._lock.release()
        if self.armed:
            self.armed = False
            t = threading.Thread(target=self.entry, daemon=True)
            t.start()
            t.join(timeout=2)


@pytest.mark.parametrize("entry", ["mic_failed", "toggle"])
def test_nothing_slips_between_opening_and_open(entry):
    conv, port, _clock = make()
    hook = _HookedLock(port, (lambda: conv.mic_failed("device lost")) if entry == "mic_failed" else conv.toggle)
    conv._lock = hook

    def open_mic():
        port.calls.append(("open_mic",))
        hook.armed = True

    port.open_mic = open_mic
    conv.toggle()
    assert not conv.is_open
    assert len(port.named("open_mic")) == 1
    assert port.named("close_mic") == [("close_mic",)]


def test_the_reader_voice_pauses_the_silence_but_does_not_restart_it():
    conv, _port, clock = opened(silence=60)
    clock.now += 50
    conv.voice(True)   # the reader reads while the person works
    clock.now += 5
    conv.tick()
    assert conv.is_open  # not while it plays
    conv.voice(False)
    clock.now += 5
    conv.tick()
    assert not conv.is_open  # 60 s with no word of the person, the reader's voice does not count


def test_the_end_of_the_answer_restarts_the_silence():
    conv, _port, clock = opened(silence=60)
    clock.now += 50
    conv.voice(True)
    conv.voice(False)
    conv.answer_said()
    clock.now += 59
    conv.tick()
    assert conv.is_open
    clock.now += 1
    conv.tick()
    assert not conv.is_open
