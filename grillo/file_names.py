# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""File names said well: "IMG_20240312_154502.jpg" becomes, in Italian, "i emme gi 12 marzo 2024 ore 15 e 45 e 2
punto gei peg" (letter names, date, time, "dot" and the extension spelled out).

Windows voices have their own text normalization; Piper does not, and a file name reaches it
as a single unpronounceable word. Here it is split before being passed to the voice.

Only what looks like a file name is touched: a word that ends with a known extension
(".pdf") or has an underscore. Also the dates written 2024-03-12, frequent in names with
spaces ("Screenshot 2024-03-12 alle 10.15.22.png"). The rest of the sentence stays as it is. Inside the name:
- it is split on hyphens, underscores and dots, between lowercase and uppercase ("relazioneFinale") and
  between letters and digits ("foto3");
- dates (20240312, 2024-03-12, 12-03-2024, 12_03_24), with the time if it follows, are said as dates; with dots and
  a year of two digits not after a word such as "alle" or a date, where 21.01.16 is a time;
- "v2" and "v1.0.3" become "version"; without the "v" three or more numbers with dots (Setup-0.2.19) keep "dot";
- long numbers or ones with leading zeros are said digit by digit, "0" and "02" in words: some Windows voices take
  "0 2" for a date ("zero febbraio");
- acronyms (IMG, CV, HTML) and words without vowels (bkp) are said letter by letter;
- the extension, even a double one (".tar.gz"), is said after "dot".
"""

import datetime
import re

from .languages import FileNameWords, profile
from .versions import words as version_words

# The words that depend on the language (extensions, letter names, months, "dot", "version", the time)
# are in the language profile (grillo/languages): only the way of splitting a name stays here.

# A word with dots or hyphens in the middle, but not at the end: "IMG_0001.png." stops before the last dot.
_WORD = re.compile(r"[\w\-]+(?:\.[\w\-]+)*")

_DATA_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")

# The pieces inside a name, in the order they are tried.
_PIECES = re.compile(r"""
    (?<!\d)(?P<anno>\d{4})[-_.]?(?P<mese>\d{2})[-_.]?(?P<giorno>\d{2})
        (?:[-_.\sT]?(?P<ora>\d{2})[-_.:]?(?P<min>\d{2})(?:[-_.:]?(?P<sec>\d{2}))?)?(?!\d)
  | (?<!\d)(?P<g>\d{1,2})[-_.](?P<m>\d{1,2})[-_.](?P<a>\d{4})(?!\d)
  | (?<!\d)(?<!\d[-_.])(?P<g2>\d{2})(?P<sep>[-_.])(?P<m2>\d{2})(?P=sep)(?P<a2>\d{2})(?!\d|[-_.]\d)
  | (?<![^\W_])[vV](?P<versione>\d+(?:\.\d+)*)(?!\d)
  | (?<!\d)(?<!\d\.)(?P<puntata>[0-9]+(?:\.[0-9]+){2,})(?!\d)
  | (?P<lettere>[^\W\d_]+)
  | (?P<cifre>\d+)
