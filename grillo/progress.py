# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Progress bars: what to say of a long operation from what its bar shows over time.

The reader gives `ProgressWatch` a look at the windows with a bar about once a second (see progress_probe.py and
reader_progress.py); here it is decided whether the bar is a wait at all (a bar that stands still is the space on a
disk, the battery, a volume), which tens to say, and how it ended. Pure logic: it can be tried anywhere.
"""

import re
from dataclasses import dataclass, field

from .i18n import _

TEN = 10                # points between one announcement and the next
BETWEEN = 5.0           # seconds between two announcements, at least
SHORTEST = 3.0          # seconds: a shorter operation says nothing, the focus speaks for it
STILL_WAITING = 30.0    # seconds between two «Operation in progress» of a bar without a percentage
STALLED = 30.0          # seconds without moving after which it is said
AT_MAXIMUM = 1.0        # seconds at the maximum before it counts as the end: an installer starts again from zero
NEW_PHASE = 10.0        # points lost in one go: a new phase. Less is a bar that trembles
NEAR_END = 90.0         # from here on a fall is the next phase of an installation, not a step back
WINDOWS_MAX = 4         # operations followed together
TEXTS_MAX, TEXTS_LONG = 3, 300   # new texts said at the end, and their characters in all


@dataclass(frozen=True)
class Bar:
    key: tuple              # RuntimeId, or (hwnd,) without one
    name: str
    percent: float | None   # None: no percentage
    area: int


@dataclass(frozen=True)
class Look:
    """One look at a window."""

    window: int
    title: str
    front: bool
    alive: bool             # the window still exists
    answered: bool          # False: the program did not answer, nothing is concluded
    bars: tuple[Bar, ...] = ()
    texts: tuple[str, ...] = ()   # its visible texts, when they were asked


@dataclass(frozen=True)
class Said:
    kind: str               # "progress" | "end"
    window: int
    text: str
    front: bool = False     # its window was in front at the last look


@dataclass
class _Seen:
    """One bar of the window, followed or not."""

    percent: float | None
    grown: int = 0
    fell: bool = False      # it started again: the bar of one file, beside that of all


@dataclass
class _Wait:
    key: tuple
    percent: float | None
    start: float            # when it began to move (without a percentage: when it was seen)
    since: float            # when the value last changed
    front_at: float         # when its window was last in front
    title: str = ""
    front: bool = True
    grown: int = 0          # how many times the value grew
    fallen: int = 0         # and how many times it turned back from halfway: a level (a microphone) always does
    rising: bool = False    # the last change was a growth
    real: bool = False      # it is a wait: from here on its end is said
    ten: int = 0            # the last ten said or passed
    said_at: float = float("-inf")
    stalled: bool = False
    maximum_at: float | None = None
    ended: bool = False
    texts: tuple[str, ...] = ()   # those of the start
    last: tuple[str, ...] = ()    # and the last ones before the end
    bars: dict[tuple, _Seen] = field(default_factory=dict)


def bare(text: str) -> str:
    """The text without its digits: two that differ only there are the same one, with a counter inside."""
    return " ".join(re.sub(r"\d+", "", text).split())


def _counts(text: str) -> bool | None:
    """Whether the text counts something; None if it is not a count (a percentage, a time, no words, no digits)."""
    numbers = re.findall(r"\d+", text)
    if not numbers or not bare(text) or re.search(r"\d\s*%|%\s*\d|\d:\d", text):
        return None
    return any(int(n) for n in numbers)


def new_texts(before: tuple[str, ...], after: tuple[str, ...]) -> list[str]:
    """The texts that were not there before. One whose digits alone changed (a time left, a count) is not new, unless it
    counted nothing and now does: «Failed: 0» and then «Failed: 3»."""
    known, out, room = {bare(t) for t in before}, [], TEXTS_LONG
    nothing = {bare(t) for t in before if _counts(t) is False}
    for text in after:
        text = " ".join(text.split())[:room]
        if not text or bare(text) in known - nothing or bare(text) in known and not _counts(text):
            continue
        known.add(bare(text))
        nothing.discard(bare(text))
        out.append(text)
        room -= len(text)
        if len(out) == TEXTS_MAX or room <= 0:
            break
    return out


def say_percent(value: float) -> str:
    return _("{percent} percent").format(percent=int(value))


def _plain_title(title: str) -> str:
    """Without the percentage some titles carry («Completing: 25%»): it would be an old one."""
    return re.sub(r"[\s:(\-]*\d+(?:[.,]\d+)?\s*%\)?[\s:\-]*", " ", title).strip()


@dataclass
class ProgressWatch:
    """The operations followed, by window."""

    waits: dict[int, _Wait] = field(default_factory=dict)

    def tracked(self) -> set[int]:
        """The windows to look at every second: not those whose bar stands still or has ended."""
        return {h for h, w in self.waits.items() if not w.ended and (w.real or w.grown or w.percent is None)}

    def waiting(self, window: int | None = None) -> bool:
        """A wait is under way (in that window, if given)."""
        return any(w.real and not w.ended for h, w in self.waits.items() if window in (None, h))

    def knows(self, window: int) -> bool:
        """A bar has been seen in that window."""
        return window in self.waits

    def ending(self, window: int) -> bool:
        """The bar of that window is at the maximum, and it is not sure yet that this is the end."""
        w = self.waits.get(window)
        return bool(w and w.real and not w.ended and w.maximum_at is not None)

    def look(self, looks: list[Look], now: float) -> list[Said]:
        out = []
        for one in looks:
            said = self._one(one, now)
            if said:
                out.append(said)
        while len(self.waits) > WINDOWS_MAX:
            del self.waits[min(self.waits, key=lambda h: self.waits[h].front_at)]
        return out

    def _one(self, look: Look, now: float) -> Said | None:
        w = self.waits.get(look.window)
        if w and look.alive:
            w.title, w.front = look.title or w.title, look.front
            if look.front:
                w.front_at = now
        if not look.alive:
            return self._gone(look, w, now, _("The window of the operation closed"))
        if not look.answered:
            return None
        if not look.bars:
            if w and w.percent is None:
                return self._gone(look, w, now, _("Wait over"))
            return self._gone(look, w, now, w and _("Progress bar gone at {percent}").format(
                percent=say_percent(w.percent or 0)))
        if w is None:
            bar = max(look.bars, key=lambda b: (bool(b.name), b.area))
            if look.front:   # a bar never seen in front is nobody's wait
                self.waits[look.window] = _Wait(bar.key, bar.percent, now, now, now, look.title, texts=look.texts,
                                                last=look.texts, bars={b.key: _Seen(b.percent) for b in look.bars})
            return None
        self._move(w, self._which(w, look.bars, now), now)
        if look.texts and w.maximum_at is None:
            # The first ones stay those of the start: an error shown halfway is still new at the end.
            w.texts, w.last = w.texts or look.texts, look.texts
        if not w.real and not look.front:
            del self.waits[look.window]
            return None
        return self._say(look, w, now)

    def _which(self, w: _Wait, bars: tuple[Bar, ...], now: float) -> Bar:
        """The bar that tells the operation: one that moves and, of two, that of all the files and not of each one."""
        before, w.bars = w.bars, {}
        for b in bars:
            seen = w.bars[b.key] = before.get(b.key) or _Seen(b.percent)
            if b.percent is not None and seen.percent is not None:
                seen.grown += b.percent > seen.percent
                seen.fell = seen.fell or seen.percent - b.percent >= NEW_PHASE
            seen.percent = b.percent

        def worth(b: Bar) -> tuple:
            s = w.bars[b.key]
            moves = s.grown > 0
            return (moves, moves and (s.percent or 0) < 100, not s.fell, b.key == w.key, bool(b.name), b.area)

        best = max(bars, key=worth)
        if best.key == w.key or w.key not in w.bars:   # the same one, or the one that has taken its place
            return best
        old = before.get(best.key)
        w.key, w.percent, w.grown, w.fallen = best.key, old.percent if old else None, w.bars[best.key].grown, 0
        w.rising, w.maximum_at, w.stalled, w.since = False, None, False, now
        w.ten = int((best.percent or 0) // TEN) * TEN if w.real else 0
        if not w.real:
            w.start = now
        return best

    def _move(self, w: _Wait, bar: Bar, now: float) -> None:
        """The new value of the bar in the wait."""
        old, new, w.key, w.percent = w.percent, bar.percent, bar.key, bar.percent
        if new is None:
            w.maximum_at = None
            w.real = w.real or now - w.start >= SHORTEST
            return
        if w.ended and new < 100:   # the same bar again, for another operation
            w.start, w.since, w.real, w.ended, w.stalled = now, now, False, False, False
            w.grown = w.fallen = 0
            w.texts = w.last = ()
            w.ten, w.maximum_at = int(new // TEN) * TEN, None
            return
        if old is not None and old < NEAR_END and old - new >= NEW_PHASE / 2 and w.rising:
            w.fallen += 1   # once for a whole way back: an installation that is undone goes back to zero
        if old is not None and new != old:
            w.rising = new > old
        if old is None or old - new >= NEW_PHASE:
            w.ten, w.since, w.stalled = int(new // TEN) * TEN, now, False
        elif new > old:
            w.grown, w.since, w.stalled = w.grown + 1, now, False
        elif new < old:
            w.since, w.stalled = now, False
        elif not w.grown and not w.real:
            w.start = now     # it has not started yet
        # An operation may turn back once or twice, a level does it as often as it grows.
        w.real = (w.real or w.grown >= 2) and w.fallen * 4 <= w.grown
        if new < 100:
            w.maximum_at = None
        elif w.maximum_at is None:
            w.maximum_at = now

    def _say(self, look: Look, w: _Wait, now: float) -> Said | None:
        if w.ended or not w.real:
            return None
        if w.maximum_at is not None:
            return self._end(look, w, now, _("Completed")) if now - w.maximum_at >= AT_MAXIMUM else None
        if not w.front or now - w.start < SHORTEST:
            return None
        text = ""
        if w.percent is None:
            if now - w.said_at >= STILL_WAITING:
                text = _("Operation in progress")
        elif now - w.since >= STALLED:
            if not w.stalled:
                w.stalled, text = True, _("Stalled at {percent}").format(percent=say_percent(w.percent))
        else:
            ten = int(w.percent // TEN) * TEN
            if ten > w.ten and now - w.said_at >= BETWEEN:
                w.ten, text = ten, say_percent(ten)
        if not text:
            return None
        w.said_at = now
        return Said("progress", look.window, text)

    def _gone(self, look: Look, w: _Wait | None, now: float, outcome: str | None) -> Said | None:
        """The bar or its window is no longer there."""
        if w is None:
            return None
        del self.waits[look.window]
        if w.ended or not w.real:
            return None
        return self._end(look, w, now, _("Completed") if w.maximum_at is not None else outcome or "")

    def _end(self, look: Look, w: _Wait, now: float, outcome: str) -> Said | None:
        w.ended = True
        if (w.maximum_at or now) - w.start < SHORTEST:
            return None
        new = new_texts(w.texts, look.texts)
        text = ". ".join(t.rstrip(".") for t in new) or outcome
        if new and (not w.texts or not new_texts(w.last, look.texts)):
            # Already there before the end, or who knows since when: a file's name or an error. Never «Completed».
            text = _("Operation ended") + ". " + text
        title = "" if w.front else _plain_title(w.title)
        return Said("end", look.window, f"{title}: {text}" if title else text, w.front)
