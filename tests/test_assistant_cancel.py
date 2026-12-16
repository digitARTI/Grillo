# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Cancelling while the model is answering: Grillo stops at once, it does not wait for the answer to end."""

import threading
import time
from types import SimpleNamespace as NS

import pytest

pytest.importorskip("openai")
from grillo import llm, provider  # noqa: E402


def _chunk(text):
    return NS(choices=[NS(delta=NS(content=text, tool_calls=None, model_extra={}), finish_reason=None)])


class Stream:
    """A model that says one word and then goes quiet until `go`; it remembers being closed."""

    def __init__(self, first="Allora "):
        self.first, self.go, self.closed = first, threading.Event(), threading.Event()

    def __iter__(self):
        if self.first:
            yield _chunk(self.first)
        self.go.wait(10)
        yield _chunk("la risposta.")

    def close(self):
        self.closed.set()


def _brain(monkeypatch, create, on_text=lambda t: None):
    monkeypatch.setattr(provider, "create", create)
    monkeypatch.setattr(llm.Brain, "_where", lambda self: "")
    monkeypatch.setattr(provider, "arguments", lambda *a: {})
    return llm.Brain(NS(), confirm=lambda t: True, on_tool=lambda n: None, on_text=on_text)


def _ask(brain):
    out = []
    t = threading.Thread(target=lambda: out.append(brain.ask("ciao")), daemon=True)
    t.start()
    return t, out


def test_cancel_stops_a_model_that_is_writing(monkeypatch):
    stream, seen, wrote = Stream(), [], threading.Event()

    def on_text(text):
        seen.append(text)
        wrote.set()

    brain = _brain(monkeypatch, lambda *a, **k: stream, on_text)
    t, out = _ask(brain)
    assert wrote.wait(5)
    started = time.perf_counter()
    brain.cancel()
    t.join(2)
    assert not t.is_alive() and time.perf_counter() - started < 1
    assert out == [brain._abort()]
    assert seen[-1] is None                       # the voice prepared for the half answer is thrown away
    stream.go.set()
    assert stream.closed.wait(5)                  # and the service is told to stop


@pytest.mark.parametrize("streaming", [True, False])
def test_cancel_stops_a_model_that_has_not_answered_yet(monkeypatch, streaming):
    asked, go = threading.Event(), threading.Event()

    def create(*a, **k):
        asked.set()
        go.wait(10)
        return Stream()

    brain = _brain(monkeypatch, create, (lambda t: None) if streaming else None)
    t, out = _ask(brain)
    assert asked.wait(5)
    brain.cancel()
    t.join(2)
    stuck = t.is_alive()
    go.set()
    assert not stuck and len(out) == 1


def test_after_a_cancel_the_next_request_is_answered(monkeypatch):
    streams = [Stream(), Stream("Ecco ")]
    streams[1].go.set()
    wrote, left = threading.Event(), list(streams)
    brain = _brain(monkeypatch, lambda *a, **k: left.pop(0), lambda t: wrote.set())
    t, _out = _ask(brain)
    assert wrote.wait(5)
    brain.cancel()
    t.join(2)
    streams[0].go.set()                           # the old answer ends only now: nobody must hear it
    assert brain.ask("e ora?") == "Ecco la risposta."


def test_an_error_of_the_service_still_reaches_who_asked(monkeypatch):
    def create(*a, **k):
        raise ConnectionError("rete assente")

    with pytest.raises(ConnectionError):
        _brain(monkeypatch, create).ask("ciao")
