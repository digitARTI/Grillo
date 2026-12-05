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

# Estensioni comuni e come dirle. Solo dopo un punto: molte sono anche parole («app», «log», «go»).
# «com» manca apposta, perché è la fine degli indirizzi web.
ESTENSIONI = {
    # documenti
    "pdf": "pi di effe", "doc": "doc", "docx": "doc ics", "dot": "dot", "dotx": "dot ics",
    "odt": "o di ti", "ods": "o di esse", "odp": "o di pi", "odg": "o di gi", "rtf": "erre ti effe",
    "txt": "ti ics ti", "md": "emme di", "epub": "i pab", "mobi": "mobi", "pages": "peigis",
    "xls": "ics elle esse", "xlsx": "ics elle esse ics", "xlsm": "ics elle esse emme", "csv": "ci esse vu",
    "ppt": "pi pi ti", "pptx": "pi pi ti ics", "pps": "pi pi esse", "ppsx": "pi pi esse ics",
    "p7m": "pi sette emme", "p7s": "pi sette esse", "xml": "ics emme elle", "json": "geison",
    "yaml": "iamel", "yml": "iamel", "toml": "tomel", "ini": "ini", "cfg": "config", "conf": "conf",
    "log": "log", "srt": "esse erre ti",
    # posta e contatti
    "eml": "e emme elle", "msg": "emme esse gi", "pst": "pi esse ti", "ics": "i ci esse",
    "vcf": "vu ci effe",
    # immagini
    "jpg": "gei peg", "jpeg": "gei peg", "png": "pi enne gi", "gif": "gif", "bmp": "bi emme pi",
    "tif": "tiff", "tiff": "tiff", "svg": "esse vu gi", "webp": "web pi", "heic": "eic",
    "ico": "icona", "psd": "pi esse di", "raw": "rou", "dng": "di enne gi",
    # audio e video
    "mp3": "emme pi tre", "mp4": "emme pi quattro", "m4a": "emme quattro a", "wav": "uav",
    "flac": "flac", "ogg": "ogg", "aac": "a a ci", "wma": "vu emme a", "opus": "opus",
    "avi": "avi", "mkv": "emme cappa vu", "mov": "mov", "wmv": "vu emme vu", "webm": "web emme",
    "m4v": "emme quattro vu",
    # archivi e immagini disco
    "zip": "zip", "rar": "rar", "7z": "sette zeta", "tar": "tar", "gz": "gi zeta", "tgz": "ti gi zeta",
    "bz2": "bi zeta due", "xz": "ics zeta", "iso": "iso", "img": "i emme gi", "dmg": "di emme gi",
    "cab": "cab",
    # programmi e sistema
    "exe": "e ics e", "msi": "emme esse i", "msix": "emme esse i ics", "appx": "app ics",
    "dll": "di elle elle", "sys": "sis", "bat": "bat", "cmd": "ci emme di", "ps1": "pi esse uno",
    "vbs": "vu bi esse", "reg": "reg", "lnk": "collegamento", "url": "u erre elle", "apk": "a pi cappa",
    "jar": "giar", "deb": "deb", "rpm": "erre pi emme", "bak": "bak", "tmp": "temp", "old": "old",
    # codice
    "py": "pai", "pyw": "pai vu", "ipynb": "i pai enne bi", "js": "gei esse", "mjs": "emme gei esse",
    "ts": "ti esse", "tsx": "ti esse ics", "jsx": "gei esse ics", "html": "acca ti emme elle",
    "htm": "acca ti emme", "css": "ci esse esse", "php": "pi acca pi", "java": "giava",
    "class": "class", "c": "ci", "h": "acca", "cpp": "ci pi pi", "hpp": "acca pi pi", "cs": "ci esse",
    "rs": "erre esse", "rb": "erre bi", "sh": "esse acca", "lua": "lua", "sql": "esse cu elle",
    "db": "di bi", "sqlite": "esse cu lait", "mdb": "emme di bi", "accdb": "a ci ci di bi",
    "onnx": "o enne enne ics",
    # caratteri
    "ttf": "ti ti effe", "otf": "o ti effe", "woff": "uof", "woff2": "uof due",
}

