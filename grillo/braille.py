# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What goes on the braille bar: regions, window, cursor, messages, routing keys.

Pure logic, modeled on NVDA (see reports/Barre braille negli screen reader.md): no Windows, no
driver, no reading the time on its own. Whoever uses it passes the instant of the messages
(`message`) and calls `timestamp` so that they expire, as with gestures.py.

Three things can go on the bar:
- an element (`element`), from the parts the reader composes with reader.parts, written as
  braille_presentation.py says: by default the whole name, the role and the abbreviated states;
- a line of text with the cursor (`text`): the window moves so that the cursor fits in it;
- a message (`message`): it covers the rest for `message_duration` seconds, then what was there
  before comes back, or what arrived in the meantime. A routing key closes it earlier.

The translation into braille is a separate step (`translate`): it receives the text and returns the
cells and the two maps between characters and cells, because one character can take several cells
(the capital sign) and a routing key must know which character it matches. The default one puts one
character in each cell as it is: it serves the tests and the fake display. The real one (liblouis,
with the Italian 6 and 8 dot tables) comes with the first driver.

The display is any object with `cells` (how many it has) and `write(cells, cursor)`: the cells are
always a whole row, the cursor is the index of the cell where it is, or None. With display None
nothing is shown, but the state is kept: when a bar connects, it already knows what to show.
"""

import time
from typing import Callable, Protocol

from .braille_presentation import Presentation

MESSAGE_DURATION = 4.0   # seconds a message stays on the bar
CELLS_WITHOUT_DISPLAY = 40

Translator = Callable[[str], tuple[list, list[int], list[int]]]

class Display(Protocol):
    cells: int

    def write(self, cells: list, cursor: int | None) -> None: ...


def one_char_one_cell(text: str) -> tuple[list, list[int], list[int]]:
    """The test translator: each character is one cell, as it is."""
    positions = list(range(len(text)))
    return list(text), positions, positions[:]


class _Region:
    """A translated text: the cells, the maps between characters and cells, the cursor cell."""

    def __init__(self, text: str, translate: Translator, cursor: int | None = None,
                 selection: tuple[int, int] | None = None, formats: list[tuple[int, int]] | None = None):
        self.text, self.position, self.selection, self.formats = text, cursor, selection, formats
        self.cells, self.from_text, self.to_text = translate(text)
        self.marked: set[int] = set()   # the cells of the selection: dots 7 and 8 (see Braille.highlight)
        for begin, end in ([selection] if selection else []) + list(formats or []):
            begin, end = max(0, begin), min(len(text), end)
            self.marked |= {j for j, i in enumerate(self.to_text) if begin <= i < end}
        self.cursor: int | None = None   # the cursor cell
        if cursor is not None:
            cursor = max(0, min(cursor, len(text)))
            # At the end of the line the cursor is in the cell after the last one, which stays empty.
            self.cursor = self.from_text[cursor] if cursor < len(text) else len(self.cells)
        self.with_cursor = cursor is not None

    def wrap(self, columns: int, empty_one) -> None:
        """On a multi-row bar: words are not split between one row and the next. Where a word does not
        fit, the row ends with empty cells and the word starts on the next row. The maps between characters and
        cells, the cursor and the marked cells follow the new cells."""
        n = len(self.cells)
        if columns <= 0 or n <= columns:
            return
        spaces = {j for j, i in enumerate(self.to_text) if i < len(self.text) and self.text[i].isspace()}
        old_cells: list[int | None] = []   # for each new cell, the one before (None: filler)
        skipped: list[int] = []          # spaces at the start of a row, which are not shown
        j = 0
        while j < n:
            if old_cells and j in spaces and len(old_cells) % columns == 0:
                skipped.append(j)        # the row above was full: the space between the two rows is not needed
                j += 1
                continue
            end = min(n, j + columns)
            if end < n and end not in spaces and (end - 1) not in spaces:
                k = max((x for x in range(j, end) if x in spaces), default=None)
                if k is not None:
                    end = k + 1          # the row ends with the space: the word goes below
            old_cells += list(range(j, end))
            if end < n:
                old_cells += [None] * (columns - (end - j))
            j = end
        new_of = {v: k for k, v in enumerate(old_cells) if v is not None}
        for v in skipped:   # a skipped space leads to the first cell of the next row
            new_of[v] = min((k for k, w in enumerate(old_cells) if w is not None and w > v), default=len(old_cells))
        cells = [self.cells[v] if v is not None else empty_one for v in old_cells]
        to_text, next_one = [0] * len(old_cells), len(self.text)
        for k in range(len(old_cells) - 1, -1, -1):   # a filler leads to the character that comes after
            if old_cells[k] is not None:
                next_one = self.to_text[old_cells[k]]
            to_text[k] = next_one
        self.from_text = [new_of[c] for c in self.from_text]
        if self.cursor is not None:
            self.cursor = len(cells) if self.cursor >= n else new_of[self.cursor]
        self.marked = {new_of[c] for c in self.marked if c not in skipped}
        self.cells, self.to_text = cells, to_text

    def length(self) -> int:
        return len(self.cells) + (1 if self.cursor == len(self.cells) else 0)

    def character(self, cell: int) -> int | None:
        """The character that matches a cell; after the last one, the end of the text."""
        if 0 <= cell < len(self.to_text):
            return self.to_text[cell]
        if cell == len(self.cells):
            return len(self.text)
        return None


def dots_7_8(cell):
    """How a selected cell is marked: dots 7 and 8 added (the test cells, which are text, stay as they are)."""
    return cell | 0xC0 if isinstance(cell, int) else cell


class Braille:
    def __init__(self, display: Display | None, translate: Translator = one_char_one_cell,
                 message_duration: float = MESSAGE_DURATION, empty_one=" ", highlight=dots_7_8):
        self.display = display
        self.presentation = Presentation()       # how an element is written (braille_presentation.py)
        self.highlight = highlight
        self.empty_one = empty_one                      # the cell without dots: " " with the test translator, 0 with liblouis
        self.translate = translate
        self.message_duration = message_duration
        self._below: _Region | None = None     # the element or the line of text
        self._begin = 0                        # the first cell of the window over _under
        self._message: _Region | None = None
        self._message_start = 0
        self._message_end: float | None = None
        self._fixed = False                     # the message stays until it is closed (a question)
        self.version = 0                       # goes up with every new element, line or reading (see the reader's braille echo)

    @property
    def cells(self) -> int:
        return self.display.cells if self.display else CELLS_WITHOUT_DISPLAY

    def _region(self, text: str, cursor: int | None = None, selection=None, formats=None) -> _Region:
        r = _Region(text, self.translate, cursor, selection, formats)
        lines = getattr(self.display, "lines", 1) if self.display else 1
        if lines > 1:
            r.wrap(self.cells // lines, self.empty_one)
        return r

    # --- the bar and the translation ----------------------------------------------------------------

    def connect(self, display: Display | None) -> None:
        """A bar has connected (or disconnected, with None): shows what is there at once."""
        changed = display is not self.display
        self.display = display
        if changed:
            self._redo()
        if self._below and self._below.with_cursor:
            self._begin = self._window_with(self._below.cursor)
        else:
            self._begin = 0
        self._message_start = 0
        self._show()

    def change_translator(self, translate: Translator, empty_one=None) -> None:
        """Another table: what is on the bar is translated again."""
        self.translate = translate
        if empty_one is not None:
            self.empty_one = empty_one
        self._redo()
        self.connect(self.display)

    def _redo(self) -> None:
        """The regions are redone: another table, or another bar (with more rows the line break changes)."""
        if self._below:
            s = self._below
            self._below = self._region(s.text, s.position, s.selection, s.formats)
        if self._message:
            self._message = self._region(self._message.text)

    def with_cursor(self) -> bool:
        """The bar has a line of text with the cursor (not an element, not a message)."""
        return not self._message and bool(self._below and self._below.with_cursor)

    def has_message(self) -> bool:
        return self._message is not None

    # --- what comes from the reader -----------------------------------------------------------

    def element(self, parts: list[tuple[str, str]], app: str = "", kind: str = "") -> None:
        """An element with the focus or reached by navigation: shown from the start, as the
        presentation wants (braille_presentation.py)."""
        text = self.presentation.text(parts, app, kind)
        self._below, self._begin = self._region(text), 0
        self.version += 1
        self._show()

    def text(self, line: str, position: int, selection: tuple[int, int] | None = None,
              formats: list[tuple[int, int]] | None = None) -> None:
        """The cursor's line in a field or in a document, and how many characters come before it. selection:
        from which to which character of the line is selected; formats: the bold, italic or underlined
        runs. Both have dots 7 and 8."""
        self._below = self._region(line, position, selection, formats)
        self._begin = self._window_with(self._below.cursor)
        self.version += 1
        self._show()

    def reading(self, text: str, resume: bool = False) -> None:
        """A text to read by scrolling, without a cursor: the sentence of continuous reading, what a command
        says, the assistant's answer. From the start; with resume, if the new text continues the previous
        one (an answer that arrives in pieces), the window stays where the user moved it."""
        stays = (resume and self._below is not None and not self._below.with_cursor
                 and text.startswith(self._below.text))
        begin = self._begin if stays else 0
        self._below, self._begin = self._region(text), begin
        self.version += 1
        self._show()

    def message(self, text: str, now: float, duration: float | None = None) -> None:
        """A notice above the rest. duration: seconds (None: the one in the settings; 0: until it is
        closed with close_message or with a routing key)."""
        if self._fixed and duration != 0:
            return   # there is a question waiting for an answer: a notice does not cover it (it stays in the log)
        self._message, self._message_start = self._region(text), 0
        d = self.message_duration if duration is None else duration
        self._message_end = now + d if d else None
        self._fixed = d == 0
        self._show()

    def close_message(self) -> None:
        self._fixed = False
        if self._message is not None:
            self._close_message()

    def char_at_cell(self, cell: int) -> str | None:
        """The character shown under a cell of the window (study mode says it)."""
        region, begin = (self._message, self._message_start) if self._message else (self._below, self._begin)
        if not region or not 0 <= cell < self.cells:
            return None
        i = region.character(begin + cell)
        return region.text[i] if i is not None and i < len(region.text) else None

    # --- time ------------------------------------------------------------------------------------

    def deadline(self) -> float | None:
        """When `timestamp` must be called (None: nothing waiting)."""
        return self._message_end

    def timestamp(self, now: float) -> None:
        if self._message_end is not None and now >= self._message_end:
            self._close_message()

    # --- bar keys ------------------------------------------------------------------------

    def forward(self) -> bool:
        """The next window. False if already at the end: the bar does not change."""
        return self._scroll(+1)

    def back(self) -> bool:
        return self._scroll(-1)

    def route(self, cell: int) -> int | None:
        """A routing key above a cell of the window. On a message it closes it; on a line of text it
        returns the character to move the cursor to; otherwise None."""
        if not self.display:
            return None
        if self._message:
            if not self._fixed:
                self._close_message()   # a notice closes; a question stays until it is answered
            return None
        if not self._below or not self._below.with_cursor or not 0 <= cell < self.cells:
            return None
        return self._below.character(self._begin + cell)

    # --- inside -----------------------------------------------------------------------------------

    def _window_with(self, cell: int | None) -> int:
        return 0 if not cell else cell - cell % self.cells

    def _scroll(self, toward: int) -> bool:
        if not self.display:
            return False
        region = self._message or self._below
        if not region:
            return False
        begin = self._message_start if self._message else self._begin
        new = begin + toward * self.cells
        if new < 0 or new >= region.length():
            return False
        if self._message:
            self._message_start = new
            if self._message_end is not None:   # whoever is reading a long notice has time to finish it
                self._message_end = max(self._message_end, time.perf_counter() + self.message_duration)
        else:
            self._begin = new
        self._show()
        return True

    def _close_message(self) -> None:
        self._message = self._message_end = None
        self._show()

    def _show(self) -> None:
        if not self.display:
            return
        region, begin = (self._message, self._message_start) if self._message else (self._below, self._begin)
        n = self.cells
        cells = list(region.cells[begin:begin + n]) if region else []
        if region and region.marked:
            cells = [self.highlight(c) if begin + j in region.marked else c for j, c in enumerate(cells)]
        cells += [self.empty_one] * (n - len(cells))
        cursor = None
        if region and region.cursor is not None and begin <= region.cursor < begin + n:
            cursor = region.cursor - begin
        self.display.write(cells, cursor)
