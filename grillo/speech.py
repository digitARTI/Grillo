# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The screen reader's fast voice: it starts at once and falls silent at once.

Kokoro (tts.py) is the voice of long answers and takes more than a second to start. Here we
need the opposite: a short sentence at every key, within a tenth of a second. The engines, chosen
with reader.engine in the settings (READER_ENGINE in development):

- piper (default, the owner's choice of 18/11/2026): local neural voice. More
  natural but slower to synthesize: 30 ms a letter, 100 ms "Invia, pulsante" ("Send, button"), 200-300 ms
  a focus with its state (tools/bench_voices.py). That is why the sentence is synthesized in pieces, comma
  by comma, and the first piece plays while the others are prepared. If the model is not there it
  falls back to the Windows voice (on the Mac to the Apple voices, grillo/mac/apple_voice.py);
- onecore, sapi5, sapi5_other: the Windows voices (modern, Microsoft's SAPI5, other programs'
  SAPI5; see voices.py), 6-56 ms per sentence. The most ready. Each has its own voice in the settings;
  if the engine has no voices OneCore is used. Only on Windows: on the Mac the voice is Piper, and the
  Apple voices (apple) when Piper does not start.

In both cases:

- the synthesis is done in memory;
- the silence that the voice puts at the start of every sentence (over 100 ms) is cut;
- the audio goes out through an always-open, low-latency stream: nothing is opened at every sentence,
  and to fall silent it is enough to empty the queue.

Measured on this laptop: playing with SAPI directly the first word arrives after about
260 ms; this way it stays under 100.

With the whole Grillo (phase 3 of the plan) this is the only voice: the assistant's answers too
go through here, on a separate channel. Reading has precedence: while the reader speaks the
answer waits, then resumes; a user key (silence) silences both.
"""

import collections
import logging
import os
import queue
import re
import sys
import threading
import time
from typing import Callable

import numpy as np

from . import events  # noqa: F401  sets multithreaded COM before pythoncom is loaded
from . import secure_mode, secure_settings, versions, voice_language, voices
from .private_log import said
from .settings import read
from .languages import is_voice_language, profile

log = logging.getLogger("grillo.speech")
WINDOWS = sys.platform == "win32"  # elsewhere (macOS) no SAPI or OneCore: Piper, and the Apple voices as backup

_VOICES = tuple(rf"{root}\{path}" for root, path in voices.CATEGORIES)  # the same as the settings list
_NON_XML = 16        # the text is read as it is, even if it contains < and >
OBJECT = "\ufffc"  # the place of an image or an object in a text (Gecko, Office)
_THRESHOLD = 250        # amplitude below which it is silence (16-bit samples)
SPEED = (-10, 10)
VOLUME = (10, 100)  # with silence we would not know how to come back
_LONG, _START = 7, 4  # a piece with more than 7 words starts from the first 4
# Words synthesized in one go, at most: a key waits for the piece in progress. Piper: 12 words about 0.1-0.2 s, 160
# words 1.8 s. The system voices: 40 words 60 ms, 300 words 1 s.
PIPER_WORDS, SYSTEM_WORDS = 12, 40
WORD_LETTERS = 60   # a longer "word" (a key, an address without slashes) counts as several
AHEAD = 12.0        # seconds of sound ready in advance, at most: a whole document is not synthesized at once
AHEAD_LOOK = 0.5    # seconds between two looks at how much of it has been played
VOICE_WAITS = (2.0, 5.0, 10.0, 30.0)  # seconds between one attempt and the next when the voice does not start
OUTPUT_LOOK = 0.5        # seconds between two looks at the audio output (_watch_output)
OUTPUT_QUIET = 4         # looks in a row without a request for audio: the output has vanished
PREPARE_AFTER = 2.0      # seconds of silence after which the voice prepares a short sentence in advance
SECURE_PIPER_WAIT = 2.0  # seconds: on the secure desktop, Piper not ready by then means the Windows voice
PIPER_WAIT = 1.0         # seconds: Piper not ready by then, the system voice speaks until it is
OUTPUT_IDLE = 120        # Mac: looks in a row (a minute) without anything to play: the output is paused
# Sentence pieces synthesized with Piper kept in memory: going back to an element (Tab forward and
# back in a window) the name and role are not synthesized again. Only short pieces: a
# line of text is unlikely to repeat, and each second of audio at 48 kHz weighs about 100 kB.
_REMEMBER, _SHORT_CHUNK = 300, 40
_WORDS = re.compile(r"[^\s\\/]+[\\/]?|[\\/]")
_PIECES = re.compile(r"(?<=[,;:.!?])\s+")  # where a sentence can be split without it being heard


def _words(text: str) -> list[tuple[int, int]]:
    """Where its words are, as (from, to)."""
    return [(i, min(i + WORD_LETTERS, m.end())) for m in _WORDS.finditer(text)
            for i in range(m.start(), m.end(), WORD_LETTERS)]


def _cut(text: str, words: list[tuple[int, int]], most: int) -> list[tuple[str, bool]]:
    """Those words of the text in pieces of about the same length, none longer than most, as (text, breath): only the
    last one ends where the sentence breathes."""
    n = -(-len(words) // most)
    ends = [len(words) * i // n for i in range(n + 1)]
    return [(text[words[a][0]:words[b - 1][1]], b == len(words)) for a, b in zip(ends, ends[1:])]


_OTHER_VOICES = 2  # Piper voices of other languages kept loaded


def _without_objects(text: str) -> str:
    """The text in one line, with a space for every OBJECT: the voices read it as a strange word."""
    return " ".join(str(text).replace(OBJECT, " ").split())


def _piper_folder():
    from .config import CONFIG

    return CONFIG.models_dir / "piper"


def piper_pieces(text: str) -> list[tuple[str, bool]]:
    """A sentence as Piper gets it, as (piece, breath): comma by comma, and none longer than PIPER_WORDS."""
    out: list[tuple[str, bool]] = []
    for piece in _PIECES.split(text):
        if not piece.strip():
            continue
        words = _words(piece)  # slashes count as spaces: a path is a single, very long word
        # A long start without commas (a path, a whole sentence) would make us wait half a second: the first words
        # start by themselves. A small break is heard, but the sound arrives at once, and that is what counts
        # while moving around.
        if not out and len(words) > _LONG:
            out += [(piece[words[0][0]:words[_START - 1][1]], False)]
            words = words[_START:]
        out += _cut(piece, words, PIPER_WORDS)
    return out


def system_pieces(text: str) -> list[tuple[str, bool]]:
    """A sentence as the Windows and Apple voices get it, as (piece, breath): whole up to SYSTEM_WORDS, then as many
    words as fit up to a punctuation mark. Without punctuation it is cut where the words end."""
    if len(text) <= SYSTEM_WORDS or len(_words(text)) <= SYSTEM_WORDS:
        return [(text, True)]
    out: list[tuple[str, bool]] = []
    together, count = [], 0

    def close() -> None:
        nonlocal together, count
        if together:
            out.append((" ".join(together), True))
        together, count = [], 0

    for piece in _PIECES.split(text):
        n = len(words := _words(piece))
        if not n:
            continue
        if count + n > SYSTEM_WORDS:
            close()
        if n > SYSTEM_WORDS:
            out += _cut(piece, words, SYSTEM_WORDS)
        else:
            together.append(piece)
            count += n
    close()
    return out


class Samples:
    """Audio waiting to be played, in the pieces it arrived in: adding one or taking a few milliseconds does not copy
    the rest. The caller holds the lock."""

    def __init__(self):
        self._pieces: collections.deque[np.ndarray] = collections.deque()
        self._length = 0

    def __len__(self) -> int:
        return self._length

    def append(self, pcm: np.ndarray) -> None:
        if len(pcm):
            self._pieces.append(pcm)
            self._length += len(pcm)

    def take(self, n: int) -> np.ndarray:
        """The next n samples, or those there are."""
        parts, missing = [], n
        while missing and self._pieces:
            first = self._pieces[0]
            if len(first) > missing:
                self._pieces[0] = first[missing:]
                first = first[:missing]
            else:
                self._pieces.popleft()
            parts.append(first)
            missing -= len(first)
        self._length -= n - missing
        return np.concatenate(parts) if parts else np.zeros(0, np.int16)

    def whole(self) -> np.ndarray:
        """All of it, without taking it (for the tests and the tools)."""
        return np.concatenate(self._pieces) if self._pieces else np.zeros(0, np.int16)

    def clear(self) -> None:
        self._pieces.clear()
        self._length = 0


def _speed(v: int) -> int:
    """A speed brought within SPEED (a spelling piece is slower than the voice, but not below the minimum)."""
    return max(SPEED[0], min(SPEED[1], v))



def _description(token) -> str:
    try:
        return token.GetDescription() if token is not None else "Windows default"
    except Exception:
        return "?"


def error_signal() -> None:
    """Three low tones (on the Mac three system beeps), which do not go through synthesis: the voice does not
    start and the user must know."""
    try:
        if WINDOWS:
            import winsound

            for _ in range(3):
                winsound.Beep(300, 250)
        else:
            import AppKit

            for _ in range(3):
                AppKit.NSBeep()
                time.sleep(0.3)
    except Exception:
        log.debug("Not even the beep is available", exc_info=True)


# The stages from key to sound, in order. Their sum is the whole measurement (Speaker.measures):
# - evento (event): from the key to the classic Windows event that wakes the reader;
# - lettore (reader): from the event (or key) to when the reader thread takes it from its queue;
# - descrizione (description): UI Automation and composing the sentence, up to the request to the voice;
# - coda voce (voice queue): from the request to when the voice thread takes it;
# - sintesi (synthesis): up to the first piece of audio ready;
# - consegna (delivery): until the sound card asks for it (one turn of its buffer);
# - uscita (output): the latency the audio stream declares, up to the speakers.
STAGES = ("evento", "lettore", "descrizione", "coda voce", "sintesi", "consegna", "uscita")


def phases(since: float, stages: dict, now: float, output: float) -> dict[str, float | None]:
    """The delay of a sentence split into PHASES, in milliseconds. None: that stage is not there (a key's
    echo waits for no Windows event) and its time ends up in the next phase."""
    def ms(a, b):
        return (b - a) * 1000 if a is not None and b is not None else None

    signal, work = stages.get("segnale"), stages.get("lavoro")
    taken, ready = stages.get("presa"), stages.get("sintetizzata")
    return {
        "evento": ms(since, signal),
        "lettore": ms(signal if signal is not None else since, work),
        "descrizione": ms(work if work is not None else since, stages.get("richiesta")),
        "coda voce": ms(stages.get("richiesta"), taken),
        "sintesi": ms(taken, ready),
        "consegna": ms(ready, now),
        "uscita": output * 1000,
    }


class Speaker:
    """say() queues a sentence, silence() throws everything away. It can be called from any thread."""

    def __init__(self, mute: bool = False):
        # For tests: it does everything except send the audio to the speakers (also with GRILLO_MUTE=1, or GRILLO_MUTO=1, in the environment,
        # to try the whole Grillo without it speaking).
        self.mute = mute or "1" in (os.environ.get("GRILLO_MUTE"), os.environ.get("GRILLO_MUTO"))
        self.activate = True
        self.engine = ""  # "piper", the Windows engine used or "apple": known when the voice is ready
        self._family = "onecore"  # the Windows engine really used (see _choose)
        self.speed = read("reader.rate")  # within SPEED: the limits are in the schema
        self.volume = read("reader.volume")
        if secure_mode.ACTIVE:   # the copy on the UAC prompt is never too low to hear
            self.volume = max(self.volume, secure_settings.MIN_VOLUME)
        self.pronunciation = None  # the pronunciation dictionary (dictionary.Pronunciation), if there is one
        self.on_spoken = None   # (number, "finito" (finished) or "interrotto" (interrupted)) of an assistant piece
        # (text, milliseconds from the request to the first sound): for the logs and the test bench
        self.measures: collections.deque = collections.deque(maxlen=500)
        # The same measures split by phase (text, {phase: milliseconds}), in the same order: see STAGES
        self.phases: collections.deque = collections.deque(maxlen=500)
        # (when the reader began the work in progress, the Windows event that woke it or None):
        # the reader says it with mark(), it only serves to split the delay into phases
        self._stages: tuple[float, float | None] = (0.0, None)
        self.spoken: collections.deque = collections.deque(maxlen=500)  # the sentences, in order
        self.origin: float | None = None  # the key that asked for the next sentence, if known
        self._queue: queue.Queue = queue.Queue()
        self.failed: int | None = None    # the generation of the last sentence that the voice could not say to the end
        self._gen = 0                     # changes at every silence_reading(): old sentences are discarded
        self._gen_ass = 0                 # the same for the assistant's answers
        self._lock = threading.Lock()
        self._audio = Samples()
        self._room = threading.Event()    # set when the reading is silenced: who waits for room (_wait_for_room) looks
        # The assistant's answer: [number, audio] in pieces, and [number, None] at the end of each.
        self._ass: collections.deque = collections.deque()
        self._spoken_texts: queue.Queue = queue.Queue()
        self._wait: tuple[str, float, dict] | None = None  # queued sentence that has not played yet, and its stages
        # Whoever wants to know when a sentence really starts to play (on_start of say): [samples missing
        # before its start, function]. Continuous reading uses it to keep the braille display in step with the voice.
        self._marks: list[list] = []
        self._output = 0.0                # latency declared by the audio stream, in seconds
        self._hz = 0                      # frequency of the audio stream, when the voice is ready
        self._stream = None               # the audio stream (None when mute): kept alive here
        self._late_piper: queue.Queue | None = None  # Piper still loading: it arrives here (_load_piper_in_time)
        self._paused = False              # Mac: the output is stopped, there has been nothing to play (_pause_output)
        self._pausing = threading.Lock()  # to stop and start it; never asked for with _lock held
        self._turns = 0                   # times the audio was asked for (_play): a dead output stops asking
        self._consumer: threading.Thread | None = None  # who takes the audio while there is no stream (_injected)
        self._unwatched = threading.Event()  # set: the output is no longer watched (_watch_output)
        # Pieces already synthesized (Piper or Windows voice), by (text, speed, breath): sentences prepared in advance
        # stay always, the last pieces said until _REMEMBER newer ones arrive.
        self._cache: dict[tuple[str, int, bool], np.ndarray] = {}
        self._recent: collections.OrderedDict[tuple[str, int, bool], np.ndarray] = collections.OrderedDict()
        # The short sentences to keep ready, as (text, speed offset): the voice's ones (0) and the spelling ones
        # (_spelling_offset); _to_prepare are those still to synthesize, as (text, speed), the next one last.
        self._short_phrases: list[tuple[str, int]] = []
        self._spelling_offset = 0
        self._to_prepare: list[tuple[str, int]] = []
        self.last_text = ""  # the last sentence said to be remembered (say with remember, say_assistant)
        # For reader.voice_by_language: the Windows voices installed, by language, and the other Piper voices, by
        # name: None while it loads, False if it does not load.
        self._tokens: dict[str, object] = {}
        self._others: dict[str, object] = {}
        self._others_lock = threading.Lock()
        self._ready = threading.Event()
        threading.Thread(target=self._work_lock, name="voce-lettore", daemon=True).start()
        threading.Thread(target=self._announce_spoken, name="voce-detti", daemon=True).start()

    # --- from outside -----------------------------------------------------------------

    def say(self, text: str, interrupt: bool = True, since: float | None = None, force: bool = False,
           generation: int | None = None, raw: bool = False, written: bool = False,
           on_start: Callable[[], None] | None = None, speed_offset: int = 0, pause_ms: int = 0,
           remember: bool = True, beep: str | None = None, language: str = "", name: str = "") -> None:
        """since: when the reason to speak arose (the key, the event), to measure the real delay.
        interrupt silences the earlier reading, not the assistant's answer: that one stops
        while the reader speaks and then resumes (only silence() silences it, that is a user key).
        force: speaks even with the voice off (Grillo plus S), for things the user depends on.
        generation: the one read by whoever speaks before starting (generation()); if in the meantime
        the reading was silenced the sentence is not said. It is for whoever queues several pieces in a row.
        raw: without the pronunciation dictionary (to let a word of the dictionary itself be heard).
        written: it is the text of a field or a document. Only the user's dictionary counts, without
        the built-in English words: there you must hear what is written.
        on_start: called (from the audio thread: it must only enqueue) when the sentence starts to
        play. Not called if the sentence does not play: voice off, silenced, synthesis failed.
        speed_offset: added to the voice's speed for this sentence (a slower spelling piece).
        pause_ms: silence after the sentence, if it was not interrupted.
        remember: it becomes last_text (not for the spelling pieces, which repeat the sentence).
        beep: a sound of _SOUNDS just before the sentence, in its turn in the queue (sound() would play at once).
        language, name: the language of a page's text inside the sentence (voice_language), which with
        reader.voice_by_language is said by a voice of that language; the rest stays in Grillo's voice."""
        text = _without_objects(text)
        if remember and text:
            self.last_text = text
        parts = None
        if language and text and not raw:
            text, parts = self._in_language(text, language, _without_objects(name), written)
        elif self.pronunciation and text and not raw:
            text = self.pronunciation(text, integrate=not written)
        if interrupt:
            self.silence_reading()
        since, self.origin = since or self.origin, None
        if text and (self.activate or force):
            now = time.perf_counter()
            since = since or now
            stages = {"richiesta": now}
            if on_start is not None:
                stages["al_via"] = on_start
            if speed_offset:
                stages["_velocita"] = speed_offset
            if pause_ms:
                stages["_pausa"] = pause_ms
            if beep:
                stages["_bip"] = beep
            if parts:
                stages["_parti"] = parts
            work, signal = self._stages
            if since <= work <= now:  # the reader's work that led to this sentence, not an earlier one
                stages["lavoro"] = work
                if signal is not None and since <= signal <= work:
                    stages["segnale"] = signal
            self._queue.put((self._gen if generation is None else generation, text, since, None, stages))

    def _in_language(self, text: str, language: str, name: str,
                     written: bool) -> tuple[str, list[tuple[str, str]] | None]:
        """The sentence with its pronunciation, and its (piece, language) if a piece of it has another voice; None if
        it is all Grillo's. A voice of its own language reads a word as it is: no built-in respelling there, and no dates
        in Grillo's words (nor in its own: 03/04 is another day in London and in New York). A version number (0.2.19) is
        the same everywhere: it is said in the words of that language."""
        parts = None
        if read("reader.voice_by_language") and language != profile().code and self.has_voice(language):
            parts = voice_language.split(text, name, language)
            if not any(lang for _, lang in parts):
                parts = None
        if self.pronunciation:
            if not parts:
                return self.pronunciation(text, integrate=not written), None
            parts = [(self.pronunciation(p, integrate=not written and not lang, dates=not lang), lang)
                     for p, lang in parts]
            parts = [(versions.normalize(p, lang) if lang else p, lang) for p, lang in parts]
        return (" ".join(p for p, _ in parts), parts) if parts else (text, None)

    def has_voice(self, language: str) -> bool:
        """A voice of that language is on the PC, for the engine in use."""
        if self.engine == "piper" and self._other_piper(language):
            return True
        if WINDOWS:
            return language in self._tokens
        from .mac import apple_voice

        return apple_voice.speaks(language)

    def _in_parts(self, parts: list[tuple[str, str]], piper, hz: int, v: int, backup):
        """The audio of a sentence in more than one language. A voice that fails leaves its piece to Grillo's."""
        for text, language in parts:
            if not language:
                yield from self._synthesize_piper(piper, text, hz, v) if piper else backup(text, v)
                continue
            try:
                yield from self._synthesize_in(language, text, piper, hz, v, backup)
            except Exception as e:
                log.warning("No voice for the language %s (%s: %s)", language, type(e).__name__, e)
                yield from self._synthesize_piper(piper, text, hz, v) if piper else backup(text, v)

    def _synthesize_in(self, language: str, text: str, piper, hz: int, v: int, backup):
        """With Piper, a Piper voice of the language if it is loaded; otherwise a system voice of the language. These
        pieces are not remembered: the memory is of Grillo's voice."""
        other = self._other_piper(language) if piper else None
        if not other:
            yield from backup(text, v, language=language)
            return
        for chunk, breath in piper_pieces(text):
            pcm = self._chunk(other, chunk, v, breath, hz, keep=False)
            if pcm is not None:
                yield pcm

    def _other_piper(self, language: str):
        """The Piper voice of another language, if it is loaded. If it is on the PC and is not, it starts loading in
        the background: it takes seconds, and no one waits."""
        name = voice_language.piper_voice(language, _piper_folder())
        if not name:
            return None
        with self._others_lock:
            if name not in self._others:
                loaded = [n for n, voice in self._others.items() if voice]
                if len(loaded) >= _OTHER_VOICES:  # each one is tens of megabytes
                    del self._others[loaded[0]]
                self._others[name] = None
                threading.Thread(target=self._load_other, args=(name,), name="tts-other-language", daemon=True).start()
            return self._others.get(name) or None

    def _load_other(self, name: str) -> None:
        try:
            from piper import PiperVoice

            voice = self._piper_with_threads(PiperVoice, _piper_folder() / (name + ".onnx"),
                                             read("reader.piper_threads"))
            list(voice.synthesize("ok"))  # the first synthesis costs more: not at the first sentence
        except Exception as e:
            log.warning("The voice %s does not load (%s: %s)", name, type(e).__name__, e)
            voice = False  # not tried again
        with self._others_lock:
            self._others[name] = voice

    def mark(self, work: float, signal: float | None = None) -> None:
        """The reader starts to deal with something (work) because a Windows event arrived
        (signal, None if it is a key or a timeout). It does not change what is said: it serves to split the
        delay into phases (see STAGES and tools/bench_reader.py)."""
        self._stages = (work, signal)

    def say_assistant(self, text: str, n: int) -> None:
        """An assistant answer said with this voice, on the assistant's channel."""
        text = " ".join(str(text).split())
        if text:
            self.last_text = text
        if self.pronunciation and text:
            text = self.pronunciation(text)
        if not text or not self.activate:
            self._spoken_texts.put((n, "finito"))
            return
        self._queue.put((self._gen_ass, text, time.perf_counter(), n, {}))

    def play_assistant(self, n: int, pcm: np.ndarray, hz: int) -> None:
        """Ready-made assistant audio (Kokoro): brought to the stream's frequency and queued."""
        if not self._ready.wait(15) or not self.activate or not len(pcm):
            self._spoken_texts.put((n, "finito"))
            return
        pcm = _resample(pcm.astype(np.int16), hz, self._hz)
        if self.volume < 100:
            pcm = (pcm.astype(np.int32) * self.volume // 100).astype(np.int16)
        with self._lock:
            self._ass.append([n, pcm])
            self._ass.append([n, None])
        self._resume_output()

    def sound(self, name: str) -> None:
        """A short sound in place of a word: listening, thinking, error, done."""
        if not self._ready.wait(5) or not self.activate:
            return
        pcm = _sound(name, self._hz)
        if self.volume < 100:
            pcm = (pcm.astype(np.int32) * self.volume // 100).astype(np.int16)
        with self._lock:
            self._audio.append(pcm)
        self._resume_output()

    def silence(self) -> None:
        """A user key: everyone quiet, reading and assistant."""
        self.silence_reading()
        self.silence_assistant()

    def silence_reading(self) -> None:
        with self._lock:
            self._gen += 1
            self._audio.clear()
            self._wait = None
            self._marks.clear()
        self._room.set()

    def silence_assistant(self) -> None:
        with self._lock:
            self._gen_ass += 1
            interrupted = list(dict.fromkeys(chunk[0] for chunk in self._ass))
            self._ass.clear()
        for n in interrupted:
            self._spoken_texts.put((n, "interrotto"))

    def assistant_speaks(self) -> bool:
        with self._lock:
            return bool(self._ass)

    def prepare(self, phrases: list[str], spelling: list[str] = (), spelling_offset: int = 0) -> None:
        """Short sentences (letters, digits, symbols) to synthesize in advance, when the voice is free:
        the echo of characters no longer waits for synthesis. spelling: the pieces of spelling, kept
        ready at the speed of the voice plus spelling_offset. It replaces the earlier lists."""
        self._spelling_offset = spelling_offset
        self._short_phrases = [(t, 0) for t in dict.fromkeys(phrases)] \
            + [(t, spelling_offset) for t in dict.fromkeys(spelling)]
        self._to_prepare = self._series()
        self._wake()

    def _series(self) -> list[tuple[str, int]]:
        """The short sentences to prepare, as (text, speed) at the current speed, the first one last."""
        return [(t, _speed(self.speed + o)) for t, o in reversed(self._short_phrases)]

    def _wake(self) -> None:
        """An empty item in the queue: the voice, waiting idle, notices there is something to prepare."""
        self._queue.put((None, "", 0.0, None, {}))

    def _announce_spoken(self) -> None:
        while True:
            n, outcome = self._spoken_texts.get()
            if self.on_spoken:
                try:
                    self.on_spoken(n, outcome)
                except Exception:
                    log.exception("Error in the end-of-answer notice")

    def speak(self) -> bool:
        # It also counts the sentence being synthesized: with the neural voice it lasts tenths of a second,
        # and at that moment the queue is empty and the audio is not there yet.
        with self._lock:
            return bool(len(self._audio)) or self._queue.unfinished_tasks > 0

    def generation(self) -> int:
        """Changes every time the reading is silenced: what was waiting will no longer be said."""
        return self._gen

    def play(self) -> bool:
        """There is audio coming out (speak says so even if more is arriving)."""
        with self._lock:
            return bool(len(self._audio))

    def wait_for(self, seconds: float = 10.0) -> None:
        """Until the end of what it is saying (for tests and for exit)."""
        end = time.monotonic() + seconds
        while self.speak() and time.monotonic() < end:
            time.sleep(0.01)

    def change_speed(self, step: int) -> int:
        self.speed = max(SPEED[0], min(SPEED[1], self.speed + step))
        self._to_prepare = self._series()  # the short sentences, both series, at the new speed
        self._wake()
        return self.speed

    def change_volume(self, step: int) -> int:
        self.volume = max(VOLUME[0], min(VOLUME[1], self.volume + step))  # with the keys you never reach silence
        return self.volume

    # --- voice thread -----------------------------------------------------------------

    def _work_lock(self) -> None:
        if WINDOWS:
            hz, backup, backup_name = self._start_windows()
        else:
            hz, backup, backup_name = self._start_mac()
        # On the Mac there are no Windows engines to choose: the voice is Piper, the Apple voices the backup.
        engine = read("reader.engine")
        if not WINDOWS and engine not in ("piper", "apple"):
            log.info("The engine %s is only on Windows: using Piper", engine)
        piper = None
        if engine == "piper" or (not WINDOWS and engine != "apple"):
            piper = self._load_piper_in_time()
        self.engine = "piper" if piper else self._family if WINDOWS else "apple"
        if not WINDOWS and not piper and self._late_piper is None:
            self._warm_apple(backup)
        self._hz = hz
        log.info("Reader voice: %s, %d Hz, output %.0f ms", self._piper_name if piper else backup_name(),
                 hz, self._output * 1000)
        self._ready.set()
        if read("reader.voice_by_language"):  # the other language of Grillo's: listed or loaded before it is needed
            try:
                self.has_voice("en" if profile().code != "en" else "it")
            except Exception:
                log.warning("The voice of the other language is not ready", exc_info=True)

        done_one = False  # there is a sentence taken from the queue and not yet closed (see speak)

        while True:
            if done_one:
                self._queue.task_done()
                done_one = False
            try:
                # With the voice idle for a while it prepares the short sentences, one at a time: never while the
                # reader is in use, where it would steal the processor from the real sentence (measured with 0.3 s of
                # waiting: a key arriving during a preparation waited up to 130 ms more).
                # Nor with the system voice while Piper is still loading: Piper would not use them.
                gen, text, since, n, stages = self._queue.get(
                    timeout=PREPARE_AFTER if self._to_prepare and self._late_piper is None else None)
            except queue.Empty:
                try:
                    self._prepare_one(piper, hz, backup)
                except Exception:
                    log.exception("Preparation of the short sentences failed")  # the voice thread must not end
                continue
            done_one = True
            if self._late_piper is not None and not self._late_piper.empty():
                piper, self._late_piper = self._late_piper.get(), None
                if piper:
                    log.info("From now on the reader speaks with %s", self._piper_name)
                    self._cache, self._recent = {}, collections.OrderedDict()  # they are of the other voice
                    self._to_prepare = self._series()
                    self.engine = "piper"
                elif not WINDOWS:
                    self._warm_apple(backup)
            stages["presa"] = time.perf_counter()
            on_start = stages.pop("al_via", None)
            v = _speed(self.speed + stages.pop("_velocita", 0))
            pause = int(hz * stages.pop("_pausa", 0) / 1000)
            beep = stages.pop("_bip", None)
            assistant = n is not None
            if gen != (self._gen_ass if assistant else self._gen):
                if assistant:
                    self._spoken_texts.put((n, "interrotto"))
                continue  # in the meantime a key arrived: it is no longer needed
            first, finished = True, True
            self._resume_output()  # before the synthesis: it starts meanwhile
            parts = stages.pop("_parti", None)
            try:
                for pcm in (self._in_parts(parts, piper, hz, v, backup) if parts
                            else self._synthesize_piper(piper, text, hz, v) if piper else backup(text, v)):
                    if first and beep and not assistant:
                        pcm = np.concatenate((_sound(beep, hz), pcm))  # the beep in its turn, before the sentence
                    if self.volume < 100:
                        pcm = (pcm.astype(np.int32) * self.volume // 100).astype(np.int16)
                    with self._lock:
                        if gen != (self._gen_ass if assistant else self._gen):
                            finished = False
                            break  # a key while synthesizing: the rest of the sentence is not needed
                        if assistant:
                            self._ass.append([n, pcm])
                            continue
                        if first and not len(self._audio) and self._wait is None:
                            stages["sintetizzata"] = time.perf_counter()
                            self._wait = (text, since, stages)
                        if first and on_start is not None:
                            self._marks.append([len(self._audio), on_start])  # it starts after what is already there
                        self._audio.append(pcm)
                        if first:
                            self.spoken.append(text)
                    first = False
                    self._wait_for_room(gen, hz)
            except Exception:
                log.exception("Speech synthesis failed for %s", said(text, 80))
                self.failed = gen  # a question that must be heard whole was not (reader._hear_whole)
            if pause and not first and not assistant:
                with self._lock:
                    if gen == self._gen:  # not after an interrupted sentence
                        self._audio.append(np.zeros(pause, np.int16))
            if assistant:
                with self._lock:
                    if finished and gen == self._gen_ass:
                        self._ass.append([n, None])
                        finished = None
                if finished is not None:
                    self._spoken_texts.put((n, "interrotto"))

    def _wait_for_room(self, gen: int, hz: int) -> None:
        """Until less than AHEAD seconds of sound are waiting, or the reading is silenced. Only the reading: the
        assistant's answers are short, and waiting here for them would hold back the reader."""
        while True:
            self._room.clear()
            with self._lock:
                if gen != self._gen or len(self._audio) < AHEAD * hz:
                    return
            self._room.wait(AHEAD_LOOK)

    def _start_windows(self):
        """The Windows voices (SAPI5, OneCore): the first one that really speaks, and the audio stream. Returns
        (stream frequency, the backup voice as a generator of pieces, the name of that voice for the log)."""
        assert events.sys.coinit_flags == 0  # it must hold before pythoncom is loaded
        import pythoncom
        import win32com.client

        # Multithreaded like the whole reader process (see events.py): an "apartment" thread that
        # waits on a queue blocks the event subscriptions made by the other threads.
        pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
        attempts = 0
        while True:
            stream = None
            try:
                voice = win32com.client.Dispatch("SAPI.SpVoice")
                stream, hz, data_format = self._open()
                # The first synthesis loads the voice and costs 150 ms more: better to pay them at startup. It is also needed to
                # know whether the voice really speaks: a broken or 32-bit-only SAPI5 can be chosen but does not speak, and the
                # reader must not stay mute. The next candidate is tried.
                voice.AudioOutputStream = win32com.client.Dispatch("SAPI.SpMemoryStream")
                for n, (token, family) in enumerate(self._choose(win32com.client) or [(None, "onecore")]):
                    try:
                        if token is not None:
                            voice.Voice = token
                        voice.Speak("pronto", _NON_XML)
                    except Exception as e:
                        log.warning("The voice '%s' does not speak (%s): trying the next one", _description(token), e)
                        continue
                    if n:
                        log.warning("Using the voice '%s' instead of the chosen one", _description(token))
                    self._family = family
                    break
                else:
                    raise RuntimeError("No Windows voice speaks")
                break
            except Exception:
                # No voice speaks: we do not give up. The process stays alive (braille bar, commands) and the
                # supervisor would not restart it. Often it is the audio service or the voice not yet ready
                # at logon.
                if stream is not None and hasattr(stream, "close"):
                    try:
                        stream.close()
                    except Exception:
                        log.debug("Audio stream not closed", exc_info=True)
                if attempts == 0:
                    log.exception("The reader voice does not start: trying again")
                    error_signal()
                    self._ready.set()  # whoever waits for the voice does not stay stuck
                else:
                    log.warning("The reader voice still does not start (attempt %d)", attempts + 1)
                time.sleep(VOICE_WAITS[min(attempts, len(VOICE_WAITS) - 1)])
                attempts += 1
        if attempts:
            log.info("The reader voice started at attempt %d", attempts + 1)
            self.silence_reading()  # the sentences accumulated meanwhile are old
        self._stream = stream  # it must live as long as the reader
        self._watch(hz)

        def windows(text: str, v: int, fixed: bool = False, language: str = ""):
            # Short sentences from memory, as with Piper: the Windows voices are fast, but a letter
            # from memory is there at once.
            def synthesize(piece: str, breath: bool) -> np.ndarray:
                mem = win32com.client.Dispatch("SAPI.SpMemoryStream")
                mem.Format.Type = data_format
                voice.AudioOutputStream = mem
                voice.Rate = v
                if not language:
                    voice.Speak(piece, _NON_XML)
                else:
                    ours = voice.Voice
                    voice.Voice = self._tokens[language]
                    try:
                        voice.Speak(piece, _NON_XML)
                    finally:
                        voice.Voice = ours
                return _trim(np.frombuffer(bytes(mem.GetData()), dtype=np.int16), hz, breath)

            for piece, breath in system_pieces(text):
                if language:
                    yield synthesize(piece, breath)
                else:
                    yield self._remembered_or((piece, v, breath), fixed, lambda: synthesize(piece, breath))

        return hz, windows, lambda: voice.Voice.GetDescription()

    def _start_mac(self):
        """The audio stream, and the Apple voices as the backup voice (grillo/mac/apple_voice.py). Returns the same
        as _start_windows."""
        from .mac import apple_voice

        self._stream, hz, _ = self._open()
        self._watch(hz)

        def apple(text: str, v: int, fixed: bool = False, language: str = ""):
            # From memory like the Windows voices: a letter said before is there at once.
            for piece, breath in system_pieces(text):
                if language:
                    yield _trim(apple_voice.synthesize(piece, v, hz, language), hz, breath)
                    continue
                yield self._remembered_or((piece, v, breath), fixed,
                                          lambda: _trim(apple_voice.synthesize(piece, v, hz), hz, breath))

        return hz, apple, apple_voice.voice_name

    def _warm_apple(self, apple) -> None:
        """The first sentence of the Apple voice: it loads the voice (a few tenths of a second, better at startup)
        and says whether it speaks. If it does not, the user must know."""
        try:
            list(apple("pronto", _speed(self.speed)))
        except Exception:
            log.exception("The Apple voice does not speak: the reader stays silent")
            error_signal()

    def _remembered_or(self, key: tuple[str, int, bool], fixed: bool,
                       synthesize: Callable[[], np.ndarray]) -> np.ndarray:
        """A piece of a backup voice (Windows, Apple): from memory, or synthesized and remembered if short."""
        pcm = self._remembered(key, fixed)
        if pcm is None:
            pcm = synthesize()
            if fixed or len(key[0]) <= _SHORT_CHUNK:
                self._remember(key, pcm, fixed)
        return pcm

    def _prepare_one(self, piper, hz: int, backup=None) -> None:
        """One short sentence synthesized in advance, with Piper or with the backup voice (Windows, Apple)."""
        # The reader thread can replace the list at any moment (prepare, change_speed): one reference only,
        # otherwise between the check and the pop the list could have become empty.
        items = self._to_prepare
        if not items:
            return
        text, v = items.pop()
        try:
            # The sentences prepared at another speed are no longer needed: without this, every speed change would
            # keep another series in memory. The two series stay: the voice's speed and the spelling one.
            speeds = {self.speed, _speed(self.speed + self._spelling_offset)}
            self._cache = {k: pcm for k, pcm in self._cache.items() if k[1] in speeds}
            if piper:
                self._chunk(piper, text, v, True, hz, fixed=True)
            elif backup is not None:
                list(backup(text, v, fixed=True))
        except Exception as e:
            log.debug("Short phrase %s not prepared: %s", said(text), e)

    def _load_piper_in_time(self):
        """Piper if it is ready within PIPER_WAIT, otherwise None: from cold it takes seconds, and meanwhile the
        system voice speaks. When it is ready it arrives in _late_piper, and the voice changes between two sentences.
        On the secure desktop the prompt is already there and the session is short: after SECURE_PIPER_WAIT the
        Windows voice stays (the late load is thrown away)."""
        arriving: queue.Queue = queue.Queue()

        def load() -> None:
            arriving.put(self._load_piper())
            self._wake()

        threading.Thread(target=load, name="voce-piper", daemon=True).start()
        try:
            return arriving.get(timeout=SECURE_PIPER_WAIT if secure_mode.ACTIVE else PIPER_WAIT)
        except queue.Empty:
            pass
        if secure_mode.ACTIVE:
            log.warning("Piper not ready in %.1f s: the Windows voice for this session", SECURE_PIPER_WAIT)
        else:
            log.info("Piper not ready in %.1f s: the system voice speaks until it is", PIPER_WAIT)
            self._late_piper = arriving
        return None

    def _load_piper(self):
        """The neural voice, if the model is there (reader.voice_piper, otherwise the assistant's one).
        The reader downloads nothing: it must start even without a network."""
        from .config import CONFIG

        name = read("reader.voice_piper") or CONFIG.piper_voice
        model = CONFIG.models_dir / "piper" / (name + ".onnx")
        try:
            if not model.exists():
                raise FileNotFoundError(model)
            from piper import PiperVoice, SynthesisConfig

            t0 = time.perf_counter()
            piper = self._piper_with_threads(PiperVoice, model, read("reader.piper_threads"))
            self._piper_cfg, self._piper_name = SynthesisConfig, f"Piper {name}"
            list(piper.synthesize("pronto"))  # the first synthesis costs more: better to pay it at startup
            log.info("Piper %s loaded in %.1f s", name, time.perf_counter() - t0)
            return piper
        except Exception as e:
            log.warning("Neural voice not available (%s: %s): using the backup voice", type(e).__name__, e)
            return None

    @staticmethod
    def _piper_with_threads(PiperVoice, model, threads: int):
        """Piper with few threads: with all the cores it competes for the processor with the app being
        read, and a short sentence arrives later (82 ms with 2, 117 with all). The model is loaded
        only once: while loading it keeps Python busy, and the reader waits."""
        if not threads:
            return PiperVoice.load(str(model))
        import inspect
        import json
        from pathlib import Path

        import onnxruntime
        from piper.config import PiperConfig

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads, options.inter_op_num_threads = threads, 1
        config = PiperConfig.from_dict(json.loads(Path(f"{model}.json").read_text(encoding="utf-8")))
        espeak = inspect.signature(PiperVoice.load).parameters["espeak_data_dir"].default
        return PiperVoice(config=config, session=onnxruntime.InferenceSession(
            str(model), sess_options=options, providers=["CPUExecutionProvider"]),
            espeak_data_dir=Path(espeak), download_dir=Path.cwd())

    def _synthesize_piper(self, piper, text: str, hz: int, v: int | None = None):
        """One piece at a time: the first plays while the others are synthesized (Piper runs at about
        ten times real time, so between one piece and the next there is no gap). v: the speed, the voice's one if None."""
        v = self.speed if v is None else v
        for chunk, breath in piper_pieces(text):
            pcm = self._chunk(piper, chunk, v, breath, hz)
            if pcm is not None:
                yield pcm

    def _chunk(self, piper, chunk: str, v: int, breath: bool, hz: int, fixed: bool = False,
               keep: bool = True) -> np.ndarray | None:
        """A piece of sentence already at the stream's frequency: from memory if it is there, otherwise synthesized
        and remembered. fixed: a sentence prepared in advance, which is not forgotten. None: nothing to say.
        Only from the voice thread."""
        key = (chunk, v, breath)
        if keep and (pcm := self._remembered(key, fixed)) is not None:
            return pcm
        # The reader's speed (-10..10) becomes the duration of the sounds: 3 -> 0.77, 10 -> 0.5.
        cfg = self._piper_cfg(length_scale=1 / (1 + 0.1 * v) if v >= 0 else 1 - 0.1 * v)
        parts = list(piper.synthesize(chunk, syn_config=cfg))
        if not parts:
            return None
        since = parts[0].sample_rate
        pcm = _resample(_trim(np.concatenate([np.frombuffer(c.audio_int16_bytes, np.int16) for c in parts]),
                                  since, breath=breath), since, hz)
        if keep and (fixed or len(chunk) <= _SHORT_CHUNK):
            self._remember(key, pcm, fixed)
        return pcm

    def _remembered(self, key: tuple[str, int, bool], fixed: bool = False) -> np.ndarray | None:
        """A piece already synthesized (any engine), or None. Only from the voice thread."""
        pcm = self._cache.get(key)
        if pcm is None:
            pcm = self._recent.pop(key, None)
            if pcm is not None:
                self._remember(key, pcm, fixed)  # it goes back among the most recent
        return pcm

    def _remember(self, key: tuple[str, int, bool], pcm: np.ndarray, fixed: bool) -> None:
        if fixed:
            self._cache[key] = pcm
            return
        self._recent[key] = pcm
        while len(self._recent) > _REMEMBER:
            self._recent.popitem(last=False)  # the least recently used

    def _choose(self, com) -> list:
        """The voices to try, in order, as (SAPI token, engine): the voice of the chosen engine
        (reader.voice_onecore, _sapi5 or _sapi5_other: the name, or a piece of the name), then the Italian ones of the
        engine, the Italian ones of the other engines (OneCore first), the others. An engine with no voices falls back to
        OneCore. With Piper they are the backup voices, if the model does not start: those of OneCore."""
        try:
            from .settings import SETTINGS

            if (changed_ones := voices.migrate(SETTINGS, voices.listing())):
                log.info("Earlier voice choices moved to the new engines: %s", ", ".join(changed_ones))
        except Exception:
            log.exception("Cannot move the Windows voice chosen before")
        tokens: dict[str, list] = {f: [] for f in voices.FAMILIES}
        for n, category in enumerate(_VOICES):
            try:
                cat = com.Dispatch("SAPI.SpObjectTokenCategory")
                cat.SetId(category, False)
                for t in cat.EnumerateTokens():
                    try:
                        vendor = t.GetAttribute("Vendor")
                    except Exception:
                        vendor = ""
                    tokens[voices.family(n, vendor)].append(t)
            except Exception:
                continue
        self._tokens = {}
        for family_name in voices.FAMILIES:  # for reader.voice_by_language: the first voice of each language
            for t in tokens[family_name]:
                try:
                    number = int(t.GetAttribute("Language").split(";")[0], 16)
                except Exception:
                    continue
                if language := voice_language.code(number):
                    self._tokens.setdefault(language, t)
        engine = read("reader.engine")
        family = engine if engine in voices.FAMILIES else "onecore"
        if not tokens[family]:
            log.warning("No voice for the engine %s: using Windows OneCore", family)
            family = "onecore" if tokens["onecore"] else next((f for f in tokens if tokens[f]), family)
        chosen_ones = tokens[family]
        before = []
        wanted = read(voices.FAMILIES[family])
        if wanted:
            try:
                found_one = voices.locate([t.GetDescription() for t in chosen_ones], wanted)
            except Exception:
                found_one = None
            if found_one is not None:
                before = [chosen_ones[found_one]]
            else:
                log.warning("The voice '%s' is not there: using the first voice of the language", wanted)

        def italian(t) -> bool:  # of Grillo's language (grillo/languages): Italian if it is Italian
            try:
                return is_voice_language(t.GetAttribute("Language").lower().split(";")[0])
            except Exception:
                return False

        order = [family] + [f for f in voices.FAMILIES if f != family]
        groups = [(family, before)] + [(f, [t for t in tokens[f] if italian(t)]) for f in order] \
            + [(f, [t for t in tokens[f] if not italian(t)]) for f in order]
        candidates, seen_ones = [], set()
        for f, group in groups:
            for t in group:
                if (key := (f, _description(t))) not in seen_ones:
                    seen_ones.add(key)
                    candidates.append((t, f))
        if candidates and not before and not italian(candidates[0][0]):
            log.warning("No Windows voice for the language: using the first of the engine")
        return candidates

    def _open(self):
        """The audio stream: WASAPI at 48 kHz if there is one (a few milliseconds), otherwise the default one."""
        if self.mute:
            return self._injected(22050), 22050, 22
        if not WINDOWS:
            return self._open_mac()
        for device, hz, channels in self._outputs():
            try:
                return self._open_output(device, hz, channels), hz, _SAPI_FORMATS[hz]
            except Exception as e:
                log.info("Audio output %s at %d Hz not available (%s)", device, hz, e)
        log.warning("No audio output: the reader stays silent until there is one")
        error_signal()
        return self._injected(48000), 48000, _SAPI_FORMATS[48000]  # the rate is for good: the voice is made for it

    @staticmethod
    def _outputs(rate: int | None = None) -> list[tuple[int | None, int, int]]:
        """Windows: the outputs to try, in order, as (device, rate, channels). rate: only at that one (the voice is
        already made for it)."""
        import sounddevice as sd

        from . import audio_devices

        tries = []
        # The chosen output (see audio_devices.py): at 48 kHz, or at its own rate if that fails (WDM-KS).
        chosen = audio_devices.resolve(audio_devices.OUTPUT, read("audio.speech_output"),
                                        read("audio.speech_output_api"))
        if chosen is not None:
            tries.append((chosen, rate or 48000, 2))
            if not rate and (hz := audio_devices.device_rate(chosen)) in _SAPI_FORMATS and hz != 48000:
                tries.append((chosen, hz, 2))
        for api in sd.query_hostapis():
            if "WASAPI" in api["name"] and api["default_output_device"] >= 0:
                tries.append((api["default_output_device"], rate or 48000, 2))
        tries.append((None, rate or 22050, 1))
        return tries

    def _open_output(self, device: int | None, hz: int, channels: int):
        """An output of Windows, already playing. Raises if it does not open."""
        import sounddevice as sd

        from . import audio_devices

        # WASAPI opens only at the device's rate (a Bluetooth headset at 32 kHz did not open at
        # 48): with auto_convert Windows converts it.
        return self._started(sd.OutputStream(device=device, samplerate=hz, channels=channels, dtype="int16",
                                             latency="low", callback=self._play,
                                             extra_settings=audio_devices.extra_settings(device)))

    def _open_mac(self):
        """The audio stream on the Mac: CoreAudio's default output at 48 kHz, otherwise at 22 kHz. The
        format (the third value) is SAPI's: there is none here. Without an output _watch_output looks for one."""
        for hz in (48000, 22050):
            try:
                return self._open_default(hz), hz, None
            except Exception as e:
                log.info("Audio output at %d Hz not available (%s)", hz, e)
        log.warning("No audio output: the reader stays silent until there is one")
        error_signal()
        return self._injected(48000), 48000, None  # the rate is for good: the voice is made for it

    def _open_default(self, hz: int):
        """The Mac's default output, already playing. Raises if there is none."""
        import sounddevice as sd

        return self._started(sd.OutputStream(samplerate=hz, channels=1, dtype="int16", latency="low",
                                             callback=self._play))

    def _started(self, stream):
        try:
            stream.start()
        except Exception:
            stream.close()
            raise
        self._output = float(stream.latency)
        return stream

    def _watch(self, hz: int) -> None:
        if not self.mute:
            threading.Thread(target=self._watch_output, args=(hz,), name="audio-output", daemon=True).start()

    def _watch_output(self, hz: int) -> None:
        """On a thread of its own: an output that vanishes (headphones turned off) just stops asking for the
        audio, without an error, and one that was not there at the start can arrive later. After OUTPUT_QUIET looks
        without a request the default output is opened again, and so on until one plays. The looks are counted,
        not the seconds: a process that was held back as a whole has missed its looks too."""
        if WINDOWS:
            import pythoncom

            pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)  # PortAudio starts again from here
        seen, quiet, lost, idle = self._turns, 0, self._stream is None, 0
        while not self._unwatched.wait(OUTPUT_LOOK):
            idle = 0 if WINDOWS or self._stream is None or self._busy() else idle + 1
            if idle >= OUTPUT_IDLE and not self._paused:
                self._pause_output()
            if self._paused:
                seen, quiet = self._turns, 0  # it does not ask for audio because we stopped it
                continue
            if self._stream is not None and self._turns != seen:
                seen, quiet = self._turns, 0
                if lost:
                    lost = False
                    log.info("The audio output is back")
                continue
            quiet += 1
            if quiet < OUTPUT_QUIET:
                continue
            if not lost:
                lost = True
                log.warning("The audio output has stopped: looking for another one")
            quiet = 0
            try:
                self._reopen(hz)
            except Exception as e:
                log.debug("No audio output yet (%s)", e)
                if self._consumer is None or not self._consumer.is_alive():
                    self._injected(hz)  # what is said meanwhile is lost, not kept for later
            seen = self._turns

    def _busy(self) -> bool:
        """There is something to play, or a sentence being prepared."""
        with self._lock:
            return bool(len(self._audio) or self._ass) or self._queue.unfinished_tasks > 0

    def _pause_output(self) -> None:
        """Mac: an open output, even a silent one, keeps the computer from going to sleep by itself."""
        with self._pausing:
            if self._busy():
                return
            try:
                self._stream.stop()
                self._paused = True
            except Exception:
                log.debug("Audio output not paused", exc_info=True)

    def _resume_output(self) -> None:
        """There is something to play: a paused output starts again (30 ms, measured on an M1)."""
        if not self._paused:
            return
        with self._pausing:
            if self._paused:
                self._paused = False
                try:
                    self._stream.start()
                except Exception as e:  # it has vanished meanwhile: _watch_output opens another one
                    log.info("The paused audio output does not start again (%s)", e)

    def _reopen(self, hz: int) -> None:
        """Opens the output again, at the rate the voice is made for (the system converts it): the default one, on
        Windows the chosen one first. PortAudio lists the outputs only when it starts, so it is started again: that
        kills every stream of the process, and the reader has only this one (stt.py and tts.py are the assistant's,
        another process). Never with self._lock held: closing waits for the callback, which takes it."""
        import sounddevice as sd

        old, self._stream = self._stream, None
        if old is not None:
            for end in (old.abort, old.close):
                try:
                    end()
                except Exception:
                    log.debug("Audio stream not closed", exc_info=True)
        try:
            sd._terminate()
        except Exception:
            log.debug("PortAudio was not running", exc_info=True)  # the last start failed
        sd._initialize()
        if not WINDOWS:
            self._stream = self._open_default(hz)
            return
        for n, (device, rate, channels) in enumerate(tries := self._outputs(hz)):
            try:
                self._stream = self._open_output(device, rate, channels)
                return
            except Exception:
                if n == len(tries) - 1:
                    raise

    def stop_output_watch(self) -> None:
        """The output is no longer opened again (the tests)."""
        self._unwatched.set()

    def _injected(self, hz: int):
        """Without speakers (or in a test): the audio is consumed all the same at real pace, so "is speaking"
        and the timings have the same meaning. It ends when there is a real stream: the two would share the audio."""
        def consume() -> None:
            out = np.zeros((hz // 100, 1), np.int16)
            while self._stream is None:
                self._play(out, len(out))
                time.sleep(0.01)

        self._consumer = threading.Thread(target=consume, name="voce-muta", daemon=True)
        self._consumer.start()
        return None

    def _play(self, out, frames, *_):
        """Called by the sound card every few milliseconds: delivers the next samples. Reading first;
        the assistant's answer only when the reading is silent."""
        self._turns += 1
        ended_up, started_ones = [], []
        with self._lock:
            wait = None
            if len(self._audio):
                chunk = self._audio.take(frames)
                wait, self._wait = self._wait, None
                for mark_one in self._marks:
                    if mark_one[0] < len(chunk):
                        started_ones.append(mark_one[1])
                    mark_one[0] -= len(chunk)
                if started_ones:
                    self._marks = [s for s in self._marks if s[0] >= 0]
            else:
                parts, missing = [], frames
                while self._ass and (missing or self._ass[0][1] is None):
                    n, pcm = self._ass[0]
                    if pcm is None:
                        self._ass.popleft()
                        ended_up.append(n)
                        continue
                    parts.append(pcm[:missing])
                    if len(pcm) > missing:
                        self._ass[0][1] = pcm[missing:]
                        missing = 0
                    else:
                        missing -= len(pcm)
                        self._ass.popleft()
                chunk = np.concatenate(parts) if parts else np.zeros(0, np.int16)
        for n in ended_up:
            self._spoken_texts.put((n, "finito"))
        for f in started_ones:
            try:
                f()
            except Exception:
                log.exception("al_via failed")
        if wait:
            now = time.perf_counter()
            self.measures.append((wait[0], (now - wait[1] + self._output) * 1000))
            self.phases.append((wait[0], phases(wait[1], wait[2], now, self._output)))
        out[:len(chunk)] = chunk[:, None]
        out[len(chunk):] = 0


# The rates SAPI can write, with their format (SPSTREAMFORMAT: 16 bit, mono).
_SAPI_FORMATS = {16000: 18, 22050: 22, 24000: 26, 32000: 30, 44100: 34, 48000: 38}


def _resample(pcm: np.ndarray, since: int, a: int) -> np.ndarray:
    """Brings the audio to the stream's frequency (Piper outputs at 22 kHz, the speakers run at 48). In the
    frequency domain: it does not add the hiss of a simple interpolation, and on a piece
    of sentence it costs a few milliseconds."""
    if since == a or not len(pcm):
        return pcm
    # Convenient lengths for the transform (a base block for a power of two), with silence
    # at the end: with any length the same computation costs ten times as much.
    common = int(np.gcd(since, a))
    base, k = since // common, 1
    while base * k < len(pcm):
        k *= 2
    inside, outside = base * k, a // common * k
    spectrum = np.fft.rfft(pcm.astype(np.float32), inside)
    new = np.zeros(outside // 2 + 1, dtype=spectrum.dtype)
    m = min(len(spectrum), len(new))
    new[:m] = spectrum[:m]
    wave = np.fft.irfft(new, outside)[:int(round(len(pcm) * a / since))] * (outside / inside)
    return np.clip(wave, -32768, 32767).astype(np.int16)


_SOUNDS = {  # (frequency, milliseconds) one after the other
    "ascolto": ((660, 60), (880, 70)),
    "penso": ((523, 70),),
    "errore": ((440, 110), (330, 160)),
    "fatto": ((880, 60),),
    "rotore": ((784, 50), (988, 60)),   # entering touchpad mode
    "maiuscola": ((1500, 40),),          # before a capital letter, when spelling
}


def _sound(name: str, hz: int) -> np.ndarray:
    """Short, soft tones, generated here: no files to distribute."""
    parts = []
    for f, ms in _SOUNDS.get(name, ((660, 60),)):
        t = np.arange(int(hz * ms / 1000)) / hz
        wave = np.sin(2 * np.pi * f * t) * 0.22 * 32767
        edge = min(len(t) // 4, int(hz * 0.008))
        if edge:
            ramp = np.linspace(0, 1, edge)
            wave[:edge] *= ramp
            wave[-edge:] *= ramp[::-1]
        parts += [wave, np.zeros(int(hz * 0.015))]
    return np.concatenate(parts).astype(np.int16)


def _trim(pcm: np.ndarray, hz: int, breath: bool = True) -> np.ndarray:
    """Removes the silence at the start (pure delay) and shortens the one at the end. Without breath:
    for a piece cut mid-sentence, which must attach to the next one."""
    strong = np.flatnonzero(np.abs(pcm) > _THRESHOLD)
    if not len(strong):
        return pcm[:0]
    begin = max(0, strong[0] - hz // 200)          # 5 ms before the first sound
    end = min(len(pcm), strong[-1] + (hz // 12 if breath else hz // 50))  # a breath between one sentence and the next
    return pcm[begin:end]
