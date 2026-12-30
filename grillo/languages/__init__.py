# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What changes with the language besides the messages: speech recognition, phonemes, voices, braille
table, and the words Grillo uses to understand what the user says or types (the grammar and the examples
of the spoken commands, the words that do not count, yes and no).

Messages go through gettext (grillo/i18n.py); this is the rest. One module per language (it.py, en.py),
plain data, loaded on first use. profile() follows grillo.i18n.current_language(), which is decided on
first use too: so nothing here is computed when a module is imported, and the settings keep "" for
"the language's default" (voices, braille table) and resolve it when they are used.
"""

import importlib
from dataclasses import dataclass


@dataclass(frozen=True, eq=False)
class FileNameWords:
    """How a voice of the language says the parts of a file name (grillo/file_names.py)."""

    extensions: dict[str, str]  # "pdf" -> how to say it (only after a dot: many are also words)
    letters: dict[str, str]     # a letter -> its name, for acronyms and words without vowels
    months: tuple[str, ...]     # January..December, as said in a date
    vowels: frozenset[str]      # the letters that make a word sayable
    dot: str                    # the word for "." before an extension and between version numbers
    version: str                # "version {number}": {number} is the digits joined with the dot word
    date: str                   # {day} {month} {year}
    time: str                   # {hour} {minute} (ints)
    seconds: str                # added to time when there are seconds: {second} (int)
    digits: tuple[str, ...]     # 0..9 in words: "02" is said "zero due", never "0 2", which a voice can take for a date


@dataclass(frozen=True, eq=False)
class DateWords:
    """How a voice of the language says the dates and times written in a text (grillo/dates.py)."""

    order: str                       # "dmy" or "mdy": how 03/04/24 is read
    months: tuple[str, ...]          # January..December, as said in a date
    month_abbreviations: dict[str, int]    # "dic" -> 12, lower case
    weekdays: tuple[str, ...]        # Monday..Sunday
    weekday_abbreviations: dict[str, int]  # "lun" -> 0, lower case
    date: str                        # {day} {month} {year}
    date_no_year: str                # {day} {month}
    month_year: str                  # {month} {year}
    first_day: str                   # the day 1 said as a word ("primo"), or "" for the number
    time: str                        # {hour} {minute} (ints)
    time_exact: str                  # {hour} (int), when the minutes are 00
    seconds: str                     # added to time when there are seconds: {second} (int)
    at: str                          # between a date and its time: a pause, so that they are heard apart
    time_words: tuple[str, ...]      # words that say a time follows: there 10.30 is a time and not a number
    range: str                       # {start} {end}: two times or dates joined by a hyphen
    until: str                       # the end of a range whose start is already said ("dalle 10" + "alle" + 12)
    am_pm: bool                      # 10:30 PM stays 10:30 PM (True) or becomes 22:30 (False)


@dataclass(frozen=True, eq=False)
class ClaimWords:
    """How the assistant says that it did something (grillo/claims.py): pieces of regular expressions, whole words."""

    me: str                          # before the verb, when it speaks of itself: «I», «ho»
    passive: str                     # the same, of the thing: «has been»
    denied: str                      # what makes it no claim: a negation, or somebody else who did it
    pressed: str                     # pressed, clicked
    done: str                        # what takes at least a press: sent, booked


@dataclass(frozen=True, eq=False)
class LanguageProfile:
    code: str                       # "en" | "it", as in grillo.i18n.LANGUAGES
    whisper: str                    # the language Whisper transcribes
    phonemizer: str                 # the espeak-ng language for Kokoro's phonemes
    sapi_lcid: str                  # the Windows language id of the voices (hex, as in the registry)
    piper_voice: str                # the default Piper voice (a file in modelli\piper, from model_urls)
    kokoro_voices: tuple[str, ...]  # the Kokoro voices of the language, the default first
    braille_table: str              # the default braille table (braille_translate.TABLES)
    ocr_language: str               # the Windows OCR language asked first (BCP-47 tag)
    # The names to try for the locale of dates and times (names of days and months), in order: the C library
    # name, the Windows name, the BCP-47 tag. The first one the system knows is used (__main__.py).
    time_locales: tuple[str, ...]
    # The language's name in English, for the prompts of the model: they are in English and end with
    # «Reply in {llm_language_name}.» (llm.py, understand.py, screen.py).
    llm_language_name: str
    # The built-in respelling of common English words (risorse/pronuncia_inglese.json, dictionary.py) is
    # for a voice of this language: True only where the voice would say English words wrong.
    respell_english_words: bool
    # Spoken commands (route.py): the fixed grammar, "phrase|phrase" -> reader method, after cleaning
    # (lower case, no punctuation, apostrophes as spaces, no accents).
    command_phrases: dict[str, str]
    command_examples: dict[str, list[str]]  # reader method -> how people say it, for the classifier
    assistant_examples: list[str]   # requests for the assistant that look like commands but are not
    stopwords: frozenset[str]       # words that do not say what the phrase is about
    action_verbs: frozenset[str]    # verbs asking to do something: the phrase is for the assistant
    fillers: tuple[str, ...]        # words dropped at the start of a phrase («Grillo», «ehm»...)
    trailing_fillers: tuple[str, ...]  # words dropped at the end («please», «thanks»...)
    # The hands-free conversation (conversation.py): the whole phrases, after the same cleaning as the spoken
    # commands, that close it and that stop the assistant's work.
    conversation_end: tuple[str, ...]
    conversation_stop: tuple[str, ...]
    stem_length: int                # letters of a word that must be in the examples of the command
    yes_words: frozenset[str]       # how the language writes yes and no (settings files, answers)
    no_words: frozenset[str]
    # Words that hint at a request with several actions in a row («open Outlook, then...»): the assistant is
    # told to make a plan first (llm._looks_complex). Whole words or phrases, case-insensitive.
    multi_step_words: tuple[str, ...]
    # The local choice of a control (choice.py): words that do not say which control, and generic
    # control types, verbs and objects (needed neither to choose nor enough to choose).
    control_stopwords: frozenset[str]
    control_generic: frozenset[str]
    file_names: FileNameWords       # how file names are said (file_names.py)
    dates: DateWords                # how dates and times are said (dates.py)
    version_point: str              # the "." of a version number, in words (versions.py)
    version_words: tuple[str, ...]  # the words that say a version follows: after them 0.2 is one too, not a decimal
    claims: ClaimWords              # how the assistant says that it did something (claims.py)


_loaded: dict[str, LanguageProfile] = {}


def profile(code: str | None = None) -> LanguageProfile:
    """The profile of a language; None: the language Grillo uses (grillo.i18n.current_language())."""
    if code is None:
        from grillo.i18n import current_language

        code = current_language()
    p = _loaded.get(code)
    if p is None:
        from grillo.i18n import LANGUAGES

        if code not in LANGUAGES:
            raise ValueError(f"unsupported language: {code!r}")
        p = _loaded[code] = importlib.import_module(f"{__name__}.{code}").PROFILE
    return p


def all_profiles() -> list[LanguageProfile]:
    from grillo.i18n import LANGUAGES

    return [profile(code) for code in LANGUAGES]


def _primary(lcid: str) -> int | None:
    try:
        return int(lcid.strip(), 16) & 0x3FF
    except ValueError:
        return None


def is_voice_language(attribute: str, code: str | None = None) -> bool:
    """A Windows voice speaks the language: its Language attribute ("410", "409;9", "809", or a tag like
    "it-IT") has the same primary language as the profile, whatever the country (en-US, en-GB...)."""
    p = profile(code)
    want = _primary(p.sapi_lcid)
    for part in str(attribute or "").lower().split(";"):
        part = part.strip()
        if part and (_primary(part) == want or part.split("-")[0] == p.code):
            return True
    return False
