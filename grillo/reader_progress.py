# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader's long waits: when to look at the progress bars, and how what they say reaches the voice and
the braille bar. What to say is decided in progress.py; who asks the programs is progress_probe.py, on its own thread."""

import logging
import time

from . import focus, platform
from .i18n import _
from .private_log import said
from .progress import Look, ProgressWatch, bare
from .reader_text import same
from .settings import read

log = logging.getLogger("grillo.reader")

SEARCH_EVERY = 5.0     # seconds between two searches for a bar in the window in front: one without a percentage
                       # sends no event
SLOW_SEARCH = 0.2      # seconds: a search that takes longer is done only every SLOW_EVERY
TEXTS_EVERY = 5.0      # seconds between two readings of the texts of the window of an operation
OUTCOME_KEPT = 600.0   # seconds an outcome waits for the voice to be free
SLOW_EVERY = 30.0
AFTER_A_KEY = 1.0      # seconds after a key: it may have silenced the voice, or be about to speak
REPEATED = 2.0         # seconds: an outcome the program has just announced by itself is not said again
AFTER_END = 5.0        # seconds after the end in which the focus is looked at every second
NOTHING_ACTIVE = 1.0   # seconds without an active element after the end before it is said
RENAMES = 5.0          # seconds between two names of the same element said without a key
_VALUE, _STATE, _NAME = 0x800E, 0x800A, 0x800C   # Windows events: what changed
_BUTTON = 50000
BUTTON_EVERY = 2.0     # seconds between two looks at a button with the focus on macOS, which does not say its changes


if platform.MAC:  # the signals of macOS tell only the bars, with the number of their window
    def _root(hwnd: int) -> int:
        return hwnd

    def _is_bar(hwnd: int) -> bool:
        return True
else:
    import ctypes
    from ctypes import wintypes

    def _root(hwnd: int) -> int:
        """The top window that holds hwnd."""
        return int(ctypes.windll.user32.GetAncestor(wintypes.HWND(hwnd), 2) or 0)  # GA_ROOT

    def _is_bar(hwnd: int) -> bool:
        """A classic progress bar, by its class (msctls_progress32, TNewProgressBar, CCProgressBar)."""
        buf = ctypes.create_unicode_buffer(64)
        ctypes.windll.user32.GetClassNameW(wintypes.HWND(hwnd), buf, 64)
        return "progress" in buf.value.lower()


def _make_probe(done):
    from .progress_probe import Probe

    return Probe(done)


class ProgressFollow:
    """The part of Reader (reader.py) about long waits: it uses its voice, its bar and its look at the focus."""

    def _progress_state(self) -> None:
        self._probe = None                  # who asks the programs (None: secure desktop, tests)
        self._waits = ProgressWatch()
        self._progress_waiting = ""         # an announcement waiting for the voice to be free: only the newest
        self._outcome: tuple[str, int, bool, float] | None = None   # an end to say: text, window, in front, when
        self._outcome_played = False        # the voice has started to say it
        self._outcome_voice = False         # it is being said: the focus does not cut it
        self._progress_texts = float("-inf")  # when the texts of the window in front were last asked
        self._progress_window = 0           # the window in front at the last search
        self._progress_searched = float("-inf")  # when that search was
        self._progress_took = 0.0           # and how long it took
        self._progress_moved = False        # a value changed in the window in front
        self._progress_bar = False          # and it was that of a progress bar
        # The focus that changes without a key and without an event: during a wait, just after it, or a button.
        self._focus_due: float | None = None   # when to look at it outside a wait
        self._focus_asked = 0.0             # when it was last asked
        self._focus_until = float("-inf")   # up to when it is looked at after the end of a wait
        self._focus_tried: tuple | None = None  # the last one given to the reader: once is enough
        self._renamed_at = float("-inf")
        self._nothing_since = 0.0           # since when there is no active element (0: there is one)
        self._nothing_said = False

    def _progress_start(self) -> None:
        if self.secure:
            return
        self._probe = _make_probe(lambda looks, focused, took: self._q.put(
            ("avanzamento", looks, focused, took, time.perf_counter())))
        self.signals.on_change = self._progress_changed

    def _progress_changed(self, kind: int, hwnd: int) -> None:
        """From the thread of the Windows events, in bursts: it only leaves a note for the next turn."""
        if kind == _VALUE:
            if hwnd and not self._progress_bar and _root(hwnd) == self._front():
                self._progress_moved = True
                self._progress_bar = _is_bar(hwnd)
        elif kind in (_STATE, _NAME) and hwnd and self._focus_due is None:
            u = self._last_element or {}
            if u.get("hwnd") == hwnd and u.get("tipo") == _BUTTON:
                self._focus_due = 0.0

    def _progress_turn(self, now: float) -> None:
        """About once a second, from _watch_turn."""
        if self._probe is None:
            return
        self._progress_speak()
        front, windows, followed, search = self._front(), set(), False, False
        if read("reader.progress") == "off":
            self._waits = ProgressWatch()
        else:
            windows = self._waits.tracked()
            followed = front in windows
            search = bool(front) and self._search_due(front, now)
            if search:
                windows.add(front)
        if (platform.MAC and self._focus_due is None and now - self._focus_asked >= BUTTON_EVERY
                and (self._last_element or {}).get("tipo") == _BUTTON):
            self._focus_due = 0.0
        look = (self._waits.waiting(front) or now < self._focus_until
                or self._focus_due is not None and now >= self._focus_due)
        texts = search and followed and now - self._progress_texts >= TEXTS_EVERY
        if not (windows or look) or not self._probe.ask(sorted(windows), front, texts, look):
            return
        if texts:
            self._progress_texts = now
        if search:
            self._progress_window, self._progress_searched = front, now
            self._progress_moved = self._progress_bar = False
        if look:
            self._focus_asked, self._focus_due = now, None

    def _search_due(self, front: int, now: float) -> bool:
        if front != self._progress_window:
            return True
        passed = now - self._progress_searched
        # A bar already found is only read again, which costs little. Otherwise the event may be any value: in a large
        # document every key sends one, and a search of seconds would hold the program.
        certain = self._progress_bar or self._waits.knows(front)
        pause = 0.0 if certain else min(SLOW_EVERY, 20 * self._progress_took)
        if self._progress_moved and passed >= max(0.9, pause):
            return True
        return passed >= (SLOW_EVERY if self._progress_took > SLOW_SEARCH else SEARCH_EVERY)

    def _progress_read(self, looks: list[Look], focused: dict | None, took: float, t: float) -> None:
        """What the probe found."""
        if looks:
            self._progress_took = took
        mode = read("reader.progress")
        for one in self._waits.look(looks, t) if mode != "off" else ():
            if one.kind == "end":
                self._progress_end(one.text, one.window, one.front, t)
            elif mode == "voice":
                self._progress_waiting = one.text
        self._progress_speak()
        if focused is not None:
            self._focus_probed(focused, t)

    def _focus_probed(self, d: dict, t: float) -> None:
        """The active element, asked without a key: if it is not the one last said, the reader looks at it."""
        if max(self._key_at, self._input_at) > self._focus_asked:
            return   # a key meanwhile: what it does counts
        if self._waits.ending(self._front()):
            return   # in a moment the outcome, and the focus after it
        if self._outcome or self._outcome_voice and self.voice.speak():
            self._focus_until = t + AFTER_END
            return   # the focus would cut the outcome: after it
        if focus.empty(d) or focus.root(d) or d.get("tipo") == focus.WINDOW:
            self._nothing_active(t)
            return
        self._nothing_since = 0.0
        u = self._last_element or {}
        tried = (d.get("rid"), d.get("nome"), d.get("abilitato"))
        if same(d, u, rectangle=False) and d.get("abilitato") == u.get("abilitato"):
            self._focus_tried = None
            return
        if tried == self._focus_tried:
            return   # the reader has already looked at it, and chose not to say it
        if d.get("rid") and d.get("rid") == u.get("rid") and d.get("nome") != u.get("nome"):
            if bare(d.get("nome") or "") == bare(u.get("nome") or ""):
                return   # a counter in the name: it would speak without end
            if t - self._renamed_at < RENAMES:
                self._focus_due = self._renamed_at + RENAMES
                return
            self._renamed_at = t
        self._focus_tried = tried
        self._verify = time.perf_counter()

    def _nothing_active(self, t: float) -> None:
        """No element has the focus: after the end of a wait it is said, once, or the keys would seem dead."""
        if t >= self._focus_until or self._nothing_said:
            return
        self._nothing_since = self._nothing_since or t
        if t - self._nothing_since < NOTHING_ACTIVE:
            return
        self._nothing_said = True
        text = _("No active element, press Tab")
        self.voice.say(text, interrupt=False)
        self.braille.message(text, time.perf_counter())

    def _progress_speak(self) -> None:
        """What waits, if nobody is speaking or listening: it never covers anything. The end comes first."""
        if self.voice.speak() or self.voice.assistant_speaks() or self._speaking or self._col_focus:
            return
        if time.perf_counter() - self._key_at < AFTER_A_KEY:
            return
        self._outcome_voice = False
        if self._outcome:
            self._say_outcome()
            return
        if not self._progress_waiting:
            return
        text, self._progress_waiting = self._progress_waiting, ""
        log.info("Progress: %s", said(text))
        self.voice.say(text, interrupt=False)
        self.braille.message(text, time.perf_counter())

    def _progress_end(self, text: str, window: int, was_front: bool, t: float) -> None:
        """How the operation went. It waits here and not in the queue of the voice, which any key empties."""
        self._progress_waiting = ""
        front = window == self._front()
        if front or was_front:   # the window may have closed: the focus is wherever it has ended up
            self._focus_until, self._nothing_since, self._nothing_said = t + AFTER_END, 0.0, False
        when = self._announced.get(text, (float("-inf"), ""))[0]
        if t - when < REPEATED:
            self._verify = time.perf_counter()
            return
        log.info("End of the operation: %s", said(text))
        self.braille.message(text, time.perf_counter())
        self._outcome, self._outcome_played = (text, window, front, time.perf_counter()), False

    def _say_outcome(self) -> None:
        text, window, front, since = self._outcome
        now = time.perf_counter()
        if self._outcome_played or not self.voice.activate or now - since > OUTCOME_KEPT or self._announced.get(text, (0.0, ""))[0] > since:
            self._outcome = None   # heard, too old, or announced meanwhile by the program itself
            return
        self._outcome_voice = True
        if front and window == self._front():   # together with where the focus is now
            self._outcome = None
            self._speak_with_focus(text)
            self._verify = now
        else:
            self.voice.say(text, interrupt=False, on_start=self._outcome_started)

    def _outcome_started(self) -> None:
        """From the thread of the voice. Until then a key may have thrown the sentence away: it is said again."""
        self._outcome_played = True
