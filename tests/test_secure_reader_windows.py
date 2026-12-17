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


def test_refused_commands_say_the_phrase(secure, fake_reader, monkeypatch, language):
    from grillo import reader

    l = fake_reader
    assert l.secure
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


def test_password_field_never_read(secure, fake_reader, fake_display, monkeypatch):
    from grillo import braille

    l = fake_reader
    assert l.secure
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


def test_bar_typing_refused(secure, fake_reader, fake_display, monkeypatch, language):
    from grillo import braille, braille_keys, reader
    from grillo.braille_hid import Gesture

    l = fake_reader
    assert l.secure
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


def test_no_ocr_and_no_java_or_web_on_the_secure_desktop(secure, fake_reader, monkeypatch):
    l = fake_reader
    assert l.secure
    monkeypatch.setattr(type(l), "_in_background", _never)
    l._ocr(1)
    l._say_window((1, []))   # a window with nothing for UI Automation: elsewhere this goes to OCR
    assert {m.name for m in l.app_modules.app_modules}.isdisjoint({"java", "web"})


def test_the_prompt_is_read_in_the_background_then_the_focus(secure, fake_reader, monkeypatch):
    """A UI Automation call that hangs on the prompt does not hold the reader's thread: the window is read in the
    background, and the focus comes after it."""
    import threading

    from grillo import reader

    l = fake_reader
    release = threading.Event()

    def slow_phrases(hwnd):
        release.wait(5)
        return ["Vuoi consentire a questa app di apportare modifiche al dispositivo?", "Sì, pulsante"]

    monkeypatch.setattr(reader, "_window_phrases", slow_phrases)
    monkeypatch.setattr(reader, "_front_window", lambda secure: 0)
    monkeypatch.setattr(type(l), "_focus_now", lambda self: {"nome": "No", "tipo": 50000})
    l.voice.origin = None   # as the real Speaker before any key
    t0 = time.monotonic()
    l._secure_start()
    assert time.monotonic() - t0 < 1
    assert len(l.voice.spoken) == 1   # the title only, for now
    release.set()
    job = l._q.get(timeout=5)
    assert job[0] == "protetto_finestra"
    getattr(l, reader._JOBS[job[0]])(*job[1:])
    assert l.voice.spoken[1:3] == ["Vuoi consentire a questa app di apportare modifiche al dispositivo?",
                                   "Sì, pulsante"]
    assert l.voice.spoken[-1] == reader.phrase({"nome": "No", "tipo": 50000})


UAC_PHRASES = ["Controllo dell'account utente", "Chiudi, pulsante",
               "Vuoi consentire a questa app di apportare modifiche al dispositivo?",
               "Processore dei comandi di Windows", "Autore verificato: Microsoft Windows",
               "Mostra altri dettagli, collegamento", "Mostra  altri DETTAGLI", "Sì, pulsante", "No, pulsante"]


def _secure_prompt(l, monkeypatch, phrases, focus):
    """_secure_start then the reading's job, with the window phrases and the focus given."""
    from grillo import reader

    monkeypatch.setattr(reader, "_window_phrases", lambda hwnd: list(phrases))
    monkeypatch.setattr(reader, "_front_window", lambda secure: 0)
    monkeypatch.setattr(reader, "_title", lambda hwnd: "Controllo dell'account utente")
    monkeypatch.setattr(type(l), "_focus_now", lambda self: focus)
    monkeypatch.setattr(reader, "phrase", lambda d: f"{d['nome']}, pulsante")
    bar = []
    monkeypatch.setattr(type(l), "_element_to_braille", lambda self, d: bar.append(d))
    l.voice.origin = None
    l._secure_start()
    job = l._q.get(timeout=5)
    assert job[0] == "protetto_finestra"
    getattr(l, reader._JOBS[job[0]])(*job[1:])
    return bar


def test_the_prompt_reading_does_not_cut_what_is_being_said(secure, fake_reader, monkeypatch):
    """At ready the focus may already be speaking (said by the focus event): nothing of the reading interrupts it."""
    l = fake_reader
    _secure_prompt(l, monkeypatch, UAC_PHRASES, {"nome": "No", "tipo": 50000})
    assert l.voice.calls
    assert all(not kw["interrupt"] for _text, kw in l.voice.calls), l.voice.calls


def test_the_prompt_reading_says_no_phrase_twice(secure, fake_reader, monkeypatch):
    """The title once, the link's own text not after the link, the focus not after the same last phrase."""
    l = fake_reader
    focus = {"nome": "No", "tipo": 50000}
    bar = _secure_prompt(l, monkeypatch, UAC_PHRASES, focus)
    assert l.voice.spoken == ["Controllo dell'account utente", "Chiudi, pulsante",
                              "Vuoi consentire a questa app di apportare modifiche al dispositivo?",
                              "Processore dei comandi di Windows", "Autore verificato: Microsoft Windows",
                              "Mostra altri dettagli, collegamento", "Sì, pulsante", "No, pulsante"]
    assert bar == [focus]   # the focus still goes to the bar
    assert l._last_element == focus


def test_the_prompt_focus_is_said_when_it_is_not_the_last_phrase(secure, fake_reader, monkeypatch):
    l = fake_reader
    bar = _secure_prompt(l, monkeypatch, UAC_PHRASES[:-1], {"nome": "No", "tipo": 50000})
    assert l.voice.spoken[-2:] == ["Sì, pulsante", "No, pulsante"]
    assert bar


def test_the_secure_phrases_filter():
    from grillo import reader

    assert reader._secure_phrases("Titolo", ["titolo", "A, pulsante", "a", "B", "Titolo", "C, collegamento",
                                             "c", "c"]) == ["A, pulsante", "B", "C, collegamento"]
    assert reader._secure_phrases("", ["A", "A"]) == ["A"]


def test_the_volume_starts_at_the_minimum_at_least(settings_tmp, secure):
    from grillo import secure_settings, speech

    settings_tmp.set("reader.volume", 10)
    assert speech.Speaker(mute=True).volume == secure_settings.MIN_VOLUME


MUTEX_HOLDER = """
import ctypes, sys
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateMutexW.restype = ctypes.c_void_p
handle = kernel32.CreateMutexW(None, False, "Local\\\\GrilloProtetto")
print("held" if handle else "error", flush=True)
sys.stdin.readline()
"""


def test_a_mutex_of_a_user_program_does_not_stop_the_copy(monkeypatch, caplog):
    """A normal program of the session makes Local\\GrilloProtetto first: the copy still starts."""
    import logging

    from grillo import secure_desktop

    monkeypatch.setattr(secure_desktop, "_mutex", None)
    holder = subprocess.Popen([sys.executable, "-I", "-c", MUTEX_HOLDER], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        with caplog.at_level(logging.WARNING, logger="grillo.secure_desktop"):
            assert secure_desktop.take_mutex() is False
        assert "another owner" in caplog.text
    finally:
        if secure_desktop._mutex:
            import ctypes

            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(secure_desktop._mutex))
        holder.stdin.write("\n")
        holder.stdin.flush()
        holder.wait(10)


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
import grillo.reader_start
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

    settings_tmp.set("reader.engine", "piper")   # no longer the Windows default: the copy says Piper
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
