# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The open microphone hands over finished sentences from a thread of its own."""

import threading
import time
from types import SimpleNamespace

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

        self.silent = 0

        def on_silent():
            self.silent += 1

        self.mic = om.OpenMic(on_start, on_utt, self.failures.append, probability=probability,
                              opener=opener or opener_, on_silent=on_silent)
        self.rate = rate

    def wait_idle(self):
        # a sentinel-free way to let the worker drain: poll the queue
        for _ in range(200):
            if self.mic._session.queue.empty():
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
    om = _import("open_mic")
    gate = threading.Event()
    in_level = threading.Event()
    probe_threads = []
    failures = []
    stream = FakeStream()
    holder = {}

    def opener(callback, finished_callback=None):
        holder["cb"] = callback
        return stream, 16000

    def probability(frame):
        probe_threads.append(threading.current_thread().name)
        return 0.1

    def on_level(v):
        in_level.set()
        gate.wait(2)

    mic = om.OpenMic(lambda: None, lambda a: None, failures.append, probability=probability, opener=opener,
                     on_level=on_level)
    mic.start()
    try:
        holder["cb"](np.zeros((FRAME, 1), np.float32), FRAME, None, None)
        assert in_level.wait(2)  # the worker holds the first block
        overflow = SimpleNamespace(input_overflow=True)
        holder["cb"](np.zeros((FRAME, 1), np.float32), FRAME, None, overflow)
        assert mic._session.queue.qsize() == 1  # the callback only queued it
        assert probe_threads == []  # nothing of the Endpointer ran in the callback
        gate.set()
        for _ in range(100):
            if len(probe_threads) >= 2:
                break
            time.sleep(0.02)
        assert set(probe_threads) == {"open-mic"}
        assert failures == []
    finally:
        gate.set()
        mic.stop()


def test_stop_from_on_failure_closes_the_stream():
    om = _import("open_mic")
    stream = FakeStream()
    holder = {}
    done = threading.Event()

    def opener(callback, finished_callback=None):
        holder["fin"] = finished_callback
        return stream, 16000

    def on_failure(reason):
        holder["mic"].stop()
        done.set()

    mic = holder["mic"] = om.OpenMic(lambda: None, lambda a: None, on_failure, probability=prob, opener=opener)
    mic.start()
    holder["fin"]()
    assert done.wait(2)
    for _ in range(100):
        if "close" in stream.calls:
            break
        time.sleep(0.02)
    assert stream.calls == ["start", "stop", "close"]
    mic.stop()  # safe afterwards


def test_a_stale_block_or_failure_from_session_1_never_reaches_session_2():
    om = _import("open_mic")
    callbacks = []
    failures = []
    starts = []

    def opener(callback, finished_callback=None):
        callbacks.append((callback, finished_callback))
        return FakeStream(), 16000

    mic = om.OpenMic(lambda: starts.append(1), lambda a: None, failures.append, probability=prob, opener=opener)
    mic.start()
    mic.stop()
    mic.start()
    try:
        old_cb, old_fin = callbacks[0]
        for _ in range(5):
            old_cb(LOUD.reshape(-1, 1), FRAME, None, None)
        old_fin()
        time.sleep(0.2)
        assert starts == []
        assert failures == []
        assert mic._session.queue.qsize() == 0
    finally:
        mic.stop()


def test_an_old_worker_blocked_in_a_callback_does_not_call_back_after_stop(monkeypatch):
    om = _import("open_mic")
    monkeypatch.setattr(om, "_JOIN_TIMEOUT", 0.1)
    release = threading.Event()
    inside = threading.Event()
    utterances = []

    def on_start():
        inside.set()
        release.wait(5)

    mic = om.OpenMic(on_start, utterances.append, lambda r: None, probability=prob,
                     opener=lambda cb, fin=None: (FakeStream(), 16000))
    mic.start()
    mic.feed_block(np.concatenate([np.tile(LOUD, 5), np.tile(QUIET, 30)]), 16000)
    assert inside.wait(2)
    mic.stop()  # the join times out: the worker is still in on_start
    release.set()
    time.sleep(0.3)
    assert utterances == []
    assert not any(t.name == "open-mic" for t in threading.enumerate())


