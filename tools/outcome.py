# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The outcome of a test: written by the tool on Windows, judged by the Mac.

Standard library only. A step is {"nome": str, "ok": bool, "detto": str}.
"""

import argparse

from cliflags import add_flag
import json
import os
import tempfile
from pathlib import Path


def remove_old(arguments: list[str]) -> None:
    """Removes the file given by --outcome. Every test calls it before everything else.

    If it then breaks without writing anything (even already at the imports), the outcome of an earlier round
    does not stay there looking like the current one.
    """
    parser = argparse.ArgumentParser(add_help=False)
    add_flag(parser, "--outcome", "--esito", dest='outcome')
    path = parser.parse_known_args(arguments)[0].outcome
    if path is not None:
        Path(path).unlink(missing_ok=True)


def reason(exception: BaseException) -> str:
    """The «errore» (error) text for a test that ended early: the sys.exit message, or the exception."""
    if isinstance(exception, SystemExit) and isinstance(exception.code, str):
        return exception.code
    return repr(exception)


def unique_names(steps: list[dict]) -> list[dict]:
    """Copies of the steps with all-different names: «nome», «nome (2)»… in the order they appear.

    Every test goes through here before write: the judgment rejects an outcome with repeated names.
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
    """Writes the outcome (if there is a path) and returns the test's exit code.

    0 only if there is no error, there is at least one step and every step has "ok" equal to True.
    """
    if path is not None:
        # with ASCII characters only, even a broken text read from the screen can be written
        text = json.dumps({"prova": trial, "errore": error, "passi": steps}, indent=2)
        _replace(Path(path), text)
    succeeded = error is None and bool(steps) and all(p.get("ok") is True for p in steps)
    return 0 if succeeded else 1


def _replace(destination: Path, text: str) -> None:
    """Writes to a temporary file and then renames it: the outcome is there whole or not at all."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=destination.parent, suffix=".tmp")
    temporary = Path(name)
    try:
        with open(descriptor, "w", encoding="ascii") as file:
            file.write(text)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
