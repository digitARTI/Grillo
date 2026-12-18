# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader's screen review (Grillo+Shift+R): the texts, icons and boxes found in the picture of the window, gone
through with the keys. How they are found is in review.py."""

import logging
import threading

from . import command_gate, platform, review
from .i18n import _, ngettext
from .keys import CTRL, SHIFT, VK
from .reader_text import _review_kind, character

log = logging.getLogger("grillo.reader")

_F10 = 0x79


class ScreenReview:
    """The part of Reader (reader.py) about the screen review: it uses its voice, its keys and its window."""

    def review(self) -> None:
        if self._question_waiting():
            return
        if not self._screen_allowed():
            return
        window = self._front()
        self.voice.say(_("Reviewing the screen"))
        self._open_request += 1
        n = self._open_request

        def run() -> None:
            try:
                rect = review.area(window)
                elements = review.read(rect, with_roles=True)
            except Exception:
                log.exception("Screen review failed")
                rect, elements = None, None
            self._q.put(("revisione_pronta", n, window, rect, elements))

        threading.Thread(target=run, name="revisione", daemon=True).start()

    def _review_ready(self, n: int, window: int, rect, elements) -> None:
        if n != self._open_request:
            return
        if elements is None:
            self.voice.say(_("I can't read the screen"))
            return
        if not elements:
            self.voice.say(_("I can't find anything on the screen"))
            return
        if self._front() != window:
            self.voice.say(_("The window has changed: screen review cancelled"))
            return
        self._rev = (window, rect, elements, review.lines(elements))
        self._rev_i = 0
        self._find, self._typing_for = "", "revisione"
        self._take_keys()
        self.voice.say(ngettext("Screen review, {n} element. Arrow keys to move, Enter to click, Escape to leave.",
                              "Screen review, {n} elements. Arrow keys to move, Enter to click, Escape to leave.",
                              len(elements)).format(n=len(elements)))
        self.voice.say(self._review_phrase(0), interrupt=False)

    def _review_phrase(self, i: int) -> str:
        __, rect, elements, __ = self._rev
        e = elements[i]
        if e.text:
            # The role from the rules (roles.py), when one is sure; plain text does not say it.
            if not e.role or e.role == "testo":
                return e.text
            from .roles import spoken_role, spoken_state

            return ", ".join(p for p in (e.text, spoken_role(e.role), spoken_state(e.state) if e.state else "") if p)
        # An icon is recognized better by the text next to it than by its position.
        cx, cy = e.center
        h = e.rect[3] - e.rect[1]
        near = [s for s in elements if s.text and abs(s.center[1] - cy) <= max(h, s.rect[3] - s.rect[1])
                  and min(abs(s.rect[0] - e.rect[2]), abs(e.rect[0] - s.rect[2])) <= 3 * max(h, 16)]
        if near:
            s = min(near, key=lambda s: abs(s.center[0] - cx))
            order = _("{kind}, before {text}") if s.center[0] > cx else _("{kind}, after {text}")
            return order.format(kind=_review_kind(e), text=s.text)
        return f"{_review_kind(e)}, {review.zone(e.rect, rect)}"

    def _go_review(self, i: int, nothing: str = "") -> None:
        __, __, elements, __ = self._rev
        if not 0 <= i < len(elements):
            self.voice.say(nothing or (_("Start") if i < 0 else _("End")))
            return
        self._rev_i = i
        self.voice.say(self._review_phrase(i))

    def _exit_review(self, spoken: str = "") -> None:
        self._leave_keys()
        self._rev = None
        if spoken:
            self.voice.say(spoken)

    def _review_key(self, vk: int, ch: str) -> None:
        window, __, elements, line = self._rev
        if vk == 0x1B:
            return self._exit_review(_("Screen review closed"))
        if self._front() != window:
            return self._exit_review(_("The window has changed: screen review closed"))
        i = self._rev_i
        shift, ctrl = bool(self.keys._down & SHIFT), bool(self.keys._down & CTRL)
        # A Mac keyboard has no Applications key: there Ctrl+Enter (as Ctrl+click is the Mac's right click) and
        # Shift+F10 (its other name; on an Apple keyboard F10 is Mute without Fn) are the right click.
        if platform.MAC and ((vk == _F10 and shift) or (vk == VK["invio"] and ctrl)):
            vk, shift = 0x5D, False
        if vk in (VK["giu"], VK["destra"]) or (vk == VK["tab"] and not shift):
            self._go_review(i + 1)
        elif vk in (VK["su"], VK["sinistra"]) or vk == VK["tab"]:
            self._go_review(i - 1)
        elif vk == VK["inizio"]:
            self._go_review(0)
        elif vk == VK["fine"]:
            self._go_review(len(elements) - 1)
        elif vk == VK["paggiu"]:  # the first thing of the next line
            self._go_review(next((j for j in range(i, len(elements)) if line[j] > line[i]), len(elements)),
                          _("Last line"))
        elif vk == VK["pagsu"]:  # the first thing of the previous line (or of this one, if not at the start)
            r = line[i] - 1 if i == 0 or line[i - 1] != line[i] else line[i]
            self._go_review(next((j for j in range(len(elements)) if line[j] == r), -1), _("First line"))
        elif vk in (VK["invio"], 0x5D):  # Enter: click; Shift+Enter: double click; menu key: right
            e = elements[i]
            why = review.click(e, window, how_many=2 if shift else 1, right=vk == 0x5D)
            if why:
                return self.voice.say(why)
            # We exit: after the click you type in the app (a field) or the screen changes.
            mouse_click = _("Double click on") if shift else _("Right click on") if vk == 0x5D else _("Click on")
            self._exit_review(f"{mouse_click} {self._review_phrase(i)}")
        elif vk == VK["spazio"] and not ctrl:  # only the mouse over: for the suggestions that appear
            if not command_gate.input_allowed():
                return
            self._mouse_to(*elements[i].center)
            self.voice.say(_("Mouse moved here"))
        elif ch and ch.strip():  # a letter: the next text that starts like that
            c = ch.lower()
            n = len(elements)
            j = next((k % n for k in range(i + 1, i + 1 + n) if elements[k % n].text.lower().startswith(c)), None)
            if j is None:
                self.voice.say(_("Nothing starts with {letter}").format(letter=character(ch)))
            else:
                self._go_review(j)
