# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reduced reader of the copy on the secure desktop (secure_mode active): refused commands, password fields,
the braille keyboard, the lean imports and the voice that does not wait for Piper. Windows is required: reader.py
and speech.py load it.

Run them on Windows (python -m pytest tests/test_secure_reader_windows.py); elsewhere they are skipped.
"""

import subprocess
import sys
import time
from pathlib import Path

import pytest

from grillo.i18n import _

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def secure(monkeypatch):
    from grillo import secure_mode

    monkeypatch.setattr(secure_mode, "ACTIVE", True)


def _refusal() -> str:
    from grillo import command_gate

    return _(command_gate.SECURE_REFUSAL)


def _never(*_args, **_kwargs):
    raise AssertionError("an action on the secure desktop")


def test_refused_commands_say_the_phrase(fake_reader, secure, monkeypatch, language):
    from grillo import reader

    l = fake_reader
    monkeypatch.setattr(reader.events, "activate", _never)
    for method in ("object_activate", "describe_screen", "menu", "close"):
        l.voice.spoken.clear()
        l._run_command(method, 0.0, False)
        assert l.voice.spoken == [_refusal()], method
    assert not l.closing.is_set()
    l.voice.spoken.clear()
    l._run_command("read_time", 0.0, False)
    assert l.voice.spoken and _refusal() not in l.voice.spoken


class _PasswordModule:
    """What a module would give if the field let its text out: the test is that the reader still says nothing of it."""

    def __getattr__(self, name):
        raise AttributeError(name)

    def text_at_cursor(self, d, unit):
        return "segreto"

    def selection(self, d):
        return "segreto"

    def line_with_selection(self, d):
        return ("segreto", 7, None)


def test_password_field_never_read(fake_reader, fake_display, secure, monkeypatch):
    from grillo import braille

    l = fake_reader
    l.braille = braille.Braille(fake_display)
    monkeypatch.setattr(l, "module", _PasswordModule())
    l._last_element = {"password": True, "valore": "segreto", "nome": "Password", "tipo": 50004}
    l._line = ("segreto", 7)
    for method in ("read_line", "read_word", "read_character", "read_selection"):
        l._run_command(method, 0.0, False)
    for t in (10.0, 10.1):   # spell_last pressed twice: spelled, then with the phonetic alphabet
        l._run_command("spell_last", t, True)
    assert l.voice.spoken
    assert not [text for text in l.voice.spoken if "segreto" in str(text)]
    assert not [line for line, _cursor in fake_display.written_ones if "segreto" in line]


def test_bar_typing_refused(fake_reader, fake_display, secure, monkeypatch, language):
    from grillo import braille, braille_keys, reader
    from grillo.braille_hid import Gesture

    l = fake_reader
    l.braille = braille.Braille(fake_display)
    monkeypatch.setattr(reader.braille_keys, "write", _never)
    monkeypatch.setattr(reader.braille_keys, "press", _never)
    monkeypatch.setattr(type(l), "_rotor_arrow", _never)
    tab = frozenset({"space", "dot4", "dot5", "dot6", "dot7"})
    l._bar_map = {**l._bar_map, braille_keys.key(tab): "keys:tab"}
    l._last_element, l._line = {"tipo": 50004}, ("ciao", 1)
    for g in (Gesture(frozenset({"dot1", "dot2"})), Gesture(tab), Gesture(frozenset({"space"})),
              Gesture(frozenset({"char:a"})), Gesture(frozenset(), (2,))):
        l.voice.spoken.clear()
        l._bar_keys(g, time.perf_counter())
        assert l.voice.spoken == [_refusal()], g
    l.voice.spoken.clear()
    l.braille.element([("nome", "a" * 30), ("ruolo", "pulsante")])
    l._bar_keys(Gesture(frozenset({"forward"})), time.perf_counter())   # scrolling the bar still works
    assert l.voice.spoken == []


def test_the_finder_stops_after_its_attempts(monkeypatch):
    """The copy on the secure desktop does not wait for a bar the user's Grillo kept: three searches, then it stops."""
    from grillo import braille_hid

    searches = []
    monkeypatch.setattr(braille_hid.Finder, "_find", lambda self: searches.append(1))
    monkeypatch.setattr(braille_hid.Finder, "_warn_unsupported", lambda self: None)
    finder = braille_hid.Finder(lambda message: None, each=0.01, attempts=3)
    deadline = time.monotonic() + 2
    while not finder._stop.is_set() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert finder._stop.is_set()
    time.sleep(0.1)
    assert len(searches) == 3


LEAN_SCRIPT = """
import sys
sys.path.insert(0, ".")
from grillo import secure_mode
secure_mode.activate({})
import grillo.reader
print(sorted(m for m in sys.modules if m.startswith("grillo.")))
"""
HEAVY = {"grillo.tts", "grillo.llm", "grillo.provider", "grillo.assistant", "grillo.stt", "grillo.ocr",
         "grillo.updater", "grillo.download_voices", "grillo.ui", "grillo.agent"}


def test_secure_imports_stay_lean():
    done = subprocess.run([sys.executable, "-I", "-c", LEAN_SCRIPT], cwd=ROOT, capture_output=True, timeout=120)
    assert done.returncode == 0, done.stdout.decode(errors="replace")[-2000:]
    loaded = set(eval(done.stdout.decode().strip().splitlines()[-1]))
    assert "grillo.reader" in loaded
    assert not loaded & HEAVY, loaded & HEAVY


def test_piper_too_slow_uses_windows(settings_tmp, secure, monkeypatch):
    from grillo import speech, voices

    assert settings_tmp.value("reader.engine") == "piper"

    def slow(self):
        time.sleep(3)
        return object()

    monkeypatch.setattr(speech.Speaker, "_load_piper", slow)
    t0 = time.monotonic()
    v = speech.Speaker(mute=True)
    assert v._ready.wait(4)
    assert time.monotonic() - t0 < 4
    assert v.engine in voices.FAMILIES
