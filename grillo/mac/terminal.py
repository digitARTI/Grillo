# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The output of the commands in the Terminal of macOS: which text is new.

Measured live (macOS 15): the text area holds the whole history, by logical lines (a line wrapped on the screen has no
line break), and the cursor is at its end. How long it is, where the cursor is and a piece of the text cost 0.1-0.3 ms
each even with 2 million characters; its whole value 5-11 ms. So the value is never asked, only the text after the
last line read, TAIL characters at most.

A full-screen program (less, nano, vim, top) has a screen of its own, which the Terminal puts after the whole text of
before, empty rows included, and takes away when it ends. The text of before always ends with an empty row: so with such
a program the last rows, as many as the window has, come after an empty one (full_screen), and the last command is above
them (after "clear" it is among them). Nothing is said then, unless the prompt is at the cursor; an output that only
looks so is said as soon as it goes on.

What is new comes from comparing the last KEEP characters read with what is there now: a program can write its last line
again (a percentage), or some lines above, or empty the history. The line of the cursor, without a line break, is open:
it is said when it has been still for a while (a question), and then only what is added to it.

What the user types is on the screen like the rest: it is told from the output with the letters that have appeared
(echo.py), kept in memory for RECENT seconds (Typed). No text of the terminal goes in the logs.
"""

import re
import threading
from collections import Counter

TAIL = 20000     # UTF-16 units read at once, at most
KEEP = 1500      # units before the line of the cursor compared with what is there now
_BEFORE = 200    # units looked for when the text has moved (the history has lost its start)
_LINE = 1000     # units of the line of the cursor looked at for the prompt
_ENOUGH = 40     # units that tell a place from another
RECENT = 2.0     # seconds in which what was typed can still appear (a slow connection)
_ECHO = 0.15     # a key just before the last reading may not have been on the screen yet
_SHELL = re.compile(r"(?:[$#>❯]|(?<!\d)%) ?$")   # how the prompt of a shell ends; 50% is not one
_NO_NEWLINE = re.compile(r"[%#] {2,}$")  # what zsh adds to an output without a line break at its end
_NUMBERS = re.compile(r"\d[\d.,:]*\s?(?:[kKMGT]?i?[bB](?:/s)?\b)?|[\W_]+")


def units(s: str) -> str:
    """The text with one character for each UTF-16 unit: the positions of macOS are its indexes."""
    if not s or max(s) < "\U00010000":
        return s
    raw = s.encode("utf-16-le", "surrogatepass")
    return "".join(chr(int.from_bytes(raw[i:i + 2], "little")) for i in range(0, len(raw), 2))


def plain(s: str) -> str:
    """Back from units."""
    return s.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


def _common(a: str, b: str) -> int:
    """How many characters at the start are the same."""
    return next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))


def _words(line: str) -> str:
    """The line without numbers and signs: what stays the same while a progress goes on."""
    return _NUMBERS.sub("", line)


def full_screen(length: int, rows: int, columns: int, row_of, row_start, read) -> int:
    """Where the screen of a full-screen program may start, 0 if there is none. length: of the text as the Terminal
    says it, without the empty rows at its end; rows, columns: of the window; row_of(index): the screen row of a
    position, None beyond the end; row_start(row): where it starts."""
    low, high = length, length + rows * (columns + 1) + 1   # the end of the text, empty rows included
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (low, middle) if row_of(middle) is None else (middle, high)
    last = row_of(low)
    first = last - rows + 1 if isinstance(last, int) else 0
    if first <= 0:
        return 0    # the text is not longer than the window
    start = row_start(first)
    return start if isinstance(start, int) and start >= 2 and read(start - 2, 2) == "\n\n" else 0


class Typed:
    """What the user types, to tell it from the output: only what has appeared on the screen (echo.py). press comes from
    the reader's thread, the rest from the one that reads the Terminal."""

    def __init__(self):
        self._lock = threading.Lock()
        self._lines: list[tuple[str, float]] = []   # typed up to Return
        self._part, self._last, self._paste = "", -1e9, -1e9
        self.any = self.pasted = False   # since the last reading

    def press(self, vk: int, character: bool, now: float) -> None:
        """A key; character: it writes one (which one is told by appeared, if it appears)."""
        if vk in MODIFIERS:
            return
        with self._lock:
            if now - self._last > RECENT:
                self._part = ""
            self._last = now
            if vk == 0x0D:
                self._paste = -1e9
            elif vk != 0x08 and not character:
                self._part = ""
                if vk == 0x56:   # Command+V: what it holds is not known
                    self._paste = now

    def appeared(self, character: str) -> None:
        with self._lock:
            self._part += character

    def deleted(self) -> None:
        with self._lock:
            self._part = self._part[:-1]

    def returned(self, now: float) -> None:
        with self._lock:
            self._lines.append((self._part, now))
            self._part = ""

    def look(self, now: float, before: float) -> None:
        """A reading starts; before: when the one before was."""
        with self._lock:
            self.any = self._last > before - _ECHO
            self.pasted = self._paste > before - _ECHO
            self._lines = [(line, t) for line, t in self._lines if now - t < RECENT]
            if now - self._last > RECENT:
                self._part = ""

    def without(self, line: str) -> str | None:
        """A line of the screen without what was typed at its end; None if it was only that."""
        line = line.rstrip()
        with self._lock:
            for i, (typed, _t) in enumerate(self._lines):
                typed = typed.strip()
                if typed and line.endswith(typed):
                    del self._lines[:i + 1]
                    return line[:-len(typed)].rstrip() or None
        return line

    def without_part(self, line: str) -> str:
        """The open line without what is being typed."""
        with self._lock:
            part = self._part
        return line[:-len(part)] if part and line.endswith(part) else line


