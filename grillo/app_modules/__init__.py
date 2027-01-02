# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The per-program modules of the reader: where a family of applications says how it should be read.

The reader asks the module of the element that has the focus at the points where applications behave
differently (who really has the focus, the text at the cursor, the braille display, the web page...). The
default module (`Module`) does what the reader does for everyone; a module for a family of
applications inherits and replaces only the points it needs.

Only the `Registry` chooses the module: first the element itself (`applies_to`, by default its class in
`classes`: for example Java, which runs inside any process), then the program of the foreground window
(`programs`), otherwise the default. To add a family: a file here next to it with its subclass, and a line in
`Registry.stock`.

Nothing of Windows is loaded here until a point asks for it: the registry can also be tried elsewhere.
"""

from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from ..chart import Chart
    from ..consequences import Field, Snapshot

FIELD, DOCUMENT = 50004, 50030  # UI Automation types where one writes
WRITABLE = {FIELD, DOCUMENT}


class Module:
    """The default module: the reader's behavior for all applications."""

    name = "predefinito"
    classes: tuple[str, ...] = ()            # prefixes of the element's UI Automation class
    window_classes: tuple[str, ...] = ()   # prefixes of the foreground window's class
    programs: frozenset[str] = frozenset()  # executables without ".exe" (see programs.name)

    def __init__(self, reader):
        self.l = reader

    def applies_to(self, d: dict) -> bool:
        """True if the element belongs to this module by what it is, before the foreground program: by
        default, if its class starts with one of the prefixes in `classes`."""
        class_name = str(d.get("classe") or "")
        return any(class_name.startswith(c) for c in self.classes)

    # --- the focus ---------------------------------------------------------------------------

    def focus_now(self, d: dict, window: int) -> dict | None:
        """The element that has the focus, starting from what UI Automation says; window is the foreground
        one (modules do not ask Windows for it themselves: the reader knows it)."""
        return d

    def on_focus(self, d: dict, window: int) -> bool:
        """The reader is about to announce d. True if the announcement is to be skipped (the module already did it)."""
        return False

    def released(self) -> None:
        """The focus has moved to an element of another module."""

    def announcement(self, source: dict) -> bool:
        """A live region or an alert of the app in use changed (source: its "tipo", "nome" and the "padre"'s type).
        True if the module keeps it quiet; otherwise the reader says it."""
        return False

    def notice(self, text: str, activity: str, t: float) -> bool:
        """A UI Automation notification from the app in use (text intact, activity). True if the
        module keeps it for itself; otherwise the reader says it as a notice."""
        return False

    def key(self, vk: int, unit: int | None = None) -> None:
        """The user pressed a key (in the reader's thread, after the voice has already been silenced).
        unit: what the reader will read at the cursor after this key (character, word, line, the
        selection), or None if nothing."""

    def typed(self, vk: int, character: str, t: float) -> bool:
        """After key: the same key with the character it writes ("" if none), at time t. For who must tell what is
        typed from what a program writes; never in the logs. True: the module sees to its echo (the job
        "eco_apparsa" of the reader, once the letter is on the screen), and the reader forgets it."""
        return False

    def menu_open(self, last: dict | None) -> bool:
        """True if the last element said is the entry of a menu that is still open: then it counts, not what
        UI Automation says (which stays on the menu bar or on the box)."""
        if not (last and last.get("menu")):
            return False
        from .. import platform

        if platform.MAC:
            return bool(platform.events.menu_open())
        from .. import menu

        return menu.opened(last.get("classe_menu"))

    # --- the text -------------------------------------------------------------------------------

    def text_at_cursor(self, d: dict, unit: int) -> str | None:
        """The character, word or line at the cursor of element d (None if it does not expose the text)."""
        from ..platform import events

        return events.text_at_cursor(unit)

    def line_and_position(self, d: dict) -> tuple[str, int] | None:
        """The cursor line and how many characters come before the cursor (Backspace echo, bar), or None."""
        from ..platform import events

        return events.line_and_position()

    def line_with_selection(self, d: dict) -> tuple[str, int, tuple[int, int] | None] | None:
        """Like line_and_position, plus the selected part of the line (dots 7 and 8 of the bar)."""
        from ..platform import events

        return events.line_with_selection()

    def selection(self, d: dict) -> str | None:
        """The selected text in the element with the focus, None if it does not expose the text."""
        from ..platform import events

        return events.selection()

    def follows_bar_cursor(self, d: dict) -> bool:
        """True if the braille display follows d's cursor even when the mouse or the application moves it."""
        return d.get("tipo") in WRITABLE and not d.get("password")

    def can_write(self, d: dict) -> bool:
        """True if d is written in: key echo and the text rotor. Writer's paragraph counts too."""
        return d.get("tipo") in WRITABLE or bool(d.get("paragrafo"))

    def echoes_shortcuts(self) -> bool:
        """True if a character key outside a field is echoed. False for programs where letters are commands
        (REAPER): there the key is silent and the program's own result is what is said."""
        return True

    def reads_at_cursor(self, d: dict) -> bool:
        """True if after an arrow the text is read at the cursor. By default not in Writer's paragraph (the focus
        says it, which moves to the new paragraph): yes with the LibreOffice module, which reads it with IAccessible2."""
        return d.get("tipo") in WRITABLE

    def reads_later(self) -> bool:
        """After key with a unit: True if the program moves its cursor late, and the module says when it can be read
        (the job "cursore_fermo" of the reader). Until then the reader would read where the cursor was."""
        return False

    # --- the consequences of a key (consequences.py) ------------------------------------------------

    def fields(self, window: int) -> "list[Field]":
        """The fields of the foreground window (window) that the reader watches after a command: compared
        before and after, what changed is said. Empty: the reader does no work after the keys."""
        return []

    # On the Mac: True if command_kind is given Command as ctrl, and Control, which does something else there, as alt.
    # False: it is given Control as it is, and nothing of Command.
    command_as_ctrl = False

    def command_kind(self, vk: int, ctrl: bool, shift: bool, alt: bool) -> str | None:
        """The kind of command of a key ("cut", "split", "move"...), or None if it is not one the module follows."""
        return None

    def confirms(self, kind: str) -> bool:
        """True if a command of that kind is said even when no watched field changes (a split moves nothing):
        consequence is then called with before and after equal. False: no change, nothing said."""
        return False

    def only_what_is_read(self) -> bool:
        """True if a command is said only with values read after it: while the program does not answer the reader asks
        again, and a field that is no longer there is forgotten. False: a field not read keeps its last value."""
        return False

    def moving(self, snap: "Snapshot") -> frozenset[str]:
        """The fields that in this reading change by themselves (the position during playback): after a key the
        reader does not wait for them to settle, or it would say nothing until playback stops."""
        return frozenset()

    def settled(self, kind: str, before: "Snapshot", after: "Snapshot", elapsed: float) -> bool:
        """The fields have stopped on something different from before, elapsed seconds after the key: False if that is
        not the effect of a command of that kind (playback that had ended by itself), and the reader keeps reading."""
        return True

    def consequence(self, kind: str, before: "Snapshot", after: "Snapshot") -> str | None:
        """What to say after a command of that kind, once the fields have settled. None: the generic sentence
        (label and value of each changed field); "": nothing."""
        return None

    def report(self, level: int) -> str | None:
        """The position in the program, said on request (level 1: one press, 2: two presses). None: none here."""
        return None

    def status_bar(self, window: int) -> str | None:
        """What the status bar command says in the foreground window (window), for a program that keeps it
        somewhere UI Automation does not call a status bar. None: the reader looks for the status bar itself."""
        return None

    # --- the rotor and continuous reading ---------------------------------------------------------

    def rotor_context(self, d: dict, window: int) -> str:
        """"testo" where one writes, otherwise "altro" (see rotor.py). window: the foreground one."""
        return "testo" if self.can_write(d) else "altro"

    def read_from_here(self) -> bool:
        """True if the module started the continuous reading by itself (Grillo+A)."""
        return False

    # --- what the program does by itself ----------------------------------------------------------

    def watch(self, now: float) -> list[str]:
        """Asked about once a second, whatever window is in front: what the program did by itself that must
        be said (a copy that ended). Empty: nothing. It must cost little: it runs for every module."""
        return []

    # --- the charts ----------------------------------------------------------------------------------

    def charts_here(self, d: dict, window: int) -> "tuple[list[Chart], list[Chart], int] | None":
        """The charts of the program that the user can explore point by point: (60 seconds, 10 minutes, index
        to start from), or None if this program has none here."""
        return None


