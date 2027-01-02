# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The default module: in a program without a module of its own, it says what a key changed.

Many classic Windows programs keep the focus on a control they draw themselves (a graph, a grid, a panel): the
keys work, but what changes is written in a read-only field or a label next to it, and Windows says nothing.
This module gives the consequences engine (consequences.py) fields to watch in any program, in two ways:

1. **By itself.** The visible Win32 children of the foreground window of class Edit (not passwords) and Static, with
   a short text, read with WM_GETTEXT and a short time-out (no UI Automation, a few milliseconds). They are said
   only when the focus is on an element that says nothing by itself (a window, a pane, a custom control) and is
   not a place where one writes, so dialogs, lists and fields stay as they are. Fields that change with no key
   (clocks, level meters) are found while no key is pressed and left out. Setting `reader.watch_fields`.
2. **Chosen by the user.** Grillo+Shift+P on an element (object navigation, or the focus) follows it in that
   program, by its AutomationId, saved in followed.json next to the settings
   ({"<program>": [{"id": ..., "tipo": ..., "nome": ...}]}, see docs/compat-contracts.md). A followed element is
   said after a key also when the focus speaks, and Grillo+P reads them.

Only the part that changed of a field's text is said: «Total: 0'23.01   Current: 0'02.24   (9%)» that becomes
«... Current: 0'03.26   (14%)» says «Current: 0'03.26, (14%)».

On macOS the fields are found by grillo/mac/watch.py; what is said, and when, is decided here.
"""

import json
import logging
import os
import re
import threading
import time
from pathlib import Path

from ..consequences import Field, Snapshot, Value, snapshot
from ..i18n import _
from . import Module

log = logging.getLogger("grillo.watch")

MAX_FIELDS = 24
MAX_TEXT = 200
IDLE_AFTER = 1.5      # seconds without keys before a field that changes counts as changing by itself
RESTLESS_FOR = 4.0    # seconds a field that changed by itself stays left out: a playing time, until it stops
READ_TIMEOUT = 150    # milliseconds for each WM_GETTEXT
ES_PASSWORD = 0x0020
SS_TYPEMASK, SS_PICTURES = 0x1F, {0x3, 0x0E, 0x0F}   # icon, bitmap, enhanced metafile: no text
# UI Automation types of a focus that says nothing by itself: window, pane, custom, group (or no type at all).
QUIET_TYPES = {None, 0, 50032, 50033, 50025, 50026}
_PARTS = re.compile(r"\s{2,}|\s*\|\s*|\s*[\r\n]+\s*")
VK_TAB, VK_ESCAPE = 0x09, 0x1B


# --- the parts that run anywhere ------------------------------------------------------------------------------

def parts(text: str) -> list[str]:
    """The pieces of a field's text: where there are two spaces or more, a «|», a new line."""
    return [p for p in (s.strip() for s in _PARTS.split(text or "")) if p]


def as_is(raw: str) -> Value:
    """A field's value with its spaces kept: two spaces or more separate its pieces (see parts)."""
    return Value(raw.strip(), None)


def changed_parts(old: str, new: str) -> str:
    """What to say of a field that went from old to new: its new pieces, or the whole text if none is new."""
    before, after = parts(old), parts(new)
    if len(before) == len(after):
        fresh = [b for a, b in zip(before, after) if a != b]
    else:
        fresh = [p for p in after if p not in before]
    return ", ".join(fresh) if fresh else " ".join(after)


def chosen(children: list[tuple[int, str, int, str]]) -> list[int]:
    """Of the window's children (handle, class, style, text), in window order, the ones worth watching: Edit fields
    (not passwords) and Static labels with a short text. At most MAX_FIELDS. An Edit where one can write counts too:
    the found fields are said only while the focus is not in a field, and programs like mp3DirectCut show their
    position in a field one can also type in."""
    out = []
    for hwnd, cls, style, text in children:
        if len(text) > MAX_TEXT:
            continue
        if cls == "Edit" and not style & ES_PASSWORD:
            out.append(hwnd)
        elif cls == "Static" and text.strip() and (style & SS_TYPEMASK) not in SS_PICTURES:
            out.append(hwnd)
        if len(out) >= MAX_FIELDS:
            break
    return out


def says_nothing(d: dict | None) -> bool:
    """True if the focus is on an element that says nothing by itself (a window, a pane, a custom control)."""
    return bool(d) and d.get("tipo") in QUIET_TYPES and not d.get("password")


