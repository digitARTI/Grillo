# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Pronunciation dictionary: the words the voice gets wrong and how to say them (phase 5 of the plan).

It lives in dictionary.json next to the user's settings, as a list of entries:
    [{"written": "ACME", "spoken": "a ci emme e", "match_case": false}, ...]
"match_case" true: the word is replaced only when written exactly like this (useful for acronyms that
are also words). It applies to the reader's voice and the assistant's.

Under the user's there is a built-in list, risorse/pronuncia_inglese.json, in the same format:
the most common English words in programs, rewritten so that an Italian voice says them well. A word
from the user always wins over the built-in one; the list is turned off with reader.english_words, and does not apply
when Grillo speaks English (respell_english_words of the language profile).
Before the words, file names are split so that the voice says them well (see file_names), and dates and times
are written in words (see dates).
The text of a field or a document is read without the built-in list and without touching file names
(see Speaker.say, written=True).
"""

import json
import logging
import os
import re
from pathlib import Path

from . import migrate, settings
from .i18n import _
from .languages import profile
from .dates import normalize as _dates
from .file_names import normalize as _file_names
from .versions import normalize as _versions

log = logging.getLogger("grillo.dictionary")

BUILT_IN = Path(__file__).parent / "risorse" / "pronuncia_inglese.json"


def file() -> Path | None:
    user = settings.SETTINGS.user_file
    return user.parent / "dictionary.json" if user else None


def _read(f: Path, what: str) -> list[dict]:
    try:
        data = json.loads(f.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        log.warning("%s unreadable (%s): ignoring it", what, e)
        return []
    voices = []
    for v in data if isinstance(data, list) else []:
        if isinstance(v, dict):
            v = migrate.dictionary_entry(v)  # also the Italian keys of 0.1.x (scritto, detto, maiuscole)
        if isinstance(v, dict) and str(v.get("written", "")).strip():
            voices.append({"written": str(v["written"]).strip(), "spoken": str(v.get("spoken", "")).strip(),
                           "match_case": bool(v.get("match_case"))})
    return voices


def read_voices(f: Path | None = None) -> list[dict]:
    f = f or file()
    return _read(f, "Pronunciation dictionary") if f else []


def read_built_in(f: Path | None = None) -> list[dict]:
    """The words of the built-in list. If the file is missing or broken, speech goes on without it."""
    f = f or BUILT_IN
    if not f.exists():
        log.warning("Built-in pronunciation list not found (%s): going without it", f)
        return []
    return _read(f, "Built-in pronunciation list")


def merge(integrate: list[dict], user: list[dict]) -> list[dict]:
    """The built-in entries the user has not redefined, then theirs: for the same word the user wins."""
    own = {v["written"].casefold() for v in user}
    return [v for v in integrate if v["written"].casefold() not in own] + list(user)


def save_voices(voices: list[dict], f: Path | None = None) -> None:
    f = f or file()
    if f is None:
        raise RuntimeError(_("No user file: the dictionary cannot be saved"))
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(voices, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, f)


def _rules(voices: list[dict]) -> list[tuple]:
    """The entries ready to replace: first those to be written exactly like this, then the others."""
    exact = {v["written"]: v["spoken"] for v in voices if v["match_case"]}
    free = {v["written"].lower(): v["spoken"] for v in voices if not v["match_case"]}
    rules = []
    for words, options, key in ((exact, 0, str), (free, re.I, str.lower)):
        if words:
            rules.append((re.compile(r"(?<!\w)(" + "|".join(map(re.escape, sorted(words, key=len, reverse=True)))
                                      + r")(?!\w)", options), words, key))
    return rules


def _apply(rules: list[tuple], text: str) -> str:
    for rule, words, key in rules:
        text = rule.sub(lambda m: words[key(m.group(1))], text)
    return text


class Pronunciation:
    """pronounce(text) -> text with the dictionary words replaced. It reloads when it changes."""

    def __init__(self, voices: list[dict] | None = None, integrate: list[dict] | None = None):
        self.load(voices, integrate)

    def load(self, voices: list[dict] | None = None, integrate: list[dict] | None = None) -> None:
        """With no arguments it reads the user's dictionary from disk and, if it is on, the built-in list.
        With the given entries it uses those (and the built-in ones given, if any) without touching the disk."""
        if voices is None:
            voices = read_voices()
            # The built-in list rewrites English words for an Italian voice: only in the languages that
            # want it (grillo/languages), never in English.
            integrate = (read_built_in() if settings.read("reader.english_words")
                         and profile().respell_english_words else [])
        # together, in one go: whoever speaks in the meantime sees either the old rules or the new ones
        self._all, self._own = _rules(merge(integrate or [], voices)), _rules(voices)

    def __call__(self, text: str, integrate: bool = True, dates: bool = True) -> str:
        """integrate=False: only the user's dictionary. Used for the text of a field or a
        document, where a rewritten English word would hide what is really written.
        With integrate, file names are also split into words (file_names), before the dictionary.
        Dates and times are said in words (dates), and so are the dots of a version number (versions), also in a
        document: 12/03/24 is a date there too. dates=False: they stay as written, for a text that a voice of another
        language says (the words would be in Grillo's)."""
        if integrate:
            text = _file_names(text)
        if dates:
            text = _versions(_dates(text))
        return _apply(self._all if integrate else self._own, text)
