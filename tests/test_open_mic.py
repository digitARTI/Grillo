# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The open microphone hands over finished sentences from a thread of its own."""

import threading
import time

import numpy as np
import pytest

from _threaded_import import _import

FRAME = 512
LOUD = np.full(FRAME, 0.5, np.float32)
QUIET = np.full(FRAME, 0.001, np.float32)


def prob(frame):
    return 0.9 if float(np.max(np.abs(frame))) > 0.1 else 0.1


class FakeStream:
    def __init__(self):
        self.calls = []

    def start(self):
        self.calls.append("start")

    def stop(self):
        self.calls.append("stop")

    def close(self):
        self.calls.append("close")


class Harness:
    def __init__(self, rate=16000, probability=prob, opener=None):
        om = _import("open_mic")
        self.stream = FakeStream()
        self.started = threading.Event()
        self.utterances = []
        self.got = threading.Event()
        self.failures = []
        self.starts = 0
        self.threads = []
        self.finished = None
        self.callback = None

        def opener_(callback, finished_callback=None):
            self.callback = callback
            self.finished = finished_callback
            return self.stream, rate

        def on_start():
            self.starts += 1
            self.threads.append(threading.current_thread().name)

        def on_utt(a):
            self.utterances.append(a)
            self.threads.append(threading.current_thread().name)
            self.got.set()

        self.mic = om.OpenMic(on_start, on_utt, self.failures.append, probability=probability,
                              opener=opener or opener_)
        self.rate = rate

    def wait_idle(self):
        # a sentinel-free way to let the worker drain: poll the queue
        for _ in range(200):
            if self.mic._queue.empty():
                time.sleep(0.02)
                return
            time.sleep(0.01)


def test_an_utterance_arrives_from_the_worker_thread():
    h = Harness()
    h.mic.start()
    try:
        for _ in range(5):
            h.mic.feed_block(LOUD, 16000)
        for _ in range(30):
            h.mic.feed_block(QUIET, 16000)
        assert h.got.wait(2)
        assert h.starts == 1
        assert len(h.utterances) == 1
        assert h.utterances[0].dtype == np.float32
        assert set(h.threads) == {"open-mic"}
    finally:
        h.mic.stop()


def test_without_headphones_the_mic_does_not_count_while_grillo_speaks():
    h = Harness()
    h.mic.start()
    try:
        h.mic.muted = True
        assert h.mic.muted is True
        for _ in range(8):
            h.mic.feed_block(LOUD, 16000)
        h.mic.muted = False
        for _ in range(30):
            h.mic.feed_block(QUIET, 16000)
        h.wait_idle()
        assert h.starts == 0
        assert h.utterances == []
    finally:
        h.mic.stop()


def test_audio_at_48k_is_brought_to_16k():
    seen = []

    def probability(frame):
        seen.append(len(frame))
        return 0.1

    h = Harness(rate=48000, probability=probability)
    h.mic.start()
    try:
        h.mic.feed_block(np.zeros((3 * FRAME * 10, 1), np.float32), 48000)
        h.wait_idle()
        assert len(seen) == 10
        assert set(seen) == {FRAME}
    finally:
        h.mic.stop()


def test_a_stream_that_fails_calls_on_failure_once():
    h = Harness()
    h.mic.start()
    try:
        h.finished()
        h.finished()
        for _ in range(100):
            if h.failures:
                break
            time.sleep(0.02)
        h.wait_idle()
        assert len(h.failures) == 1
    finally:
        h.mic.stop()


def test_stop_joins_the_worker_and_closes_the_stream():
    h = Harness()
    h.mic.start()
    h.mic.stop()
    assert h.stream.calls == ["start", "stop", "close"]
    assert not any(t.name == "open-mic" for t in threading.enumerate())
    h.finished()  # a stream that ends because of stop() is not a failure
    h.mic.stop()  # twice is safe
    assert h.failures == []


def test_start_raises_when_the_microphone_does_not_open():
    def opener(callback, finished_callback=None):
        raise OSError("no microphone")

    h = Harness(opener=opener)
    with pytest.raises(OSError):
        h.mic.start()
    assert not any(t.name == "open-mic" for t in threading.enumerate())


def test_an_exception_in_a_callback_does_not_kill_the_worker():
    om = _import("open_mic")
    got = threading.Event()
    stream = FakeStream()

    def on_start():
        raise RuntimeError("boom")

    mic = om.OpenMic(on_start, lambda a: got.set(), lambda r: None, probability=prob,
                     opener=lambda cb, fin=None: (stream, 16000))
    mic.start()
    try:
        for _ in range(5):
            mic.feed_block(LOUD, 16000)
        for _ in range(30):
            mic.feed_block(QUIET, 16000)
        assert got.wait(2)
    finally:
        mic.stop()


def test_the_stream_callback_only_queues_the_block():
    h = Harness()
    h.mic.start()
    try:
        h.callback(np.zeros((FRAME, 1), np.float32), FRAME, None, None)
        h.wait_idle()
    finally:
        h.mic.stop()
