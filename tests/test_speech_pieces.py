# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""How the reader's voice cuts a long text and how far ahead of the sound it goes. Nothing is played: the Speaker is
mute and its audio stays in the queue, to be looked at."""

import sys
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

pytestmark = pytest.mark.skipif(sys.platform not in ("win32", "darwin"), reason="Windows or macOS")

from grillo import speech  # noqa: E402

WORDS = [f"parola{i}" for i in range(200)]


def _until(check, seconds=5.0) -> bool:
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        time.sleep(0.005)
    return bool(check())


class FakePiper:
    """One second of sound for every piece; it remembers what it synthesized."""

    def __init__(self):
        self.synthesized = []

    def synthesize(self, text, syn_config=None):
        self.synthesized.append(text)
        return [SimpleNamespace(audio_int16_bytes=np.full(22050, 1000, np.int16).tobytes(), sample_rate=22050)]


@pytest.fixture
def voice(monkeypatch):
    """A mute Speaker on a fake Piper; nobody takes the audio."""
    piper, real = FakePiper(), speech.read

    def load(self):
        self._piper_cfg, self._piper_name = (lambda **k: None), "Piper finto"
        return piper

    monkeypatch.setattr(speech, "read", lambda key: "piper" if key == "reader.engine" else real(key))
    monkeypatch.setattr(speech.Speaker, "_load_piper", load)
    monkeypatch.setattr(speech.Speaker, "_injected", lambda self, hz: None)
    v = speech.Speaker(mute=True)
    assert v._ready.wait(15)
    v.volume, v.piper = 100, piper
    return v


# --- the pieces ---------------------------------------------------------------------------------------

def test_short_sentences_are_cut_only_at_the_commas():
    assert speech.piper_pieces("Invia, pulsante") == [("Invia,", True), ("pulsante", True)]


def test_a_long_start_still_begins_with_its_first_words():
    pieces = speech.piper_pieces(" ".join(WORDS[:9]))
    assert pieces == [(" ".join(WORDS[:4]), False), (" ".join(WORDS[4:9]), True)]


def test_no_piece_for_piper_is_longer_than_the_ceiling():
    pieces = speech.piper_pieces("Titolo, " + " ".join(WORDS) + ". Fine.")
    assert max(len(p.split()) for p, _ in pieces) <= speech.PIPER_WORDS
    assert " ".join(p for p, _ in pieces) == "Titolo, " + " ".join(WORDS) + ". Fine."


def test_a_cut_in_the_middle_of_a_sentence_has_no_breath():
    pieces = speech.piper_pieces("Titolo, " + " ".join(WORDS[:20]) + ". Fine.")
    assert [b for _, b in pieces] == [True, False, True, True]


def test_the_cut_never_leaves_a_word_alone():
    pieces = speech.piper_pieces("Titolo, " + " ".join(WORDS[:speech.PIPER_WORDS + 1]))
    assert min(len(p.split()) for p, _ in pieces[1:]) >= speech.PIPER_WORDS // 2


def test_a_word_without_end_is_cut_too():
    pieces = speech.piper_pieces("x" * 1000)
    assert max(len(p) for p, _ in pieces) <= speech.PIPER_WORDS * (speech.WORD_LETTERS + 1)
    assert "".join(p for p, _ in pieces).replace(" ", "") == "x" * 1000


def test_the_cut_changes_nothing_of_the_text():
    text = "il 16/12/2026 e/o dopo in C:\\Documenti\\Contratti\\vecchi " + " ".join(WORDS[:60])
    for pieces in (speech.piper_pieces("Nota, " + text), speech.system_pieces(text)):
        assert len(pieces) > 1 and all(p in "Nota, " + text for p, _ in pieces)


def test_the_system_voices_get_an_ordinary_sentence_whole():
    text = "Documento senza titolo, modifica, riga 3 di 20. Premi F2 per cambiare nome."
    assert speech.system_pieces(text) == [(text, True)]


def test_the_system_voices_get_a_long_paragraph_in_pieces_cut_at_the_punctuation():
    sentence = " ".join(WORDS[:25]) + "."
    assert speech.system_pieces(" ".join([sentence] * 3)) == [(sentence, True)] * 3


def test_the_system_voices_get_a_long_run_without_punctuation_in_pieces():
    pieces = speech.system_pieces(" ".join(WORDS))
    assert max(len(p.split()) for p, _ in pieces) <= speech.SYSTEM_WORDS
    assert [b for _, b in pieces] == [False] * (len(pieces) - 1) + [True]
    assert " ".join(p for p, _ in pieces) == " ".join(WORDS)


def test_a_key_during_a_long_run_stops_the_synthesis_at_the_piece_in_progress(voice):
    started, go = threading.Event(), threading.Event()
    real = voice.piper.synthesize

    def slow(text, syn_config=None):
        out = real(text)
        if len(voice.piper.synthesized) == 2:
            started.set()
            go.wait(5)
        return out

    voice.piper.synthesize = slow
    voice.say(" ".join(WORDS))
    assert started.wait(5)
    voice.say("Invia")
    go.set()
    assert _until(lambda: "Invia" in voice.piper.synthesized)
    assert voice.piper.synthesized.index("Invia") == 2


# --- the audio ready in advance -------------------------------------------------------------------------

def test_the_queue_gives_back_the_samples_in_order():
    q = speech.Samples()
    q.append(np.arange(5, dtype=np.int16))
    q.append(np.arange(5, 8, dtype=np.int16))
    q.append(np.zeros(0, np.int16))
    assert len(q) == 8
    assert q.take(3).tolist() == [0, 1, 2] and q.take(4).tolist() == [3, 4, 5, 6]
    assert len(q) == 1 and q.take(10).tolist() == [7] and len(q) == 0 and q.take(4).tolist() == []
    q.append(np.ones(2, np.int16))
    q.clear()
    assert len(q) == 0 and len(q.whole()) == 0


def test_a_long_reading_is_not_synthesized_all_at_once(voice):
    for i in range(60):
        voice.say(f"frase {i}", interrupt=False)
    assert _until(lambda: len(voice._audio) >= speech.AHEAD * voice._hz)
    time.sleep(0.3)
    made = len(voice.piper.synthesized)
    assert speech.AHEAD <= made <= speech.AHEAD + 3
    with voice._lock:
        voice._audio.take(5 * voice._hz)                  # five seconds played
    assert _until(lambda: len(voice.piper.synthesized) >= made + 4)


def test_a_long_reading_is_said_whole_and_in_order(voice):
    phrases = [f"frase {i}" for i in range(40)]
    for p in phrases:
        voice.say(p, interrupt=False)

    def played():
        with voice._lock:
            voice._audio.take(voice._hz)
        return voice._queue.unfinished_tasks == 0

    assert _until(played, 20)
    assert voice.piper.synthesized == phrases and list(voice.spoken) == phrases


def test_a_key_is_answered_at_once_while_the_voice_waits_for_the_sound(voice):
    for i in range(60):
        voice.say(f"frase {i}", interrupt=False)
    assert _until(lambda: len(voice._audio) >= speech.AHEAD * voice._hz)
    time.sleep(0.1)
    started = time.perf_counter()
    voice.say("Invia")
    assert _until(lambda: "Invia" in voice.piper.synthesized)
    assert time.perf_counter() - started < speech.AHEAD_LOOK / 2