def test_the_queue_never_grows_past_its_bound_while_the_worker_is_stuck():
    om = _import("open_mic")
    release = threading.Event()
    inside = threading.Event()

    def on_utterance(a):
        inside.set()
        release.wait(5)

    mic = om.OpenMic(lambda: None, on_utterance, lambda r: None, probability=prob,
                     opener=lambda cb, fin=None: (FakeStream(), 16000), max_blocks=5)
    mic.start()
    try:
        mic.feed_block(np.concatenate([np.tile(LOUD, 5), np.tile(QUIET, 30)]), 16000)
        assert inside.wait(2)
        for _ in range(50):
            mic.feed_block(QUIET, 16000)
            assert mic._session.queue.qsize() <= 5
        assert mic._session.dropped > 0
    finally:
        release.set()
        mic.stop()


def test_an_error_at_every_block_is_logged_once_and_ends_with_on_failure(caplog):
    def broken(frame):
        raise RuntimeError("onnxruntime")

    h = Harness(probability=broken)
    h.mic.start()
    try:
        with caplog.at_level("ERROR", logger="grillo.open_mic"):
            for _ in range(60):
                h.mic.feed_block(LOUD, 16000)
            for _ in range(200):
                if h.failures:
                    break
                time.sleep(0.01)
            h.wait_idle()
        assert len(h.failures) == 1 and "RuntimeError" in h.failures[0]
        assert sum("worker had an error" in r.getMessage() for r in caplog.records) == 1
    finally:
        h.mic.stop()


def test_errors_that_do_not_repeat_do_not_stop_the_microphone():
    calls = [0]

    def sometimes(frame):
        calls[0] += 1
        if calls[0] % 2:
            raise RuntimeError("once in a while")
        return 0.1

    h = Harness(probability=sometimes)
    h.mic.start()
    try:
        for _ in range(60):
            h.mic.feed_block(QUIET, 16000)
        h.wait_idle()
        assert h.failures == []
    finally:
        h.mic.stop()


# --- a microphone that opens and gives nothing ---------------------------------------------------

def _until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        time.sleep(0.01)
    return condition()


def test_a_stream_that_opens_and_gives_no_audio_is_a_failure(monkeypatch):
    """Another program holds the device, a headset that did not wake up: nobody would ever be heard."""
    om = _import("open_mic")
    monkeypatch.setattr(om, "POLL", 0.02)
    h = Harness()
    h.mic.start()
    try:
        assert _until(lambda: h.failures)
        time.sleep(0.2)
        assert len(h.failures) == 1
    finally:
        h.mic.stop()


def test_silence_is_not_a_failure(monkeypatch):
    om = _import("open_mic")
    monkeypatch.setattr(om, "POLL", 0.05)
    h = Harness()
    h.mic.start()
    try:
        for _ in range(40):  # half a second of audio of a quiet room, longer than the limit without any
            h.callback(np.full((160, 1), 0.001, np.float32), 160, None, None)
            time.sleep(0.0125)
        assert h.failures == [] and h.silent == 0
    finally:
        h.mic.stop()


def test_audio_that_is_only_zeros_is_told_once():
    """macOS without the permission, a headset with its switch off: the audio arrives, and it is all zeros."""
    h = Harness()
    h.mic.start()
    try:
        for _ in range(12):
            h.callback(np.zeros((16000, 1), np.float32), 16000, None, None)
        assert _until(lambda: h.silent)
        h.wait_idle()
        assert h.silent == 1 and h.failures == []
    finally:
        h.mic.stop()


def test_a_sound_heard_before_the_zeros_means_the_microphone_works():
    h = Harness()
    h.mic.start()
    try:
        h.callback(np.full((16000, 1), 0.001, np.float32), 16000, None, None)
        for _ in range(12):
            h.callback(np.zeros((16000, 1), np.float32), 16000, None, None)
        h.wait_idle()
        assert h.silent == 0
    finally:
        h.mic.stop()