class Followed:
    """The elements the user follows, by program: {"<program>": [{"id": ..., "tipo": ..., "nome": ...}]}."""

    def __init__(self, f: Path | None = None):
        self._f = f
        self._lock = threading.Lock()
        self.programs: dict[str, list[dict]] = {}
        self._loaded = False

    def file(self) -> Path | None:
        if self._f is not None:
            return self._f
        from .. import settings

        user = settings.SETTINGS.user_file
        return user.parent / "followed.json" if user else None

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        f = self.file()
        if f is None:
            return
        try:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return
        except (OSError, ValueError) as e:
            log.warning("Followed elements unreadable (%s): ignoring them", e)
            return
        if isinstance(data, dict):
            self.programs = {str(p): [i for i in items if isinstance(i, dict) and str(i.get("id") or "")]
                             for p, items in data.items() if isinstance(items, list)}

    def of(self, program: str) -> list[dict]:
        with self._lock:
            self._load()
            return list(self.programs.get(program, []))

    def toggle(self, program: str, d: dict) -> bool | None:
        """Follows d in program, or stops following it if it already was. True: now followed; False: no longer;
        None: it cannot be followed (no AutomationId) or not saved."""
        element_id = str(d.get("id_auto") or "")
        if not element_id or not program:
            return None
        with self._lock:
            self._load()
            items = self.programs.setdefault(program, [])
            here = [i for i in items if str(i.get("id")) == element_id]
            if here:
                items.remove(here[0])
                if not items:
                    del self.programs[program]
                now = False
            else:
                items.append({"id": element_id, "tipo": d.get("tipo"), "nome": str(d.get("nome") or "")})
                now = True
            try:
                self._save()
            except (OSError, RuntimeError) as e:
                log.warning("Followed elements not saved: %s", e)
                return None
        return now

    def _save(self) -> None:
        f = self.file()
        if f is None:
            raise RuntimeError("No user file")
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(self.programs, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                       encoding="utf-8")
        os.replace(tmp, f)


FOLLOWED = Followed()


class WatchModule(Module):
    name = "predefinito"   # the default module: same name, the reader and the tests know it so

    def __init__(self, reader, followed: Followed | None = None):
        super().__init__(reader)
        self.followed = followed or FOLLOWED
        self._window = 0
        self._program = ""
        self._auto: list[Field] = []       # found by themselves
        self._pinned: list[Field] = []     # followed by the user
        self._moved: dict[str, float] = {}  # found field -> time.monotonic() it last changed with no key
        self._auto_now = False             # the last key came with a focus that says nothing
        self._key_t = 0.0                  # time.monotonic() of the last key
        self._idle: dict[str, str] | None = None   # the texts read while no key was pressed

    # --- the fields --------------------------------------------------------------------------------

    def fields(self, window: int) -> list[Field]:
        from .. import events
        from ..settings import read
        from .programs import for_window

        self._window, self._program = window, for_window(window)
        self._moved, self._idle = {}, None
        self._pinned = [Field(f"f{i['id']}", str(i.get("nome") or ""),
                              events.UiaField(window, (str(i["id"]),), (), None), as_is)
                        for i in self.followed.of(self._program)]
        self._auto = []
        if read("reader.watch_fields"):
            self._auto = [Field(f"w{h}", "", _Text(h, self), as_is) for h in chosen(_children(window))]
        return self._pinned + self._auto

    def command_kind(self, vk: int, ctrl: bool, shift: bool, alt: bool) -> str | None:
        self._key_t = time.monotonic()
        self._idle = None
        if alt or vk in (VK_TAB, VK_ESCAPE):
            return None
        d = getattr(self.l, "_last_element", None)
        writes = bool(d) and self.can_write(d)
        self._auto_now = bool(self._auto) and says_nothing(d) and not writes
        if self._auto_now or (self._pinned and not writes):
            return "change"
        return None

    @property
    def restless(self) -> set[str]:
        """The found fields that changed with no key in the last RESTLESS_FOR seconds: a clock, a level meter, the
        time of something playing. They are not said, and not even read after a key."""
        now = time.monotonic()
        return {k for k, t in self._moved.items() if now - t < RESTLESS_FOR}

    def is_restless(self, key: str) -> bool:
        t = self._moved.get(key)
        return t is not None and time.monotonic() - t < RESTLESS_FOR

    def consequence(self, kind: str, before: Snapshot, after: Snapshot) -> str | None:
        said: list[str] = []
        for key, value in after.items():
            old = before.get(key)
            if old == value or self.is_restless(key) or (key.startswith("w") and not self._auto_now):
                continue
            text = changed_parts(old.raw if old else "", value.raw)
            if text and text not in said:   # a followed field is often found by itself too
                said.append(text)
        return ". ".join(said)

    def report(self, level: int) -> str | None:
        if not self._pinned:
            return None
        now = snapshot(self._pinned)
        texts = [now[f.key].raw for f in self._pinned if f.key in now and now[f.key].raw]
        return ". ".join(texts) or None

    def _front(self) -> int:
        return _foreground()

    def watch(self, now: float) -> list[str]:
        """While no key is pressed, the found fields that change all the same are learned and left out."""
        if not self._auto or time.monotonic() - self._key_t < IDLE_AFTER:
            return []
        if self._front() != self._window:
            return []
        texts = self._read_idle()
        if self._idle is not None:
            moved = {k for k, t in texts.items() if k in self._idle and t is not None and t != self._idle[k]}
            if moved - set(self._moved):
                log.debug("Fields that change by themselves: %d", len(moved | set(self._moved)))
            clock = time.monotonic()
            self._moved.update(dict.fromkeys(moved, clock))
        self._idle = {k: t for k, t in texts.items() if t is not None}
        return []

    def _read_idle(self) -> dict[str, str | None]:
        return {f.key: f.source.raw() for f in self._auto}

    # --- following an element ------------------------------------------------------------------------

    def toggle_follow(self, d: dict, window: int) -> str:
        """Grillo+Shift+P: follows d in the foreground program, or stops. The sentence to say."""
        from .programs import for_window

        name = str(d.get("nome") or d.get("tipo_locale") or d.get("id_auto") or "")
        now = self.followed.toggle(for_window(window), d)
        if now is None:
            return _("This element cannot be followed")
        if now:
            return _("Following {element}").format(element=name)
        return _("No longer following {element}").format(element=name)