""", re.X)


def _syllable(word: str, w: FileNameWords) -> str:
    return " ".join(w.letters.get(c, c) for c in word.lower())


def _pronounceable(acronym: str, w: FileNameWords) -> bool:
    """A short acronym that can be said as a word: it ends in a vowel and has no two consonants in a row (IVA)."""
    s = acronym.lower()
    return s[-1] in w.vowels and not any(a not in w.vowels and b not in w.vowels for a, b in zip(s, s[1:]))


def _split_capitals(word: str) -> list[str]:
    """"relazioneFinale" -> relazione, Finale; "HTMLParser" -> HTML, Parser."""
    chunks, begin = [], 0
    for i in range(1, len(word)):
        before, c = word[i - 1], word[i]
        after = word[i + 1] if i + 1 < len(word) else ""
        if (before.islower() and c.isupper()) or (before.isupper() and c.isupper() and after.islower()):
            chunks.append(word[begin:i])
            begin = i
    return chunks + [word[begin:]]


def _word(p: str, w: FileNameWords, shouted: bool = False) -> str:
    """shouted: the whole name is in capitals (HKEY_CLASSES_ROOT): there capitals do not make an acronym, and
    only what has no vowels is spelled."""
    if not w.vowels & set(p.lower()) or (p.isupper() and len(p) <= 4 and not shouted and not _pronounceable(p, w)):
        return _syllable(p, w)
    return p


def _shouted(name: str) -> bool:
    """A name in capitals made of words (HKEY_LOCAL_MACHINE, MAX_FILE_SIZE): at least two pieces of letters, one of
    them of four letters or more. "DSC_0042" or "ABC_DEF" stay acronyms."""
    pieces = re.findall(r"[^\W\d_]+", name)
    return len(pieces) >= 2 and not any(c.islower() for c in name) and any(len(p) >= 4 for p in pieces)


def _spoken_number(digits: str, w: FileNameWords) -> str:
    if digits == "0" or (len(digits) == 2 and digits[0] == "0"):
        return " ".join(w.digits[int(d)] for d in digits)
    if len(digits) > 4 or (len(digits) > 1 and digits[0] == "0"):
        return " ".join(digits)
    return digits


def _data(year: str, month: str, day: str, w: FileNameWords) -> str | None:
    try:
        d = datetime.date(int(year), int(month), int(day))
    except ValueError:
        return None
    return w.date.format(day=d.day, month=w.months[d.month - 1], year=d.year) if 1900 <= d.year <= 2099 else None


def _short_date(day: str, month: str, year: str, w: FileNameWords) -> str | None:
    """12_03_24: the year is said as it is written, as in dates.py."""
    try:
        d = datetime.date(2000 + int(year), int(month), int(day))
    except ValueError:
        return None
    return w.date.format(day=d.day, month=w.months[d.month - 1], year=year)


def _hour(hour: str, minutes: str, seconds: str | None, w: FileNameWords) -> str | None:
    h, m, s = int(hour), int(minutes), int(seconds or 0)
    if h > 23 or m > 59 or s > 59:
        return None
    return w.time.format(hour=h, minute=m) + (w.seconds.format(second=s) if seconds else "")


def _simple(text: str, w: FileNameWords) -> list[str]:
    """Only letters and digits, without dates or versions: for the pieces that looked like dates and are not."""
    spoken = []
    for m in re.finditer(r"[^\W\d_]+|\d+", text):
        spoken += ([_spoken_number(m.group(), w)] if m.group()[0].isdigit()
                  else [_word(p, w) for p in _split_capitals(m.group())])
    return spoken


def _name(name: str, w: FileNameWords, after_time_word: bool = False) -> str:
    spoken, shouted = [], _shouted(name)
    for m in _PIECES.finditer(name):
        if m["anno"]:
            data = _data(m["anno"], m["mese"], m["giorno"], w)
            hour = _hour(m["ora"], m["min"], m["sec"], w) if data and m["ora"] else None
            if data and (hour or not m["ora"]):
                spoken += [data] + ([hour] if hour else [])
            else:
                spoken += _simple(m.group(), w)
        elif m["a"]:
            data = _data(m["a"], m["m"], m["g"], w)
            spoken += [data] if data else _simple(m.group(), w)
        elif m["a2"]:
            time = after_time_word and m["sep"] == "." and m.start() == 0
            data = None if time else _short_date(m["g2"], m["m2"], m["a2"], w)
            spoken += [data] if data else _simple(m.group(), w)
        elif m["versione"]:
            spoken.append(w.version.format(number=f" {w.dot} ".join(m["versione"].split("."))))
        elif m["puntata"]:
            spoken.append(version_words(m["puntata"], w.dot, w.digits[0]))
        elif m["lettere"]:
            spoken += [_word(p, w, shouted) for p in _split_capitals(m["lettere"])]
        else:
            spoken.append(_spoken_number(m["cifre"], w))
    return " ".join(spoken)


_DOTTED_TIME = re.compile(r"\d{2}\.\d{2}\.\d{2}(?!\d)")   # 21.01.16: a time or a date


def _after_time_word(before: str, time_words: tuple[str, ...]) -> bool:
    """before, the text just before a name, ends with a word that announces a time ("alle", "at") or with a date."""
    words = "|".join(map(re.escape, ("at", *time_words)))
    return bool(re.search(rf"(?:\b(?:{words})|\d{{4}}-\d{{2}}-\d{{2}})\s+$", before, re.I))


def _file(word: str, w: FileNameWords, after_time_word: bool = False) -> str:
    rest, extensions = word, []
    for _ in range(2):  # at most two: ".tar.gz", ".xml.p7m", ".jpg.exe"
        base, point, extension = rest.rpartition(".")
        if not point or not base or extension.lower() not in w.extensions:
            break
        rest, extensions = base, [w.extensions[extension.lower()]] + extensions
    if not extensions and "_" not in word:
        # it does not look like a file name; a date written 2024-03-12, often found in names with spaces, does
        return _name(word, w) if _DATA_ISO.fullmatch(word) and _data(*word.split("-"), w) else word
    return " ".join([_name(rest, w, after_time_word)] + [f"{w.dot} {e}" for e in extensions]).strip()


def normalize(text: str, language: str | None = None) -> str:
    """The text with the file names rewritten so that a voice says them well; the rest does not change. In
    Grillo's language, or in the one given ("it", "en")."""
    if "." not in text and "_" not in text:
        return text
    p = profile(language)
    w = p.file_names
    return _WORD.sub(lambda m: _file(m.group(), w, bool(_DOTTED_TIME.match(m.group()))
                                     and _after_time_word(text[max(0, m.start() - 20):m.start()], p.dates.time_words)), text)
