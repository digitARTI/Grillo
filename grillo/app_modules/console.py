# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The console module: the classic Windows console (conhost) and Windows Terminal.

Command output is read on its own, by lines, after what is being said; with a cap on long
outputs (over THRESHOLD lines it says how many remain above and then the last LAST_ONES). Lines arrive
in bursts: the collector joins them and gives them after CALM seconds of silence, or at most after MAX_WAIT
from the first (for output that does not stop). A key throws away those waiting.

A letter typed is echoed only once it has appeared (echo.py): neither conhost nor the terminals say that a program hides
what is typed (the password of ssh, of getpass), and it was read aloud.

Above is the part that does not depend on Windows; the real module is ConsoleModule, further down.
"""

import ctypes
import logging
import queue
import threading
import time
import unicodedata

from .. import echo
from ..i18n import _, ngettext

log = logging.getLogger("grillo.console")

THRESHOLD = 50            # new lines at once beyond which only the last ones are said
LAST_ONES = 20            # how many, in that case
CALM = 0.15           # seconds without new lines after which it reads
MAX_WAIT = 1.0   # seconds from the first line after which it reads anyway
RECALLED = 0.5       # seconds after up or down arrow in which a single Windows Terminal line is the recalled command


def overflow() -> str:
    """The output went past the classic console's screen: how many lines, nobody knows."""
    return _("more lines above")


def _last_full(lines: list[str]) -> int:
    i = len(lines) - 1
    while i > 0 and not lines[i].strip():
        i -= 1
    return i


def _logical_line_start(lines: list[str], i: int, width: int) -> int:
    """The first screen line of the logical line that ends at i: the full lines above it up to the width
    are the same line wrapped."""
    while width and i > 0 and len(lines[i - 1]) >= width:
        i -= 1
    return i


def _logical_line_end(lines: list[str], i: int, width: int) -> int:
    while width and i < len(lines) - 1 and len(lines[i]) >= width:
        i += 1
    return i


def _prompt(line: str) -> str:
    """The prompt of a command line (up to the last ">", as in cmd and PowerShell), or its beginning."""
    j = line.rfind(">")
    return line[:j + 1] if j >= 0 else line[:3]


def new_lines(before: list[str], after: list[str], cursor: int | None = None, mark_overflow: bool = False,
                cursor_before: int | None = None) -> list[str]:
    """The lines of `after` (the screen now) that are command output compared to `before` (the screen
    read last time). cursor and cursor_before are the indexes of the cursor's line, that is the prompt
    (without them, the last non-empty line); what is below is empty screen.

    There is output only if the cursor moved to a new logical line below the previous prompt: as long as it stays
    there (typing, deleting, recalling a command with the arrows, the line wrapping) there is nothing to
    say, the key already did the echo. The previous prompt is found again by looking at how far the
    screen scrolled (the console scrolls only upward). If it is not found, the output went past the screen: all of it is
    new, and with mark_overflow at the head there is overflow() (the classic console shows only the screen)."""
    # The console pads lines with spaces up to its width: it is known only from a padded line.
    width = max((len(r) for r in [*before, *after] if r != r.rstrip()), default=0)
    a = [r.rstrip() for r in before]
    b = [r.rstrip() for r in after]
    if any(len(r) > width for r in [*a, *b]):
        width = 0  # a longer text line: that was not the console's width
    if not b or not any(b):
        return []
    pa = cursor_before if cursor_before is not None and cursor_before < len(a) else _last_full(a) if a else -1
    c = cursor if cursor is not None and cursor < len(b) else _last_full(b)
    a, b = a[:pa + 1], b[:c + 1]
    if not a:
        return b
    ia = _logical_line_start(a, pa, width)
    ib = _logical_line_start(b, c, width)
    prompt = _prompt(a[ia])
    for k in range(ia + 1):  # k: how many lines the screen scrolled
        j = ia - k           # where the previous prompt's line is now
        if j < len(b) and b[:j] == a[k:ia] and b[j].startswith(prompt):
            if ib == j:
                return []    # the cursor is still on the previous prompt
            return b[_logical_line_end(b, j, width) + 1:]
    return [overflow(), *b] if mark_overflow else b


