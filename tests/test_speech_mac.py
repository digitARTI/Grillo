# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader's voice on macOS: Piper, and the Apple voices when Piper does not start. Nothing is played:
the Speaker is mute, and its audio is consumed at real pace without going to the speakers."""

import sys
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")

from grillo import speech  # noqa: E402
from grillo.mac import apple_voice  # noqa: E402


class FakePiper:
    """0.1 s of silence for every piece; it remembers what it synthesized."""

    def __init__(self):
        self.synthesized = []

    def synthesize(self, text, syn_config=None):
        self.synthesized.append(text)
        return [SimpleNamespace(audio_int16_bytes=np.zeros(2205, np.int16).tobytes(), sample_rate=22050)]


@pytest.fixture
def settings(monkeypatch):
    """reader.engine as the test wants it, the other settings as they are; never a beep."""
    values = {}
    real = speech.read
    monkeypatch.setattr(speech, "read", lambda key: values[key] if key in values else real(key))
    monkeypatch.setattr(speech, "error_signal", lambda: None)
    return values


def _piper(monkeypatch, piper):
    def load(self):
        if piper is None:
            return None
        self._piper_cfg, self._piper_name = (lambda **k: None), "Piper finto"
        return piper

    monkeypatch.setattr(speech.Speaker, "_load_piper", load)


def _said(speaker, text, seconds=2.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if text in speaker.spoken:
            return True
        time.sleep(0.01)
    return False


def test_the_mac_voice_starts_without_windows(settings, monkeypatch):
    settings["reader.engine"] = "piper"
    piper = FakePiper()
    _piper(monkeypatch, piper)
    speaker = speech.Speaker(mute=True)
    assert speaker._ready.wait(5)
    assert speaker.engine == "piper"
    speaker.say("ciao")
    assert _said(speaker, "ciao")
    assert "ciao" in piper.synthesized


def test_without_piper_the_apple_voice_speaks(settings, monkeypatch):
    settings["reader.engine"] = "piper"
    _piper(monkeypatch, None)
    asked = []

    def synthesize(text, rate, hz):
        asked.append((text, rate, hz))
        return np.full(hz // 10, 1000, np.int16)

    monkeypatch.setattr(apple_voice, "synthesize", synthesize)
    monkeypatch.setattr(apple_voice, "voice_name", lambda: "Alice finta")
    speaker = speech.Speaker(mute=True)
    assert speaker._ready.wait(5)
    assert speaker.engine == "apple"
    speaker.say("ciao")
    assert _said(speaker, "ciao")
    assert ("ciao", speaker.speed, 22050) in asked  # at the reader's speed, at the stream's frequency


def test_apple_voice_gives_int16_audio():
    pytest.importorskip("AVFoundation")
    pcm = apple_voice.synthesize("prova", 0, 22050)
    assert pcm.dtype == np.int16 and len(pcm) > 0


def test_the_apple_voice_speaks_from_the_voice_thread():
    """The reader calls it from its voice thread: each sentence its own audio (the file is reused)."""
    pytest.importorskip("AVFoundation")
    got, errors = {}, []

    def voice_thread():
        try:
            for text in ("a", "casella di controllo, non selezionata", "b"):
                got[text] = apple_voice.synthesize(text, 0, 22050)
        except Exception as e:  # noqa: BLE001  reported by the test thread
            errors.append(e)

    t = threading.Thread(target=voice_thread, name="voce-lettore")
    t.start()
    t.join(30)
    assert not errors and not t.is_alive()
    for pcm in got.values():
        assert pcm.dtype == np.int16 and len(pcm) > 0
    assert len(got["casella di controllo, non selezionata"]) > 2 * len(got["a"])
    assert len(got["b"]) < len(got["casella di controllo, non selezionata"])  # not the previous sentence again


def test_the_apple_voice_goes_faster_with_the_reader_speed():
    factors = [apple_voice._factor(v) for v in range(-10, 11)]
    assert factors == sorted(factors) and factors[0] == 0.5 and factors[-1] == 2 and apple_voice._factor(0) == 1


class FakeSound:
    """sounddevice with an output that can vanish. As with PortAudio, a stream whose output has gone is never called
    again, and an output that comes back is seen only after PortAudio starts again."""

    def __init__(self, there=True):
        self.there = self.seen = there
        self.streams = []
        self.restarts = 0

    def _terminate(self):
        assert not [s for s in self.streams if s.open]  # it would kill them

    def _initialize(self):
        self.restarts += 1
        self.seen = self.there

    def vanish(self):
        self.there = False
        for s in self.streams:
            s.alive = False

    def OutputStream(self, **options):
        if not (self.seen and self.there):
            raise RuntimeError("Error querying device -1")
        self.streams.append(FakeStream(options["callback"], options["samplerate"]))
        return self.streams[-1]


class FakeStream:
    latency = 0.01

    def __init__(self, callback, hz):
        self.callback, self.samplerate = callback, hz
        self.alive = self.open = True

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        out = np.zeros((self.samplerate // 200, 1), np.int16)
        while self.alive and self.open:
            self.callback(out, len(out), None, None)
            time.sleep(0.005)

    def abort(self):
        pass

    def close(self):
        self.open = False


@pytest.fixture
def sounding(settings, monkeypatch):
    """A Speaker that is not mute, on a fake sound card."""
    monkeypatch.delenv("GRILLO_MUTE", raising=False)
    monkeypatch.delenv("GRILLO_MUTO", raising=False)
    monkeypatch.setattr(speech, "OUTPUT_LOOK", 0.03, raising=False)
    _piper(monkeypatch, FakePiper())
    made = []

    def make(sound, **options):
        monkeypatch.setitem(sys.modules, "sounddevice", sound)
        made.append(speech.Speaker(**options))
        assert made[-1]._ready.wait(5)
        return made[-1]

    yield make
    for s in made:
        s.stop_output_watch()  # before the real sounddevice is back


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
