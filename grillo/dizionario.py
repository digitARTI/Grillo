# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Dizionario di pronuncia: le parole che la voce sbaglia e come dirle (fase 5 del piano).

Sta in dizionario.json accanto alle impostazioni dell'utente, come elenco di voci:
    [{"scritto": "ACME", "detto": "a ci emme e", "maiuscole": false}, ...]
«maiuscole» vero: la parola si sostituisce solo scritta esattamente così (utile per le sigle che
sono anche parole). Vale per la voce del lettore e per quella dell'assistente.

Sotto quello dell'utente c'è un elenco integrato, risorse/pronuncia_inglese.json, nello stesso formato:
le parole inglesi più comuni nei programmi, riscritte perché una voce italiana le dica bene. Una parola
dell'utente vince sempre su quella integrata; l'elenco si spegne con lettore.parole_inglesi, e non vale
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

from . import impostazioni
from .i18n import _
from .languages import profile
from .nomi_file import normalizza as _nomi_file

log = logging.getLogger("grillo.dizionario")

INTEGRATO = Path(__file__).parent / "risorse" / "pronuncia_inglese.json"


def file() -> Path | None:
    utente = impostazioni.IMPOSTAZIONI.file_utente
    return utente.parent / "dizionario.json" if utente else None


def _leggi(f: Path, cosa: str) -> list[dict]:
    try:
        dati = json.loads(f.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        log.warning("%s unreadable (%s): ignoring it", cosa, e)
        return []
    voci = []
    for v in dati if isinstance(dati, list) else []:
        if isinstance(v, dict) and str(v.get("scritto", "")).strip():
            voci.append({"scritto": str(v["scritto"]).strip(), "detto": str(v.get("detto", "")).strip(),
                         "maiuscole": bool(v.get("maiuscole"))})
    return voci


def leggi_voci(f: Path | None = None) -> list[dict]:
    f = f or file()
    return _leggi(f, "Dizionario di pronuncia") if f else []


def leggi_integrate(f: Path | None = None) -> list[dict]:
    """Le parole dell'elenco integrato. Se il file manca o è rotto si parla lo stesso, senza."""
    f = f or INTEGRATO
    if not f.exists():
        log.warning("Built-in pronunciation list not found (%s): going without it", f)
        return []
    return _leggi(f, "Elenco integrato di pronuncia")


def unisci(integrate: list[dict], utente: list[dict]) -> list[dict]:
    """Le voci integrate che l'utente non ha ridefinito, poi le sue: a parità di parola vince lui."""
    sue = {v["scritto"].casefold() for v in utente}
    return [v for v in integrate if v["scritto"].casefold() not in sue] + list(utente)


def salva_voci(voci: list[dict], f: Path | None = None) -> None:
    f = f or file()
    if f is None:
        raise RuntimeError(_("No user file: the dictionary cannot be saved"))
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(voci, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, f)


def _regole(voci: list[dict]) -> list[tuple]:
    """Le voci pronte per sostituire: prima quelle da scrivere esattamente così, poi le altre."""
    esatte = {v["scritto"]: v["detto"] for v in voci if v["maiuscole"]}
    libere = {v["scritto"].lower(): v["detto"] for v in voci if not v["maiuscole"]}
    regole = []
    for parole, opzioni, chiave in ((esatte, 0, str), (libere, re.I, str.lower)):
        if parole:
            regole.append((re.compile(r"(?<!\w)(" + "|".join(map(re.escape, sorted(parole, key=len, reverse=True)))
                                      + r")(?!\w)", opzioni), parole, chiave))
    return regole


def _applica(regole: list[tuple], testo: str) -> str:
    for regola, parole, chiave in regole:
        testo = regola.sub(lambda m: parole[chiave(m.group(1))], testo)
    return testo


class Pronuncia:
    """pronuncia(testo) -> testo con le parole del dizionario sostituite. Si ricarica quando cambia."""

    def __init__(self, voci: list[dict] | None = None, integrate: list[dict] | None = None):
        self.carica(voci, integrate)

    def carica(self, voci: list[dict] | None = None, integrate: list[dict] | None = None) -> None:
        """Senza argomenti legge dal disco il dizionario dell'utente e, se è acceso, l'elenco integrato.
        Con le voci date usa quelle (e le integrate date, se ci sono) senza toccare il disco."""
        if voci is None:
            voci = leggi_voci()
            # L'elenco integrato riscrive le parole inglesi per una voce italiana: solo nelle lingue che lo
            # vogliono (grillo/languages), mai in inglese.
            integrate = (leggi_integrate() if impostazioni.leggi("lettore.parole_inglesi")
                         and profile().respell_english_words else [])
        # insieme, in un colpo solo: chi parla intanto vede o le regole di prima o quelle nuove
        self._tutte, self._sue = _regole(unisci(integrate or [], voci)), _regole(voci)

    def __call__(self, testo: str, integrate: bool = True) -> str:
        """integrate=False: solo il dizionario dell'utente. Serve per il testo di un campo o di un
        documento, dove una parola inglese riscritta nasconderebbe quello che c'è scritto davvero.
        Con integrate anche i nomi di file si spezzano in parole (nomi_file), prima del dizionario."""
        if not integrate:
            return _applica(self._sue, testo)
        return _applica(self._tutte, _nomi_file(testo))
