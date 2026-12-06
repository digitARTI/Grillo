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


def remove_old(arguments: list[str]) -> None:
    """Toglie il file indicato da --esito. Ogni prova lo chiama prima di tutto il resto.

    Se poi si rompe senza scrivere niente (anche già agli import), l'esito di un giro di prima
    non resta lì a sembrare quello di adesso.
    """
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--esito", dest='outcome')
    path = parser.parse_known_args(arguments)[0].outcome
    if path is not None:
        Path(path).unlink(missing_ok=True)


def reason(exception: BaseException) -> str:
    """Il testo di «errore» per una prova finita prima: il messaggio di sys.exit, o l'eccezione."""
    if isinstance(exception, SystemExit) and isinstance(exception.code, str):
        return exception.code
    return repr(exception)


def unique_names(steps: list[dict]) -> list[dict]:
    """Copie dei passi con nomi tutti diversi: «nome», «nome (2)»… nell'ordine in cui compaiono.

    Ogni prova passa di qui prima di scrivi: il giudizio rifiuta un esito con nomi ripetuti.
    """
    used: set[str] = set()
    unique = []
    for step in steps:
        name, number = step["nome"], 1
        while name in used:
            number += 1
            name = f"{step['nome']} ({number})"
        used.add(name)
        unique.append({**step, "nome": name})
    return unique


def write(path: str | None, trial: str, steps: list[dict], error: str | None = None) -> int:
    """Scrive l'esito (se c'è un percorso) e ritorna il codice di uscita della prova.

    0 solo se non c'è un errore, c'è almeno un passo e ogni passo ha "ok" uguale a True.
    """
    if path is not None:
        # con i soli caratteri ASCII anche un testo rotto letto dallo schermo si può scrivere
        text = json.dumps({"prova": trial, "errore": error, "passi": steps}, indent=2)
        _replace(Path(path), text)
    succeeded = error is None and bool(steps) and all(p.get("ok") is True for p in steps)
    return 0 if succeeded else 1


def _replace(destination: Path, text: str) -> None:
    """Scrive su un file temporaneo e poi lo rinomina: l'esito c'è intero o non c'è."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=destination.parent, suffix=".tmp")
    temporary = Path(name)
    try:
        with open(descriptor, "w", encoding="ascii") as file:
            file.write(text)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