_START, _END = 0, 1  # the ends of a UI Automation text range


def visible_screen(ranges: list, cursor_range=None) -> tuple[list[str], int | None]:
    """The visible lines of a console and the index of the cursor's one, from its visible text ranges.

    Windows 11 and Windows Terminal give the whole screen as one range. The classic console of Windows 10
    gives one range per row (30 on a normal window): reading only the first, the console looked like a
    single line and its output was never said. With several, each one is a line, and the cursor is on the
    last one that starts before it."""
    if not ranges:
        return [], None
    if len(ranges) == 1:
        lines = ranges[0].GetText(-1).split("\r\n")
        if cursor_range is None:
            return lines, None
        up_to_here = ranges[0].Clone()
        up_to_here.MoveEndpointByRange(_END, cursor_range, _START)  # the end on the start of the cursor
        return lines, up_to_here.GetText(-1).count("\r\n")
    lines = [r.GetText(-1).removesuffix("\r\n").removesuffix("\n") for r in ranges]
    cursor = None
    if cursor_range is not None:
        for i, r in enumerate(ranges):
            if r.CompareEndpoints(_START, cursor_range, _START) <= 0:
                cursor = i
            else:
                break
    return lines, cursor


_LINE_UNIT = 3      # TextUnit_Line
_ROWS_BACK = 2      # the row of the cursor and the one before it, where a deletion may go back to
_ROWS_FAR = 5       # rows from the anchor to the cursor after which a nearer one is taken
_PLACES = 1_000_000  # more than the characters between an anchor and the cursor: each anchor has its own places


