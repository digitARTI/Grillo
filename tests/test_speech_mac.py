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

pytestmark = [pytest.mark.skipif(sys.platform != "darwin", reason="macOS only"), pytest.mark.usefixtures("stop_speakers")]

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


def test_the_apple_voice_leaves_no_file_behind():
    """Live test 18/12: the reader ends with os._exit, so the atexit that removed the voice's temporary file never
    ran, and every start of the reader left a grillo-voice-*.aiff in the temporary folder."""
    import os

    pytest.importorskip("AVFoundation")
    apple_voice.synthesize("prova", 0, 22050)
    assert apple_voice._ns_file and not os.path.exists(apple_voice._ns_file)
    assert len(apple_voice.synthesize("ancora", 0, 22050)) > 0  # the same path is written again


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


# --- Piper that takes long to load ---------------------------------------------------------------

@pytest.fixture
def slow_piper(settings, monkeypatch):
    """Piper loads when the test says so; meanwhile there is the Apple voice (fake)."""
    settings["reader.engine"] = "piper"
    monkeypatch.setattr(speech, "PIPER_WAIT", 0.05)
    arrived, backup = threading.Event(), []
    piper = FakePiper()

    def load(self):
        arrived.wait(10)
        self._piper_cfg, self._piper_name = (lambda **k: None), "Piper finto"
        return load.gives

    load.gives = piper

    def synthesize(text, rate, hz):
        backup.append(text)
        return np.full(hz // 100, 1000, np.int16)

    monkeypatch.setattr(speech.Speaker, "_load_piper", load)
    monkeypatch.setattr(apple_voice, "synthesize", synthesize)
    monkeypatch.setattr(apple_voice, "voice_name", lambda: "Alice finta")
    yield arrived, backup, piper, load
    arrived.set()


def _until(check, seconds=3.0) -> bool:
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        time.sleep(0.01)
    return bool(check())


def test_while_piper_loads_the_backup_voice_speaks(slow_piper):
    arrived, backup, piper, _ = slow_piper
    speaker = speech.Speaker(mute=True)
    assert speaker._ready.wait(2) and speaker.engine == "apple"
    speaker.say("ciao")
    assert _said(speaker, "ciao") and "ciao" in backup and "ciao" not in piper.synthesized
    arrived.set()
    assert _until(lambda: speaker.engine == "piper")
    speaker.say("ciao")   # in memory with the other voice: it must not come from there
    assert _until(lambda: "ciao" in piper.synthesized)


def test_if_piper_then_fails_the_backup_voice_stays(slow_piper):
    arrived, backup, _, load = slow_piper
    load.gives = None
    speaker = speech.Speaker(mute=True)
    assert speaker._ready.wait(2)
    arrived.set()
    speaker.say("dopo")
    assert _said(speaker, "dopo") and "dopo" in backup and speaker.engine == "apple"


# --- The Apple voices as the reader's voice -----------------------------------------------------

class FakeVoice:
    def __init__(self, ident, name, language="it-IT", quality=1):
        self._i, self._n, self._l, self._q = ident, name, language, quality

    def identifier(self):
        return self._i

    def name(self):
        return self._n

    def language(self):
        return self._l

    def quality(self):
        return self._q


def _fake_av(monkeypatch, voices):
    """AVFoundation with the given voices; no real speech framework is touched."""
    av = SimpleNamespace(AVSpeechSynthesisVoice=SimpleNamespace(
        speechVoices=lambda: voices, voiceWithLanguage_=lambda code: voices[0] if voices else None))
    monkeypatch.setitem(sys.modules, "AVFoundation", av)
    monkeypatch.setattr(apple_voice, "_chosen", None)
    monkeypatch.setattr(apple_voice, "_voice_id", None)
    monkeypatch.setattr(apple_voice, "_chosen_for", None, raising=False)


def test_apple_engine_skips_piper(settings, monkeypatch):
    settings["reader.engine"] = "apple"
    loaded = []
    monkeypatch.setattr(speech.Speaker, "_load_piper_in_time", lambda self: loaded.append(1))
    monkeypatch.setattr(apple_voice, "synthesize", lambda text, rate, hz: np.full(hz // 100, 1000, np.int16))
    monkeypatch.setattr(apple_voice, "voice_name", lambda: "Alice finta")
    speaker = speech.Speaker(mute=True)
    assert speaker._ready.wait(5)
    assert speaker.engine == "apple" and not loaded
    speaker.say("ciao")
    assert _said(speaker, "ciao")


def test_chosen_apple_voice_is_used(settings, monkeypatch):
    voices = [FakeVoice("a.1", "Alice", quality=3), FakeVoice("a.2", "Federica", quality=1)]
    _fake_av(monkeypatch, voices)
    settings["reader.voice_apple"] = "a.2"
    monkeypatch.setattr("grillo.settings.read", lambda key: settings[key])
    assert apple_voice._voice() is voices[1]
    settings["reader.voice_apple"] = "a.1"   # a changed setting takes effect
    assert apple_voice._voice() is voices[0]


def test_missing_apple_voice_falls_back(settings, monkeypatch):
    voices = [FakeVoice("a.1", "Alice", quality=3), FakeVoice("a.2", "Federica", quality=1)]
    _fake_av(monkeypatch, voices)
    settings["reader.voice_apple"] = "does.not.exist"
    monkeypatch.setattr("grillo.settings.read", lambda key: settings[key])
    assert apple_voice._voice() is voices[0]


def test_listing_orders_like_pick(monkeypatch):
    voices = [FakeVoice("x.low", "Bassa", quality=1), FakeVoice("x.en", "Anna", "en-US", 3),
              FakeVoice("com.apple.voice.hi", "Alta", quality=3)]
    _fake_av(monkeypatch, voices)
    listed = apple_voice.listing("it")
    assert [v["id"] for v in listed] == ["com.apple.voice.hi", "x.low"]
    assert listed[0] == {"id": "com.apple.voice.hi", "nome": "Alta", "lingua": "it-IT"}


def test_engine_choices_per_platform():
    from grillo import settings as s
    mac = s._schema("darwin")
    assert mac["reader.engine"].choices == ("piper", "onecore", "sapi5", "sapi5_other", "apple") and mac["reader.engine"].default == "piper"
    win = s._schema("win32")
    assert win["reader.engine"].choices == ("piper", "onecore", "sapi5", "sapi5_other")
    assert win["reader.engine"].default == "onecore"
    assert "reader.voice_apple" in mac
    from grillo.settings import offered
    assert offered(mac["reader.voice_apple"]) == (sys.platform != "win32")