_LETTERE = {
    "a": "a", "b": "bi", "c": "ci", "d": "di", "e": "e", "f": "effe", "g": "gi", "h": "acca", "i": "i",
    "j": "i lunga", "k": "cappa", "l": "elle", "m": "emme", "n": "enne", "o": "o", "p": "pi", "q": "cu",
    "r": "erre", "s": "esse", "t": "ti", "u": "u", "v": "vu", "w": "doppia vu", "x": "ics", "y": "ipsilon",
    "z": "zeta",
}
_VOCALI = set("aeiouyàèéìíòóùú")
_MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre",
         "ottobre", "novembre", "dicembre")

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


def _sillaba(parola: str) -> str:
    return " ".join(_LETTERE.get(c, c) for c in parola.lower())


def _pronunciabile(sigla: str) -> bool:
    """Una sigla corta che si può dire come parola: finisce in vocale e non ha due consonanti di fila (IVA)."""
    s = sigla.lower()
    return s[-1] in _VOCALI and not any(a not in _VOCALI and b not in _VOCALI for a, b in zip(s, s[1:]))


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


def _parola(p: str) -> str:
    if not _VOCALI & set(p.lower()) or (p.isupper() and len(p) <= 4 and not _pronunciabile(p)):
        return _sillaba(p)
    return p


def _numero(cifre: str) -> str:
    if len(cifre) > 4 or (len(cifre) > 1 and cifre[0] == "0"):
        return " ".join(cifre)
    return cifre


def _data(anno: str, mese: str, giorno: str) -> str | None:
    try:
        d = datetime.date(int(anno), int(mese), int(giorno))
    except ValueError:
        return None
    return f"{d.day} {_MESI[d.month - 1]} {d.year}" if 1900 <= d.year <= 2099 else None


def _ora(ora: str, minuti: str, secondi: str | None) -> str | None:
    h, m, s = int(ora), int(minuti), int(secondi or 0)
    if h > 23 or m > 59 or s > 59:
        return None
    return f"ore {h} e {m}" + (f" e {s}" if secondi else "")


def _semplice(testo: str) -> list[str]:
    """Solo lettere e cifre, senza date né versioni: per i pezzi che sembravano date e non lo sono."""
    detto = []
    for m in re.finditer(r"[^\W\d_]+|\d+", testo):
        detto += ([_numero(m.group())] if m.group()[0].isdigit()
                  else [_parola(p) for p in _spezza_maiuscole(m.group())])
    return detto


def _nome(nome: str) -> str:
    detto = []
    for m in _PEZZI.finditer(nome):
        if m["anno"]:
            data = _data(m["anno"], m["mese"], m["giorno"])
            ora = _ora(m["ora"], m["min"], m["sec"]) if data and m["ora"] else None
            if data and (ora or not m["ora"]):
                detto += [data] + ([ora] if ora else [])
            else:
                detto += _semplice(m.group())
        elif m["a"]:
            data = _data(m["a"], m["m"], m["g"])
            detto += [data] if data else _semplice(m.group())
        elif m["versione"]:
            detto.append("versione " + " punto ".join(m["versione"].split(".")))
        elif m["lettere"]:
            detto += [_parola(p) for p in _spezza_maiuscole(m["lettere"])]
        else:
            detto.append(_numero(m["cifre"]))
    return " ".join(detto)


def _file(parola: str) -> str:
    resto, estensioni = parola, []
    for _ in range(2):  # al massimo due: «.tar.gz», «.xml.p7m», «.jpg.exe»
        base, punto, est = resto.rpartition(".")
        if not punto or not base or est.lower() not in ESTENSIONI:
            break
        resto, estensioni = base, [ESTENSIONI[est.lower()]] + estensioni
    if not estensioni and "_" not in parola:
        # non sembra un nome di file; una data scritta 2024-03-12, che c'è spesso nei nomi con spazi, sì
        return _nome(parola) if _DATA_ISO.fullmatch(parola) and _data(*parola.split("-")) else parola
    return " ".join([_nome(resto)] + ["punto " + e for e in estensioni]).strip()


def normalizza(testo: str) -> str:
    """Il testo con i nomi di file riscritti perché una voce li dica bene; il resto non cambia."""
    if "." not in testo and "_" not in testo:
        return testo
    return _PAROLA.sub(lambda m: _file(m.group()), testo)
