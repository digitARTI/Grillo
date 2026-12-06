# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Dizionario di pronuncia: le parole che la voce sbaglia e come dirle (fase 5 del piano).

Sta in dictionary.json accanto alle impostazioni dell'utente, come elenco di voci:
    [{"written": "ACME", "spoken": "a ci emme e", "match_case": false}, ...]
«match_case» vero: la parola si sostituisce solo scritta esattamente così (utile per le sigle che
sono anche parole). Vale per la voce del lettore e per quella dell'assistente.

Sotto quello dell'utente c'è un elenco integrato, risorse/pronuncia_inglese.json, nello stesso formato:
le parole inglesi più comuni nei programmi, riscritte perché una voce italiana le dica bene. Una parola
dell'utente vince sempre su quella integrata; l'elenco si spegne con reader.english_words, e non vale
quando Grillo parla inglese (respell_english_words del profilo della lingua).
Prima delle parole, i nomi di file si spezzano perché la voce li dica bene (vedi nomi_file).
Il testo di un campo o di un documento si legge senza l'elenco integrato e senza toccare i nomi di file
(vedi Voce.di, scritto=True).
"""

import json
import logging
import os
import re
from pathlib import Path

from . import migrate, settings
from .i18n import _
from .languages import profile
from .file_names import normalize as _file_names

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
    return _read(f, "Dizionario di pronuncia") if f else []


def read_built_in(f: Path | None = None) -> list[dict]:
    """Le parole dell'elenco integrato. Se il file manca o è rotto si parla lo stesso, senza."""
    f = f or BUILT_IN
    if not f.exists():
        log.warning("Built-in pronunciation list not found (%s): going without it", f)
        return []
    return _read(f, "Elenco integrato di pronuncia")


def merge(integrate: list[dict], user: list[dict]) -> list[dict]:
    """Le voci integrate che l'utente non ha ridefinito, poi le sue: a parità di parola vince lui."""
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
    """Le voci pronte per sostituire: prima quelle da scrivere esattamente così, poi le altre."""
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
    """pronuncia(testo) -> testo con le parole del dizionario sostituite. Si ricarica quando cambia."""

    def __init__(self, voices: list[dict] | None = None, integrate: list[dict] | None = None):
        self.load(voices, integrate)

    def load(self, voices: list[dict] | None = None, integrate: list[dict] | None = None) -> None:
        """Senza argomenti legge dal disco il dizionario dell'utente e, se è acceso, l'elenco integrato.
        Con le voci date usa quelle (e le integrate date, se ci sono) senza toccare il disco."""
        if voices is None:
            voices = read_voices()
            # L'elenco integrato riscrive le parole inglesi per una voce italiana: solo nelle lingue che lo
            # vogliono (grillo/languages), mai in inglese.
            integrate = (read_built_in() if settings.read("reader.english_words")
                         and profile().respell_english_words else [])
        # insieme, in un colpo solo: chi parla intanto vede o le regole di prima o quelle nuove
        self._all, self._own = _rules(merge(integrate or [], voices)), _rules(voices)

    def __call__(self, text: str, integrate: bool = True) -> str:
        """integrate=False: solo il dizionario dell'utente. Serve per il testo di un campo o di un
        documento, dove una parola inglese riscritta nasconderebbe quello che c'è scritto davvero.
        Con integrate anche i nomi di file si spezzano in parole (nomi_file), prima del dizionario."""
        if not integrate:
            return _apply(self._own, text)
        return _apply(self._all, _file_names(text))
