# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader's voice on macOS: Piper, and the Apple voices when Piper does not start. Nothing is played:
the Speaker is mute, and its audio is consumed at real pace without going to the speakers."""

import sys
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


def test_the_apple_voice_goes_faster_with_the_reader_speed():
    rates = [apple_voice._av_rate(v) for v in range(-10, 11)]
    assert rates == sorted(rates) and 0 <= rates[0] and rates[-1] <= 1
    assert apple_voice._av_rate(0) == 0.5
