# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Mac side of ../diagnosis.py: what it asks the system (Mac, as Windows there), the questions to an app with
AXUIElement (Ax, as Uia there) and the notifications of the app in front (Events).

Never in the reader's process, as there."""

import os
from collections import Counter
from collections.abc import Callable, Iterator

import AppKit

from . import ax, events

_ARCHITECTURES = {AppKit.NSBundleExecutableArchitectureARM64: "arm64",
                  AppKit.NSBundleExecutableArchitectureX86_64: "x86_64"}


class Ax:
    """The questions of the diagnosis to an app. Not those of the reader, which swallow the errors: here an app that does
    not answer is exactly what must be written (ax.Hung)."""

    NO_TEXT = "no AXSelectedTextRange"

    def __init__(self, reader_events):
        self._events = reader_events

    def focused(self):
        return self._events._focused()

    def describe(self, el) -> dict:
        return self._card(self._events.describe(el))

    @staticmethod
    def _card(d: dict) -> dict:
        """Without the description of the role: the role is in the class, and a page or a program may write there what it
        wants (aria-roledescription)."""
        return {**d, "tipo_locale": ""}

    def more(self, el, write: Callable[[str], None]) -> None:
        names = [n for n in ("AXSelectedTextRange", "AXNumberOfCharacters", "AXSelectedRows", "AXSelectedChildren",
                             "AXExpanded") if ax.attr(el, n) is not None]
        write(f"  answers to: {', '.join(names) or '-'}")

    def line_at_cursor(self) -> tuple[str, str] | None:
        el, (start, _length) = self._events._focus_text()
        return None if el is None else ("exposed", self._events._line(el, start)[0])

    def container(self, el):
        return self._events.walk(el, "su")

    def tree(self, window: int) -> Iterator[tuple[int, dict]]:
        """(level, card) of the elements, in their order. ax.Hung if the app stops answering."""
        root = ax.element(window)
        if root is None:
            return
        stack = [(el, 1) for el in reversed(list(ax.answer(root, "AXChildren") or []))]
        while stack:
            el, level = stack.pop()
            values = ax.attrs(el, [*self._events.FIELDS, "AXChildren"], strict=True)
            yield level, self._card(self._events._card(el, values[:-1]))
            if level < ax.MAX_DEPTH:
                stack.extend((c, level + 1) for c in reversed(list(values[-1] or [])))


class Mac:
    """The system, with the calls of diagnosis.Windows. A window is a number of ax.py, which means something only in this
    process: another one names it with the process of its app (see window)."""

    SYSTEM, CHILDREN = "macOS", "Other windows of the app"
    questions = Ax

    def window(self, pid: int) -> int:
        """The window in use of an app, in front or not; the app itself if it has none (the desktop of the Finder) or
        does not answer: what is asked then says it. 0 for 0."""
        if not pid:
            return 0
        app = ax.app(pid)
        try:
            found = ax.answer(app, "AXFocusedWindow") or ax.answer(app, "AXMainWindow")
        except ax.Hung:
            found = None
        return ax.number(pid, found if found is not None else app)

    def in_front(self) -> int:
        return self.window(ax.focused_pid())

    def pid(self, window: int) -> int:
        return ax.pid(window)

    def title(self, window: int) -> str:
        return ax.title(window)

    def class_name(self, window: int) -> str:
        role, subrole = (ax.attr(ax.element(window), name) for name in ("AXRole", "AXSubrole"))
        return f"{role}:{subrole}" if subrole else str(role or "")

    def _running(self, pid: int):
        return AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)

    def program(self, pid: int) -> str:
        """The name of the program's file, as on Windows: not the one the person reads, which changes with the language."""
        app = self._running(pid)
        url = app.executableURL() if app is not None else None
        if url is not None:
            return os.path.basename(str(url.path()))
        import psutil

        try:
            return psutil.Process(pid).name()
        except (psutil.Error, ValueError, OverflowError):
            return "?"

    def version(self, pid: int) -> str:
        """The version of the app, from its bundle: "-" if it does not say."""
        app = self._running(pid)
        url = app.bundleURL() if app is not None else None
        bundle = AppKit.NSBundle.bundleWithURL_(url) if url is not None else None
        return str(bundle.objectForInfoDictionaryKey_("CFBundleShortVersionString") or "-") if bundle is not None else "-"

    def processor(self, pid: int) -> str:
        """For which processor the app runs."""
        app = self._running(pid)
        if app is None:
            import platform

            return platform.machine() if pid == os.getpid() else "?"
        return _ARCHITECTURES.get(int(app.executableArchitecture()), "?")

    def about(self, pid: int) -> str:
        return f"Processor: {self.processor(pid)}"

    def children(self, window: int) -> list[int]:
        """The other windows of its app."""
        pid, here = self.pid(window), ax.element(window)
        return [ax.number(pid, w) for w in list(ax.attr(ax.app(pid), "AXWindows") or [])[:200] if not ax.same(w, here)]

    def visible(self, window: int) -> bool:
        return ax.attr(ax.element(window), "AXMinimized") is not True

    def listen(self, reader_events, write, changes: Counter, texts: bool) -> list:
        listener = Events(self, write, changes)
        listener.ready_flag.wait(5)
        return [listener]


class Events(events._Notifications):
    """The notifications of the app in front: those the reader hears (Signals) and some it does not. The ones that come in
    a burst are only counted, per program."""

    _ONE_BY_ONE = {"AXFocusedUIElementChanged", "AXFocusedWindowChanged", "AXMainWindowChanged", "AXMenuItemSelected",
                   "AXMenuOpened", "AXMenuClosed", "AXWindowCreated", "AXSheetCreated"}
    _NOT_HEARD = ["AXWindowCreated", "AXSheetCreated", "AXTitleChanged", "AXSelectedCellsChanged", "AXLayoutChanged"]
    NAMES = [*events.Signals.NAMES, *_NOT_HEARD]
    _THREAD = "diagnosis-mac"

    def __init__(self, system: Mac, write: Callable[[str], None], changes: Counter):
        self._system, self._write, self._changes = system, write, changes
        super().__init__()

    def _one(self, name: str, element, info, t: float) -> None:
        pid = ax.pid_of(element) if element is not None else ax.focused_pid()
        program = self._system.program(pid)
        if name == events._SWITCHED:
            self._write(f"[AX] another app in front: {program} ({pid})")
        elif name in self._ONE_BY_ONE:
            from ..diagnosis import name_of

            role, subrole = (ax.attr(element, n) for n in ("AXRole", "AXSubrole"))
            heard = " (Grillo does not listen to it)" if name in self._NOT_HEARD else ""
            self._write(f"[AX] {name}{heard}: {program} ({pid}), "
                        f"class {name_of(f'{role}:{subrole}' if subrole else role, True) or '-'}")
        else:
            self._changes[(program, name)] += 1
