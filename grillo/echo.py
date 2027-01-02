# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The echo of what is typed in a terminal: a letter is told only once it has appeared on the screen.

A terminal does not say that a program has turned the echo off (the password of sudo, of ssh, of a program inside
screen), and the words of the question change with the language and the program. What can be seen is whether the letter
appears: if it does not within LIMIT, or anything else happens in its place, it is not told and it is forgotten.

Nothing here belongs to a system: whoever reads the terminal gives the text before the cursor (start, look), on its own
thread; press comes from the thread of the keys. A letter that has not appeared is only in _waiting, which a timer
empties even if nobody looks any more. No text goes in the logs.
"""

import threading
import time
import unicodedata

LIMIT = 0.5      # seconds in which a letter must appear
MASKS = "*\u2022\u25cf"     # what a program writes in the place of each letter of a password
STILL = 0.03     # seconds after which a text that is not the awaited one is not a redraw half way
CONTEXT = 60     # characters before the cursor that must stay the same
MOST = 4000      # characters after them read at once, at most
_RETURNS = 20    # kept for the next look, at most
_STATES = 1.0    # seconds of earlier looks kept: the key can be heard after its letter has been seen

LETTER, DELETE, RETURN = "letter", "delete", "return"
DELETED, HIDDEN, END = "deleted", "hidden", "end"

Event = tuple[str, str, float]


def _low(c: str) -> bool:
    return "\udc00" <= c <= "\udfff"     # the second half of a character of two units


def _with_accent(shown: str, typed: str) -> bool:
    """True if shown is the letter typed with an accent: after the key of an accent alone, Windows gives the letter."""
    apart = unicodedata.normalize("NFD", shown)
    return len(apart) > 1 and apart[0] == typed


class Echo:
    """press, other: a key. start, look: what is on the screen; look gives what can be told, in order, with the time
    of the key: (LETTER, character), (DELETED, character that was there), (HIDDEN, character: it is on the screen but
    after something else, so it is known as typed and not said), (END, ""): Return.
    masks: a star in the place of a letter is told, as a star; without, nothing is. trimmed: the lines already ended
    come without their trailing blanks. limit, still: LIMIT and STILL, longer where the screen is known late."""

    def __init__(self, masks: bool = False, trimmed: bool = False, limit: float = LIMIT, still: float = STILL):
        self._masks, self._trimmed, self._limit, self._still = masks, trimmed, limit, still
        self._lock = threading.Lock()
        self._waiting: list[Event] = []
        self._base: tuple[int, str] | None = None     # (where it starts, the text up to the cursor) before them
        self._states: list[tuple[float, int, str]] = []   # the same, when it was seen
        self._other: tuple[int, float] | None = None  # a text that is not the awaited one: its hash, and since when
        self._ended: list[Event] = []                 # the Returns that nobody has looked for in time
        self._timer: threading.Timer | None = None

    @property
    def waiting(self) -> bool:
        return bool(self._waiting)

    # --- the keys ---------------------------------------------------------------------------------

    def press(self, kind: str, character: str, now: float) -> None:
        with self._lock:
            if not self._waiting:
                self._other = None
                self._base = next(((b, s) for t, b, s in reversed(self._states) if t <= now), None)
            self._waiting.append((kind, character, now))
            self._arm()

    def other(self) -> None:
        """A key that is not awaited (an arrow, Tab, a command): what is waiting is forgotten."""
        with self._lock:
            self._waiting = [w for w in self._waiting if w[0] == RETURN]
            self._base = None

    def forget(self) -> None:
        """Another terminal, or one that cannot be read."""
        with self._lock:
            self._waiting, self._base, self._states, self._other, self._ended = [], None, [], None, []

    def _arm(self, wait: float | None = None) -> None:
        if self._timer is None:
            self._timer = threading.Timer(self._limit if wait is None else wait, self._expire)
            self._timer.daemon = True
            self._timer.start()

    def _expire(self) -> None:
        now = time.perf_counter()
        with self._lock:
            self._timer = None
            old = [w for w in self._waiting if now - w[2] >= self._limit]
            self._waiting = [w for w in self._waiting if now - w[2] < self._limit]
            # A Return is no secret: the next look tells it. It does not wait, or who looks would never rest.
            self._ended = (self._ended + self._ends(old))[-_RETURNS:]
            if self._waiting:  # only for what is left of the oldest one, or it would be kept for up to twice the limit
                self._arm(max(self._limit - (now - self._waiting[0][2]), 0.001))

    # --- the screen -------------------------------------------------------------------------------

    def start(self, cursor: int) -> int:
        """From where look wants the text."""
        with self._lock:
            if self._waiting and self._base and self._base[0] <= cursor <= self._base[0] + MOST:
                return self._base[0]
            return max(0, cursor - CONTEXT)

    def look(self, begin: int, text: str, now: float) -> list[Event]:
        """text: from begin (see start) to the cursor; now: when it had been read."""
        with self._lock:
            out, self._ended = self._ended, []
            while self._waiting and now - self._waiting[0][2] >= self._limit:
                out += self._ends(self._waiting[:1])
                del self._waiting[0]
            if self._waiting:
                out += self._compare(begin, text, now)
            self._seen(begin, text, now)
            return out

    def _seen(self, begin: int, text: str, now: float) -> None:
        cut = max(0, len(text) - CONTEXT)
        state = begin + cut, text[cut:]
        if not self._states or self._states[-1][1:] != state:
            self._states.append((now, *state))
        # The newest of those too old is how the screen was at the start of the time kept.
        while len(self._states) > 1 and self._states[1][0] < now - _STATES:
            del self._states[0]

    @staticmethod
    def _ends(waiting: list[Event]) -> list[Event]:
        return [(END, "", t) for kind, _c, t in waiting if kind == RETURN]

    def _compare(self, begin: int, text: str, now: float) -> list[Event]:
        if self._base is not None and self._base[0] == begin:
            if text == self._base[1]:
                self._other = None
                return []
            n, events = self._appeared(self._base[1], text)
            if not n:
                n, events = self._accented(self._base[1], text)
            if not n and self._masks:
                n, events = self._masked(self._base[1], text)
            if n:
                del self._waiting[:n]
                cut = max(0, len(text) - CONTEXT)
                self._base, self._other = (begin + cut, text[cut:]), None
                return events
        seen = hash((begin, text))
        if self._other is None or self._other[0] != seen:
            self._other = seen, now
            if self._base is not None:
                return []     # perhaps a redraw half way, even from before where the text began: looked at again
        elif now - self._other[1] < self._still:
            return []
        # Something else is there. In doubt, silence.
        waiting, self._waiting, self._other = self._waiting, [], None
        known = self._base[1] if self._base is not None and self._base[0] == begin else ""
        self._base = None
        return self._hidden(waiting, known, text)

    def _appeared(self, before: str, text: str) -> tuple[int, list[Event]]:
        """(how many of those waiting explain the text, what to tell of them)."""
        now: list[tuple[str, int]] = [(c, -1) for c in before]   # (unit, which of those waiting has written it)
        gone: dict[int, str] = {}
        flat, returned, best = text.replace("\n", ""), False, (0, [])
        for i, (kind, character, _t) in enumerate(self._waiting):
            if kind == LETTER:
                now += [(c, i) for c in character]
            elif kind == RETURN:
                if self._trimmed:     # the blanks at the end of the line can no longer be seen: nothing is told of them
                    while now and now[-1][0] == " ":
                        now.pop()
                    gone = {k: c for k, c in gone.items() if c != " "}
                now.append(("\n", i))
                returned = True
            elif now:
                last = [now.pop()]
                if _low(last[0][0]) and now:
                    last.insert(0, now.pop())
                if last[0][1] < 0:
                    gone[i] = "".join(c for c, _i in last)
            there = "".join(c for c, _i in now)
            if there == before:
                continue      # a letter and its deletion: as if nothing had come yet
            # A full-screen program goes to the next row with a line break that nobody typed.
            whole = there == text or not returned and not self._trimmed and there.replace("\n", "") == flat
            if whole or kind == RETURN and text.startswith(there):
                best = i + 1, self._events(i + 1, {k for _c, k in now}, gone)
            if whole:
                break
        return best

    def _masked(self, before: str, text: str) -> tuple[int, list[Event]]:
        """As _appeared, for the stars written in the place of the letters: one each, no more than the letters."""
        new = text[len(before):]
        n = len(new)
        if not text.startswith(before) or not 0 < n <= len(self._waiting) or new[0] not in MASKS or set(new) != {new[0]}:
            return 0, []
        typed = self._waiting[:n]
        if any(kind != LETTER for kind, _c, _t in typed):
            return 0, []
        return n, [(LETTER, new[0], t) for _k, _c, t in typed]

    def _accented(self, before: str, text: str) -> tuple[int, list[Event]]:
        """As _appeared, when a letter has come with an accent that its key did not tell: what is there is told."""
        new = text[len(before):]
        typed = self._waiting[:len(new)]
        if not new or not text.startswith(before) or len(typed) < len(new) or any(
                kind != LETTER or shown != c and not _with_accent(shown, c) for shown, (kind, c, _t) in zip(new, typed)):
            return 0, []
        return len(new), [(LETTER, shown, t) for shown, (_k, _c, t) in zip(new, typed)]

    def _events(self, n: int, there: set[int], gone: dict[int, str]) -> list[Event]:
        out = []
        for i, (kind, character, t) in enumerate(self._waiting[:n]):
            if kind == RETURN:
                out.append((END, "", t))
            elif kind == LETTER and i in there:
                out.append((LETTER, character, t))
            elif i in gone:
                out.append((DELETED, gone[i], t))
        return out

    @staticmethod
    def _hidden(waiting: list[Event], before: str, text: str) -> list[Event]:
        """What was typed before a program wrote something: it is on the screen after that, line by line."""
        same = next((i for i, (a, b) in enumerate(zip(before, text)) if a != b), min(len(before), len(text)))
        at, line, out = same, [], []
        for kind, character, t in [*waiting, (END, "", 0.0)]:
            if kind == LETTER:
                line.append((HIDDEN, character, t))
            elif kind == DELETE:
                line = line[:-1]
            else:
                typed = "".join(c for _k, c, _t in line)
                found = text.find(typed + "\n", at) if kind == RETURN else len(text) - len(typed)
                if typed and found >= at and text.startswith(typed, found):
                    out += line
                    at = found + len(typed)
                out += [(END, "", t)] if kind == RETURN else []
                line = []
        return out
