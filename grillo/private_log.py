# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What the logs say of the user's texts: what was said, typed, read on the screen or answered. Normally only how long
they are: the logs are files that get attached to a report. security.log_texts writes them whole, to look for a fault."""

import logging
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

    def doRollover(self) -> None:
        super().doRollover()
        if _told is not None and self.stream is not None:
            self.stream.write(self.format(_line()) + self.terminator)


def tell() -> None:
    """Writes in the log whether the texts are in it, if it is not what was written last."""
    global _told
    on = bool(read("security.log_texts"))
    if on != _told:
        _told = on
        log.info("%s", TEXTS_ON if on else TEXTS_OFF)
        # braille.log has only the lines of its logger, errors-*.log only what goes to stderr.
        for handler in logging.getLogger("grillo.barra").handlers:
            handler.handle(_line())
        if errors is not None:
            try:
                errors.write(_FORMAT.format(_line()) + "\n")
                errors.flush()
            except (OSError, ValueError):
                pass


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
