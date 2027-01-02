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

When the text around the last line read is no longer there (the screen was cleared) nothing is said until the prompt of
the shell is back.

No text of the terminal goes in the logs.
"""

import re

TAIL = 20000     # UTF-16 units read at once, at most
_BEFORE = 200    # units before the last line read that must still be there
_LINE = 1000     # units of the line of the cursor looked at for the prompt
_ENOUGH = 40     # units that tell a place from another, when it has moved (the history has lost its start)
_SHELL = re.compile(r"[$%#>❯] ?$")      # how the prompt of a shell ends
_NO_NEWLINE = re.compile(r"[%#] {2,}$")  # what zsh adds to an output without a line break at its end


def units(s: str) -> str:
    """The text with one character for each UTF-16 unit: the positions of macOS are its indexes."""
    if not s or max(s) < "\U00010000":
        return s
    raw = s.encode("utf-16-le", "surrogatepass")
    return "".join(chr(int.from_bytes(raw[i:i + 2], "little")) for i in range(0, len(raw), 2))


def _text(s: str) -> str:
    """Back from units."""
    return s.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


def _common(a: str, b: str) -> str:
    n = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return a[:n]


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


class Output:
    """Follows a terminal. read(start, length) gives a piece of its text, in units; program(length) is full_screen."""

    def __init__(self, read, program=lambda length: 0):
        self._read, self._program = read, program
        self._at = 0        # where the last line read starts (or its prompt)
        self._before = ""   # the text before it
        self._head = ""     # how that line starts: the prompt
        self._prompt = ""   # the last prompt that was not empty
        self._found = 0     # the full-screen program that was already there
        self.more = False   # the last new_lines left out the start of a long output

    def start(self, cursor: int) -> None:
        """From here on: what is already there is not output."""
        begin = max(0, cursor - TAIL)
        text = self._read(begin, cursor - begin)
        self._stand(begin, text, text.rfind("\n") + 1)

    def arrive(self, length: int, cursor: int) -> None:
        """start, where a full-screen program may be running already."""
        self.start(cursor)
        self._found = 0 if self._shell_is_back(length, cursor) else self._program(length)

    def _in_program(self, length: int) -> bool:
        start = self._program(length)
        self._found = start if start == self._found else 0
        return start > self._at or self._found > 0

    def _stand(self, begin: int, text: str, line: int) -> None:
        """The last line read is at `line` of the text that starts at `begin`."""
        self._at, self._head = begin + line, text[line:]
        self._before = text[max(0, line - _BEFORE):line]
        self._prompt = self._head if self._head.strip() else self._prompt

    def _again(self, cursor: int) -> bool:
        """Finds the last line read; False if the screen has been drawn again."""
        begin = self._at - len(self._before)
        if cursor >= self._at and self._read(begin, len(self._before)) == self._before:
            now = self._read(self._at, min(cursor - self._at, TAIL))
            if now.startswith(self._head) or "\n" not in now:
                return True
        known = self._before + self._head
        if len(known) < _ENOUGH:
            return False
        begin = max(0, cursor - TAIL)
        found = self._read(begin, cursor - begin).rfind(known)
        if found < 0:
            return False
        self._at = begin + found + len(self._before)
        return True

    def _line(self, cursor: int) -> str:
        begin = max(0, cursor - _LINE)
        return self._read(begin, cursor - begin).rpartition("\n")[2]

    def _at_prompt(self, length: int, cursor: int) -> bool:
        """The shell waits for a command: the cursor right after its prompt, with nothing below."""
        return length == cursor and bool(self._prompt) and self._line(cursor).endswith(self._prompt)

    def _shell_is_back(self, length: int, cursor: int) -> bool:
        """The screen was cleared, and the cursor is after a prompt, known or not, with nothing below."""
        if length > cursor:
            return False
        line = self._line(cursor)
        return bool(self._prompt and line.startswith(self._prompt)) or bool(_SHELL.search(line))

    def new_lines(self, length: int, cursor: int) -> list[str]:
        """The lines written since the last time, without the command and the prompt."""
        self.more = False
        if not self._at_prompt(length, cursor) and self._in_program(length):
            return []
        if not self._again(cursor):
            if self._shell_is_back(length, cursor):
                self.start(cursor)
            return []
        begin = max(self._at, cursor - TAIL)
        self.more = begin > self._at
        text = self._read(begin, cursor - begin)
        if "\n" not in text:
            if not self.more:   # still on the same line: one is typing, or a percentage goes up
                self._head = _common(self._head, text) if self._head else text
                self._prompt = self._head if self._head.strip() else self._prompt
            return []
        lines = text.split("\n")
        # The first line is the one of the command, or one cut by TAIL. Not when an output was waited for on an empty
        # line; but there the prompt may have come too, and a command after it.
        typed = bool(self._head) or bool(self._prompt and lines[0].startswith(self._prompt))
        first = 1 if typed or self.more else 0
        last, line = lines[-1], len(text) - len(lines[-1])
        out = lines[first:-1]
        if self._prompt and last != self._prompt and last.endswith(self._prompt):
            rest = last[:-len(self._prompt)]   # an output without a line break at its end: the prompt is beside it
            line += len(rest)
            out.append(_NO_NEWLINE.sub("", rest))
        known = self._read(max(0, begin + line - _BEFORE), min(_BEFORE, begin + line))
        self._stand(begin, text, line)
        self._before = known
        return [_text(r).rstrip() for r in out]
