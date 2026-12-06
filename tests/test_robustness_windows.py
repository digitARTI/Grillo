# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the Reader's safety nets: notices from hosted apps, UI Automation time limits,
a voice that does not start at the first try. They need Windows; elsewhere they are skipped."""

import sys
import time
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


class FakeVoice:
    def __init__(self):
        self.spoken_texts = []

    def say(self, text, **_):
        self.spoken_texts.append(text)


@pytest.fixture
def reader():
    module = pytest.importorskip("grillo.reader")
    fake = SimpleNamespace(voice=FakeVoice(), _announced={}, _spoken_by_apps={},
                            braille=pytest.importorskip("grillo.braille").Braille(None))
    return module, fake


def test_the_notice_of_the_process_hosted_in_the_window_counts(reader, monkeypatch):
    # New Teams or WhatsApp: the window is the app's, the page (which sends the notice) is msedgewebview2's.
    module, fake = reader
    monkeypatch.setattr(module, "front_processes", lambda: {100, 200})
    module.Reader._announcement(fake, "Nuovo messaggio da Anna", 200, time.perf_counter())
    assert fake.voice.spoken_texts == ["Nuovo messaggio da Anna"]


def test_the_notice_of_an_app_behind_does_not_count(reader, monkeypatch):
    module, fake = reader
    monkeypatch.setattr(module, "front_processes", lambda: {100, 200})
    module.Reader._announcement(fake, "Download completato", 300, time.perf_counter())
    assert fake.voice.spoken_texts == []


def test_the_processes_in_front_include_that_of_the_window():
    module = pytest.importorskip("grillo.reader")
    import ctypes
    from ctypes import wintypes

    hwnd = module.user32.GetForegroundWindow()
    pids = module.front_processes()
    assert isinstance(pids, set)
    if hwnd:  # over SSH, with nobody logged in, there may be no foreground window
        pid = wintypes.DWORD()
        module.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        assert pid.value in pids


def test_ui_automation_does_not_wait_20_seconds_for_a_blocked_app():
    events = pytest.importorskip("grillo.events")
    uia = events.uia()
    assert uia.TransactionTimeout == events.QUESTION_WAIT
    assert uia.ConnectionTimeout == events.CONNECTION_WAIT


def test_the_voice_that_does_not_start_retries_and_then_speaks(monkeypatch):
    speech = pytest.importorskip("grillo.speech")
    monkeypatch.setattr(speech, "VOICE_WAITS", (0.05,))
    monkeypatch.setattr(speech, "error_signal", lambda: None)
    real_one = speech.Speaker._open
    attempts = []

    def open_(self):
        attempts.append(1)
        if len(attempts) < 3:
            raise OSError("servizio audio non ancora pronto")
        return real_one(self)

    monkeypatch.setattr(speech.Speaker, "_open", open_)
    monkeypatch.setattr(speech.Speaker, "_load_piper", lambda self: None)
    v = speech.Speaker(mute=True)
    assert v._ready.wait(5)  # whoever waits for the voice does not stay stuck even if it did not start
    end = time.monotonic() + 10
    while not v.engine and time.monotonic() < end:
        time.sleep(0.02)
    assert len(attempts) == 3 and v.engine
    v.say("prova")
    v.wait_for(5)
    assert "prova" in [d[0] if isinstance(d, tuple) else d for d in v.spoken]
