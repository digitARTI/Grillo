# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The open microphone: listens all the time and hands over finished sentences.

The audio callback of the stream only copies the block into a queue. A thread of its own brings the audio to 16 kHz,
cuts it in frames, feeds the Endpointer and calls on_start and on_utterance, so nothing slow ever runs in PortAudio.

The callbacks run on that thread and must return quickly: hand slow work (transcription) to a thread of your own.
While a callback is busy the queue fills; it holds about ten seconds of audio and then drops the new blocks.
Each start() is a session of its own (queue, Endpointer, worker): a worker of an old session never calls back.
A callback may call stop().
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable

import numpy as np

from . import stt
from .endpointer import FRAME, SAMPLE_RATE, Endpointer, silero_probability

log = logging.getLogger("grillo.open_mic")

_STOP = object()
_JOIN_TIMEOUT = 2.0
_LOG_EVERY = 5.0
POLL = 1.0  # seconds the worker waits for a block before it looks whether the stream still gives any
_NO_DATA = 5  # waits in a row without a block: the stream is open but dead. A silence is made of blocks too
_ZEROS = 5.0  # seconds of audio, from the start, that is only zeros: no microphone is that quiet
_MAX_ERRORS = 20  # errors in a row of the worker (the VAD raising at every block): the microphone has stopped


class _Failure:
    def __init__(self, reason: str) -> None:
        self.reason = reason


class _Session:
    def __init__(self, probability, max_blocks: int) -> None:
        self.queue: queue.Queue = queue.Queue(maxsize=max_blocks)
        self.endpointer = Endpointer(probability)
        self.rest = np.zeros(0, np.float32)
        self.thread: threading.Thread | None = None
        self.stream = None
        self.rate = SAMPLE_RATE
        self.stopping = False
        self.failed = False
        self.fail_lock = threading.Lock()
        self.reset_wanted = False
        self.streaming = False                # the stream has started: blocks must arrive
        self.zeros: float | None = 0.0        # seconds of zeros from the start; None once something was heard or said
        self.dropped = 0
        self.last_log = 0.0
        self.errors = 0                       # in a row
        self.error_kinds: set[str] = set()    # each logged once, with its traceback

    def put_force(self, item) -> None:
        """A control item goes in even when the queue is full: the oldest block makes room."""
        while True:
            try:
                self.queue.put_nowait(item)
                return
            except queue.Full:
                try:
                    self.queue.get_nowait()
                except queue.Empty:
                    pass


