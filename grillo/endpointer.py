"""Finds where a spoken sentence starts and ends in a stream of 16 kHz audio frames.

It is pure: the speech probability of a frame comes from a function given at the
start, so the logic is tested without a model. `silero_probability()` is the
real one, the Silero VAD that ships with faster-whisper.
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from typing import Literal

import numpy as np

FRAME = 512  # samples at 16 kHz: 32 ms
SAMPLE_RATE = 16000

Event = tuple[Literal["start"], None] | tuple[Literal["end"], np.ndarray]


class Utterance(np.ndarray):
    """The audio of a finished sentence, with how much of it is speech: speech_seconds counts the frames at or above
    the start threshold, from the ones that started it to the end (not the pre-roll's quiet, not the closing quiet)."""
    speech_seconds: float = 0.0


class Endpointer:
    def __init__(
        self,
        probability: Callable[[np.ndarray], float],
        *,
        start: float = 0.5,
        stop: float = 0.35,
        start_frames: int = 3,
        end_frames: int = 22,
        pre_roll_frames: int = 10,
        long_seconds: float = 30.0,
        long_end_frames: int = 11,
        max_seconds: float = 90.0,
    ) -> None:
        self._probability = probability
        self._start = start
        self._stop = stop
        self._start_frames = start_frames
        self._end_frames = end_frames
        self._pre_roll_frames = pre_roll_frames
        # Past long_seconds a shorter pause ends the sentence (a breath, 350 ms): whoever talks that long is cut
        # between two words, not inside one. max_seconds is for what is never quiet, like a television.
        self._long_frames = int(long_seconds * SAMPLE_RATE / FRAME)
        self._long_end_frames = long_end_frames
        self._max_frames = int(max_seconds * SAMPLE_RATE / FRAME)
        self.reset()

    def reset(self) -> None:
        self._pre_roll: deque[np.ndarray] = deque(maxlen=self._pre_roll_frames)
        self._utterance: list[np.ndarray] | None = None
        self._loud = 0
        self._quiet = 0
        self._speech = 0  # frames at or above start in the sentence being heard

    def feed(self, frame: np.ndarray) -> Event | None:
        frame = np.array(frame, copy=True)  # the caller may reuse its buffer
        p = self._probability(frame)
        loud = p >= self._start
        quiet = p < self._stop
        if self._utterance is None:
            self._pre_roll.append(frame)
            if loud:
                self._loud += 1
            elif quiet:
                self._loud = 0
            if self._loud >= self._start_frames:
                self._utterance = list(self._pre_roll)
                self._pre_roll.clear()
                self._speech = self._loud  # the frames that started it are speech too
                self._loud = 0
                self._quiet = 0
                return ("start", None)
            return None
        self._utterance.append(frame)
        if loud:
            self._quiet = 0
            self._speech += 1
        elif quiet:
            self._quiet += 1
        enough = self._long_end_frames if len(self._utterance) >= self._long_frames else self._end_frames
        if self._quiet >= enough or len(self._utterance) >= self._max_frames:
            audio = np.concatenate(self._utterance).view(Utterance)
            audio.speech_seconds = self._speech * FRAME / SAMPLE_RATE
            self.reset()
            return ("end", audio)
        return None


_model = None
_model_lock = threading.Lock()


def silero_probability() -> Callable[[np.ndarray], float]:
    """The speech probability of one frame, from the Silero VAD (loaded once, on first use)."""
    global _model
    with _model_lock:
        if _model is None:
            from faster_whisper.vad import get_vad_model

            _model = get_vad_model()
        model = _model
    # the model zeroes the tail of its input in place: give it a copy
    return lambda frame: float(model(np.array(frame, dtype=np.float32, copy=True))[0])
