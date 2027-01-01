# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What the logs say of the user's texts: what was said, typed, read on the screen or answered. Normally only how long
they are: the logs are files that get attached to a report. security.log_texts writes them whole, to look for a fault."""

import logging
import sys
import time
import traceback
from logging.handlers import RotatingFileHandler
from typing import Any, TextIO

from .settings import read

log = logging.getLogger("grillo.private_log")

# In every log, at the start of the process, when the setting changes and at the top of a log that starts again:
# report.py takes only the lines of which these say whether there are texts in them.
TEXTS_ON, TEXTS_OFF = "Texts are written in the logs", "No texts in the logs, only their length"
_told: bool | None = None  # what this process wrote last
errors: TextIO | None = None  # errors-*.log of this process, when it has one (__main__.py)
_FORMAT = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")  # of __main__.py


def _line() -> logging.LogRecord:
    return logging.LogRecord("grillo.private_log", logging.INFO, __file__, 0, "%s", (TEXTS_ON if _told else TEXTS_OFF,), None)


class LogFile(RotatingFileHandler):
    """A log that, when it starts again in a new file, first says whether there are texts in it."""

    main = False  # the log of the whole process (__main__.py)

    def doRollover(self) -> None:
        super().doRollover()
        if _told is not None and self.stream is not None:
            line = _line()
            self.stream.write(self.format(line) + self.terminator)
            if self.main:  # its older lines of state go away with its old files: report.py compares the others with it
                _tell_the_others(line)


def _tell_the_others(line: logging.LogRecord) -> None:
    """The same line, with the same time, in the logs without the line of the settings: braille.log has only the lines of
    its logger, errors-*.log only what goes to stderr."""
    for handler in logging.getLogger("grillo.barra").handlers:
        handler.handle(line)
    if errors is not None:
        try:
            errors.write(_FORMAT.format(line) + "\n")
            errors.flush()
        except (OSError, ValueError):
            pass


def tell() -> None:
    """Writes in the log whether the texts are in it, if it is not what was written last."""
    global _told
    on = bool(read("security.log_texts"))
    if on != _told:
        _told = on
        line = _line()
        if log.isEnabledFor(line.levelno):
            log.handle(line)
        _tell_the_others(line)


def said(text: Any, most: int = 200) -> str:
    """A text (or a list, or the arguments of a tool) for a log line: its length, or itself, at most `most` characters,
    if the user has turned security.log_texts on. The numbers of a tool's arguments are always written."""
    if read("security.log_texts") or _told:
        tell()  # turned on, or off, while Grillo is running: before the line this text is for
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
