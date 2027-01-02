# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""PuTTY, on Windows: a letter typed is echoed only once the window shows it (see grillo/putty.py), so a password is not
read aloud. Its output and its text cannot be read: it gives neither. The thread is the one of the console module."""

import logging
import time

from . import Module
from .. import putty
from .console import MODIFIERS, ConsoleModule

log = logging.getLogger("grillo.console")

WINDOW = "PuTTY"    # the class of its terminal; that of its settings only begins like this


class PuttyModule(ConsoleModule):
    name = "putty"
    classes = ()
    window_classes = ()
    echo_turn = 0.01

    def __init__(self, reader):
        super().__init__(reader)
        self._window = None
        self._echo = putty.Letters(lambda character, at: self._window is not None and self._window.shows(character, at))

    def applies_to(self, d: dict) -> bool:
        return d.get("classe") == WINDOW

    def _terminal(self, d: dict) -> bool:
        return False   # the class of Windows Terminal

    def on_focus(self, d: dict, window: int) -> bool:
        self._in_text = True
        self._requests.put(("cursore", int(d.get("hwnd") or window)))
        self._start()
        return Module.on_focus(self, d, window)

    def typed(self, vk: int, character: str, t: float) -> bool:
        if not self._in_text or vk in MODIFIERS:
            return False
        if not character and vk != 0x08:
            self._echo.other()
            return False
        self._echo.press(character, t)
        self._wake.set()
        self._key = (0, t)   # which one it was is not kept
        return True

    # --- the thread ---------------------------------------------------------------------------

    def _leave(self) -> None:
        super()._leave()
        window, self._window = self._window, None
        if window is not None:
            window.close()

    def _follow_cursor(self, element) -> None:
        self._window = self._open(self._wanted[1])
        cursor = self._window.cursor()
        if cursor is not None:
            self._window.prepare(cursor.width, cursor.height)    # the fonts, before the first letter

    def _open(self, hwnd: int):
        from ..glyphs_windows import Window

        return Window(hwnd)

    def _look_for_letters(self, now: float) -> None:
        if self._window is None or now < self._ask_from:
            return
        try:
            letters = self._echo.look(self._window.cursor(), time.perf_counter())
        except Exception as e:  # closed meanwhile
            log.debug("PuTTY not looked at: %s", type(e).__name__)
            self._ask_from = now + 2.0
            self._echo.other()
            return
        if letters:
            self.l._q.put(("eco_apparsa", self, letters, None))