class Registry:
    """Chooses the module for an element. window_name(hwnd) gives the program of a window,
    window_class(hwnd) its class."""

    def __init__(self, app_modules: list[Module], default: Module, window_name: Callable[[int], str],
                 window_class: Callable[[int], str] = lambda hwnd: ""):
        self.app_modules, self.default = app_modules, default
        self._window_name, self._window_class = window_name, window_class

    def for_device(self, d: dict | None, window: int) -> Module:
        for m in self.app_modules:
            if m.applies_to(d or {}):
                return m
        if any(m.window_classes for m in self.app_modules):
            class_name = self._window_class(window)
            for m in self.app_modules:
                if any(class_name.startswith(c) for c in m.window_classes):
                    return m
        if any(m.programs for m in self.app_modules):
            program = self._window_name(window)
            for m in self.app_modules:
                if program in m.programs:
                    return m
        return self.default

    @classmethod
    def stock(cls, reader, window_name: Callable[[int], str] | None = None,
                 window_class: Callable[[int], str] | None = None) -> "Registry":
        """Grillo's modules for this reader. The tests pass window_name so as not to depend on what
        is in the foreground on the PC: then the window class is empty too, if they do not pass it."""
        if window_name is None:
            from . import programs

            window_name = programs.for_window
            window_class = window_class or programs.window_class_of
        elif window_class is None:
            window_class = lambda hwnd: ""  # noqa: E731
        from .. import platform
        from .reaper import ReaperModule
        from .web import WebModule

        from .audacity import AudacityModule

        if platform.MAC:
            # The others ask UI Automation, IAccessible2, the console or the Java bridge: Windows only. REAPER only
            # keeps its letters silent, which holds on the Mac too; Audacity's fields and the web page have an engine
            # for each system.
            from ..mac.watch import MacWatchModule
            from .activity_monitor import ActivityMonitorModule
            from .libreoffice_mac import MacLibreOfficeModule
            from .terminal_mac import MacTerminalModule
            from .thunderbird_mac import MacThunderbirdModule
            from .xterm import XtermModule

            return cls([XtermModule(reader), ReaperModule(reader), ActivityMonitorModule(reader), AudacityModule(reader),
                        MacTerminalModule(reader), MacLibreOfficeModule(reader), MacThunderbirdModule(reader),
                        WebModule(reader)],
                       MacWatchModule(reader), window_name, window_class)
        from .console import ConsoleModule
        from .java import JavaModule
        from .libreoffice import LibreOfficeModule
        from .mp3directcut import Mp3DirectCutModule
        from .putty import PuttyModule
        from .taskmgr import TaskManagerModule
        from .teracopy import TeraCopyModule
        from .thunderbird import ThunderbirdModule
        from .watch import WatchModule
        from .xterm import XtermModule

        return cls([XtermModule(reader), PuttyModule(reader), JavaModule(reader), ConsoleModule(reader), LibreOfficeModule(reader), ReaperModule(reader),
                    AudacityModule(reader), Mp3DirectCutModule(reader), TaskManagerModule(reader),
                    TeraCopyModule(reader), WebModule(reader), ThunderbirdModule(reader)],
                   WatchModule(reader), window_name, window_class)
