# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the memory of the pieces synthesized with Piper: Windows is required, because speech.py loads events.py.

Run them on Windows (python -m pytest tests/test_speech_windows.py); elsewhere they are skipped.
"""

import collections
import sys
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


@pytest.fixture(scope="module")
def speech():
    return pytest.importorskip("grillo.speech")


class FakePiper:
    """One "sound" per piece, as long as the text; it counts how many times it synthesizes."""

    def __init__(self):
        self.synthesized = []

    def synthesize(self, text, syn_config=None):
        import numpy as np

        self.synthesized.append(text)
        pcm = np.full(220 * len(text), 1000, np.int16)
        return [SimpleNamespace(audio_int16_bytes=pcm.tobytes(), sample_rate=22050)]


@pytest.fixture
def voice(speech):
    V = speech.Speaker
    v = SimpleNamespace(speed=0, _cache={}, _recent=collections.OrderedDict(), _piper_cfg=lambda **k: None,
                        _to_prepare=[], _spelling_offset=0)
    v._remember = lambda *a: V._remember(v, *a)
    v._remembered = lambda *a: V._remembered(v, *a)
    v._chunk = lambda *a, **k: V._chunk(v, *a, **k)
    v.summary = lambda piper, text: list(V._synthesize_piper(v, piper, text, 22050))
    v.prepare_one = lambda piper: V._prepare_one(v, piper, 22050)
    return v


def test_going_back_to_an_element_the_pieces_are_not_synthesized_again(voice):
    piper = FakePiper()
    before = voice.summary(piper, "Invia, pulsante")
    after = voice.summary(piper, "Invia, pulsante")
    assert piper.synthesized == ["Invia,", "pulsante"]  # the piece keeps the comma: the intonation changes
    assert [len(p) for p in after] == [len(p) for p in before] == [len(before[0]), len(before[1])]


def test_a_long_piece_is_not_remembered(voice, speech):
    piper = FakePiper()
    line = "x" * (speech._SHORT_CHUNK + 1)
    voice.summary(piper, line)
    voice.summary(piper, line)
    assert piper.synthesized == [line, line]


def test_the_memory_forgets_the_least_recently_used_piece(voice, speech, monkeypatch):
    monkeypatch.setattr(speech, "_REMEMBER", 2)
    piper = FakePiper()
    for text in ("uno", "due", "uno", "tre"):  # "uno" reused: "due" is forgotten
        voice.summary(piper, text)
    voice.summary(piper, "uno")
    voice.summary(piper, "due")
    assert piper.synthesized == ["uno", "due", "tre", "due"]


def test_the_prepared_sentences_stay_and_count_as_pieces(voice, speech, monkeypatch):
    monkeypatch.setattr(speech, "_REMEMBER", 1)
    piper = FakePiper()
    voice._to_prepare = [("casella di controllo", 0)]
    voice.prepare_one(piper)
    for text in ("a", "b", "c"):
        voice.summary(piper, text)
    voice.summary(piper, "Ricordami, casella di controllo")
    assert piper.synthesized == ["casella di controllo", "a", "b", "c", "Ricordami,"]


def test_a_role_in_the_middle_of_a_sentence_counts_only_prepared_with_the_comma(voice):
    piper = FakePiper()
    voice._to_prepare = [("casella di controllo", 0), ("casella di controllo,", 0)]
    voice.prepare_one(piper)
    voice.prepare_one(piper)
    voice.summary(piper, "Ricordami, casella di controllo, non selezionata")
    assert piper.synthesized[2:] == ["Ricordami,", "non selezionata"]


def test_after_speed_change_prepared_sentences_are_left(voice):
    piper = FakePiper()
    voice._to_prepare = [("spazio", 3), ("virgola", 0)]
    voice.prepare_one(piper)
    voice.speed = 3
    voice.prepare_one(piper)
    assert [k[:2] for k in voice._cache] == [("spazio", 3)]


def test_a_prepare_arriving_during_the_preparation_does_not_stop_the_voice(voice):
    class Swapped:
        """A list of one sentence that the reader thread replaces between the check and the pop."""
        def __init__(self, items):
            self.items = items

        def __bool__(self):
            voice._to_prepare = []
            return bool(self.items)

        def pop(self):
            return self.items.pop()

    piper = FakePiper()
    voice._to_prepare = Swapped([("a", 0)])
    voice.prepare_one(piper)                 # it must not raise: it would end the voice thread
    assert ("a", 0, True) in voice._cache
    voice.prepare_one(piper)                 # nothing left: nothing to do


def test_a_failing_preparation_does_not_escape(voice):
    class Broken:
        def synthesize(self, text, syn_config=None):
            raise RuntimeError("modello rotto")

    voice._to_prepare = [("a", 0)]
    voice.prepare_one(Broken())
    assert voice._to_prepare == [] and voice._cache == {}


def _output(speech):
    import threading

    import numpy as np

    V = speech.Speaker
    v = SimpleNamespace(_lock=threading.Lock(), _audio=speech.Samples(), _wait=None, _marks=[],
                        _ass=collections.deque(), _spoken_texts=None, measures=[], phases=[], _output=0.0, _gen=0,
                        _turns=0, _room=threading.Event())
    v.play = lambda n: V._play(v, np.zeros((n, 1), np.int16), n)
    v.silence = lambda: V.silence_reading(v)
    return v, np


def test_on_start_is_called_when_the_sentence_starts_playing_not_before(speech):
    v, np = _output(speech)
    started_ones = []
    v._audio.append(np.ones(100, np.int16))                       # the previous sentence, still to be played
    v._marks = [[0, lambda: started_ones.append("prima")], [100, lambda: started_ones.append("seconda")]]
    v._audio.append(np.ones(50, np.int16))
    v.play(60)
    assert started_ones == ["prima"]
    v.play(39)
    assert started_ones == ["prima"]                              # one sample was still missing
    v.play(10)
    assert started_ones == ["prima", "seconda"] and v._marks == []


def test_after_the_reading_is_silenced_the_queued_sentences_no_longer_start(speech):
    v, np = _output(speech)
    started_ones = []
    v._audio.append(np.ones(100, np.int16))
    v._marks = [[50, lambda: started_ones.append("x")]]
    v.silence()
    v.play(200)
    assert started_ones == [] and v._marks == []


# --- which voices the Reader tries, and in what order ------------------------------------------------

class FakeToken:
    def __init__(self, name, language="410", vendor="Microsoft"):
        self.name, self.attributes = name, {"Language": language, "Vendor": vendor}

    def GetDescription(self):
        return self.name

    def GetAttribute(self, a):
        return self.attributes[a]


def fake_com(by_category):
    """com.Dispatch("SAPI.SpObjectTokenCategory") with the voices given per category (0 OneCore, 1 and 2 SAPI5)."""
    class Category:
        def SetId(self, cat, _):
            self.n = speech_mod().__dict__["_VOICES"].index(cat)

        def EnumerateTokens(self):
            return by_category.get(self.n, [])
    return SimpleNamespace(Dispatch=lambda _name: Category())


def speech_mod():
    import grillo.speech as p
    return p


def test_the_reader_tries_first_the_choice_then_the_italian_ones_then_the_others(speech, monkeypatch):
    cosimo, elsa_d, zira = FakeToken("Cosimo"), FakeToken("Elsa Desktop"), FakeToken("Zira", "409")
    broken = FakeToken("Rotta SAPI5", vendor="Altri")
    values = {"reader.engine": "sapi5_other", "reader.voice_sapi5_other": "Rotta"}
    monkeypatch.setattr(speech, "read", lambda k: values.get(k, ""))
    monkeypatch.setattr(speech.voices, "migrate", lambda *_: [])
    monkeypatch.setattr(speech.voices, "listing", lambda: [])
    v = speech.Speaker.__new__(speech.Speaker)
    candidates = v._choose(fake_com({0: [cosimo], 1: [zira, elsa_d], 2: [broken]}))
    assert [(t.name, f) for t, f in candidates] == [("Rotta SAPI5", "sapi5_other"), ("Cosimo", "onecore"),
                                                    ("Elsa Desktop", "sapi5"), ("Zira", "sapi5")]


def test_an_engine_without_voices_falls_back_to_onecore(speech, monkeypatch):
    monkeypatch.setattr(speech, "read", lambda k: {"reader.engine": "sapi5_other"}.get(k, ""))
    monkeypatch.setattr(speech.voices, "migrate", lambda *_: [])
    monkeypatch.setattr(speech.voices, "listing", lambda: [])
    v = speech.Speaker.__new__(speech.Speaker)
    candidates = v._choose(fake_com({0: [FakeToken("Cosimo")], 1: [FakeToken("Elsa Desktop")]}))
    assert [f for _, f in candidates] == ["onecore", "sapi5"]


# --- spelling pieces, last sentence, memory for every engine (a real voice, muted) -----------------

def _until(condition, seconds=10.0):
    import time

    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        time.sleep(0.02)
    return condition()


def _settled(v):
    """The voice has dealt with everything queued (the audio stays there: nobody plays it)."""
    assert _until(lambda: v._queue.unfinished_tasks == 0)


def _real_voice(speech, monkeypatch, wrap=None):
    """A real Speaker on the Windows OneCore voice, muted. The audio is not consumed, so what is queued can be
    read in _audio. wrap: replaces the SAPI voice (to count the syntheses)."""
    real_read = speech.read
    monkeypatch.setattr(speech, "read", lambda k: "onecore" if k == "reader.engine" else real_read(k))
    monkeypatch.setattr(speech.Speaker, "_injected", lambda self, hz: None)
    monkeypatch.setattr(speech, "PREPARE_AFTER", 0.05)
    if wrap is not None:
        import win32com.client

        dispatch = win32com.client.Dispatch
        monkeypatch.setattr(win32com.client, "Dispatch",
                            lambda name, *a: wrap(dispatch(name, *a)) if name == "SAPI.SpVoice" else dispatch(name, *a))
    v = speech.Speaker(mute=True)
    assert v._ready.wait(15) and _until(lambda: v.engine)
    v.speed, v.volume = 0, 100
    return v


def test_spelling_piece_is_slower_and_followed_by_silence(speech, monkeypatch):
    v = _real_voice(speech, monkeypatch)
    v.say("bi")
    _settled(v)
    normal = len(v._audio)
    v.say("bi", speed_offset=-2, pause_ms=250)
    _settled(v)
    audio, pause = v._audio.whole(), v._hz * 250 // 1000
    assert normal > 0 and len(audio) - pause > normal
    assert not audio[-pause:].any()


def test_last_text_skips_unremembered(speech, monkeypatch):
    v = _real_voice(speech, monkeypatch)
    assert v.last_text == ""
    v.say("ciao")
    v.say("x", remember=False)
    assert v.last_text == "ciao"
    v.say_assistant("risposta", 1)
    assert v.last_text == "risposta"


def test_prepare_keeps_both_speeds(speech, monkeypatch):
    v = _real_voice(speech, monkeypatch)
    v.prepare(["a"], ["bi"], -2)
    assert _until(lambda: ("a", 0, True) in v._cache and ("bi", -2, True) in v._cache)


def test_beep_goes_before_its_sentence_in_order(speech, monkeypatch):
    import numpy as np

    v = _real_voice(speech, monkeypatch)
    v.say("a")
    _settled(v)
    before = len(v._audio)
    v.say("bi", interrupt=False, beep="maiuscola")
    _settled(v)
    audio, beep = v._audio.whole(), speech._sound("maiuscola", v._hz)
    assert before and audio[:before].any()                      # "a" first
    assert np.array_equal(audio[before:before + len(beep)], beep)  # then the beep
    assert audio[before + len(beep):].any()                     # then "bi"
    tone = audio[before:before + v._hz * 40 // 1000].astype(np.float32)
    assert abs(np.argmax(np.abs(np.fft.rfft(tone))) * v._hz / len(tone) - 1500) < 50


def test_windows_engine_uses_cache(speech, monkeypatch):
    spoken = []

    class Counting:
        def __init__(self, real):
            object.__setattr__(self, "_real", real)

        def Speak(self, text, flags):
            spoken.append(text)
            return self._real.Speak(text, flags)

        def __getattr__(self, name):
            return getattr(self._real, name)

        def __setattr__(self, name, value):
            setattr(self._real, name, value)

    v = _real_voice(speech, monkeypatch, wrap=Counting)
    assert v.engine == "onecore"
    v.say("bi")
    _settled(v)
    v.say("bi")
    _settled(v)
    assert spoken.count("bi") == 1 and len(v._audio)


def test_the_place_of_an_image_is_not_read(speech, monkeypatch):
    """Gecko puts U+FFFC where an image or an attachment is: alone, it is nothing to say."""
    v = _real_voice(speech, monkeypatch)
    v.say("\ufffcSaldi fino al 50 per cento")
    assert v.last_text == "Saldi fino al 50 per cento"
    v.say("\ufffc")
    assert v.last_text == "Saldi fino al 50 per cento"
