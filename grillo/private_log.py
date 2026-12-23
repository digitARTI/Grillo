# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What the logs say of the user's texts: what was said, typed, read on the screen or answered. Normally only how long
they are: the logs are files that get attached to a report. security.log_texts writes them whole, to look for a fault."""

import logging
import sys
import time
import traceback
from typing import Any

from .settings import read


def said(text: Any, most: int = 200) -> str:
    """A text (or a list, or the arguments of a tool) for a log line: its length, or itself, at most `most` characters,
    if the user has turned security.log_texts on. The numbers of a tool's arguments are always written."""
    if read("security.log_texts"):
        whole = ", ".join(map(str, text)) if isinstance(text, (list, tuple)) else str(text)
        return whole[:most]
    if isinstance(text, dict):
        return "{" + ", ".join(f"{k}: {v if isinstance(v, (bool, int, float)) else said(v)}" for k, v in text.items()) + "}"
    if isinstance(text, (list, tuple)):
        return f"<{len(text)} texts, {sum(len(str(t)) for t in text)} characters>"
    return f"<{len(str(text))} characters>"


def trace(error: BaseException | None) -> str:
    """The traceback of an error without its texts: where it happened and which error it is. An error's text may hold what
    was on the screen, said or typed. That of a file that does not load is written: it names the file; of an error of the
    system, its number."""
    parts: list[str] = []
    seen: set[int] = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        try:
            text = str(error) if isinstance(error, (ImportError, SyntaxError)) else said(error)
        except Exception:   # the settings may be what does not work
            text = "<not known>"
        if isinstance(error, OSError) and isinstance(error.errno, int):
            text = f"[Errno {error.errno}] {text}"
        parts.append("".join(traceback.format_tb(error.__traceback__)) + f"{type(error).__name__}: {text}\n")
        error = error.__cause__ or (None if error.__suppress_context__ else error.__context__)
    return "caused:\n".join(reversed(parts))


class Formatter(logging.Formatter):
    """A log whose errors are written with trace()."""

    def formatException(self, ei) -> str:
        return trace(ei[1]).rstrip("\n")


def bare_errors() -> None:
    """From now on Python writes the errors nobody caught, and those it can only print (in a callback, or while an object
    is thrown away), with trace(). A log line that cannot be written (the disk is full) is lost, not printed with its error.
    For the processes whose stderr is a file."""
    def write(error: BaseException | None) -> None:
        sys.stderr.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} Unhandled error\n{trace(error)}")
        sys.stderr.flush()

    logging.raiseExceptions = False
    sys.excepthook = lambda kind, error, tb: write(error)
    sys.unraisablehook = lambda a: write(a.exc_value)