MODIFIERS = {0x10, 0x11, 0x12, 0x14, 0x5B, 0x5C, *range(0xA0, 0xA6)}


class Output:
    """Follows a terminal. read(start, length) gives a piece of its text, in units; program(length) is full_screen."""

    def __init__(self, read, program=lambda length: 0):
        self._read, self._program = read, program
        self._begin = 0      # where the text kept starts
        self._kept = ""      # that text, up to the cursor; its last line is the open one
        self._open = ""
        self._first = ""     # how the whole history starts: it changes when it is emptied or cut
        self._prompt = ""    # the last prompt of a shell
        self._base = None    # the open line before the user typed on it
        self._unsaid = ""    # what of the open line has still to be said
        self._said = ""      # the open line, when a part of it was last said
        self._rewritten = False  # the open line has been written again
        self._found = 0      # the full-screen program that was already there
        self._under = False  # the text kept is the one of that program
        self.more = False    # the last new_lines left out the start of a long output

    @property
    def _at(self) -> int:
        return self._begin + len(self._kept) - len(self._open)

    def start(self, cursor: int) -> None:
        """From here on: what is already there is not output."""
        begin = max(0, cursor - KEEP - _LINE)
        self._stand(begin, self._read(begin, cursor - begin))
        self._new_open(self._open)
        self._unsaid = ""
        self._learn(self._open)
        self._first = self._read(0, min(cursor, 100))

    def arrive(self, length: int, cursor: int) -> None:
        """start, where a full-screen program may be running already."""
        self.start(cursor)
        self._found = 0 if self._shell_is_back(length, cursor) else self._program(length)
        self._under = self._found > 0

    def _in_program(self, length: int) -> bool:
        start = self._program(length)
        self._found = start if start == self._found else 0
        return start > self._at or self._found > 0

    def _stand(self, begin: int, text: str) -> None:
        """Keeps the end of this text, which goes up to the cursor."""
        line = text.rfind("\n") + 1
        cut = max(0, line - KEEP)
        self._begin, self._kept, self._open = begin + cut, text[cut:], text[line:]

    def _learn(self, line: str) -> None:
        if _SHELL.search(line):
            self._prompt = line

    def _line(self, cursor: int) -> str:
        begin = max(0, cursor - _LINE)
        return self._read(begin, cursor - begin).rpartition("\n")[2]

    def _at_prompt(self, length: int, cursor: int) -> bool:
        """The shell waits for a command: the cursor right after its prompt, with nothing below."""
        return length == cursor and bool(self._prompt) and self._line(cursor).endswith(self._prompt)

    def _shell_is_back(self, length: int, cursor: int) -> bool:
        """The cursor is after a prompt, known or not, with nothing below."""
        if length > cursor:
            return False
        line = self._line(cursor)
        return bool(self._prompt and line.startswith(self._prompt)) or bool(_SHELL.search(line))

    # --- what is new ------------------------------------------------------------------------------

    def _compare(self, cursor: int) -> tuple[int, str, int | None]:
        """(where the text starts, the text from there to the cursor, how much of its start was already there). The
        last is None when nothing kept is there any more: the screen was cleared, or the history cut."""
        closed = len(self._kept) - len(self._open)
        now = self._read(self._begin, min(cursor - self._begin, TAIL)) if cursor > self._begin else ""
        same = _common(self._kept, now)
        if same >= min(closed, _ENOUGH):
            return self._begin, now, same
        begin = max(0, cursor - TAIL)
        tail = self._read(begin, cursor - begin)
        for known in (self._kept[max(0, closed - _BEFORE):], self._kept[max(0, closed - _BEFORE):closed]):
            found = tail.rfind(known) if len(known) >= _ENOUGH else -1
            if found >= 0:
                self._kept = self._kept[max(0, closed - _BEFORE):]
                self._begin, now = begin + found, tail[found:]
                return self._begin, now, _common(self._kept, now)
        if self._read(0, len(self._first)) == self._first and self._begin < cursor:
            begin = max(begin, self._begin)   # the history is the same: only what was kept has been written again
        return begin, tail[len(tail) - (cursor - begin):], None

    def new_lines(self, length: int, cursor: int, typed: Typed | None = None) -> list[str]:
        """The lines written since the last time, without the command and the prompt. The open line: see open_line."""
        typed = typed or Typed()
        self.more = False
        if not self._at_prompt(length, cursor) and self._in_program(length):
            self._unsaid = ""
            return []
        begin, text, same = self._compare(cursor)
        if same is None and self._under:   # the program that was there on arriving has ended
            self.start(cursor)
            self._under = False
            return []
        self._under = False
        closed, old = len(self._kept) - len(self._open), self._open
        out: list[str] = []
        if cursor - begin > len(text):    # more than TAIL: the end counts
            begin, same = cursor - TAIL, None
            text = self._read(begin, TAIL)
        if same is None:
            lines = text.split("\n")
            self.more = begin == cursor - TAIL
            if self.more:
                lines = lines[1:] or [""]   # the first is cut
            else:
                lines = self._not_there(lines, self._kept.split("\n"), exact=True)
            self._first = self._read(0, min(cursor, 100))
            fresh = True
        else:
            start = closed if same >= closed else self._kept.rfind("\n", 0, same) + 1
            lines = text[start:].split("\n")
            fresh = start < closed or len(lines) > 1
            if start == closed:
                out = self._same_line(lines.pop(0), fresh, typed)
            else:   # some lines above have been written again
                before = self._kept[start:].split("\n")
                lines = self._not_there(lines, before if not self._unsaid else before[:-1], exact=False)
        self._stand(begin, text)
        if fresh:
            last = lines.pop()
            out += self._middle(lines, last, typed)
            if same is not None and last == old and start < closed:
                pass   # the same open line, below the lines written again
            else:
                rest = self._new_open(last, typed)
                out += [rest] if rest else []
        return [plain(r).rstrip() for r in out]

    @staticmethod
    def _not_there(lines: list[str], before: list[str], exact: bool) -> list[str]:
        """The closed lines that were not there, and the last one. exact: otherwise one that changes only in its
        numbers is the same (a progress)."""
        there, words = Counter(before), {_words(r) for r in before} - {""}
        new = []
        for r in lines[:-1]:
            if there[r] > 0:
                there[r] -= 1
            elif exact or _words(r) not in words:
                new.append(r)
        return [*new, lines[-1]]

    def _same_line(self, line: str, closed: bool, typed: Typed) -> list[str]:
        """The open line is now this one; closed: with its line break."""
        old, prompt = self._open, self._prompt
        at_prompt = bool(prompt) and old.startswith(prompt)
        if closed and not old and not (prompt and line.startswith(prompt)):
            rest = typed.without(line) if typed.any else line   # nothing was there: output, or what was typed for it
            return [] if rest is None else [rest]
        if not closed and not old and not (prompt and line.startswith(prompt)):
            self._unsaid = "" if typed.pasted else typed.without_part(line)
            return []
        typing = typed.any or at_prompt
        if not old and prompt and line.startswith(prompt):
            typing = True     # the prompt came, and a command after it
        if typing and (line.startswith(old) or not closed or at_prompt
                       or line.startswith(prompt or "\n") or self._base and line.startswith(self._base)):
            if line != old or closed:
                if typed.any:
                    self._learn(old)
                if self._base is None:
                    self._base = old[:_common(old, line)]
                self._unsaid = ""
            if closed:
                typed.without(line)
            return []
        if line.startswith(old):
            rest = line[len(old):]
            if rest and not self._unsaid and old[-1:].isalnum() and rest[0].isalnum():
                self._unsaid = line    # half a word was said: from the start
            else:
                self._unsaid += rest
            if not closed or not self._unsaid.strip() or self._rewritten and not _words(line):
                return []    # the last: a percentage that has ended
            return [self._unsaid]
        self._rewritten = True
        self._unsaid = line
        if closed and (not _words(line) or line.strip() == self._said.strip()):
            return []    # a percentage that has ended
        return [typed.without(line) or ""] if closed else []

    def _middle(self, lines: list[str], last: str, typed: Typed) -> list[str]:
        """The closed lines without what was typed."""
        prompt = self._prompt
        if typed.pasted and not (prompt and last.endswith(prompt)):
            return []   # what was pasted, or that and its output: they cannot be told apart
        out = []
        for r in lines:
            if prompt and r.startswith(prompt) and (typed.any or len(prompt.strip()) > 3):
                typed.without(r)
                continue
            rest = typed.without(r) if typed.any else r
            out += [] if rest is None else [rest]
        return out

    def _new_open(self, line: str, typed: Typed | None = None) -> str:
        """Another line is the open one. Gives the output that is before the prompt on it."""
        self._base, self._rewritten, self._said, self._unsaid = None, False, "", ""
        prompt = self._prompt
        if prompt and line.endswith(prompt):   # an output without a line break at its end: the prompt is beside it
            self._open = prompt
            return _NO_NEWLINE.sub("", line[:-len(prompt)])
        if not (prompt and line.startswith(prompt)) and not (typed and typed.pasted):
            self._unsaid = typed.without_part(line) if typed else line
        return ""

    @property
    def waiting(self) -> bool:
        """There is something to say on the open line, if it stays still: not a number that may be going up."""
        said = self._unsaid
        if not re.search(r"[^\W\d_]|\?", said):
            return False
        return not (self._rewritten and self._said and _words(self._open) == _words(self._said))

    def open_line(self) -> list[str]:
        """What has still to be said of the open line, which has been still for a while."""
        if not self.waiting:
            return []
        said, self._unsaid, self._said = self._unsaid, "", self._open
        return [plain(said).rstrip()]
