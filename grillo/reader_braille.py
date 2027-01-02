# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader and the braille display: what goes on it and what its keys do. The display itself is in braille.py and
in its drivers, the presentation in braille_presentation.py."""

import logging
import time

from . import braille_hid, braille_keys, braille_presentation, braille_translate, command_gate, commands, platform, settings
from .app_modules import programs
from .commands import COMMANDS
from .i18n import _, ngettext
from .keys import VK
from .platform import events
from .reader_keys import _KEY_UP, _MOVES, AFTER_KEY
from .reader_text import _CELL, character, parts
from .settings import read

log_bar = logging.getLogger("grillo.barra.reader")  # it also ends up in logs/braille.log


def _file_braille(name: str = "braille.json"):
    """The user's braille files, next to the settings: braille.json (braille_presentation.py) and
    braille_keys.json (braille_keys.py)."""
    f = settings.SETTINGS.user_file
    return f.parent / name if f else None


def _file_braille_keys():
    """braille_keys.json, or braille_tasti.json of 0.1.x if the first is not there: they are written by hand, and are not
    copied (docs/compat-contracts.md, 9.5)."""
    new = _file_braille("braille_keys.json")
    old = _file_braille("braille_tasti.json")
    return old if new is not None and not new.exists() and old is not None and old.exists() else new


def _command_methods() -> set[str]:
    """The Grillo commands that a bar key can do (the methods of commands.COMMANDS)."""
    return {method for method, __, __ in COMMANDS.values()}


class BrailleBar:
    """The part of Reader (reader.py) about the braille display: it uses its voice, its module and its queue."""

    def _cursor_to_bar(self, t: float) -> None:
        """The cursor moved without a key (mouse, the app, a replacement): the line on the bar."""
        self._bar_cursor = False
        u = self._last_element or {}
        if not self.module.follows_bar_cursor(u):
            return
        self._line_and_selection_to_braille()

    def _line_and_selection_to_braille(self) -> None:
        """The cursor's line on the bar with the selected part on dots 7 and 8 (only with the bar
        connected: it costs one more question to the application)."""
        if self.braille.display is None or (self._last_element or {}).get("password"):
            return
        r = self.module.line_with_selection(self._last_element or {})
        if r:
            self._line = (r[0], r[1])
            self.braille.text(*r, formats=self._formats_of(r[0]))

    def _bar(self, bar: "braille_hid.Bar | None") -> None:
        """A bar has connected, or disconnected (None)."""
        if bar is not None and (self.bars is None or bar is not self.bars.bar):
            bar.close()   # of a search already stopped (settings change): it is no longer the right one
            return
        if bar is not None and not self._line_to_braille() and self._last_element:
            self._element_to_braille(self._last_element)  # right away where we are, without waiting for a key
        self.braille.connect(bar)
        if bar is not None:
            lines = getattr(bar, "lines", 1)
            cells = bar.cells // lines
            measure = (_("{rows} rows of {cells} cells").format(rows=lines, cells=cells) if lines > 1
                      else ngettext("{n} cell", "{n} cells", bar.cells).format(n=bar.cells))
            log_bar.info("Braille display connected: %s, %s", bar.name, measure)
            self.voice.say(_("Braille display connected: {name}, {size}").format(name=bar.name, size=measure),
                         interrupt=False)
        else:
            self.voice.say(_("Braille display disconnected"), interrupt=False)

    def _bar_notice(self, text: str) -> None:
        log_bar.info("Display: %s", text)
        self.voice.say(text, interrupt=False)

    def _back(self, cells: list[int]) -> str:
        """From cells to text with the current table (liblouis or the fallback one)."""
        back = getattr(self.braille.translate, "back", None) or braille_translate.back_8_dots
        try:
            return back(cells)
        except Exception:
            log_bar.exception("Translation from the cells failed: using the fallback table")
            return braille_translate.back_8_dots(cells)

    def _bar_keys(self, g: "braille_hid.Gesture", t: float) -> None:
        """A bar gesture: the map (braille_keys.py), then writing from the braille keyboard and the routing
        keys."""
        log_bar.info("Display keys: %s", g)
        self.voice.origin = t
        # The English names (braille_keys.gesture_name): some drivers still give the Italian ones.
        # Bars with a left and right space: for commands and for typing they count like the space.
        keys = frozenset("space" if k in ("space_left", "space_right") else k
                         for k in braille_keys.gesture_names(g.keys))
        if keys != g.keys:
            g = braille_hid.Gesture(keys, g.cells)
        if self._confirm_asked is not None:
            self._bar_confirm(g)
            return
        if g.keys not in ({"forward"}, {"back"}):
            self.voice.silence()   # like a keyboard key; scrolling does not: reading is followed with the finger
        action = self._bar_map.get(braille_keys.key(g.keys))
        if self.secure and self._bar_acts(g, action):
            # SendInput does not reach the secure desktop: system keys, typing and routing are refused.
            self._typing.end()
            self._secure_refusal()
            return
        if g.cells and not g.keys:
            self._typing.end()
            if self._studio:
                self._bar_study(g.cells[0])
            else:
                self._bar_route(g.cells[0])
            return
        if len(g.keys) == 1 and next(iter(g.keys)).startswith("char:"):
            # A character already translated by BRLTTY with its table: it is typed as it is.
            self._typing.end()
            self._bar_write(0, next(iter(g.keys))[len("char:"):])
            return
        if action == "keys:backspace" and self._typing.cells:
            self._bar_write(*self._typing.delete())   # dot 7 inside a word: the last cell goes away
        elif action:
            self._typing.end()
            self._bar_action(action)
        elif braille_keys.only_dots(g.keys):
            self._bar_write(*self._typing.cell(braille_keys.dots(g.keys)))
        elif g.keys == {"space"}:
            self._typing.end()
            self._bar_write(0, " ")
        else:
            log_bar.info("Display keys without a command: %s", g)

    def _bar_acts(self, g: "braille_hid.Gesture", action: str | None) -> bool:
        """Whether a bar gesture would send keys to the application: an action keys:, typing (dots, space, a
        character from BRLTTY) or a routing key (study mode only reads)."""
        if g.cells and not g.keys:
            return not self._studio
        if action:
            return action.startswith("keys:")
        return (braille_keys.only_dots(g.keys) or g.keys == {"space"}
                or (len(g.keys) == 1 and next(iter(g.keys)).startswith("char:")))

    def _bar_action(self, action: str) -> None:
        kind, what = action.split(":", 1)
        if kind == "display" and what == "forward":
            # Only in a field that wraps: in a one-line one (addresses, search) down would choose a suggestion.
            if (not self.braille.forward() and not self.secure and self.braille.with_cursor()
                    and self._more_lines(time.perf_counter())):
                # At the end of a field's line we go to the next line, from the start (as in NVDA).
                self._bar_arrow(0x28)
                self._bar_arrow(0x24)
        elif kind == "display" and what == "back":
            if (not self.braille.back() and not self.secure and self.braille.with_cursor()
                    and self._more_lines(time.perf_counter())):
                # At the start of a field's line we go back to the end of the previous line.
                self._bar_arrow(0x26)
                self._bar_arrow(0x23)
        elif kind == "display" and what == "study":
            self._studio = not self._studio
            spoken = (_("Study mode: the routing keys say the character") if self._studio
                     else _("Study mode off"))
            self.voice.say(spoken, force=True)
            self.braille.message(_("study") if self._studio else _("study off"), time.perf_counter())
        elif kind == "keys":
            codes = braille_keys.combination(what) or []
            if len(codes) == 1 and (codes[0][0] in _MOVES or codes[0][0] == 0x0D):
                self._bar_arrow(codes[0][0], speak=True)
            else:
                braille_keys.press(what)
                t = time.perf_counter()
                if len(codes) == 1:
                    self._key(codes[0][0], "", t, from_bar=True)   # Backspace, Tab, Esc: as from the hook
                self._key_at, self._verify = t, t + AFTER_KEY
        elif kind == "command":
            self._run_command(commands.method(what), time.perf_counter(), True)

    def _bar_write(self, delete: int, text: str) -> None:
        """Types into the application what comes from the braille keyboard. The hook does not see keys sent by
        Grillo: the echo and the line copy are updated here, as for a real key."""
        if not delete and not text:
            return
        if not braille_keys.write(text, delete):
            self._typing.end()
            log_bar.warning("Write from the display refused by the window (maybe it runs as administrator)")
            self.voice.say(_("This window does not accept typing from the display"), force=True)
            return
        t = time.perf_counter()
        for __ in range(delete):
            if self.module.typed(0x08, "", t):
                continue   # said when it goes (see _appeared)
            if self._line is not None and self._line[1] > 0:
                r, p = self._line
                if self.character_echo:
                    self.voice.say(character(r[p - 1]), since=t, remember=False)
                self._line = (r[:p - 1] + r[p:], p - 1)
            self._word = self._word[:-1]
        for ch in text:
            self._key(0, ch, t, from_bar=True)
        self._line_to_braille()

    def _bar_study(self, cell: int) -> None:
        """Study mode: the character under the cell, said. The cursor does not move."""
        ch = self.braille.char_at_cell(cell)
        self.voice.say(_("empty") if ch is None else character(ch), force=True)

    def _bar_confirm(self, g: "braille_hid.Gesture") -> None:
        """A pending assistant question: s or n typed on the braille keyboard answer. The answer
        comes from whoever has the bar in front, so from whoever read the question (channel.py)."""
        if g.keys == {"forward"}:
            self.braille.forward()      # a question longer than the bar is read by scrolling
            return
        if g.keys == {"back"}:
            self.braille.back()
            return
        if self._bar_map.get(braille_keys.key(g.keys)) == "keys:esc":
            self._confirm_key(VK["esc"], time.perf_counter())
            return
        if braille_keys.only_dots(g.keys):
            letter = self._back([braille_keys.dots(g.keys)]).lower()
        elif len(g.keys) == 1 and next(iter(g.keys)).startswith("char:"):
            letter = next(iter(g.keys))[len("char:"):].lower()   # already translated by BRLTTY
        else:
            letter = ""
        vk = {"s": VK["s"], "y": VK["y"], "n": VK["n"]}.get(letter, 0)  # yes (sì) or yes: S and Y count the same
        self._confirm_key(vk, time.perf_counter())

    def _bar_arrow(self, vk: int, speak: bool = False) -> None:
        """Sends a key to the application as the rotor does. With speak, in the text it is read where we arrive."""
        t = time.perf_counter()
        if vk in (0x25, 0x26, 0x27, 0x28, 0x0D) and self.rotor_context() == "web":
            self._quick(False, False, vk, t)   # in a page in navigation the arrows and Enter are Grillo's
            return
        if not command_gate.input_allowed():
            return
        self._key_at, self._vk, self._word = t, vk, ""
        if vk == 0x0D:
            self._line = None   # Enter: the line is no longer the same (as from the keyboard)
        writable = self.module.reads_at_cursor(self._last_element or {})
        self._read = (_MOVES[vk][1], t) if speak and writable and vk in _MOVES else None
        if vk == 0x0D:  # Enter is not an extended key (the numeric keypad one would be)
            if platform.MAC:
                self._tap(vk)
            else:
                self._press(vk)
                self._press(vk, _KEY_UP)
        else:
            self._rotor_arrow(vk, False)
        self._verify = t + AFTER_KEY

    def _bar_route(self, cell: int) -> None:
        """A routing key: closes a message, in the text it brings the cursor to that character."""
        if self.braille.has_message():
            self.braille.route(cell)
            return
        where = self.braille.route(cell)
        if where is None or not self._line:
            log_bar.info("Routing on cell %d: nothing to do here", cell + 1)
            return
        steps = where - self._line[1]
        vk = 0x27 if steps > 0 else 0x25
        for __ in range(min(abs(steps), 400)):
            self._rotor_arrow(vk, False)
        self._key_at, self._vk, self._word = time.perf_counter(), vk, ""

    def _braille_settings(self, keys: set[str]) -> None:
        """The braille settings changed from the interface: they apply at once (reader thread)."""
        self.braille.presentation = braille_presentation.Presentation.from_file(_file_braille())
        self._bar_map = braille_keys.key_map(_file_braille_keys(), _command_methods())
        if "braille.table" in keys:
            translate, how = braille_translate.choose(read("braille.table"))
            log_bar.info("Braille: %s", how)
            self.braille.change_translator(translate)
        if "braille.formatting" in keys:
            self._formatting, self._formats = read("braille.formatting"), None
        if "braille.message_timeout" in keys:
            self.braille.message_duration = read("braille.message_timeout")
        if "braille.cursor_blink" in keys:
            if self.bars:
                self.bars.blinks = read("braille.cursor_blink")
            if self.braille.display is not None:
                self.braille.display.blinks = read("braille.cursor_blink")
        if keys & {"braille.manufacturer_drivers", "braille.driver", "braille.port", "braille.brltty"} and self.bars is not None:
            # Another family or another port: the search starts over.
            self.bars.stop()
            self.bars = None
            self.braille.connect(None)
            keys = keys | {"braille.enabled"}
        if "braille.enabled" in keys:
            # released: taken back on return
            if (read("braille.enabled") and self.bars is None and not self._bar_released
                    and not platform.MAC):
                self.bars = braille_hid.Finder(self._q.put, read("braille.cursor_blink"),
                                                 vendors=read("braille.manufacturer_drivers"),
                                                 exclude={read("board.port")}, driver=read("braille.driver"),
                                                 port=read("braille.port"), brltty=read("braille.brltty"))
            elif not read("braille.enabled") and self.bars is not None:
                self.bars.stop()
                self.bars = None
                self.braille.connect(None)

    def _element_to_braille(self, d: dict, with_header: bool = False, context: str = "") -> None:
        """An element on the bar, as the presentation wants (also the per-program one). In a table
        cell, the column header when the column changes (as in NVDA)."""
        chunks = parts(d)
        if with_header and self.braille.display is not None and d.get("tipo") == _CELL:
            head = events.column_header()
            if head and head != self._header:
                chunks.append(("intestazione", head))
            self._header = head
        else:
            self._header = ""
        if context:   # the window that has just changed, after the element (said like the voice does, but at the end)
            chunks.append(("contesto", context))
        app = ""
        if self.braille.presentation.need_app() and d.get("pid"):
            app = programs.name(int(d["pid"]))
        self.braille.element(chunks, app, str(d.get("tipo_locale") or ""))

    def _line_to_braille(self) -> bool:
        """The cursor's line (self._line) on the bar, if there is one. Not for a password: the element stays."""
        if not self._line or (self._last_element or {}).get("password"):
            return False
        self.braille.text(*self._line, formats=self._formats_of(self._line[0], ask=False))
        return True

    def _formats_of(self, line: str, ask: bool = True) -> list[tuple[int, int]] | None:
        """Bold, italic and underline of the cursor's line, with "braille.formatting" on and the
        bar connected. ask=False (while typing): only those already asked for this same line."""
        if self.braille.display is None or not self._formatting:
            return None
        if ask and (self._formats is None or self._formats[0] != line):
            self._formats = (line, events.line_formatting())
        return self._formats[1] if self._formats and self._formats[0] == line else None

    def _reading_to_braille(self, phrase: str, gen: int) -> None:
        if gen == self.voice.generation():   # the reading was not interrupted in the meantime
            self.braille.reading(phrase)
