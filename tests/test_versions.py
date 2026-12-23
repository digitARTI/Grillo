# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Version numbers said well (grillo/versions.py), up to the text the voice receives: a Windows voice took the "0.2" of
"Grillo 0.2.19" for a date and said "zero febbraio"."""

import queue
import re
import threading
import time
import types

import pytest

from grillo import dictionary, settings, speech, updater, versions

n = versions.normalize
DOTTED = re.compile(r"\d\.\d+\.\d")


@pytest.mark.parametrize("written, it, en", [
    ("0.2.19", "zero punto 2 punto 19", "zero point 2 point 19"),
    ("Grillo 0.2.19 è disponibile.", "Grillo zero punto 2 punto 19 è disponibile.",
     "Grillo zero point 2 point 19 è disponibile."),
    ("Firefox 145.0.2", "Firefox 145 punto zero punto 2", "Firefox 145 point zero point 2"),
    ("Python 3.12.10.", "Python 3 punto 12 punto 10.", "Python 3 point 12 point 10."),
    ("10.0.19045", "10 punto zero punto 19045", "10 point zero point 19045"),
    ("Ubuntu 22.04.3", "Ubuntu 22 punto zero 4 punto 3", "Ubuntu 22 point zero 4 point 3"),
    ("1.2.3-1.2.5", "1 punto 2 punto 3-1 punto 2 punto 5", "1 point 2 point 3-1 point 2 point 5"),
    ("3.13.0rc1", "3 punto 13 punto zero rc1", "3 point 13 point zero rc1"),
    ("Mozilla/5.0.1", "Mozilla/5 punto zero punto 1", "Mozilla/5 point zero point 1"),
    # an address of the network has the same form and the same risk ("0.2"), and people say it with its dots
    ("10.0.0.2", "10 punto zero punto zero punto 2", "10 point zero point zero point 2"),
    ("192.168.1.1:8080", "192 punto 168 punto 1 punto 1:8080", "192 point 168 point 1 point 1:8080"),
    # two numbers are a version only if something says so
    ("versione 0.2", "versione zero punto 2", "versione zero point 2"),
    ("Version 2.0,", "Version 2 punto zero,", "Version 2 point zero,"),
    ("v0.2", "v zero punto 2", "v zero point 2"),
    ("versione 2024.3.1", "versione 2024 punto 3 punto 1", "versione 2024 point 3 point 1"),
    ("3.12.10 e 45.13.20", "3 punto 12 punto 10 e 45 punto 13 punto 20", "3 point 12 point 10 e 45 point 13 point 20"),
    ("Grillo v0.2.19", "Grillo v zero punto 2 punto 19", "Grillo v zero point 2 point 19"),
])
def test_a_version_has_no_dots_between_digits(written, it, en):
    assert n(written, "it") == it
    assert n(written, "en") == en


@pytest.mark.parametrize("text", [
    "0.2", "10.30", "costa 10.30 euro", "3.50", "1.234", "1.234.567", "1.234.567,50 euro", "-12.345.678", "www.esempio.com",
    "12/03/24", "10:30:15", "3,14", "v2", "MP3", "via 24.", "...", "2.", "",
])
def test_numbers_amounts_and_the_rest_do_not_change(text):
    assert n(text, "it") == text
    assert n(text, "en") == text


@pytest.mark.parametrize("text", ["23.12.2026", "12.23.2026", "3.12.2024", "23.12.26", "1.02.24", "2024.03.12"])
def test_a_date_that_dates_py_left_as_written_is_not_a_version(text):
    """In a page of another language, or with the day first in English: the voice still says it as a date."""
    assert n(f"on {text}.", "en") == f"on {text}."
    assert n(f"il {text}.", "it") == f"il {text}."


def test_a_language_without_a_profile_stays_as_written():
    assert n("Firefox 145.0.2", "fr") == "Firefox 145.0.2"


@pytest.mark.parametrize("written, said", [
    # what is a date or a time stays one: dates.py comes first
    ("12.03.24", "12 marzo 24"),
    ("3.12.2024", "3 dicembre 2024"),
    ("alle 10.15.22", "alle 10 e 15 e 22 secondi"),
    ("Grillo 0.2.19 del 23.12.2026", "Grillo zero punto 2 punto 19 del 23 dicembre 2026"),
    ("relazione_v1.0.3.pdf", "relazione versione 1 punto 0 punto 3 punto pi di effe"),
    # a file name without the "v": its numbers, close together, were "0 2 19"
    ("Grillo-Setup-0.2.19.exe", "Grillo Setup zero punto 2 punto 19 punto e ics e"),
    ("Grillo-0.2.zip", "Grillo zero 2 punto zip"),
    ("2026-10-03 alle 21.01.16.jpeg", "3 ottobre 2026 alle 21 zero uno 16 punto gei peg"),
])
def test_inside_the_dictionary_it(written, said):
    assert dictionary.Pronunciation([], [])(written) == said


def test_also_in_a_document():
    assert dictionary.Pronunciation([], [])("Grillo 0.2.19", integrate=False) == "Grillo zero punto 2 punto 19"


def test_a_long_text_of_digits_and_dots_is_quick():
    start = time.perf_counter()
    for text in ("1" * 100_000, "1." * 50_000, "v" * 100_000, "versione " * 20_000):
        n(text, "it")
    assert time.perf_counter() - start < 2


# --- the text handed to the voice ----------------------------------------------------------------------------------

@pytest.fixture
def speaker():
    """A Speaker that only queues, with the dictionary the reader gives it."""
    s = speech.Speaker.__new__(speech.Speaker)
    s.__dict__.update(pronunciation=dictionary.Pronunciation([], []), activate=True, origin=None, _gen=0, _gen_ass=0,
                      _stages=(0.0, None), _queue=queue.Queue(), silence_reading=lambda: None)
    return s


def handed(s) -> list[str]:
    return [s._queue.get_nowait()[1] for _ in range(s._queue.qsize())]


def test_every_sentence_of_the_updates_reaches_the_voice_without_the_dotted_number(speaker, tmp_path, monkeypatch):
    """Said raw, a voice hears a date in it; on the screen and in braille (last_text) the number stays as written."""
    shown = []

    def say(text):
        shown.append(text)
        speaker.say(text)

    u = updater.Updater(say, lambda: False, lambda: None, threading.Event(), lambda: True, tmp_path, version="0.2.19",
                        mode=lambda: "ask", open_installer=lambda path: None, installer_folder=tmp_path)
    installer = types.SimpleNamespace(version="0.2.20", size=195_000_000)
    monkeypatch.setattr(updater.aggiorna, "last_outcome", "aggiornato")
    monkeypatch.setattr(updater.aggiorna, "installer_ready", lambda i, folder: False)
    monkeypatch.setattr(updater.aggiorna, "installer_path", lambda i, folder: tmp_path / "missing.exe")
    monkeypatch.setattr(updater.aggiorna, "download_installer", lambda i, *a: tmp_path / "ready.exe")
    monkeypatch.setattr(u, "_missing_voices", lambda: [])
    monkeypatch.setattr(u, "_check", lambda: types.SimpleNamespace(version="0.2.20"))
    u.check_and_announce()             # at the start: "Grillo 0.2.20 is available"
    monkeypatch.setattr(u, "_check", lambda: None)
    u.request()                        # Grillo+U: already up to date
    u._full_installer(installer)       # the size
    u._full_installer(installer)       # the download, then "ready"
    said = handed(speaker)
    assert sum("0.2." in t for t in shown) >= 4
    assert len(said) == len(shown)
    assert not [t for t in said if DOTTED.search(t)]
    assert "zero punto 2 punto 20" in said[0] and "zero punto 2 punto 19" in said[1]
    assert speaker.last_text == shown[-1] and "0.2.20" in shown[-1]


def test_the_assistant_s_answer_in_the_reader_s_voice(speaker):
    speaker.say_assistant("Hai Firefox 145.0.2.", 1)
    assert handed(speaker) == ["Hai Firefox 145 punto zero punto 2."]


def test_a_page_in_another_language_says_it_in_its_own_words(speaker, monkeypatch):
    monkeypatch.setattr(speech, "read", lambda key: key == "reader.voice_by_language" or settings.read(key))
    speaker.has_voice = lambda language: True
    speaker.say("Python 3.12.10, collegamento", language="en", name="Python 3.12.10")
    assert speaker._queue.get_nowait()[4]["_parti"] == [("Python 3 point 12 point 10", "en"), (", collegamento", "")]
    speaker.say("Python 3.12.10", language="fr", name="Python 3.12.10")
    assert speaker._queue.get_nowait()[4]["_parti"] == [("Python 3.12.10", "fr")]