# --- Windows ----------------------------------------------------------------------------------------------------

class _Text:
    """A Win32 child window's text, as a Source: None for a field that changes by itself, or that does not
    answer (then stalled, and the fields after it are not asked)."""

    def __init__(self, hwnd: int, module: WatchModule):
        self.hwnd, self.module = hwnd, module
        self.stalled = False

    def read(self) -> str | None:
        if self.module.is_restless(f"w{self.hwnd}"):
            self.stalled = False
            return None
        return self.raw()

    def raw(self) -> str | None:
        text, self.stalled = _get_text(self.hwnd)
        return text


def _foreground() -> int:
    import ctypes

    return int(ctypes.windll.user32.GetForegroundWindow() or 0)


def _get_text(hwnd: int) -> tuple[str | None, bool]:
    """(text, stalled): WM_GETTEXT with SMTO_ABORTIFHUNG; (None, True) if the program does not answer in time."""
    import ctypes

    u = ctypes.windll.user32
    if not u.IsWindow(hwnd):
        return None, False
    buf, result = ctypes.create_unicode_buffer(MAX_TEXT * 2), ctypes.c_size_t()
    if not u.SendMessageTimeoutW(hwnd, 0x0D, MAX_TEXT * 2, buf, 0x2, READ_TIMEOUT, ctypes.byref(result)):
        return None, True
    return buf.value, False


def _children(window: int) -> list[tuple[int, str, int, str]]:
    """The visible children of the window: (handle, class, style, text), in window order. The text only for the
    classes that are watched, asked with the time-out."""
    import ctypes
    from ctypes import wintypes

    u = ctypes.windll.user32
    found: list[tuple[int, str, int]] = []
    cls = ctypes.create_unicode_buffer(32)

    def one(h, _lparam):
        if u.IsWindowVisible(h) and u.GetClassNameW(h, cls, 32) and cls.value in ("Edit", "Static"):
            found.append((int(h), cls.value, u.GetWindowLongW(h, -16) & 0xFFFFFFFF))
        return len(found) < MAX_FIELDS * 4

    u.EnumChildWindows(window, ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(one), 0)
    out = []
    for h, c, style in found:
        text, stalled = _get_text(h)
        if stalled:
            break   # the program does not answer: no more questions to it now
        out.append((h, c, style, text or ""))
    return out