def _cells(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


class BeforeCursor:
    """The text just before the cursor of a console, from its UI Automation text pattern; about 1 ms on Windows 10.

    The rows come without their trailing blanks, so a space just typed is not in the text: how many there are is told by
    the rectangles. A row that is full goes on in the next one. The places are counted from an anchor, a row just above
    the cursor. It is moved only with the cursor far and the screen still: a letter may be seen before its key is heard,
    and must be compared with what was there."""

    def __init__(self, pattern):
        self._pattern = pattern
        self._anchor = None
        self._places = 0
        self._text = ""     # the one of the last read
        self._far = False
        self._last: tuple | None = None   # (the range of the cursor, the text of its row before it)

    def read(self, keep: bool) -> tuple[int, str] | None:
        """(where it begins, the text up to the cursor). None: there is no cursor, or a selection. keep: with the
        places of the last time."""
        self._last = None
        selection = self._pattern.GetSelection()
        if selection.Length != 1:
            return None
        cursor = selection.GetElement(0)
        at = list(cursor.GetBoundingRectangles() or ())   # conhost: the cell the cursor is on
        if len(at) > 4 or len(cursor.GetText(4)) > 1:
            return None
        if self._anchor is None or cursor.CompareEndpoints(_START, self._anchor, _START) < 0:
            self._move_anchor(cursor)
        found = self._read_from_anchor(cursor, at)
        if self._far and not keep and found == self._text:
            self._move_anchor(cursor)
            found = self._read_from_anchor(cursor, at)
        self._text = found
        return self._places, found

    def _move_anchor(self, cursor) -> None:
        self._anchor = cursor.Clone()
        self._anchor.MoveEndpointByUnit(_START, _LINE_UNIT, -_ROWS_BACK)
        self._places += _PLACES

    def _read_from_anchor(self, cursor, at: list) -> str:
        here = cursor.Clone()
        here.MoveEndpointByRange(_END, cursor, _START)
        here.MoveEndpointByRange(_START, self._anchor, _START)
        rows = here.GetText(2 * echo.MOST).split("\r\n")
        self._far = len(rows) > _ROWS_FAR
        boxes = list(here.GetBoundingRectangles() or ())
        if len(boxes) >= 4 and len(at) >= 4 and at[2] > 0:
            left, top = boxes[-4:-2]
            column = round((at[0] - left) / at[2]) if abs(at[1] - top) < at[3] / 2 else 0
            rows[-1] += " " * (column - _cells(rows[-1]))
            width = round(max(boxes[2::4]) / at[2])
        else:
            width = 0
        text = ""
        for row in rows[:-1]:
            missing = width - _cells(row)
            text += row + ("" if width and missing <= 0 else " " if width and missing == 1 else "\n")
        self._last = cursor, rows[-1]
        return text + rows[-1]

    def line(self) -> tuple[str, int] | None:
        """The row of the cursor at the last read and how many characters come before it, for the braille display."""
        if self._last is None:
            return None
        cursor, before = self._last
        rest = cursor.Clone()
        rest.MoveEndpointByUnit(_END, _LINE_UNIT, 1)
        return before + rest.GetText(echo.MOST).partition("\r\n")[0], len(before)


def window_of(u, element) -> int:
    """The top window of a UI Automation element, 0 if it is not known: an element may have no window of its own."""
    for _level in range(20):
        if not element:
            break
        hwnd = element.CurrentNativeWindowHandle
        if hwnd:
            return ctypes.windll.user32.GetAncestor(hwnd, 2)   # GA_ROOT
        element = u.RawViewWalker.GetParentElement(element)
    return 0


def to_say(lines: list[str]) -> list[str]:
    """The lines to say, without the empty ones; over THRESHOLD only the last LAST_ONES, after how many remain."""
    full = [r for r in lines if r.strip()]
    if len(full) <= THRESHOLD:
        return full
    n = len(full) - LAST_ONES
    return [ngettext("{n} more line above", "{n} more lines above", n).format(n=n), *full[-LAST_ONES:]]


class Collector:
    """Joins the lines of a burst and gives them all together when the output calms down."""

    def __init__(self):
        self._lock = threading.Lock()
        self._lines: list[str] = []
        self._rest = ""  # a piece of line without a newline: wait for the next piece
        self._first_at = self._last_at = 0.0

    def add(self, lines: list[str], now: float) -> None:
        with self._lock:
            if not self._lines:
                self._first_at = now
            self._lines.extend(lines)
            self._last_at = now

    def add_text(self, text: str, now: float) -> None:
        """A piece of output as it is arrives (Windows Terminal may split a line between one notice and
        the next): whole lines go to the queue, the last piece without a newline waits for the next."""
        with self._lock:
            if not self._lines and not self._rest:
                self._first_at = now
            lines = (self._rest + text.replace("\r\n", "\n")).split("\n")
            self._rest = lines.pop()
            self._lines.extend(lines)
            self._last_at = now

    def ready_lines(self, now: float) -> list[str] | None:
        """The lines to say if it is time (see to_say), otherwise None."""
        with self._lock:
            if not self._lines and not self._rest:
                return None
            if now - self._last_at < CALM and now - self._first_at < MAX_WAIT:
                return None
            lines, self._lines = self._lines, []
            if now - self._last_at >= CALM and self._rest:  # calm: the half piece will have no follow-up
                lines.append(self._rest)
                self._rest = ""
        return to_say(lines) or None

    def clear(self) -> None:
        with self._lock:
            self._lines, self._rest = [], ""


# --- the module ------------------------------------------------------------------------

from . import Module  # noqa: E402  (after the pure part, which does not need the registry)

TERMINAL = "TermControl"  # the class of Windows Terminal's text area
OUTPUT_ACTIVITY = "TerminalTextOutput"  # the activity of Windows Terminal notifications with command output
TURN = 0.05  # seconds between one turn and the next of the console thread
QUICK = 0.3         # seconds after a key such as Tab in which it looks as often: what it does must be seen before the letter
ECHO_TURN = 0.004   # seconds between two looks while a letter typed is awaited (it takes 1-2 ms to appear)
MOVING = 1.0        # seconds after a key or a change in which the cursor is looked at, at each turn
NO_ANSWER = 2.0     # seconds without asking for the cursor, after an error
RETRY = 0.1         # seconds after which a console that does not answer is tried again; then twice as many, up to NO_ANSWER
# Shift, Control, Alt, the Windows keys and the locks: they write nothing and move nothing.
MODIFIERS = frozenset({0x10, 0x11, 0x12, 0x14, 0x5B, 0x5C, 0x90, 0x91, *range(0xA0, 0xA6)})
_TEXT, _TEXT_CHANGED = 10014, 20015  # TextPattern and UI Automation's TextChanged event


class ConsoleModule(Module):
    """The classic console (ConsoleWindowClass window: the element is a document without a class, and Windows gives
    the process of the program running in it, not conhost) and Windows Terminal (TermControl element, of type
    "testo": for the reader one did not write there)."""

    name = "console"
    classes = (TERMINAL,)
    window_classes = ("ConsoleWindowClass",)
    echo_turn = ECHO_TURN

    def __init__(self, reader):
        super().__init__(reader)
        self.collector = Collector()
        self._thread: threading.Thread | None = None
        self._start_lock = threading.Lock()
        # The requests for the thread: ("finestra", hwnd) the classic console, ("cursore", identifier of the element)
        # Windows Terminal, ("lascia",); and the state of the classic console.
        # Subscribing to TextChanged and removing oneself are calls to conhost: only in the console thread.
        self._requests: queue.Queue = queue.Queue()
        self._wanted: tuple | None = None     # the last request of a console or a terminal
        self._followed: tuple | None = None   # the one that is followed: _wanted, or None
        self._again_at = self._pause = 0.0    # when to try again, and how long after that
        self._hwnd = 0                 # the window subscribed to (0: none)
        self._element = None          # its element with the text
        self._copy: list[str] | None = None  # the screen read last time (None: to be read, without saying)
        self._copy_cursor: int | None = None  # and its cursor's line
        self.generation = 0           # changes with every key: the earlier output, even if already queued, is not said
        self._change = (0.0, 0.0)      # (first, last) TextChanged not yet read
        self._lock = threading.Lock()
        self._key = (0, 0.0)         # the last key and when (time.perf_counter)
        self._echo = echo.Echo(masks=True, trimmed=True)
        self._before: BeforeCursor | None = None   # of the text with the focus, also in Windows Terminal
        self._in_text = False         # what is typed goes in that text
        self._wake = threading.Event()   # a letter to look for
        self._moved_at = 0.0          # the last key or change
        self._ask_from = 0.0
        self._quick_until = 0.0

    # --- the console thread: starts the first time it is needed ----------------------------------

    def _start(self) -> None:
        with self._start_lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="console-lettura", daemon=True)
                self._thread.start()

    def _run(self) -> None:
        at = 0.0
        while True:
            if not self._soon():
                self._wake.wait(TURN)
            self._wake.clear()
            time.sleep(self.echo_turn if self._soon() else 0)   # at every turn: the tests end the thread here
            try:
                now = time.perf_counter()
                if now - at >= TURN:
                    self.turn(now)
                    at = now
                else:
                    self._look_for_letters(now)
            except Exception:
                log.exception("Error in the console loop")

    def _soon(self) -> bool:
        """True while it must look often: a letter is awaited, or a key such as Tab has just been pressed."""
        return self._echo.waiting or time.perf_counter() < self._quick_until

    def _look_for_letters(self, now: float) -> None:
        """What has been typed, if it has appeared: to the reader, which echoes it."""
        waiting = self._echo.waiting
        if self._before is None or now < self._ask_from or not waiting and not self._worth_a_look(now):
            return
        try:
            found = self._before.read(waiting)
            if found is None:
                return
            places, text = found
            begin = max(places, self._echo.start(places + len(text)))
            events = self._echo.look(begin, text[begin - places:], time.perf_counter())
            letters = [(kind == echo.DELETED, ch, t) for kind, ch, t in events if kind in (echo.LETTER, echo.DELETED)]
            line = self._before.line() if letters else None
        except Exception as e:  # closed meanwhile, or hung
            log.debug("Console cursor not read: %s", type(e).__name__)
            self._ask_from = now + NO_ANSWER
            self._echo.forget()
            return
        if letters:
            self.l._q.put(("eco_apparsa", self, letters, line))

    def _worth_a_look(self, now: float) -> bool:
        """Whether the cursor is looked at with no letter awaited: what is there before the next one must be known."""
        return now - self._moved_at <= MOVING

    def turn(self, now: float) -> None:
        """A turn: the requests for the classic console, the screen if it changed and calmed down, and the lines
        to the reader if the output calmed down."""
        while True:
            try:
                request = self._requests.get_nowait()
            except queue.Empty:
                break
            self._handle_request(request)
        if self._wanted is not None and self._followed is None and now >= self._again_at:
            self._follow()
        self._look_for_letters(now)
        if self._element is not None:
            self._look_at_screen(now)
        gen = self.generation  # before taking the lines: a key in between makes them old
        lines = self.collector.ready_lines(now)
        if lines:
            self.l._q.put(("output_console", self, lines, gen, now))

    def _handle_request(self, request: tuple) -> None:
        if request == self._followed and request[1]:
            return  # the same one: what is waiting to appear stays
        self._leave()
        self._wanted, self._pause = None, RETRY
        if request[0] != "lascia":
            self._wanted = request
            self._follow()

    def _leave(self) -> None:
        self._before = self._followed = None
        self._echo.forget()
        if self._element is not None:
            try:
                self._remove()
            except Exception as e:  # the console was closed: the element is no longer there
                log.debug("Console subscription not removed: %s", e)
        self._hwnd, self._element, self._copy = 0, None, None
        with self._lock:
            self._change = (0.0, 0.0)

    def _follow(self) -> None:
        """The console or the terminal that is wanted. If it does not answer yet (a window that is opening), again in a
        while: until then what is typed is not said, and nobody would know why."""
        kind, which = self._wanted
        try:
            if kind == "finestra":
                self._element = self._subscribe(which)
                self._hwnd = which
            self._follow_cursor(self._element)
        except Exception as e:
            log.log(logging.INFO if self._pause == RETRY else logging.DEBUG,
                    "Console not followed yet, what is typed is not said: %s", type(e).__name__)
            self._leave()
            self._again_at = time.perf_counter() + self._pause
            self._pause = min(2 * self._pause, NO_ANSWER)
            return
        self._followed = self._wanted

    def _follow_cursor(self, element) -> None:
        self._before = BeforeCursor(self._text_pattern(element))
        self._ask_from, self._moved_at = 0.0, time.perf_counter()

    def changed(self, now: float) -> None:
        """From the TextChanged handler: it only marks the instant (events arrive by the hundreds)."""
        self._moved_at = now
        with self._lock:
            first = self._change[0] or now
            self._change = (first, now)

    def _look_at_screen(self, now: float) -> None:
        with self._lock:
            first, last = self._change
        if self._copy is not None:
            if not last or (now - last < CALM and now - first < MAX_WAIT):
                return
        with self._lock:
            self._change = (0.0, 0.0)
        try:
            lines, cursor = self._read_screen(self._element)
        except Exception as e:
            log.debug("Console screen not read: %s", e)
            return
        if self._copy is not None:
            new = new_lines(self._copy, lines, cursor, mark_overflow=True, cursor_before=self._copy_cursor)
            if new:
                # Already calm: the collector gives them at the next turn, with the cap.
                self.collector.add(new, now - CALM)
        self._copy, self._copy_cursor = lines, cursor

    # --- UI Automation (replaced in the tests) ----------------------------------------------------

    def _focused_element(self):
        """The element with the focus, if it is in the console or the terminal that is wanted: when it is tried again the
        focus may be on another text, and what is typed would be looked for there. LookupError if it is not."""
        from .. import events

        u = events.uia()
        element, (kind, which) = u.GetFocusedElement(), self._wanted
        here = (window_of(u, element) if kind == "finestra" else tuple(element.GetRuntimeId() or ())) if element else None
        if here is None or which and here != which:
            raise LookupError("the focus is elsewhere")
        return element

    def _subscribe(self, hwnd: int):
        """Subscribes to TextChanged of the element with the focus (the console's text area)."""
        import comtypes

        from .. import events
        from comtypes.gen import UIAutomationClient as U

        u = events.uia()
        element = self._focused_element()
        module = self

        class Changed(comtypes.COMObject):
            _com_interfaces_ = [U.IUIAutomationEventHandler]

            def HandleAutomationEvent(self, sender, event):
                module.changed(time.perf_counter())
                return 0

        self._handler = Changed()  # it must stay alive as long as the subscription
        u.AddAutomationEventHandler(_TEXT_CHANGED, element, 5, None, self._handler)  # 5: it and its descendants
        log.info("Console followed (window %s)", hwnd)
        return element

    def _remove(self) -> None:
        from .. import events

        try:
            events.uia().RemoveAutomationEventHandler(_TEXT_CHANGED, self._element, self._handler)
        finally:
            self._handler = None

    def _text_pattern(self, element):
        """The text pattern of element, or (None) of the one with the focus."""
        from comtypes.gen import UIAutomationClient as U

        if element is None:
            element = self._focused_element()
        return element.GetCurrentPattern(_TEXT).QueryInterface(U.IUIAutomationTextPattern)

    def _read_screen(self, element) -> tuple[list[str], int | None]:
        """The visible lines of the console (with the spaces up to the width) and the index of the cursor's one."""
        from comtypes.gen import UIAutomationClient as U

        tp = element.GetCurrentPattern(_TEXT).QueryInterface(U.IUIAutomationTextPattern)
        ranges = tp.GetVisibleRanges()
        selection = tp.GetSelection()
        return visible_screen([ranges.GetElement(i) for i in range(ranges.Length)],
                              selection.GetElement(0) if selection.Length else None)

    # --- the hooks -------------------------------------------------------------------------

    def notice(self, text: str, activity: str, t: float) -> bool:
        if activity != OUTPUT_ACTIVITY:
            return False
        self._moved_at = t
        vk, when = self._key
        if vk in (0x26, 0x28) and t - when < RECALLED and "\n" not in text.strip():
            return True  # the command recalled with the arrows: the cursor already reads the line
        self.collector.add_text(text, t)
        self._start()
        return True

    def _terminal(self, d: dict) -> bool:
        return d.get("classe") == TERMINAL

    def can_write(self, d: dict) -> bool:
        return self._terminal(d) or super().can_write(d)

    def reads_at_cursor(self, d: dict) -> bool:
        return self._terminal(d) or super().reads_at_cursor(d)

    def follows_bar_cursor(self, d: dict) -> bool:
        return (self._terminal(d) and not d.get("password")) or super().follows_bar_cursor(d)

    def on_focus(self, d: dict, window: int) -> bool:
        # The classic console is followed with TextChanged; Windows Terminal already has its notifications.
        # Whatever the element, in these windows the keys go to the console: while it opens the focus is not yet on its
        # text, and the echo of the reader would say a password too.
        self._in_text = not d.get("password")
        if self._terminal(d):
            self._requests.put(("cursore", tuple(d.get("rid") or ())))
        else:
            self._requests.put(("finestra", window))
        self._start()
        return False

    def released(self) -> None:
        self._in_text = False
        self._requests.put(("lascia",))

    def key(self, vk: int, unit: int | None = None) -> None:
        self._key = (vk, time.perf_counter())
        self.generation += 1
        self.collector.clear()  # a key silences: the output waiting is no longer said

    def typed(self, vk: int, character: str, t: float) -> bool:
        if not self._in_text or vk in MODIFIERS:
            return False
        self._moved_at = t
        if character:
            self._echo.press(echo.LETTER, character, t)
        elif vk == 0x08:
            self._echo.press(echo.DELETE, "", t)
        elif vk == 0x0D:
            self._echo.press(echo.RETURN, "", t)
        else:
            self._echo.other()
            self._quick_until = t + QUICK
            self._wake.set()
            return False
        self._wake.set()
        if vk == 0x0D:
            return False
        self._key = (0, t)   # which one it was is not kept
        return True