class OpenMic:
    def __init__(
        self,
        on_start: Callable[[], None],
        on_utterance: Callable[[np.ndarray], None],
        on_failure: Callable[[str], None],
        *,
        probability: Callable[[np.ndarray], float] | None = None,
        opener=stt.open_input,
        on_level: Callable[[float], None] | None = None,
        on_silent: Callable[[], None] | None = None,
        max_blocks: int = 1000,
    ) -> None:
        self._on_start = on_start
        self._on_utterance = on_utterance
        self._on_failure = on_failure
        self._probability = probability
        self._opener = opener
        self._on_level = on_level
        self._on_silent = on_silent  # once: the audio arrives, but it is only zeros
        self._max_blocks = max_blocks  # about ten seconds of the usual 10 ms blocks
        self._muted = False
        self._session: _Session | None = None
        self._lock = threading.Lock()

    @property
    def muted(self) -> bool:
        return self._muted

    @muted.setter
    def muted(self, value: bool) -> None:
        value = bool(value)
        session = self._session
        if value and session is not None:
            session.reset_wanted = True  # the worker resets the Endpointer: it is the only one that touches it
        self._muted = value

    def start(self) -> None:
        with self._lock:
            if self._session is not None:
                return
            s = _Session(self._probability or silero_probability(), self._max_blocks)
            s.thread = threading.Thread(target=self._work, args=(s,), name="open-mic", daemon=True)
            self._session = s
            s.thread.start()
            try:
                s.stream, s.rate = self._opener(lambda data, frames, time_info, status: self._enqueue(s, data, s.rate),
                                                lambda: self._finished(s))
                s.stream.start()
                s.streaming = True
            except Exception:
                self._session = None
                self._shutdown(s)
                raise

    def stop(self) -> None:
        with self._lock:
            s, self._session = self._session, None
        if s is not None:
            self._shutdown(s)

    def _shutdown(self, s: _Session) -> None:
        s.stopping = True
        s.put_force(_STOP)
        if s.thread is not None and s.thread is not threading.current_thread():
            s.thread.join(timeout=_JOIN_TIMEOUT)  # a callback may call stop(): it cannot join itself
        stream, s.stream = s.stream, None
        if stream is not None:
            try:
                stream.stop()
            except Exception:
                log.debug("The microphone stream did not stop cleanly", exc_info=True)
            try:
                stream.close()
            except Exception:
                log.debug("The microphone stream did not close cleanly", exc_info=True)

    def feed_block(self, block: np.ndarray, rate: int) -> None:
        """What the stream callback calls: it only copies the block into the queue."""
        s = self._session
        if s is not None:
            self._enqueue(s, block, rate)

    def _enqueue(self, s: _Session, block, rate: int) -> None:
        # muted is read now, when the audio was heard, not when the worker gets to it
        item = (np.array(block, dtype=np.float32, copy=True), rate, self._muted)
        try:
            s.queue.put_nowait(item)
        except queue.Full:
            s.dropped += 1  # an input overflow, or a worker that is behind, only loses audio: it is not a failure

    def _finished(self, s: _Session) -> None:
        if s.stopping:
            return
        with s.fail_lock:
            if s.failed:
                return
            s.failed = True
        log.error("Open microphone failed: The microphone stream stopped by itself")
        s.put_force(_Failure("The microphone stream stopped by itself"))

    # -- the worker ---------------------------------------------------------------------------------------------

    def _work(self, s: _Session) -> None:
        waits = 0
        while True:
            try:
                item = s.queue.get(timeout=POLL)
            except queue.Empty:
                # Waits are counted, not the clock: while the PC sleeps the clock goes on, the waits do not.
                waits = waits + 1 if s.streaming and not s.stopping else 0
                if waits == _NO_DATA:
                    self._dead(s)
                continue
            waits = 0
            if item is _STOP or s.stopping:
                return
            try:
                if isinstance(item, _Failure):
                    self._call(s, self._on_failure, item.reason)
                else:
                    self._process(s, *item)
                    s.errors = 0
                self._log_drops(s)
            except Exception as e:
                self._worker_error(s, e)

    def _dead(self, s: _Session) -> None:
        with s.fail_lock:
            if s.failed:
                return
            s.failed = True
        log.error("Open microphone failed: the stream is open but gives no audio")
        self._call(s, self._on_failure, "The microphone gives no audio")

    def _look_for_zeros(self, s: _Session, block: np.ndarray, rate: int) -> None:
        if s.zeros is None or not block.size:
            return
        if np.any(block):
            s.zeros = None
            return
        s.zeros += len(block) / rate
        if s.zeros >= _ZEROS:
            s.zeros = None
            log.warning("The microphone gives only zeros: no permission, or switched off")
            if self._on_silent:
                self._call(s, self._on_silent)

    def _worker_error(self, s: _Session, e: Exception) -> None:
        """An error that repeats (at every block) is logged once, and after _MAX_ERRORS in a row the microphone counts
        as stopped: on_failure, once, so that the conversation closes and says so instead of staying deaf."""
        kind = type(e).__name__
        if kind not in s.error_kinds:
            s.error_kinds.add(kind)
            log.exception("The open microphone worker had an error")
        s.errors += 1
        if s.errors < _MAX_ERRORS:
            return
        with s.fail_lock:
            if s.failed:
                return
            s.failed = True
        log.error("Open microphone failed: %d errors in a row (%s)", s.errors, kind)
        self._call(s, self._on_failure, f"The microphone stopped working ({kind})")

    def _log_drops(self, s: _Session) -> None:
        if s.dropped and time.monotonic() - s.last_log >= _LOG_EVERY:
            n, s.dropped = s.dropped, 0
            s.last_log = time.monotonic()
            log.warning("Open microphone: dropped %d blocks, the worker is behind", n)

    def _call(self, s: _Session, fn, *args) -> None:
        if s.stopping:  # a worker of a finished session never calls back
            return
        try:
            fn(*args)
        except Exception:
            log.exception("A callback of the open microphone raised")

    def _process(self, s: _Session, block: np.ndarray, rate: int, muted: bool) -> None:
        if s.reset_wanted:
            s.reset_wanted = False
            s.endpointer.reset()
            s.rest = np.zeros(0, np.float32)
        self._look_for_zeros(s, block, rate)
        if self._on_level and block.size:  # a meter: all channels, muted audio too
            rms = float(np.sqrt(np.mean(block ** 2)))
            self._call(s, self._on_level, min(100.0, rms * 600))
        if muted:
            s.endpointer.reset()
            s.rest = np.zeros(0, np.float32)
            return
        audio = block[:, 0] if block.ndim > 1 else block
        if rate != SAMPLE_RATE and audio.size:
            n = int(len(audio) * SAMPLE_RATE / rate)
            if n == 0:
                return
            audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
        audio = np.concatenate([s.rest, audio])
        n_frames = len(audio) // FRAME
        for i in range(n_frames):
            if s.stopping:
                return
            event = s.endpointer.feed(audio[i * FRAME:(i + 1) * FRAME])
            if event is None:
                continue
            if event[0] == "start":
                self._call(s, self._on_start)
            else:
                self._call(s, self._on_utterance, event[1])
        s.rest = audio[n_frames * FRAME:].copy()
