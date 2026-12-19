# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The open microphone: listens all the time and hands over finished sentences.

The audio callback of the stream only copies the block into a queue. A thread of its own brings the audio to 16 kHz,
cuts it in frames, feeds the Endpointer and calls on_start and on_utterance, so nothing slow ever runs in PortAudio.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable

import numpy as np

from . import stt
from .endpointer import FRAME, SAMPLE_RATE, Endpointer, silero_probability

log = logging.getLogger("grillo.open_mic")

_STOP = object()


class _Failure:
    def __init__(self, reason: str) -> None:
        self.reason = reason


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
    ) -> None:
        self._on_start = on_start
        self._on_utterance = on_utterance
        self._on_failure = on_failure
        self._probability = probability
        self._opener = opener
        self._on_level = on_level
        self._queue: queue.Queue = queue.Queue()
        self._muted = False
        self._reset_wanted = False
        self._stream = None
        self._thread: threading.Thread | None = None
        self._stopping = False
        self._failed = False
        self._lock = threading.Lock()
        self._fail_lock = threading.Lock()
        self._rate = SAMPLE_RATE
        self._rest = np.zeros(0, np.float32)
        self._endpointer: Endpointer | None = None

    @property
    def muted(self) -> bool:
        return self._muted

    @muted.setter
    def muted(self, value: bool) -> None:
        value = bool(value)
        if value:
            self._reset_wanted = True  # the worker resets the Endpointer: it is the only one that touches it
        self._muted = value

    def start(self) -> None:
        with self._lock:
            if self._thread is not None:
                return
            self._stopping = False
            self._failed = False
            self._endpointer = Endpointer(self._probability or silero_probability())
            self._thread = threading.Thread(target=self._work, name="open-mic", daemon=True)
            self._thread.start()
            try:
                self._stream, self._rate = self._opener(self._callback, self._finished)
                self._stream.start()
            except Exception:
                self._shutdown()
                raise

    def stop(self) -> None:
        with self._lock:
            self._shutdown()

    def _shutdown(self) -> None:
        self._stopping = True
        thread, self._thread = self._thread, None
        if thread is not None:
            self._queue.put(_STOP)
            thread.join(timeout=2.0)
        stream, self._stream = self._stream, None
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
        # muted is read now, when the audio was heard, not when the worker gets to it
        self._queue.put((np.array(block, dtype=np.float32, copy=True), rate, self._muted))

    def _callback(self, data, frames, time_info, status) -> None:
        # an input overflow only loses some audio: it is not a failure
        self.feed_block(data, self._rate)

    def _finished(self) -> None:
        if not self._stopping:
            self._fail("The microphone stream stopped by itself")

    def _fail(self, reason: str) -> None:
        with self._fail_lock:
            if self._failed:
                return
            self._failed = True
        log.error("Open microphone failed: %s", reason)
        self._queue.put(_Failure(reason))

    # -- the worker ---------------------------------------------------------------------------------------------

    def _work(self) -> None:
        while True:
            item = self._queue.get()
            if item is _STOP:
                return
            try:
                if isinstance(item, _Failure):
                    self._call(self._on_failure, item.reason)
                else:
                    self._process(*item)
            except Exception:
                log.exception("The open microphone worker had an error")

    def _call(self, fn, *args) -> None:
        try:
            fn(*args)
        except Exception:
            log.exception("A callback of the open microphone raised")

    def _process(self, block: np.ndarray, rate: int, muted: bool) -> None:
        if self._reset_wanted:
            self._reset_wanted = False
            self._endpointer.reset()
            self._rest = np.zeros(0, np.float32)
        if self._on_level and block.size:
            rms = float(np.sqrt(np.mean(block ** 2)))
            self._call(self._on_level, min(100.0, rms * 600))
        if muted:
            self._endpointer.reset()
            self._rest = np.zeros(0, np.float32)
            return
        audio = block[:, 0] if block.ndim > 1 else block
        if rate != SAMPLE_RATE and audio.size:
            n = int(len(audio) * SAMPLE_RATE / rate)
            if n == 0:
                return
            audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
        audio = np.concatenate([self._rest, audio])
        n_frames = len(audio) // FRAME
        for i in range(n_frames):
            event = self._endpointer.feed(audio[i * FRAME:(i + 1) * FRAME])
            if event is None:
                continue
            if event[0] == "start":
                self._call(self._on_start)
            else:
                self._call(self._on_utterance, event[1])
        self._rest = audio[n_frames * FRAME:].copy()

