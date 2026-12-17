# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""note(), for the «except Exception» around a question to an application: the application may be gone, hung or badly
made, and the answer is then «nothing», in silence. But the same «except» also hides the mistakes of Grillo's own code:
those leave a line in the log, once for each place. The text of the error is not written: it may come from the screen."""

import logging
import sys

log = logging.getLogger("grillo.unexpected")

# What a mistake in the code raises. A COM object that is not there raises ValueError, a question that fails COMError or
# OSError: those are the application's.
_OURS = (NameError, TypeError, AttributeError, KeyError, IndexError, AssertionError, ImportError)
_seen: set[tuple[str, int, str]] = set()


def note() -> None:
    """Called inside an «except»: writes the error in progress if it looks like ours and is new."""
    error = sys.exc_info()[1]
    if not isinstance(error, _OURS):
        return
    tb = error.__traceback__
    while tb is not None and tb.tb_next is not None:
        tb = tb.tb_next
    if tb is None:
        return
    code, kind = tb.tb_frame.f_code, type(error).__name__
    place = (code.co_filename, tb.tb_lineno, kind)
    if place in _seen:
        return
    _seen.add(place)
    log.warning("Unexpected %s at %s:%d, in %s (written once)", kind, code.co_filename.replace("\\", "/").rsplit("/", 1)[-1],
                tb.tb_lineno, code.co_name)
