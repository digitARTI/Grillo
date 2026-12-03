# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""L'esito di una prova: lo scrive lo strumento su Windows, lo giudica il Mac.

Solo libreria standard. Un passo è {"nome": str, "ok": bool, "detto": str}.
"""

import argparse
import json
import os
import tempfile
from pathlib import Path


def togli_vecchio(argomenti: list[str]) -> None:
    """Toglie il file indicato da --esito. Ogni prova lo chiama prima di tutto il resto.

    Se poi si rompe senza scrivere niente (anche già agli import), l'esito di un giro di prima
    non resta lì a sembrare quello di adesso.
    """
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--esito")
    percorso = parser.parse_known_args(argomenti)[0].esito
    if percorso is not None:
        Path(percorso).unlink(missing_ok=True)


def motivo(eccezione: BaseException) -> str:
    """Il testo di «errore» per una prova finita prima: il messaggio di sys.exit, o l'eccezione."""
    if isinstance(eccezione, SystemExit) and isinstance(eccezione.code, str):
        return eccezione.code
    return repr(eccezione)


def nomi_unici(passi: list[dict]) -> list[dict]:
    """Copie dei passi con nomi tutti diversi: «nome», «nome (2)»… nell'ordine in cui compaiono.

    Ogni prova passa di qui prima di scrivi: il giudizio rifiuta un esito con nomi ripetuti.
    """
    usati: set[str] = set()
    unici = []
    for passo in passi:
        nome, numero = passo["nome"], 1
        while nome in usati:
            numero += 1
            nome = f"{passo['nome']} ({numero})"
        usati.add(nome)
        unici.append({**passo, "nome": nome})
    return unici


def scrivi(percorso: str | None, prova: str, passi: list[dict], errore: str | None = None) -> int:
    """Scrive l'esito (se c'è un percorso) e ritorna il codice di uscita della prova.

    0 solo se non c'è un errore, c'è almeno un passo e ogni passo ha "ok" uguale a True.
    """
    if percorso is not None:
        # con i soli caratteri ASCII anche un testo rotto letto dallo schermo si può scrivere
        testo = json.dumps({"prova": prova, "errore": errore, "passi": passi}, indent=2)
        _sostituisci(Path(percorso), testo)
    riuscita = errore is None and bool(passi) and all(p.get("ok") is True for p in passi)
    return 0 if riuscita else 1


def _sostituisci(destinazione: Path, testo: str) -> None:
    """Scrive su un file temporaneo e poi lo rinomina: l'esito c'è intero o non c'è."""
    destinazione.parent.mkdir(parents=True, exist_ok=True)
    descrittore, nome = tempfile.mkstemp(dir=destinazione.parent, suffix=".tmp")
    temporaneo = Path(nome)
    try:
        with open(descrittore, "w", encoding="ascii") as file:
            file.write(testo)
        os.replace(temporaneo, destinazione)
    finally:
        temporaneo.unlink(missing_ok=True)
