# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Nomi di file detti bene: «IMG_20240312_154502.jpg» diventa «i emme gi 12 marzo 2024 ore 15 e 45 e 2
punto gei peg».

Le voci di Windows hanno una loro normalizzazione del testo; Piper no, e un nome di file gli arriva
come un'unica parola impronunciabile. Qui si spezza prima di passarlo alla voce.

Si tocca solo quello che sembra un nome di file: una parola che finisce con un'estensione nota
(«.pdf») o che ha un trattino basso. In più le date scritte 2024-03-12, frequenti nei nomi con gli
spazi («Screenshot 2024-03-12 alle 10.15.22.png»). Il resto della frase resta com'è. Dentro il nome:
- si divide su trattini, trattini bassi e punti, tra minuscole e maiuscole («relazioneFinale») e
  tra lettere e cifre («foto3»);
- le date (20240312, 2024-03-12, 12-03-2024), con l'orario se segue, si dicono come date;
- «v2» e «v1.0.3» diventano «versione»;
- i numeri lunghi o con zeri davanti si dicono cifra per cifra;
- le sigle (IMG, CV, HTML) e le parole senza vocali (bkp) si dicono lettera per lettera;
- l'estensione, anche doppia («.tar.gz»), si dice dopo «punto».
"""

import datetime
import re

from .languages import FileNameWords, profile

# Le parole che dipendono dalla lingua (estensioni, nomi delle lettere, mesi, «punto», «versione», l'ora)
# stanno nel profilo della lingua (grillo/languages): qui resta solo il modo di spezzare un nome.

# Una parola con punti o trattini in mezzo, ma non alla fine: «IMG_0001.png.» si ferma prima dell'ultimo punto.
_WORD = re.compile(r"[\w\-]+(?:\.[\w\-]+)*")

_DATA_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")

# I pezzi dentro un nome, nell'ordine in cui si provano.
_PIECES = re.compile(r"""
    (?<!\d)(?P<anno>\d{4})[-_.]?(?P<mese>\d{2})[-_.]?(?P<giorno>\d{2})
        (?:[-_.\sT]?(?P<ora>\d{2})[-_.:]?(?P<min>\d{2})(?:[-_.:]?(?P<sec>\d{2}))?)?(?!\d)
  | (?<!\d)(?P<g>\d{1,2})[-_.](?P<m>\d{1,2})[-_.](?P<a>\d{4})(?!\d)
  | (?<![^\W_])[vV](?P<versione>\d+(?:\.\d+)*)(?!\d)
  | (?P<lettere>[^\W\d_]+)
  | (?P<cifre>\d+)
""", re.X)


def _syllable(word: str, w: FileNameWords) -> str:
    return " ".join(w.letters.get(c, c) for c in word.lower())


def _pronounceable(acronym: str, w: FileNameWords) -> bool:
    """Una sigla corta che si può dire come parola: finisce in vocale e non ha due consonanti di fila (IVA)."""
    s = acronym.lower()
    return s[-1] in w.vowels and not any(a not in w.vowels and b not in w.vowels for a, b in zip(s, s[1:]))


def _split_capitals(word: str) -> list[str]:
    """«relazioneFinale» -> relazione, Finale; «HTMLParser» -> HTML, Parser."""
    chunks, begin = [], 0
    for i in range(1, len(word)):
        before, c = word[i - 1], word[i]
        after = word[i + 1] if i + 1 < len(word) else ""
        if (before.islower() and c.isupper()) or (before.isupper() and c.isupper() and after.islower()):
            chunks.append(word[begin:i])
            begin = i
    return chunks + [word[begin:]]


def _word(p: str, w: FileNameWords) -> str:
    if not w.vowels & set(p.lower()) or (p.isupper() and len(p) <= 4 and not _pronounceable(p, w)):
        return _syllable(p, w)
    return p


def _spoken_number(digits: str) -> str:
    if len(digits) > 4 or (len(digits) > 1 and digits[0] == "0"):
        return " ".join(digits)
    return digits


def _data(year: str, month: str, day: str, w: FileNameWords) -> str | None:
    try:
        d = datetime.date(int(year), int(month), int(day))
    except ValueError:
        return None
    return w.date.format(day=d.day, month=w.months[d.month - 1], year=d.year) if 1900 <= d.year <= 2099 else None


def _hour(hour: str, minutes: str, seconds: str | None, w: FileNameWords) -> str | None:
    h, m, s = int(hour), int(minutes), int(seconds or 0)
    if h > 23 or m > 59 or s > 59:
        return None
    return w.time.format(hour=h, minute=m) + (w.seconds.format(second=s) if seconds else "")


def _simple(text: str, w: FileNameWords) -> list[str]:
    """Solo lettere e cifre, senza date né versioni: per i pezzi che sembravano date e non lo sono."""
    spoken = []
    for m in re.finditer(r"[^\W\d_]+|\d+", text):
        spoken += ([_spoken_number(m.group())] if m.group()[0].isdigit()
                  else [_word(p, w) for p in _split_capitals(m.group())])
    return spoken


def _name(name: str, w: FileNameWords) -> str:
    spoken = []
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
        elif m["versione"]:
            spoken.append(w.version.format(number=f" {w.dot} ".join(m["versione"].split("."))))
        elif m["lettere"]:
            spoken += [_word(p, w) for p in _split_capitals(m["lettere"])]
        else:
            spoken.append(_spoken_number(m["cifre"]))
    return " ".join(spoken)


def _file(word: str, w: FileNameWords) -> str:
    rest, extensions = word, []
    for _ in range(2):  # al massimo due: «.tar.gz», «.xml.p7m», «.jpg.exe»
        base, point, extension = rest.rpartition(".")
        if not point or not base or extension.lower() not in w.extensions:
            break
        rest, extensions = base, [w.extensions[extension.lower()]] + extensions
    if not extensions and "_" not in word:
        # non sembra un nome di file; una data scritta 2024-03-12, che c'è spesso nei nomi con spazi, sì
        return _name(word, w) if _DATA_ISO.fullmatch(word) and _data(*word.split("-"), w) else word
    return " ".join([_name(rest, w)] + [f"{w.dot} {e}" for e in extensions]).strip()


def normalize(text: str, language: str | None = None) -> str:
    """Il testo con i nomi di file riscritti perché una voce li dica bene; il resto non cambia. Nella
    lingua di Grillo, o in quella data («it», «en»)."""
    if "." not in text and "_" not in text:
        return text
    w = profile(language).file_names
    return _WORD.sub(lambda m: _file(m.group(), w), text)
