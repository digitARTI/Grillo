# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The terminal inside VS Code and the other programs that use xterm.js (see grillo/xterm.py): a letter typed is echoed
only once it has appeared, as in the console, whose thread this keeps. The output is not read here: VS Code announces
it by itself. The editor and the other fields of the program are not this module's."""

import contextlib
import logging
import time

from . import Module, programs
from .. import echo, xterm
from ..i18n import _
from ..events import CHARACTER, LINE, WORD
from ..text_units import word_starts
from .console import MOVING, ConsoleModule

log = logging.getLogger("grillo.console")

# The rows are written again once a second: a letter is awaited for longer, and a row that is not the awaited one may
# only be an old one.
LIMIT, STILL = 1.6, 1.2
ECHO_TURN = 0.025   # seconds between two looks while a letter is awaited: each is 2-5 ms of the program's time
IDLE = 0.2          # the same while nobody types
# After an arrow the cursor is read where it stops: it moves after some 0.15 s, a row is written again within one second.
SETTLED = 0.08      # seconds without moving, after it has moved
UNMOVED = 0.4       # seconds after which a character or a word is read anyway: there was nowhere to go
BLIND = 1.5         # seconds without its rows, and without keys, after which the person is told: it may be opening


# The programs made from VS Code, where the keys of the notice are these. On the Mac VS Code runs as "electron".
VS_CODE = frozenset({"code", "code - insiders", "vscodium", "codium", "cursor", "windsurf", "electron",
                     "visual studio code", "visual studio code - insiders"})


def not_said(program: str) -> str:
    """F1 first: in the terminal the other keys go to the shell, and there may be no editor open to press them in."""
    from .. import platform

    if program not in VS_CODE:
        return _("What you type here is not said.")
    if platform.MAC:
        return _("What you type here is not said. To hear it press F1, then Shift+Option+F1, then Escape.")
    return _("What you type here is not said. To hear it press F1, then Shift+Alt+F1, then Escape.")


class XtermModule(ConsoleModule):
    name = "xterm"
    classes = (xterm.CLASS,)
    window_classes = ()
    echo_turn = ECHO_TURN

    def __init__(self, reader):
        super().__init__(reader)
        self._echo = echo.Echo(masks=True, limit=LIMIT, still=STILL)
        self._looked_at = 0.0
        self._arrow: tuple | None = None   # (unit, when, generation, where the cursor was): to be read once it has moved
        self._place: tuple = (None, 0.0)   # where the cursor was at the last look, and since when
        self._blind: tuple = (None, 0.0, 0.0)   # the terminal that does not show its rows, the first and the last failure
        self._pid = 0
        self._sure = True                  # it is a terminal; if not it only may be one, and nothing is told of it
        self._warned = False               # said, once each time Grillo is started

    def _terminal(self, d: dict) -> bool:
        return False   # the class of Windows Terminal

    def on_focus(self, d: dict, window: int) -> bool:
        self._in_text = True
        self._pid = d.get("pid") or 0
        self._sure = not d.get("in_arrivo")
        self._requests.put(("cursore", d.get("rid")))
        self._start()
        return Module.on_focus(self, d, window)

    def key(self, vk: int, unit: int | None = None) -> None:
        super().key(vk, unit)
        self._arrow = None
        if unit in (CHARACTER, WORD, LINE) and self._before is not None:
            now = time.perf_counter()
            self._moved_at = now
            self._arrow = unit, now, self.generation, self._place[0]
            self._wake.set()

    def reads_later(self) -> bool:
        return self._arrow is not None

    # --- the thread ---------------------------------------------------------------------------

    def _run(self) -> None:
        from .. import platform

        if platform.MAC:
            import objc

            self._pool = objc.autorelease_pool
        super()._run()

    _pool = contextlib.nullcontext

    def _soon(self) -> bool:
        return self._arrow is not None or super()._soon()

    def _leave(self) -> None:
        super()._leave()
        self._arrow, self._place = None, (None, 0.0)

    def _worth_a_look(self, now: float) -> bool:
        return now - self._looked_at >= (ECHO_TURN if now - self._moved_at <= MOVING else IDLE)

    def _look_for_letters(self, now: float) -> None:
        with self._pool():
            if self._before is not None and (self._echo.waiting or self._worth_a_look(now)):
                super()._look_for_letters(now)
                self._looked_at = now
                if self._ask_from > now:   # not read: the terminal may have been drawn again, its rows are others
                    self._before = self._followed = self._arrow = None
                    self._again_at = self._ask_from
                else:
                    self._look_for_arrow(now)

    def _look_for_arrow(self, now: float) -> None:
        """Where the cursor is, and if it has stopped after an arrow: to the reader, which reads there."""
        line = self._before.line()
        if line is None:
            return
        place = self._before.row(), *line
        if place != self._place[0]:
            self._place = place, now
        arrow = self._arrow
        if arrow is None:
            return
        unit, when, generation, old = arrow
        if unit == LINE:   # the column moves before the row is written again
            moved, most = old is None or place[:2] != old[:2], LIMIT
        else:
            moved, most = place != old, UNMOVED
        if moved and now - self._place[1] >= SETTLED or now - when >= most:
            if self._arrow is arrow:
                self._arrow = None
            self.l._q.put(("cursore_fermo", self, unit, generation))

    def turn(self, now: float) -> None:
        super().turn(now)
        which, first, last = self._blind
        if (self._sure and not self._warned and which is not None and self._wanted == which and last - first >= BLIND
                and now - self._moved_at >= BLIND):
            self._warned = True
            self.l._q.put(("annuncio", not_said(programs.name(self._pid) if self._pid else ""), 0, now))

    def _follow_cursor(self, element) -> None:
        try:
            with self._pool():
                self._before = xterm.BeforeCursor(self._screen(self._wanted[1]))
        except xterm.NoRows:
            now = time.perf_counter()
            self._blind = self._wanted, self._blind[1] if self._blind[0] == self._wanted else now, now
            raise
        self._blind = None, 0.0, 0.0
        self._ask_from, self._moved_at = 0.0, time.perf_counter()

    def _screen(self, rid):
        """The rows of the terminal with the focus; LookupError if it does not show them."""
        from ..platform import events

        return events.xterm_screen(rid)

    def read_from_here(self) -> bool:
        self.l.read_line()   # the field has nothing after the cursor, and holds the keys typed
        return True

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
        line = self._line()
        if line is None:
            return None
        text, at = line
        if unit == CHARACTER:
            return text[at:at + 1]
        if unit == WORD:
            starts = [s for s in word_starts(text) if s <= at]
            begin = starts[-1] if starts else 0
            return text[begin:next((s for s in word_starts(text) if s > at), len(text))]
        return text
