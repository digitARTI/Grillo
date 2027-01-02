# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The terminal inside VS Code and the other programs that use xterm.js (see grillo/xterm.py): a letter typed is echoed
only once it has appeared, as in the console, whose thread this keeps. The output is not read here: VS Code announces
it by itself. The editor and the other fields of the program are not this module's."""

import contextlib
import logging
import time

from . import Module
from .. import echo, xterm
from ..text_units import word_starts
from .console import MOVING, ConsoleModule

log = logging.getLogger("grillo.console")

# The rows are written again once a second: a letter is awaited for longer, and a row that is not the awaited one may
# only be an old one.
LIMIT, STILL = 1.6, 1.2
ECHO_TURN = 0.025   # seconds between two looks while a letter is awaited: each is 2-5 ms of the program's time
IDLE = 0.2          # the same while nobody types


class XtermModule(ConsoleModule):
    name = "xterm"
    classes = (xterm.CLASS,)
    window_classes = ()
    echo_turn = ECHO_TURN

    def __init__(self, reader):
        super().__init__(reader)
        self._echo = echo.Echo(masks=True, limit=LIMIT, still=STILL)
        self._looked_at = 0.0

    def _terminal(self, d: dict) -> bool:
        return False   # the class of Windows Terminal

    def on_focus(self, d: dict, window: int) -> bool:
        self._in_text = True
        self._requests.put(("cursore", d.get("rid")))
        self._start()
        return Module.on_focus(self, d, window)

    # --- the thread ---------------------------------------------------------------------------

    def _run(self) -> None:
        from .. import platform

        if platform.MAC:
            import objc

            self._pool = objc.autorelease_pool
        super()._run()

    _pool = contextlib.nullcontext

    def _worth_a_look(self, now: float) -> bool:
        return now - self._looked_at >= (ECHO_TURN if now - self._moved_at <= MOVING else IDLE)

    def _look_for_letters(self, now: float) -> None:
        with self._pool():
            if self._before is not None and (self._echo.waiting or self._worth_a_look(now)):
                super()._look_for_letters(now)
                self._looked_at = now
                if self._ask_from > now:   # not read: the terminal may have been drawn again, its rows are others
                    self._before = self._followed = None
                    self._again_at = self._ask_from

    def _follow_cursor(self, element) -> None:
        with self._pool():
            self._before = xterm.BeforeCursor(self._screen(self._wanted[1]))
        self._ask_from, self._moved_at = 0.0, time.perf_counter()

    def _screen(self, rid):
        """The rows of the terminal with the focus; LookupError if it does not show them."""
        from ..platform import events

        return events.xterm_screen(rid)

    # --- the text: from the last look, never from the field ---------------------------------------

    def _line(self) -> tuple[str, int] | None:
        before = self._before
        return before.line() if before is not None else None

    def line_and_position(self, d: dict) -> tuple[str, int] | None:
        return self._line()

    def line_with_selection(self, d: dict) -> tuple[str, int, tuple[int, int] | None] | None:
        line = self._line()
        return (*line, None) if line is not None else None

    def selection(self, d: dict) -> str | None:
        return None

    def text_at_cursor(self, d: dict, unit: int) -> str | None:
        from ..platform import events

        line = self._line()
        if line is None:
            return None
        text, at = line
        if unit == events.CHARACTER:
            return text[at:at + 1]
        if unit == events.WORD:
            starts = [s for s in word_starts(text) if s <= at]
            begin = starts[-1] if starts else 0
            return text[begin:next((s for s in word_starts(text) if s > at), len(text))]
        return text
