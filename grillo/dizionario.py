# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Dizionario di pronuncia: le parole che la voce sbaglia e come dirle (fase 5 del piano).

Sta in dizionario.json accanto alle impostazioni dell'utente, come elenco di voci:
    [{"scritto": "ACME", "detto": "a ci emme e", "maiuscole": false}, ...]
«maiuscole» vero: la parola si sostituisce solo scritta esattamente così (utile per le sigle che
sono anche parole). Vale per la voce del lettore e per quella dell'assistente.
"""

import json
import logging
import os
import re
from pathlib import Path

from . import impostazioni

log = logging.getLogger("grillo.dizionario")


def file() -> Path | None:
    utente = impostazioni.IMPOSTAZIONI.file_utente
    return utente.parent / "dizionario.json" if utente else None


def leggi_voci(f: Path | None = None) -> list[dict]:
    f = f or file()
    if f is None:
        return []
    try:
        dati = json.loads(f.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        log.warning("Dizionario di pronuncia illeggibile (%s): lo ignoro", e)
        return []
    voci = []
    for v in dati if isinstance(dati, list) else []:
        if isinstance(v, dict) and str(v.get("scritto", "")).strip():
            voci.append({"scritto": str(v["scritto"]).strip(), "detto": str(v.get("detto", "")).strip(),
                         "maiuscole": bool(v.get("maiuscole"))})
    return voci


def salva_voci(voci: list[dict], f: Path | None = None) -> None:
    f = f or file()
    if f is None:
        raise RuntimeError("Nessun file dell'utente: il dizionario non si può salvare")
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(voci, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, f)


class Pronuncia:
    """pronuncia(testo) -> testo con le parole del dizionario sostituite. Si ricarica quando cambia."""

    def __init__(self, voci: list[dict] | None = None):
        self.carica(voci)

    def carica(self, voci: list[dict] | None = None) -> None:
        voci = leggi_voci() if voci is None else voci
        esatte = {v["scritto"]: v["detto"] for v in voci if v["maiuscole"]}
        libere = {v["scritto"].lower(): v["detto"] for v in voci if not v["maiuscole"]}
        self._esatte = self._libere = None
        if esatte:
            self._esatte = (re.compile(r"(?<!\w)(" + "|".join(map(re.escape, sorted(esatte, key=len, reverse=True)))
                                       + r")(?!\w)"), esatte)
        if libere:
            self._libere = (re.compile(r"(?<!\w)(" + "|".join(map(re.escape, sorted(libere, key=len, reverse=True)))
                                       + r")(?!\w)", re.I), libere)

    def __call__(self, testo: str) -> str:
        if self._esatte:
            regola, voci = self._esatte
            testo = regola.sub(lambda m: voci[m.group(1)], testo)
        if self._libere:
            regola, voci = self._libere
            testo = regola.sub(lambda m: voci[m.group(1).lower()], testo)
        return testo
