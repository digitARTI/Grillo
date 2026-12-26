# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The audio output of the reader's voice that vanishes (headphones turned off) and comes back, on Windows and macOS.
The sound card is fake."""

import sys
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

pytestmark = pytest.mark.skipif(sys.platform not in ("win32", "darwin"), reason="Windows or macOS")

from grillo import audio_devices, speech  # noqa: E402


class FakePiper:
    """0.1 s of silence for every piece."""

    def synthesize(self, text, syn_config=None):
        return [SimpleNamespace(audio_int16_bytes=np.zeros(2205, np.int16).tobytes(), sample_rate=22050)]


def _said(speaker, text) -> bool:
    return _until(lambda: text in speaker.spoken, 2.0)


class FakeSound:
    """sounddevice with an output that can vanish. As with PortAudio, a stream whose output has gone is never called
    again, and an output that comes back is seen only after PortAudio starts again."""

    def __init__(self, there=True):
        self.there = self.seen = there
        self.streams = []
        self.restarts = 0
        self.asked = []  # (output, rate, channels) of every attempt

    def _terminate(self):
        assert not [s for s in self.streams if s.open]  # it would kill them

    def _initialize(self):
        self.restarts += 1
        self.seen = self.there

    def vanish(self):
        self.there = False
        for s in self.streams:
            s.alive = False

    def query_hostapis(self):
        return [{"name": "Windows WASAPI", "default_output_device": 3 if self.seen else -1}]

    def OutputStream(self, **options):
        self.asked.append((options.get("device"), options["samplerate"], options["channels"]))
        if not (self.seen and self.there):
            raise RuntimeError("Error querying device -1")
        self.streams.append(FakeStream(options["callback"], options["samplerate"], options["channels"]))
        return self.streams[-1]


class FakeStream:
    latency = 0.01

    def __init__(self, callback, hz, channels):
        self.callback, self.samplerate, self.channels = callback, hz, channels
        self.alive = self.open = True
        self.thread = None

    def start(self):
        self.alive = True
        thread = threading.Thread(target=self._run, daemon=True)
        thread.start()
        self.thread = thread  # only once started: the end of the test joins it from another thread

    def _run(self):
        out = np.zeros((self.samplerate // 200, self.channels), np.int16)
        while self.alive and self.open:
            self.callback(out, len(out), None, None)
            time.sleep(0.005)

    def stop(self):
        self.alive = False

    def abort(self):
        pass

    def close(self):
        self.open = False


@pytest.fixture
def sounding(monkeypatch, stop_speakers):
    """A Speaker that is not mute, on a fake sound card."""
    monkeypatch.delenv("GRILLO_MUTE", raising=False)
    monkeypatch.delenv("GRILLO_MUTO", raising=False)
    monkeypatch.setattr(speech, "OUTPUT_LOOK", 0.03, raising=False)

    def load(self):
        self._piper_cfg, self._piper_name = (lambda **k: None), "Piper finto"
        return FakePiper()

    real, chosen = speech.read, {"reader.engine": "piper", "audio.speech_output": "", "audio.speech_output_api": "auto"}
    monkeypatch.setattr(speech, "read", lambda key: chosen[key] if key in chosen else real(key))
    monkeypatch.setattr(speech, "error_signal", lambda: None)
    monkeypatch.setattr(speech.Speaker, "_load_piper", load)
    monkeypatch.setattr(audio_devices, "extra_settings", lambda index: None)
    made, sounds = [], []

    def make(sound, **options):
        sounds.append(sound)
        monkeypatch.setitem(sys.modules, "sounddevice", sound)
        made.append(speech.Speaker(**options))
        assert made[-1]._ready.wait(15)
        return made[-1]

    yield make
    for s in made:
        s.stop_output_watch()  # before the real sounddevice is back
    for stream in [stream for sound in sounds for stream in sound.streams]:
        stream.alive = False  # its thread stands for the card: it goes on until told
        if stream.thread:
            stream.thread.join(10)


def _until(check, seconds=3.0) -> bool:
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        time.sleep(0.01)
    return bool(check())


def test_the_voice_comes_back_on_another_output_when_its_own_vanishes(sounding, caplog):
    caplog.set_level("INFO", logger="grillo.speech")
    sound = FakeSound()
    speaker = sounding(sound)
    sound.vanish()  # the headphones are turned off
    assert _until(lambda: sound.restarts >= 4)  # it keeps trying...
    speaker.say("uno")
    assert _until(lambda: _said(speaker, "uno") and not speaker.speak())  # ...and meanwhile nothing piles up
    sound.there = True
    assert _until(lambda: len(sound.streams) == 2 and speaker._stream is sound.streams[1])
    assert not sound.streams[0].open and sound.streams[1].samplerate == speaker._hz
    assert _until(lambda: not speaker._consumer.is_alive())  # only the sound card takes the audio
    speaker.say("due")
    assert _said(speaker, "due") and _until(lambda: not speaker.speak())
    assert _until(lambda: "back" in caplog.text)
    assert len([r for r in caplog.records if r.levelname == "WARNING"]) == 1  # one line for the whole outage


def test_the_voice_starts_when_an_output_arrives_after_grillo(sounding):
    sound = FakeSound(there=False)
    speaker = sounding(sound)
    assert speaker._stream is None and speaker._consumer.is_alive()
    sound.there = True
    assert _until(lambda: speaker._stream is not None)
    assert _until(lambda: not speaker._consumer.is_alive())
    assert sound.streams[0].samplerate == speaker._hz


def test_a_working_output_is_left_alone(sounding):
    sound = FakeSound()
    speaker = sounding(sound)
    time.sleep(0.5)
    assert len(sound.streams) == 1 and sound.restarts == 0 and speaker._stream is sound.streams[0]


def test_a_mute_voice_never_opens_an_output(sounding):
    sound = FakeSound()
    speaker = sounding(sound, mute=True)
    time.sleep(0.4)
    assert sound.streams == [] and sound.restarts == 0 and speaker._stream is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_on_windows_the_new_output_is_the_one_windows_gives_now(sounding):
    """The voice is made for one rate: the other output is opened at that one, WASAPI first."""
    sound = FakeSound()
    speaker = sounding(sound)
    sound.asked.clear()
    sound.vanish()
    sound.there = True
    assert _until(lambda: len(sound.streams) == 2)
    assert sound.asked[0] == (3, speaker._hz, 2)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_on_windows_the_chosen_output_is_looked_for_first(sounding, monkeypatch):
    sound = FakeSound()
    speaker = sounding(sound)
    monkeypatch.setattr(audio_devices, "resolve", lambda *a, **k: 7)
    sound.asked.clear()
    sound.vanish()
    sound.there = True
    assert _until(lambda: len(sound.streams) == 2)
    assert sound.asked[0] == (7, speaker._hz, 2)


@pytest.mark.skipif(sys.platform == "win32", reason="only the Mac: an open output keeps it awake")
def test_after_a_long_silence_the_output_is_paused_and_the_voice_starts_it_again(sounding, monkeypatch):
    monkeypatch.setattr(speech, "OUTPUT_IDLE", 5)
    sound = FakeSound()
    speaker = sounding(sound)
    stream = sound.streams[0]
    assert _until(lambda: not stream.alive)
    time.sleep(0.3)  # many looks: a paused output is not a lost one
    assert len(sound.streams) == 1 and not stream.alive
    turns = speaker._turns
    speaker.say("ciao")
    assert _until(lambda: "ciao" in speaker.spoken and speaker._turns > turns and not speaker.play())
    assert len(sound.streams) == 1
    assert _until(lambda: not stream.alive)  # and again
    turns = speaker._turns
    speaker.sound("fatto")
    assert _until(lambda: speaker._turns > turns)
