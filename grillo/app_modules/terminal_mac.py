# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Terminal of macOS: the output of the commands, read on its own as in the console of Windows (console.py, whose
thread, pauses and caps it keeps). Which lines are new is told by mac/terminal.py."""

import logging
import time

from . import Module
from ..mac.terminal import Typed
from .console import CALM, LAST_ONES, MAX_WAIT, TURN, ConsoleModule, overflow

log = logging.getLogger("grillo.console")

_TEXT_AREA = "AXTextArea"
OPEN_CALM = 0.4  # seconds without changes after which a line without its line break is said: a question
NO_ANSWER = 2.0  # seconds without asking the Terminal anything, after it did not answer


class MacTerminalModule(ConsoleModule):
    name = "terminale"
    classes = ()
    window_classes = ()
    programs = frozenset({"terminal"})

    def __init__(self, reader):
        super().__init__(reader)
        self._output = None                # mac/terminal.Output of the text area followed
        self._seen = (-1, -1)              # (length, cursor) at the last turn
        self._ask_from = 0.0
        self._typed = Typed()
        self._read_at = self._changed_at = 0.0   # the last reading, the last change

    def _terminal(self, d: dict) -> bool:
        return False  # the class of Windows Terminal

    def on_focus(self, d: dict, window: int) -> bool:
        # By element, not by window: the tabs of a window have each its text area.
        if d.get("classe") == _TEXT_AREA and not d.get("password"):
            self._requests.put(("finestra", d.get("rid")))
            self._start()
        else:
            self._requests.put(("lascia",))
        return Module.on_focus(self, d, window)

    def typed(self, vk: int, character: str) -> None:
        self._typed.press(vk, character, time.perf_counter())

    # --- the thread ---------------------------------------------------------------------------

    def _run(self) -> None:
        import objc

        while True:
            time.sleep(TURN)
            try:
                with objc.autorelease_pool():
                    self.turn(time.perf_counter())
            except Exception:
                log.exception("Error in the terminal loop")

    def _subscribe(self, rid: int):
        from ..mac import ax, events, terminal

        element = events.focus_element()
        if element is None or ax.identity(element) != rid:
            raise LookupError("the focus has moved")
        self._output = terminal.Output(lambda start, length: terminal.units(self._piece(element, start, length)),
                                       lambda length: self._full_screen(element, length))
        self._seen = (-1, -1)
        return element

    def _remove(self) -> None:
        self._output = None

    @staticmethod
    def _piece(element, start: int, length: int) -> str:
        from ..mac import ax

        if length <= 0:
            return ""
        s = ax.param(element, "AXStringForRange", (start, length))
        if not isinstance(s, str):
            raise LookupError("no text")
        return s

    def _full_screen(self, element, length: int) -> int:
        from ..mac import ax, terminal

        # The text area is as tall as the whole history: the window is the scroll area around it. What is left of a row
        # in the height of the text is its margin. The height of the window comes rounded: 343 for 24 rows of 343.35.
        whole = ax.size(ax.answer(element, "AXSize"))
        size = ax.size(ax.answer(ax.answer(element, "AXParent"), "AXSize"))
        letter = ax.rect_size(ax.param(element, "AXBoundsForRange", (0, 1)))
        if not whole or not size or not letter or not letter[0] or not letter[1]:
            log.debug("Terminal: the size of the window is not known, a full-screen program is not recognized")
            return 0

        def start(row):
            found = ax.param(element, "AXRangeForLine", row)
            return found[0] if isinstance(found, tuple) else None

        return terminal.full_screen(length, int((size[1] - whole[1] % letter[1]) / letter[1] + 0.05), int(whole[0] // letter[0]),
                                    lambda at: ax.param(element, "AXLineForIndex", at), start,
                                    lambda at, n: self._piece(element, at, n))

    @staticmethod
    def _place(element) -> tuple[int, int] | None:
        """(length of the text, where the cursor is); None if the Terminal does not say it."""
        from ..mac import ax

        length = ax.answer(element, "AXNumberOfCharacters")
        cursor = ax.text_range(ax.answer(element, "AXSelectedTextRange"))
        if not isinstance(length, int) or cursor is None:
            return None
        # A selection made with the mouse or with Shift is not where the commands write.
        return length, (cursor[0] if not cursor[1] else length)

    def _look_at_screen(self, now: float) -> None:
        if now < self._ask_from:
            return
        try:
            place = self._place(self._element)
            if place is None:
                return
            if self._seen == (-1, -1):
                self._output.arrive(*place)
                self._seen, self._change = place, (0.0, 0.0)
                return
            if place != self._seen:
                self._seen = place
                self._changed_at = now
                self.changed(now)
            first, last = self._change
            if not last:
                if self._output.waiting and now - self._changed_at >= OPEN_CALM:
                    self.collector.add(self._output.open_line(), now - CALM)
                return
            if now - last < CALM and now - first < MAX_WAIT:
                return
            self._typed.look(now, self._read_at)
            lines = self._output.new_lines(*place, self._typed)
            self._change, self._read_at = (0.0, 0.0), now   # after: a reading that fails is done again
        except Exception as e:  # closed meanwhile, or hung
            log.debug("Terminal not read: %s", type(e).__name__)
            self._ask_from = now + NO_ANSWER
            return
        if self._output.more:
            lines = [overflow(), *[r for r in lines if r.strip()][-LAST_ONES:]]
        if lines:
            self.collector.add(lines, now - CALM)
