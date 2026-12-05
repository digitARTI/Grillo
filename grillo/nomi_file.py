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
_PAROLA = re.compile(r"[\w\-]+(?:\.[\w\-]+)*")

_DATA_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")

# I pezzi dentro un nome, nell'ordine in cui si provano.
_PEZZI = re.compile(r"""
    (?<!\d)(?P<anno>\d{4})[-_.]?(?P<mese>\d{2})[-_.]?(?P<giorno>\d{2})
        (?:[-_.\sT]?(?P<ora>\d{2})[-_.:]?(?P<min>\d{2})(?:[-_.:]?(?P<sec>\d{2}))?)?(?!\d)
  | (?<!\d)(?P<g>\d{1,2})[-_.](?P<m>\d{1,2})[-_.](?P<a>\d{4})(?!\d)
  | (?<![^\W_])[vV](?P<versione>\d+(?:\.\d+)*)(?!\d)
  | (?P<lettere>[^\W\d_]+)
  | (?P<cifre>\d+)
""", re.X)


def _sillaba(parola: str, w: FileNameWords) -> str:
    return " ".join(w.letters.get(c, c) for c in parola.lower())


def _pronunciabile(sigla: str, w: FileNameWords) -> bool:
    """Una sigla corta che si può dire come parola: finisce in vocale e non ha due consonanti di fila (IVA)."""
    s = sigla.lower()
    return s[-1] in w.vowels and not any(a not in w.vowels and b not in w.vowels for a, b in zip(s, s[1:]))


def _spezza_maiuscole(parola: str) -> list[str]:
    """«relazioneFinale» -> relazione, Finale; «HTMLParser» -> HTML, Parser."""
    pezzi, inizio = [], 0
    for i in range(1, len(parola)):
        prima, c = parola[i - 1], parola[i]
        dopo = parola[i + 1] if i + 1 < len(parola) else ""
        if (prima.islower() and c.isupper()) or (prima.isupper() and c.isupper() and dopo.islower()):
            pezzi.append(parola[inizio:i])
            inizio = i
    return pezzi + [parola[inizio:]]


def _parola(p: str, w: FileNameWords) -> str:
    if not set(w.vowels) & set(p.lower()) or (p.isupper() and len(p) <= 4 and not _pronunciabile(p, w)):
        return _sillaba(p, w)
    return p


def _numero(cifre: str) -> str:
    if len(cifre) > 4 or (len(cifre) > 1 and cifre[0] == "0"):
        return " ".join(cifre)
    return cifre


def _data(anno: str, mese: str, giorno: str, w: FileNameWords) -> str | None:
    try:
        d = datetime.date(int(anno), int(mese), int(giorno))
    except ValueError:
        return None
    return w.date.format(day=d.day, month=w.months[d.month - 1], year=d.year) if 1900 <= d.year <= 2099 else None


def _ora(ora: str, minuti: str, secondi: str | None, w: FileNameWords) -> str | None:
    h, m, s = int(ora), int(minuti), int(secondi or 0)
    if h > 23 or m > 59 or s > 59:
        return None
    return w.time.format(hour=h, minute=m) + (w.seconds.format(second=s) if secondi else "")


def _semplice(testo: str, w: FileNameWords) -> list[str]:
    """Solo lettere e cifre, senza date né versioni: per i pezzi che sembravano date e non lo sono."""
    detto = []
    for m in re.finditer(r"[^\W\d_]+|\d+", testo):
        detto += ([_numero(m.group())] if m.group()[0].isdigit()
                  else [_parola(p, w) for p in _spezza_maiuscole(m.group())])
    return detto


def _nome(nome: str, w: FileNameWords) -> str:
    detto = []
    for m in _PEZZI.finditer(nome):
        if m["anno"]:
            data = _data(m["anno"], m["mese"], m["giorno"], w)
            ora = _ora(m["ora"], m["min"], m["sec"], w) if data and m["ora"] else None
            if data and (ora or not m["ora"]):
                detto += [data] + ([ora] if ora else [])
            else:
                detto += _semplice(m.group(), w)
        elif m["a"]:
            data = _data(m["a"], m["m"], m["g"], w)
            detto += [data] if data else _semplice(m.group())
        elif m["versione"]:
            detto.append(w.version.format(number=f" {w.dot} ".join(m["versione"].split("."))))
        elif m["lettere"]:
            detto += [_parola(p, w) for p in _spezza_maiuscole(m["lettere"])]
        else:
            detto.append(_numero(m["cifre"]))
    return " ".join(detto)


def _file(parola: str, w: FileNameWords) -> str:
    resto, estensioni = parola, []
    for _ in range(2):  # al massimo due: «.tar.gz», «.xml.p7m», «.jpg.exe»
        base, punto, est = resto.rpartition(".")
        if not punto or not base or est.lower() not in w.extensions:
            break
        resto, estensioni = base, [w.extensions[est.lower()]] + estensioni
    if not estensioni and "_" not in parola:
        # non sembra un nome di file; una data scritta 2024-03-12, che c'è spesso nei nomi con spazi, sì
        return _nome(parola, w) if _DATA_ISO.fullmatch(parola) and _data(*parola.split("-"), w) else parola
    return " ".join([_nome(resto, w)] + [f"{w.dot} {e}" for e in estensioni]).strip()


def normalizza(testo: str, lingua: str | None = None) -> str:
    """Il testo con i nomi di file riscritti perché una voce li dica bene; il resto non cambia. Nella
    lingua di Grillo, o in quella data («it», «en»)."""
    if "." not in testo and "_" not in testo:
        return testo
    w = profile(lingua).file_names
    return _PAROLA.sub(lambda m: _file(m.group(), w), testo)
