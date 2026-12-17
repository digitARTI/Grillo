# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo's screen reader (phase A): says where you are while you move around with the keyboard.

    python -m grillo --reader

It uses no language model and works without a network: Windows events and keys become
sentences, and the fast voice (speech.py) says them at once. Commands are given by holding down the
Grillo key (Ins or Caps Lock) and, where possible, follow NVDA's, so whoever comes from there
does not have to relearn. The list is in COMMANDS; Grillo key + 1 reads it.
"""

import contextlib
import ctypes
import datetime as dt
import logging
import os
import queue
import re
import sys
import threading
import time
from collections import deque
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable

from . import keys, braille, braille_hid, braille_presentation, braille_keys, braille_translate, understand, focus, java, menu, review, receivers, touchpad, web
from . import platform
from .platform import events, Keys  # the system's engines: events.py and keys.py on Windows, mac/ on macOS
from .dictionary import Pronunciation
from .labels import LABELS
from .app_modules import FIELD, WRITABLE, Registry, programs
from .consequences import SETTLE_STEP, Settler, Snapshot, changed, generic_phrase, say_time, snapshot
from .gestures import Gestures
from . import chart_mode, command_gate, commands, desktop, elevation, key_guard, secure_mode, secure_settings, settings, spelling
from .i18n import _, current_language, ngettext, pgettext
from .private_log import said
from .settings import read
from .speech import SPEED, VOLUME, Speaker, error_signal
from .commands import COMMANDS
from .rotor import Mode, Rotor
from .keys import ALT, CTRL, SHIFT, VK, WIN, TablePerLanguage

log = logging.getLogger("grillo.reader")
log_bar = logging.getLogger("grillo.barra.reader")  # it also ends up in logs/braille.log
WINDOWS = sys.platform == "win32"
user32 = ctypes.WinDLL("user32", use_last_error=True) if WINDOWS else None  # on macOS: not there, not called
if platform.MAC:
    from objc import autorelease_pool as _pool
else:
    _pool = contextlib.nullcontext

def _roles() -> dict[int, str]:
    return {50000: _("button"), 50001: _("calendar"), 50002: _("check box"), 50003: _("combo box"),
            50004: _("edit"), 50005: _("link"), 50006: _("image"), 50008: _("list"), 50009: _("menu"),
            50010: _("menu bar"), 50012: _("progress bar"), 50013: _("radio button"),
            50014: _("scroll bar"), 50015: _("slider"), 50016: _("spin button"), 50017: _("status bar"),
            50018: _("tab control"), 50019: _("tab"), 50021: _("tool bar"), 50022: _("tool tip"),
            50023: _("tree view"), 50026: _("group"), 50028: _("grid"), 50030: _("document"),
            50031: _("menu button"), 50032: _("window"), 50034: _("header"), 50035: _("header"),
            50036: _("table"), 50037: _("title bar")}


# How each type of control is said aloud. Those that are missing are not said: for a list
# item or a text the name is enough. It is translated when needed, not at import.
ROLES = TablePerLanguage(_roles)


def _spoken_states() -> tuple[str, ...]:
    """The states that the reader says after the name and role (see states): prepared in advance."""
    return (_("checked"), _("not checked"), _("half checked"), _("selected"), _("not selected"),
            pgettext("item with a check box", "checked"), pgettext("item with a check box", "not checked"), pgettext("item with a check box", "half checked"), _("pressed"), _("not pressed"), pgettext("switch", "on"),
            pgettext("switch", "off"), _("expanded"), _("collapsed"), _("unavailable"), _("read only"), _("submenu"))
_CHECKBOX, _COMBO_BOX, _RADIO, _TAB = 50002, 50003, 50013, 50019
_SLIDERS = {50015, 50016}  # slider and spin box: what changes with the arrows is their value
_DATA_ITEM = 50029  # a table cell (WinForms DataGridView): the name is the place, the content is the value
_VALUE_KEYS = {0x26, 0x28, 0x21, 0x22}  # up, down, page up and down: they change the value of a spin field
_VALUE_MAX = 200  # characters: a longer text in a field is not the value of a spin field
_MENU_ITEM = 50011
_CELL = 50029   # DataItem: cells of Excel, Word and web tables
ECHO_NOTICE, ECHO_LONG = 600, 5000   # characters: a notice on the bar, and at most what is put on the bar
_VOICES = {50007, 50024, 50029}           # list items, tree items, rows
_FIELD, _WRITABLE = FIELD, WRITABLE  # where you type (see app_modules.Module)
_CONTAINERS = {50032, 50033, 50026, 50008, 50023, 50021, 50018, 50010, 50025, 50037, 50036, 50028}

def _characters() -> dict[str, str]:
    return {" ": _("space"), ".": _("dot"), ",": _("comma"), ";": _("semicolon"), ":": _("colon"),
            "!": _("exclamation mark"), "?": _("question mark"), "-": _("dash"), "_": _("underscore"),
            "'": _("apostrophe"), '"': _("quote"), "(": _("open parenthesis"), ")": _("close parenthesis"),
            "[": _("open bracket"), "]": _("close bracket"), "{": _("open brace"), "}": _("close brace"),
            "/": _("slash"), "\\": _("backslash"), "@": _("at"), "#": _("hash"), "*": _("star"),
            "+": _("plus"), "=": _("equals"), "<": _("less than"), ">": _("greater than"), "&": _("and sign"),
            "%": _("percent"), "€": _("euro"), "$": _("dollar"), "|": _("vertical bar"),
            "\u00a0": _("space"), "~": _("tilde"), "^": _("caret"), "`": _("backtick"), "°": _("degrees"),
            "§": _("section sign"), "£": _("pound"), "¥": _("yen"), "«": _("open guillemet"),
            "»": _("close guillemet"), "…": _("ellipsis"), "–": _("en dash"), "—": _("em dash"),
            "‘": _("open single quote"), "’": _("apostrophe"), "“": _("open quote"), "”": _("close quote"),
            "·": _("middle dot"), "•": _("bullet"), "©": _("copyright"), "®": _("registered"),
            "™": _("trademark")}


# How each character that is not a letter or a digit is said; it is translated when needed.
CHARACTERS = TablePerLanguage(_characters)


def _spelling_symbols() -> dict[str, str]:
    """How spelling says the characters that are not letters or digits (see spelling.pieces)."""
    return {**CHARACTERS, "\n": _("new line"), "\r": _("new line"), "\r\n": _("new line"),
            "\t": pgettext("character", "tab"), "←": _("left arrow"), "→": _("right arrow"), "↑": _("up arrow"),
            "↓": _("down arrow"), "×": _("times"), "÷": _("divided by"), "±": _("plus or minus"), "✓": _("check mark"),
            "²": _("squared"), "³": _("cubed"), "½": _("one half"), "¿": _("inverted question mark"),
            "¡": _("inverted exclamation mark"), "¶": _("paragraph mark")}


def _days() -> list[str]:
    return [_("Monday"), _("Tuesday"), _("Wednesday"), _("Thursday"), _("Friday"), _("Saturday"), _("Sunday")]


def _months() -> list[str]:
    return [_("January"), _("February"), _("March"), _("April"), _("May"), _("June"), _("July"), _("August"),
            _("September"), _("October"), _("November"), _("December")]

AFTER_KEY = 0.12  # seconds: safety net if no event arrives after a key
# seconds: a command the module confirms (split, undo...) that moved no watched field is said after this, and
# after any other key the fields stop being read (in Audacity the fields that do change have changed within 50 ms)
CONFIRM_AFTER = 0.15
AFTER_CHANGE = 0.5  # seconds after a key in which a "something changed here" must be looked at
DOUBLE_PRESS = keys.DOUBLE  # seconds: a second Grillo+P within this asks for the detail
REPEATED = 2.0        # seconds within which the same notice is not repeated
SAME_NOTICE = 0.3     # seconds within which the same notice from the app in use counts as one that arrived by two routes
WHILE_APPEARING = 0.6  # seconds in which the same element, if it only changes place on the screen, is not repeated
NO_ANSWER = 3.0  # seconds in which it retries if to the question "who has the focus?" Windows answers with the desktop
HUNG_LOOK = 1.0  # seconds between two looks at a program Windows says is hung (see events.hung)
SLOW_READING = 1.5  # seconds after which Grillo+B says it is still reading (an MMC console takes 3-5 s)
PRESSED_EVERY, PRESSED_WAIT = 0.05, 0.5  # seconds, macOS: how often and how long a tick just pressed is looked at
# Seconds, macOS: how often and how long the name of a protected field is waited for before saying that it has the keys
SECURE_EVERY, SECURE_WAIT = 0.1, 1.0
LATE_VALUE = 0.4  # seconds, macOS: a drop-down button gets the value chosen in its menu a little after the menu closes
PASSING_DELAY = 0.25   # seconds the focus must stay on a window or a panel for it to be said (focus.py)
AFTER_CHOICE = 0.08  # seconds: a chosen suggestion is said if meanwhile the focus has not gone elsewhere
AFTER_CURSOR = 0.06  # seconds: if Windows does not say the cursor moved, it is read anyway
MOUSE_SELECTION = 0.15  # seconds after the mouse button is let go: the text selected with it is read
# seconds without keys after which a selection that changes is the mouse's (a double click is over before the event)
MOUSE_QUIET = 0.5
DIALOG_QUIET = 0.6  # seconds after a dialog opened: the text it selects by itself (the Save name) is not said
SAID_SELECTION = 200    # characters: a longer selected or unselected piece is said by its length
READ_SELECTION = 2000   # characters of the selection read by its command, at most
CONSOLE_FOLLOW_UP = 10.0  # seconds within which new console output takes the place of what is not yet said
HEARTBEAT = 2.0         # seconds between one "alive" and the next to the supervisor: if they stop, the reader is stuck
COL_FOCUS = 0.5       # seconds: how long a Grillo window's text waits for the focus to announce itself with
WATCH_EVERY = 1.0     # seconds between one look and the next at what the programs do by themselves (Module.watch)
METER_EVERY = 10.0    # seconds between one look and the next at whether the system meter must run (charts)

# Keys that move the cursor in the text -> what to read next (with Ctrl, without Ctrl).
_MOVES = {0x25: (events.WORD, events.CHARACTER), 0x27: (events.WORD, events.CHARACTER),
           0x26: (events.LINE, events.LINE), 0x28: (events.LINE, events.LINE),
           0x21: (events.LINE, events.LINE), 0x22: (events.LINE, events.LINE),
           0x24: (events.LINE, events.CHARACTER), 0x23: (events.LINE, events.CHARACTER),
           0x2E: (events.CHARACTER, events.CHARACTER)}
# The jobs of the reader's queue: (name, *args) -> method
_JOBS = {
    "annuncio": "_announcement",
    "barra": "_bar",
    "barra_avviso": "_bar_notice",
    "barra_tasti": "_bar_keys",
    "braille_da_app": "_braille_from_app",
    "canale": "_channel",
    "cattura": "_capture",
    "comando": "_command",
    "conseguenza": "_consequence",
    "cursore": "_cursor",
    "cursore_barra": "_cursor_to_bar",
    "detto_da_app": "_spoken_from_app",
    "dita": "_fingers",
    "esci": "_exit",
    "desktop_protetto": "_secure_desktop",
    "esci_touchpad": "_exit_touchpad",
    "finestra_letta": "_window_read",
    "guarda": "_look",
    "impostazioni_cambiate": "_settings_changed",
    "indice": "_index",
    "indietro": "_back",
    "lettura_al_braille": "_reading_to_braille",
    "lettura_lenta": "_slow_reading",
    "menu": "_menu",
    "menu_java": "_menu_java",
    "notifica": "_notification",
    "notifica_subito": "_notification_now",
    "output_console": "_output_console",
    "protetto_finestra": "_secure_window",
    "protetto_inizio": "_secure_start",
    "proposta_nome": "_proposed_name",
    "rapido": "_quick",
    "revisione_pronta": "_review_ready",
    "ricerca_fatta": "_search_done",
    "rilascio": "_release",
    "risposta": "_answer",
    "risposta_assistente": "_assistant_answer",
    "scelta": "_choice",
    "stato": "_state",
    "tasti_protetti": "_keys_secured",
    "tastiera_rimessa": "_keyboard_restored",
    "tasto": "_key",
    "blocco": "_lock_key",
    "selezione_mouse": "_mouse_selection",
    "tasto_conferma": "_confirm_key",
    "voiceover_fatto": "_voiceover_switched",
}
# Reader jobs that come from a Windows or UI Automation event: the last field is when it arrived
_FROM_EVENT = {"guarda", "cursore", "menu", "menu_java", "scelta", "annuncio", "notifica",
                "notifica_subito"}
_ARROWS = {0x25, 0x26, 0x27, 0x28, 0x21, 0x22, 0x23, 0x24}  # arrows, page up and down, home and end
_SELECTION = -1  # in place of the text unit: after Shift + arrow the selection is read
_FORWARD = {0x27, 0x28, 0x22, 0x23}  # right, down, Page Down, End: with Shift they move the end of the selection
# Ctrl + these keys leave the selection as it is (copy, select all, bold, italic, underline)
_KEEP_SELECTION = {0x43, 0x2D, 0x41, 0x42, 0x49, 0x55}
_DELETED = -2  # after Backspace: the character that disappeared from the line is said

# The rotor (Grillo+Alt+arrows): what up and down do in each mode (the keys of rotor.MODES).
_ROTOR_WEB = {"titoli": VK["h"], "collegamenti": VK["k"], "campi": VK["f"], "pulsanti": VK["b"],
               "riferimenti": VK["d"]}  # like the key in the page: up with Shift, down without
# (up key, down key), with Ctrl, what to read next
_ROTOR_TEXT = {"caratteri": ((0x25, 0x27), False, events.CHARACTER),
                 "parole": ((0x25, 0x27), True, events.WORD),
                 "righe": ((0x26, 0x28), False, events.LINE)}
# (command for up, command for down): down lowers, as in VoiceOver; the up and down echo change it
_ECHO_ATTRIBUTES = {
    "eco_caratteri": "character_echo",
    "eco_parole": "word_echo",
}
_ROTOR_SETTINGS = {"velocita": ("faster", "slower"), "volume": ("louder", "quieter"),
                        "eco_caratteri": ("change_character_echo",) * 2, "eco_parole": ("change_word_echo",) * 2}
# The touchpad mode gestures (gestures.py): always, only in a page in navigation, elsewhere.
_ROTOR_GESTURES = {"gira+": "rotor_right", "gira-": "rotor_left", "su": "rotor_up", "giu": "rotor_down"}
_PAGE_GESTURES = {"destra": VK["giu"], "sinistra": VK["su"], "doppio_tocco": VK["invio"]}
_OBJECT_GESTURES = {"destra": "object_next", "sinistra": "object_previous", "doppio_tocco": "object_activate"}
_NEUTRAL = 0xFF  # a code that is no key (as in keys.py): Alt released afterwards does not open the menu
_EXTENDED, _KEY_UP = 1, 2  # KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP
# The few Windows keys the reader sends itself, with their names in mac/keyboard.py: Enter and the arrows.
_MAC_KEYS = {0x0D: "invio", 0x25: "sinistra", 0x26: "su", 0x27: "destra", 0x28: "giu"}


def _key_event(vk: int, flags: int = 0) -> None:
    """Windows: a key down (or up, with _KEY_UP) sent to the application, with the scan code like a real key."""
    user32.keybd_event(vk, user32.MapVirtualKeyW(vk, 0) & 0xFF, flags, 0)


def _mac_tap(vk: int, word: bool = False) -> None:
    """macOS: a key pressed and released in the application; word: with Option, which moves by word as Ctrl does on
    Windows (Ctrl+arrow changes Space). Without the keys the user is holding, and without letting them go."""
    from .mac import keyboard

    keyboard.tap(_MAC_KEYS[vk], *(["alt"] if word else []))


def _move_mouse(x: int, y: int) -> None:
    if WINDOWS:
        user32.SetCursorPos(x, y)
    else:
        desktop.move_mouse(x, y)


def _deleted(before: tuple[str, int] | None, after: tuple[str, int] | None) -> str | None:
    """The character removed by Backspace, if the current line is the previous one without exactly the
    character before the cursor. Otherwise None: better to be silent than to say a wrong character."""
    if not before or not after:
        return None
    (r0, p0), (r1, p1) = before, after
    if p0 >= 1 and p1 == p0 - 1 and r1 == r0[:p0 - 1] + r0[p0:]:
        return r0[p0 - 1]
    return None
_PHRASES = re.compile(r"(?<=[.!?;:])\s+|[\r\n]+")


def _toggle(d: dict) -> bool:
    """The switches of modern windows (Windows Settings): for UI Automation they are buttons."""
    return bool(d.get("ha_spunta")) and str(d.get("classe") or "").endswith("ToggleSwitch")


def states(d: dict) -> list[str]:
    """The state of an element, in words: it is what is repeated when it changes (a tick, a value)."""
    kind, out = d.get("tipo"), []
    if d.get("ha_spunta") and kind == _RADIO:
        # A radio button is "selected" or not. Firefox also exposes its tick: once is enough.
        if not d.get("ha_selezione"):
            out.append(_("selected") if d.get("spunta") == 1 else _("not selected"))
    elif d.get("ha_spunta"):
        s = d.get("spunta")
        if kind == _CHECKBOX:
            out.append({0: _("not checked"), 1: _("checked")}.get(s, _("half checked")))
        elif _toggle(d):
            out.append(pgettext("switch", "on") if s == 1 else pgettext("switch", "off"))
        elif kind in _VOICES:  # a tree or list item with its checkbox (Folder Options)
            out.append({0: pgettext("item with a check box", "not checked"), 1: pgettext("item with a check box", "checked")}.get(s, pgettext("item with a check box", "half checked")))
        else:
            out.append(_("pressed") if s == 1 else _("not pressed"))
    if d.get("ha_selezione"):
        if kind in (_TAB, _RADIO):
            out.append(_("selected") if d.get("selezionato") else _("not selected"))
        elif kind in _VOICES and not d.get("selezionato"):
            out.append(_("not selected"))
    if d.get("ha_espansione") and d.get("espansione") in (0, 1):
        # A menu item that opens is a "submenu", open or closed: so it does not change state while
        # the menu opens and closes, and you do not hear "expanded" and right after "collapsed".
        out.append(_("submenu") if kind == _MENU_ITEM else _("expanded") if d["espansione"] == 1 else _("collapsed"))
    if d.get("vuoto"):
        out.append(_("empty"))  # a list with no items (events._without_items)
    if d.get("password"):
        out.append(_("password"))
    elif kind in (_FIELD, _COMBO_BOX) and d.get("ha_valore"):
        # Not for a document: the "value" is the whole text, and on arriving you would hear the start
        # of the page at every window change. The text is read with the arrows and the commands.
        value = " ".join(str(d.get("valore") or "").split())
        out.append(value[:200] if value else _("empty"))
    elif d.get("cella") and d.get("ha_valore"):  # a spreadsheet cell (app_modules/libreoffice.py): the content
        value = " ".join(str(d.get("valore") or "").split())
        out.append(value[:200] if value else pgettext("spreadsheet cell", "empty"))
    elif kind == _DATA_ITEM and d.get("ha_valore") and " ".join(str(d.get("valore") or "").split()) not in (
            "", " ".join(str(d.get("nome") or "").split())):
        out.append(" ".join(str(d["valore"]).split())[:200])
    elif kind in _SLIDERS and d.get("ha_valore") and " ".join(str(d.get("valore") or "").split()):
        # The text of the value, when there is one: it says more than the number ("-0.1 dB", "center").
        # REAPER's sliders (OSARA's FX parameters, the faders) have only this.
        out.append(" ".join(str(d["valore"]).split())[:200])
    elif d.get("ha_intervallo") and isinstance(d.get("intervallo"), (int, float)):
        number = f"{d['intervallo']:g}"
        out.append(number.replace(".", ",") if current_language() == "it" else number)  # the decimal comma
    if kind in _WRITABLE and d.get("sola_lettura") and d.get("ha_valore"):
        out.append(_("read only"))
    out += d.get("di_menu") or []  # of a classic menu item: checked, submenu, the shortcut
    if d.get("abilitato") is False:
        out.append(_("unavailable"))
    return out


def changes(d: dict, new_ones: list[str], arrow: bool) -> list[str]:
    """Which state changes to say after a key. A list item that loses selection because with an
    arrow you moved to the next one is not said: right after the new item arrives."""
    if arrow and d.get("tipo") in _VOICES and new_ones == [_("not selected")]:
        return []
    return new_ones


def parts(d: dict) -> list[tuple[str, str]]:
    """What an element's announcement is made of, piece by piece: (field, text), with field
    "nome" (name), "ruolo" (role), "stato" (state) or "posizione" (position). The voice joins them into a sentence (phrase), braille
    abbreviates them (braille_presentation). A learned label (Grillo+E) counts as the name."""
    name = LABELS.name(d) or d.get("nome") or _unnamed_window(d)
    out = [("nome", name)]
    # The other columns of a row (Disk Management, Services): part of what the item is, before its state.
    out += [("nome", text) for text in d.get("colonne") or []]
    role = _("switch") if _toggle(d) else ROLES.get(d.get("tipo"))
    if role:
        out.append(("ruolo", role))
    elif not name:
        out.append(("ruolo", str(d.get("tipo_locale") or _("element"))))
    out += [("stato", s) for s in states(d)]
    try:
        if int(d.get("posizione") or 0) > 0 and int(d.get("quanti") or 0) > 0:
            out.append(("posizione", _("{position} of {total}").format(position=int(d["posizione"]), total=int(d["quanti"]))))
    except (TypeError, ValueError):
        pass
    return [(field, text) for field, text in out if text]


def _unnamed_window(d: dict) -> str:
    """The name of Windows panes that have none, known by their class: otherwise only "pane" is heard."""
    if d.get("classe") == "LauncherTipWnd":
        return _("Win+X menu")
    return ""


def phrase(d: dict) -> str:
    """How an element is announced: name, type, state, position. E.g. "Invia, pulsante" ("Send, button")."""
    return ", ".join(text for __, text in parts(d))


def same(a: dict | None, b: dict | None, rectangle: bool = True) -> bool:
    keys = ("tipo", "nome", "rect", "hwnd", "pid") if rectangle else ("tipo", "nome", "hwnd", "pid")
    return bool(a and b) and all(a.get(k) == b.get(k) for k in keys)


def character(c: str) -> str:
    if c in CHARACTERS:
        return CHARACTERS[c]
    return _("capital {letter}").format(letter=c) if c.isupper() else c


def lock_state(vk: int, on: bool) -> str:
    """What a lock key says when it is pressed, as in NVDA."""
    return {0x14: (_("Caps Lock off"), _("Caps Lock on")), 0x90: (_("Num Lock off"), _("Num Lock on")),
            0x91: (_("Scroll Lock off"), _("Scroll Lock on"))}[vk][on]


def selection_words(text: str, selected: bool) -> str:
    """A piece of text that became selected or stopped being so, as it is said."""
    n, blank = len(text), text.isspace()
    new_line = blank and any(c in text for c in "\r\n\v")
    if n > SAID_SELECTION or (blank and n > 1 and not new_line):
        return (ngettext("{n} character selected", "{n} characters selected", n) if selected else
                ngettext("{n} character unselected", "{n} characters unselected", n)).format(n=n)
    if new_line:
        shown = _("new line")
    elif text == "\t":
        shown = pgettext("character", "tab")
    else:
        shown = text if blank else text.strip()   # around a word they add nothing; alone they are what changed
        shown = character(shown) if len(shown) == 1 else shown
    return (_("selected {text}") if selected else _("unselected {text}")).format(text=shown)


def selection_change(before: str, after: str, forward: bool) -> str:
    """What to say when the selection goes from before to after with Shift and a key (forward: right, down, End,
    Page Down), as NVDA does: only the piece added or taken away. When the selection jumped elsewhere, all of it."""
    if after == before:
        return "" if after else _("no selection")
    if not after:
        return selection_words(before, False)
    if not before:
        return selection_words(after, True)
    grew = len(after) > len(before)
    big, small = (after, before) if grew else (before, after)
    at_end, at_start = big.startswith(small), big.endswith(small)
    # Both can hold ("aa" and "aaa"): the key says which end moved. Growing forward moves the end, shrinking
    # forward moves the start (the selection was made backwards).
    if at_end and (not at_start or forward == grew):
        return selection_words(big[len(small):], grew)
    if at_start:
        return selection_words(big[:len(big) - len(small)], grew)
    return selection_words(after, True)


class _LastInput(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("tick", wintypes.DWORD)]


def _foreground() -> int:
    """The window in front, or 0 (on Windows the user32 call: the tests that replace reader.user32 see it)."""
    if not WINDOWS:
        return desktop.foreground()
    return user32.GetForegroundWindow()


def _idle_ms() -> int:
    """Milliseconds since the last key, click or mouse movement of the user (anyone's: Windows keeps one)."""
    if not WINDOWS:
        return desktop.idle_ms()
    info = _LastInput(ctypes.sizeof(_LastInput), 0)
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return 1 << 30
    return (ctypes.windll.kernel32.GetTickCount() - info.tick) & 0xFFFFFFFF


def _primary_button_down() -> bool:
    """The main mouse button is held (the right one for a mouse set for the left hand)."""
    if not WINDOWS:
        return desktop.primary_button_down()
    return bool(user32.GetAsyncKeyState(0x02 if user32.GetSystemMetrics(23) else 0x01) & 0x8000)


def hour() -> str:
    n = dt.datetime.now()
    return _("It is {hour}:{minute:02d}, {weekday} {month} {day}").format(
        hour=n.hour, minute=n.minute, weekday=_days()[n.weekday()], day=n.day, month=_months()[n.month - 1])


def _review_kind(e) -> str:
    """What a review element is, in words: the role from the rules, otherwise whether it is a text, an icon
    or a frame (review.py's keys stay in Italian)."""
    if e.role:
        from .roles import spoken_role

        return spoken_role(e.role)
    return {"scritta": pgettext("found on screen", "text"), "icona": _("icon"), "riquadro": _("box")}.get(e.kind, e.kind)


def _dialog_texts(window: int, d: dict) -> list[str]:
    """The question of a dialog that opened with the focus on element d (macOS only: mac/events.py)."""
    if not platform.MAC:
        return []
    rect = d.get("rect")
    return events.dialog_texts(window, rect[1] if rect else None)


def _describe(el) -> dict:
    """The card of an element just activated: on macOS its app may hang, and the wait has a limit (mac/events.py)."""
    return events.describe_in_time(el) if platform.MAC else events.describe(el)


def _title(hwnd: int) -> str:
    if not WINDOWS:
        return focus.title_to_say(desktop.title(hwnd).strip(), desktop.class_name(hwnd))
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    class_name = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, class_name, 64)
    return focus.title_to_say(buf.value.strip(), class_name.value)


_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM) if WINDOWS else None


def front_processes() -> set[int]:
    """The processes of the foreground window and of those it hosts. The content of a modern app
    (CalculatorApp inside ApplicationFrameHost) or of a WebView2 page (new Teams, new Outlook,
    WhatsApp) belongs to another process: its notices count like the window's. On macOS a window has no
    windows of other processes inside: only its own."""
    hwnd = _foreground()
    pids: set[int] = set()
    if not hwnd:
        return pids
    if not WINDOWS:
        pid = desktop.pid(hwnd)
        return {pid} if pid else pids

    def add(h, __=None) -> bool:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value:
            pids.add(pid.value)
        return True

    add(hwnd)
    user32.EnumChildWindows(hwnd, _WNDENUMPROC(add), 0)
    return pids


def _already_said(value, heard: str) -> bool:
    """True if the value (a consequences.Value), as it would be said or as the program writes it, is a whole
    piece of what the reader has just said."""
    forms = {value.raw} | ({say_time(value.seconds)} if value.seconds is not None else set())
    return any(f and re.search(rf"(?<!\w){re.escape(f)}(?!\w)", heard) for f in forms)


@dataclass(frozen=True)
class Pressed:
    """A check box or a radio button of the page that the reader has pressed, and its states before (macOS)."""

    element: object
    rid: int
    before: list[str]
    when: float


def _turns(closed: threading.Event):
    """The turns of the reader's loop until it is closed, on macOS each in an autorelease pool of its own: the thread
    never ends, and would never free what the accessibility gives it."""
    while not closed.is_set():
        with _pool():
            yield


class Reader:
    def __init__(self, voice: Speaker | None = None, also_injected: bool = False, with_receivers: bool = True,
                 secure: bool = False):
        """secure: the copy on the secure desktop (reader.main_secure): no receivers, no BRLTTY, a bar looked for
        only a few times, the base keys, no OCR."""
        self.secure = secure
        with_receivers = with_receivers and not secure
        self.voice = voice or Speaker()
        if self.voice.pronunciation is None:
            self.voice.pronunciation = Pronunciation()
        # Ready in advance, when the voice is free: first letters, digits and symbols (the character echo
        # does not wait for synthesis), then the states and roles, which are whole pieces of the focus sentences
        # ("Ricordami, casella di controllo, non selezionata" / "Remember me, checkbox, not selected"): a changed tick is said at once. A
        # role in mid-sentence keeps the comma, which for the voice is another piece (the intonation changes).
        self._state()
        self._prepare_voice()
        self.signals = events.Signals(self._on_signal, lambda d, t: self._q.put(("menu", d, t)),
                                      lambda name, role, t: self._q.put(("scelta", name, role, t)),
                                      lambda: time.perf_counter() - self._key_at < AFTER_CHANGE)
        # Java programs (Swing): Windows sees only the frame, the rest is asked of Java (java.py).
        # On macOS the engines the Mac does not have yet stay off (platform.Off): Java, receivers, bars.
        # Not on the secure desktop: there is no Java program nor browser there (their modules are left out, see _state).
        if platform.MAC:
            self.java = platform.Off()
        else:
            self.java = None if secure else java.Bridge(lambda t: self._q.put(("guarda", t)),
                                                        lambda d, t: self._q.put(("menu_java", d, t)))
        self.announcements = events.Announcements(lambda text, pid, t: self._q.put(("annuncio", text, pid, t)),
                                      lambda t: self._q.put(("guarda", t)),
                                      lambda text, pid, att, t, interrupt:
                                      self._q.put(("notifica_subito" if interrupt else "notifica", text, pid, att, t)))
        # What applications say directly to NVDA and JAWS (Sonarpad, for example).
        # with_receivers false (reader test benches and tests): they stay off, and the test PC does not
        # end up with NVDA's service open and JAWS's name registered.
        if platform.MAC:
            self.receivers, self.intake = platform.Off(), platform.Off()  # NVDA and JAWS are not on the Mac
        else:
            self.receivers = receivers.Receivers(
                self._q.put, lambda channel: with_receivers and read(f"reader.receive_{channel}"),
                each=receivers.EVERY if with_receivers else 0)
            self.intake = self.receivers.intake
        self.keys = Keys(self._on_key, self._on_command, also_injected,
                           lambda ca, m, vk: self._q.put(("rapido", ca, m, vk, time.perf_counter())))
        self.keys.on_toggle = lambda vk, on: self._q.put(("blocco", vk, on, time.perf_counter()))
        engine = None   # the page's own: UI Automation
        if platform.MAC:
            from .mac.web import AxEngine

            engine = AxEngine()
        self.web = None if secure else web.Page(self.voice, self.keys, phrase, ROLES, self._q.put, engine)
        if platform.MAC:
            self.signals.on_window = self._window_in_front
            self.signals.on_field = self._field_in_focus
            self.signals.on_menu_open = self._menu_over
            self.keys.on_secure = lambda: self._q.put(("tasti_protetti",))
        # What goes on the braille bar (braille.py), and who looks for and keeps the bar connected (braille_hid.py).
        translate, how = braille_translate.choose(read("braille.table"))
        log_bar.info("Braille: %s", how)
        self.braille = braille.Braille(None, translate=translate, message_duration=read("braille.message_timeout"),
                                       empty_one=0)
        self.braille.presentation = braille_presentation.Presentation.from_file(_file_braille())
        if read("braille.enabled") and not platform.MAC:
            # On the secure desktop: never BRLTTY (BrlAPI is a network connection), and the bar the user's Grillo
            # did not leave is not waited for.
            self.bars = braille_hid.Finder(self._q.put, read("braille.cursor_blink"),
                                                 vendors=read("braille.manufacturer_drivers"),
                                                 exclude={read("board.port")},
                                                 driver="auto" if secure and read("braille.driver") == "brltty"
                                                 else read("braille.driver"),
                                                 port=read("braille.port"),
                                                 brltty=False if secure else read("braille.brltty"),
                                                 attempts=3 if secure else None)
        self.keys.on_release = lambda vk: self._q.put(("rilascio", vk, time.perf_counter()))
        self.keys.on_restored = lambda: self._q.put(("tastiera_rimessa",))
        # What Grillo says for a command also goes on the bar (see _with_echo): the voice is wrapped here.
        real_say = self.voice.say

        def say_with_echo(text, *a, **k):
            if self.with_voiceover:
                return  # the Mac is in VoiceOver's hands (Grillo+F5): one voice at a time
            real_say(text, *a, **k)
            if text and threading.current_thread() is self._thread:
                self._note_spoken(str(text))
                if self._eco is not None:
                    self._eco.append(str(text))

        self.voice.say = say_with_echo
        self._thread = threading.Thread(target=self._run, name="lettore", daemon=True)
        self._thread.start()

    @classmethod
    def for_tests(cls, voice, window_name: Callable[[int], str] = lambda hwnd: "") -> "Reader":
        """The reader with all its state but without starting anything: no threads, hooks, real voice, Java
        bridge, web page, receivers or bars (they are None: whoever tests replaces them with their fakes).
        window_name: the foreground program for the module registry (by default none)."""
        l = cls.__new__(cls)
        l.secure = secure_mode.ACTIVE
        l.voice = voice
        l.signals = l.java = l.announcements = l.receivers = l.intake = l.keys = l.web = None
        l._state(window_name)
        return l

    def _state(self, window_name: Callable[[int], str] | None = None) -> None:
        """The reader's fields that start nothing (see for_tests). window_name: for the module registry;
        without it, the real program of the foreground window."""
        self.character_echo = read("keyboard.echo_characters")
        self.word_echo = read("keyboard.echo_words")
        # The base keys with those chosen by the user (tasti.json); on the secure desktop only the base ones:
        # tasti.json is in the user's profile.
        self.commands = commands.active_ones({} if self.secure else None)
        # With the whole Grillo (core.py): the channel to the other processes, and whether the assistant is there.
        self.channel = None
        self.assistant_alive = False
        self.ui_alive = False
        self._speaking = False                # Grillo+V held: the assistant is listening
        self._confirm_asked: float | None = None  # when the confirmation waiting for a key was asked
        self._capture_after: Callable[[int, str], None] | None = None  # who gets the keys once it is answered
        self._line: tuple[str, int] | None = None  # the cursor's line and its position, for Backspace
        self._selected = ""   # the selected text last said: after Shift + a key only what changed is said
        self._mouse_sel = 0.0  # when the text selection changed with the mouse (0: not waiting)
        self._dialog_at = 0.0  # when a dialog that says its question opened (see DIALOG_QUIET)
        self._input_at = 0.0   # the last key or command (from the hook's thread): see MOUSE_QUIET
        self._lines: tuple[float, bool] | None = None  # (key, the field wraps): see _more_lines
        self._to_label: dict | None = None   # the element being given a name (Grillo+E)
        self._proposal: tuple[dict, str] | None = None  # the name proposed by the vision (Grillo+Shift+E)
        self._rev = None                   # screen review: (window, rectangle, elements, rows)
        self._rev_i = 0                    # the review element reached
        self._chart: tuple | None = None   # chart exploration (Grillo+Shift+G): (Explorer, window, module)
        self._meter = None                 # the system meter for the Task Manager charts, made when first needed
        self._meter_control = None         # and who decides when it runs (system_meter.MeterControl)
        self._meter_window = 0             # the foreground window at the last look at the meter
        self._watch_at = 0.0               # when the modules were last asked what their programs did (Module.watch)
        self._meter_at = -METER_EVERY       # and when that look was
        self._exit_at = 0.0                 # the first Grillo+Q: at the second it closes
        self.closed = threading.Event()
        self.closing = threading.Event()  # closing has begun (closed comes later, when the voice has finished)
        self._q: queue.Queue = queue.Queue()
        self._last_element: dict | None = None   # the element announced last
        self._last_at = 0.0
        self._window = 0
        self._menu_up = False  # macOS: a menu is open (set from the notifications' thread)
        self._without_page = 0  # macOS: the window in front, if its page could not be read (see _look_for_page)
        self._under_menu: dict | None = None  # macOS: the last element said before the items of a menu
        self._late_since = (0, 0.0)  # the window whose program gives no answer, and since when (0: it answers)
        self._stalled = 0    # the window whose program was said not to respond, until it answers again
        self._protected = 0  # the process of the administrator window already warned about (see _protected_warning)
        self._said_suggestion: dict | None = None  # the result of a search field said last (see _say_suggestion)
        self._word = ""
        self._position_asked = -DOUBLE_PRESS  # when Grillo+P was last pressed
        self._key_at = 0.0                # when the last key was pressed
        self._vk = 0                       # and which one
        self._mute_since = 0.0                # since when the question "who has the focus?" gets no answer
        self._verify = 0.0               # when to look at the focus again (0: not needed)
        self._looked_at = 0.0               # when the focus was last looked at
        self._deferred: tuple[dict, float] | None = None  # a passing element, and since when it has been seen
        self._read: tuple[int, float] | None = None  # after an arrow in the text: (unit, when)
        self._nav = None                   # object of object navigation (None: the focus)
        self._pressed: Pressed | None = None  # macOS: the tick of the page whose new state is still to be said
        self._pressed_look = 0.0           # and when to look at it
        self._secure_since = 0.0           # macOS: when secure input was noticed (a password field has the keys)
        self._secure_look = 0.0            # and when to look whether it can be said (0: nothing to say)
        self._active: tuple[float, list[str]] | None = None  # object just activated: (when, earlier state)
        self._found: list = []           # results of the last search
        self._console_a = -CONSOLE_FOLLOW_UP  # when the last console output arrived
        self.last_alive = time.monotonic()    # the last turn of the reader's thread (the core's guard reads it)
        self._heartbeat_at = 0.0              # the last "alive" sent to the supervisor (whole Grillo)
        self._window_generation = 0             # the voice generation when the whole window was requested
        self._window_done = 0                   # the last Grillo+B request whose reading has arrived
        self._secure_title = ""                 # the prompt's title said by _secure_start (not said again)
        self._found_index = 0
        self._find = ""
        self._silent = False                # the last activation does not want "Fatto" (it comes from a web page)
        self.with_voiceover = False         # macOS, Grillo+F5: VoiceOver reads, Grillo is silent until Grillo+F5
        self._voiceover_switch: threading.Thread | None = None  # Grillo+F5's switch of VoiceOver, while it runs
        self._typing_for = "cerca"             # what the text being typed to the reader is for
        self._open_request = 0                # the last thing asked of the model: old answers are thrown away
        self._spoken_choice: tuple[str, float] | None = None  # a chosen suggestion: said if the focus does not move
        self._tab: tuple[str, float] | None = None       # the tab just chosen: the next focus says it
        self._col_focus: tuple[str, float] | None = None    # the text of a Grillo page: the next focus says it
        self._bar_cursor = False        # a cursor event for the bar is already queued
        self.braille = braille.Braille(None)  # the real one is set by __init__, with the table from the settings
        self.bars: braille_hid.Finder | None = None
        self._bar_released = False   # the bar was handed over for a Windows prompt (_secure_desktop)
        self._announced: dict[str, tuple[float, str]] = {}  # text -> (when, route) it was said, so as not to repeat it
        self._spoken_by_apps: dict[str, float] = {}  # the same for what apps say to NVDA or JAWS
        self._backlog = receivers.Backlog()  # how much app voice is still waiting (only from the reader's thread)
        # The per-program modules (app_modules/): they read the engines above (self.java, self.web) from the reader.
        self.app_modules = Registry.stock(self, window_name)
        if self.secure:   # no Java bridge nor web page on the secure desktop (self.java, self.web are None)
            self.app_modules.app_modules = [m for m in self.app_modules.app_modules if m.name not in ("java", "web")]
        self.module = self.app_modules.default  # the module of the announced focus
        self.rotor = Rotor()
        self._bar_map = braille_keys.key_map(_file_braille_keys(), _command_methods())
        self._typing = braille_keys.Writing(self._back)   # the word typed from the braille keyboard
        self._studio = False               # study mode: a routing key says the character
        self._header = ""            # the column header last shown on the bar
        self._assistant: tuple[str, float] = ("", 0.0)  # the assistant's answer on the bar, and when
        self._formatting = read("braille.formatting")
        self._formats: tuple[str, list] | None = None   # the formatting asked for the last line
        self.touchpad: touchpad.Touchpad | None = None  # touchpad mode, if on
        self._gestures: Gestures | None = None
        self._eco: list[str] | None = None  # what a command says, for the bar (see _with_echo)
        # The consequences of a key (consequences.py): the fields the focus module watches in the foreground
        # window, their last settled values, and the wait after a key for them to settle.
        self._fields: list = []
        self._fields_window = 0              # the window whose fields are watched
        self._stable: Snapshot = {}
        self._settler: Settler | None = None
        self._settle_read: Snapshot | None = None   # the last reading while settling
        self._settle_next: tuple[float, int, str, float] | None = None  # (when, generation, kind, key time)
        self._confirmed = False             # the command of the pending wait has already been confirmed (see confirms)
        self._consequence_gen = 0           # one per key: a consequence of an older key is not said
        self._spoken: deque[str] = deque(maxlen=8)  # what the reader said since the last key (for the consequences)
        self._presses = 1                  # presses in a row of the command being run (see _run_command)
        self._press_counter = spelling.PressCounter()
        self._thread: threading.Thread | None = None  # the reader's thread (None: not started)

    def _prepare_voice(self) -> None:
        """The sentences to synthesize in advance (see __init__), with the spelling pieces of the chosen alphabet
        at the spelling speed: done again when the alphabet, the spelling speed or the language change."""
        roles = list(dict.fromkeys(ROLES.values()))
        self.voice.prepare([character(c) for c in "abcdefghijklmnopqrstuvwxyz0123456789"]
                          + list(CHARACTERS.values()) + [_("empty"), _("end"), _("new line"), _("star")]
                          + list(_spoken_states()) + [r + "," for r in roles] + roles,
                          spelling=spelling.all_pieces(current_language(), read("reader.spelling_alphabet"),
                                                       _spelling_symbols()),
                          spelling_offset=read("reader.spelling_rate"))

    def ready_flag(self, seconds: float = 15.0) -> bool:
        return all(e.wait(seconds) for e in (self.voice._ready, self.signals.ready_flag, self.announcements.ready_flag,
                                             self.keys.ready_flag))

    def _on_signal(self, kind: str, t: float) -> None:
        if self.with_voiceover:
            return
        # The "changes" arrive in bursts from the whole desktop: they count only right after a key.
        if kind == "cursore":
            if self._read:
                self._q.put(("cursore", t))
            elif self.braille.display is not None and not self._bar_cursor:
                # With the bar the cursor is always followed, even when the mouse or the app moves it: once
                # per burst (the flag is turned off when the reader takes it).
                self._bar_cursor = True
                self._q.put(("cursore_barra", t))
            if not self._read and not self._mouse_sel and self._by_mouse(t):
                self._mouse_sel = t  # set here too: the burst of a drag queues it once
                self._q.put(("selezione_mouse", t))
        elif kind == "focus" or t - self._key_at < AFTER_CHANGE:
            self._q.put(("guarda", t))

    # --- keyboard (hook thread: only immediate things) ---------------------------------------

    def _on_command(self, ctrl: bool, shift: bool, vk: int, alt: bool) -> None:
        t = self._input_at = time.perf_counter()
        tp = self.touchpad
        if tp is not None and self.commands.get(commands.key(ctrl, shift, vk, alt), ("",))[0] == "touchpad_mode":
            # Leaves touchpad mode: the mouse is unblocked at once, even if the reader's thread is stuck
            # on an unresponsive application. The rest (Windows gestures, voice) is done by the command from the queue.
            tp.active = False
        self._q.put(("comando", ctrl, shift, vk, t, alt))

    def _on_key(self, vk: int, ch: str) -> None:
        if vk in SHIFT | ALT | WIN:
            return  # alone they say nothing and do not interrupt: they are for composing other keys
        if self.with_voiceover:
            return  # VoiceOver echoes and interrupts itself
        self._input_at = time.perf_counter()
        self.voice.silence()
        self._q.put(("tasto", vk, ch, time.perf_counter(), bool(self.keys._down & CTRL),
                     bool(self.keys._down & SHIFT), bool(self.keys._down & ALT)))

    # --- the work --------------------------------------------------------------------------

    def _run(self) -> None:
        for __ in _turns(self.closed):
            self.last_alive = time.monotonic()
            now = time.perf_counter()
            if self.channel and now - self._heartbeat_at >= HEARTBEAT:
                # From this thread, not another: it says the reader is working, not just that the process is there.
                self._heartbeat_at = now
                self.channel.send({"t": "vivo", "a": "supervisore"})
            try:
                self._meter_turn(now)
            except Exception:
                log.exception("System meter")
            self._watch_turn(now)
            deadlines = [s for s in (self._verify, self._read[1] + AFTER_CURSOR if self._read else 0.0,
                                    self._active[0] + AFTER_KEY if self._active else 0.0,
                                    self._pressed_look if self._pressed else 0.0, self._secure_look,
                                    self._spoken_choice[1] + AFTER_CHOICE if self._spoken_choice else 0.0,
                                    self._col_focus[1] + COL_FOCUS if self._col_focus else 0.0,
                                    (self._gestures.deadline() or 0.0) if self._gestures else 0.0,
                                    self._settle_next[0] if self._settle_next else 0.0,
                                    self._mouse_sel + MOUSE_SELECTION if self._mouse_sel else 0.0,
                                    self.braille.deadline() or 0.0) if s]
            try:
                ev = self._q.get(timeout=max(0.0, min(deadlines) - now) if deadlines else 1.0)
            except queue.Empty:
                now = time.perf_counter()
                self.voice.mark(now)
                try:
                    if self._read and now >= self._read[1] + AFTER_CURSOR:
                        self._cursor(now)
                    if self._active and now >= self._active[0] + AFTER_KEY:
                        self._activated()
                    if self._pressed and now >= self._pressed_look:
                        self._after_press()
                    if self._secure_look and now >= self._secure_look:
                        self._say_secured()
                    if self._spoken_choice and now >= self._spoken_choice[1] + AFTER_CHOICE:
                        self._suggestion()
                    if self._verify and now >= self._verify:
                        self._verify = 0.0
                        self._look_again()
                    if self._col_focus and now >= self._col_focus[1] + COL_FOCUS:
                        self._without_focus()
                    if self._settle_next and now >= self._settle_next[0]:
                        self._consequence(*self._settle_next[1:])
                    if self._mouse_sel and now >= self._mouse_sel + MOUSE_SELECTION:
                        self._selection_by_mouse(now)
                    if self._gestures:
                        self._gestures.timestamp(now)
                    self.braille.timestamp(now)
                except Exception:
                    log.exception("Reader error after the wait")
                continue
            # For the bench: since when the reader has been working on it and, if a Windows event woke it, when it arrived.
            self.voice.mark(time.perf_counter(), ev[-1] if ev[0] in _FROM_EVENT else None)
            try:
                getattr(self, _JOBS[ev[0]])(*ev[1:])
                # Even when events never leave the queue empty: a message does not stay on the bar, and the
                # fields read after a key are read again on time.
                self.braille.timestamp(time.perf_counter())
                if self._settle_next and time.perf_counter() >= self._settle_next[0]:
                    self._consequence(*self._settle_next[1:])
            except Exception:
                log.exception("Reader error on %s", ev[0])

    def _look(self, t: float) -> None:
        """Windows says that the focus or the element changed: we go and look, once per burst."""
        if t < self._looked_at:
            return  # signal older than the last look: already seen
        self._looked_at = time.perf_counter()
        self._look_again()
        if not self._verify:
            # Sometimes the event arrives a moment before the focus is really on the new element.
            self._verify = time.perf_counter() + 0.06

    def _announcement(self, text: str, pid: int, t: float, interrupt: bool = False, route: str = "announcement") -> None:
        """Something an application says by itself: a notification, an area that updates. With interrupt (the app
        asked for MostRecent) it cuts what is being said, as the app means it to. The route says how it arrived
        ("announcement", "notification"; "grillo" is Grillo's own text, see _speak_with_focus)."""
        if not text:
            log.debug("Announcement without text (process %d)", pid)
            return
        if pid:  # Windows notifications (pid 0) always count; the rest only from the app being used
            in_front = front_processes()
            if pid not in in_front:
                log.debug("Announcement from an app not in the foreground (%d, in front %s): %s", pid, sorted(in_front),
                          said(text))
                return
        now = time.perf_counter()
        # Pruning uses the longer window on purpose: a different route or a Windows notice still needs the entry.
        self._announced = {k: v for k, v in self._announced.items() if now - v[0] < REPEATED}
        # The same UI Automation notification from an app is a double only within SAME_NOTICE (a repeated "1 Drums"
        # must be heard again); live regions and alerts (the announcement route), another route, or Windows (pid 0)
        # keep the longer REPEATED: a page or Office that repeats an area is not said again.
        when, how = self._announced.get(text, (-REPEATED, route))
        if now - when < (SAME_NOTICE if pid and how == route == "notification" else REPEATED):
            return  # the same notice often arrives by two routes
        if now - self._spoken_by_apps.get(receivers.clean(text), -REPEATED) < REPEATED:
            return  # the app has just said it to NVDA or JAWS too: once is enough
        self._announced[text] = (now, route)
        log.info("Announcement: %s", said(text))
        # Normally after what is being said: a notice must not cut the sentence being listened to.
        self.voice.say(text[:600], interrupt=interrupt, since=t)
        self.braille.message(text[:600], time.perf_counter())

    def _notification_now(self, text: str, pid: int, activity: str, t: float) -> None:
        """A notification that asked for MostRecent: like _notification, but it cuts the voice."""
        self._notification(text, pid, activity, t, interrupt=True)

    def _notification(self, text: str, pid: int, activity: str, t: float, interrupt: bool = False) -> None:
        """A UI Automation notification, with the text intact and its activity. If it is from the app being
        used, the focus module is asked first (Windows Terminal output belongs to the console module);
        otherwise it is a notice like the others."""
        if pid and pid not in front_processes():
            log.debug("Notification from an app not in the foreground (%d): %s", pid, said(text))
            return
        if self.module.notice(text, activity, t):
            return
        self._announcement(" ".join(text.split()), pid, t, interrupt, route="notification")

    def _output_console(self, module, lines: list[str], gen: int, t: float) -> None:
        """The new lines of a console (app_modules/console.py), already capped: queued, one sentence per line, so
        a key stops them all. If a key was pressed afterwards they are no longer said. If the voice is still
        saying the earlier output (a command that does not stop), that gives way to this: the queue
        does not grow faster than it is listened to."""
        if gen != module.generation:
            return
        if self.voice.speak() and t - self._console_a < CONSOLE_FOLLOW_UP:
            self.voice.silence_reading()
        self._console_a = t
        for r in lines:
            self.voice.say(r, interrupt=False, written=True, since=t)

    def _spoken_from_app(self, text: str, channel: str, t: float) -> None:
        """What an application said to NVDA or JAWS, received by Grillo (receivers.py).

        It does not go through _announcement: the app asked to speak on purpose, so it counts even if it is not in
        the foreground and even if it repeats the same sentence, as it would with the reader it addresses."""
        self.intake.spoken()
        now = time.perf_counter()
        if any(now - when < REPEATED and receivers.clean(notice) == text
               for notice, (when, _route) in self._announced.items()):
            return  # just said as an app notice: once is enough
        self._spoken_by_apps = {k: v for k, v in self._spoken_by_apps.items() if now - v < REPEATED}
        self._spoken_by_apps[text] = now
        # Read only once: if a key silences the voice halfway through the pieces, the later ones are not said.
        generation = self.voice.generation()
        if not self._backlog.accept(text, now, generation, stop=not self.voice.speak()):
            # An app that speaks faster than it can be said: the rest is lost.
            log.info("Too much speech waiting, discarded (%s): %s", channel, said(text))
            return
        log.info("Spoken by an app (%s): %s", channel, said(text))
        self.braille.message(text[:600], now)
        for chunk in receivers.in_chunks(text):   # in pieces: between one and the next a key stops the voice
            self.voice.say(chunk, interrupt=False, since=t, generation=generation)

    def _braille_from_app(self, text: str, channel: str, t: float) -> None:
        """A message an app sent to NVDA's or JAWS's bar: on the bar as a notice, without voice."""
        self.intake.spoken()
        log_bar.info("Braille from an app (%s): %s", channel, text[:120])
        self.braille.message(text, time.perf_counter())

    def _more_lines(self, when: float) -> bool:
        """Whether the field with the focus wraps (events.more_lines), asked only once per key: after an
        arrow the cursor events arrive two or three in a row."""
        if self._lines is None or self._lines[0] != when:
            self._lines = (when, events.more_lines())
        return self._lines[1]

    def _cursor(self, t: float) -> None:
        """The text cursor moved after an arrow: what is there is read."""
        if not self._read:
            return
        unit, when = self._read
        if (unit == events.LINE and self._vk in (0x26, 0x28) and (self._last_element or {}).get("tipo") == _FIELD
                and not self._more_lines(when)):
            # Up or down arrow in a one-line field: if there is a list of suggestions below, in a
            # moment the chosen item arrives (see _choice), and the field's line, which has not changed, is not needed.
            # A field that wraps has no suggestions: there the line is read at once, without waiting
            # (measured with tools/bench_reader.py: it was 60 ms more on every line).
            if time.perf_counter() < when + AFTER_CURSOR:
                return
            if self._say_suggestion(self._last_element):
                self._read = None  # Windows Search: the result is in the list the field controls, not in an event
                return
            if self._value_changing(unit):
                return
        self._read = None
        if unit == _SELECTION:
            chosen = self.module.selection(self._last_element or {})
            if chosen is None:   # not "no selection": it is not known
                self._selected = ""
                self.voice.say(_("The selection cannot be read here"), since=when, written=True)
                return
            spoken = selection_change(self._selected, chosen, self._vk in _FORWARD)
            self._selected = chosen
            if spoken:
                self.voice.say(spoken, since=when, written=True)
            self._line_and_selection_to_braille()
            return
        if unit == _DELETED:
            before, self._line = self._line, self.module.line_and_position(self._last_element or {})
            self._line_to_braille()
            deleted = _deleted(before, self._line)
            if deleted:
                self.voice.say(_("new line") if deleted in "\r\n" else character(deleted), since=when, remember=False)
            return
        text = self.module.text_at_cursor(self._last_element or {}, unit)
        if text is None:
            return  # the element does not expose the text: there is nothing to read
        if unit == events.CHARACTER:
            spoken = _("new line") if text in ("\r", "\n", "\r\n") else character(text) if text else _("end")
        else:
            spoken = text.strip() or _("empty")
        self.voice.say(spoken, since=when, written=True)
        self._line = self.module.line_and_position(self._last_element or {})  # after speaking: for the Backspace echo
        if self._line:
            self._formats_of(self._line[0])   # the new line: its formatting, once
        self._line_to_braille()

    def _value_changing(self, unit) -> bool:
        """Up or down in a one-line field whose line is no longer its value: the arrows are changing the value
        (a Java spin box moves the cursor while it replaces the text, and in the middle the text is empty). The
        line is not read: one more look says the new value, once, when it has settled (_spun_value)."""
        u = self._last_element or {}
        value = " ".join(str(u.get("valore") or "").split())
        if not u.get("ha_valore") or u.get("password") or len(value) >= _VALUE_MAX:
            return False
        line = self.module.text_at_cursor(u, unit)
        if line is None or " ".join(line.split()) == value:
            return False
        # The line may also differ because the text wraps on the screen, or because more_lines does not see the
        # line breaks (Java): one more look at the focus, only here, tells that from a value that is changing.
        d = self._focus_now()
        if d and same(d, u):
            raw = str(d.get("valore") or "")
            # An empty line counts only where there are line breaks: Java gives one after the last character too.
            if " ".join(raw.split()) == value and (line.strip() or "\n" in raw or "\r" in raw):
                return False
            if not self._single_line_value(d):
                return False
        self._read = None
        self._verify = time.perf_counter() + AFTER_KEY
        return True

    def _single_line_value(self, d: dict) -> bool:
        """Whether the value of the field d can be that of a spin box, not a text on several lines: no line breaks
        inside, and the cursor's line is not just a piece of it (a text that wraps on the screen)."""
        raw = str(d.get("valore") or "").strip("\r\n")
        if len(raw) >= _VALUE_MAX or "\n" in raw or "\r" in raw:
            return False
        value = " ".join(raw.split())
        line = " ".join((self.module.text_at_cursor(d, events.LINE) or "").split())
        return not line or line == value or line not in value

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

    # --- the braille bar (braille.py, braille_hid.py) --------------------------------------------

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
                _mac_tap(vk)
            else:
                _key_event(vk)
                _key_event(vk, _KEY_UP)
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

    def _with_echo(self, do, reading: bool = False) -> None:
        """Does `do` and, if it spoke without touching the bar, puts on the bar what it said: a notice
        (lasting according to its length), or with reading a text that stays until something else arrives. This way whoever
        uses only braille also gets the title, the time, the status bar, OCR, review."""
        if self._eco is not None:   # inside another one: it collects the outer one's
            do()
            return
        self._eco, before = [], self.braille.version
        try:
            do()
        finally:
            spoken, self._eco = self._eco, None
            if spoken and self.braille.version == before:
                text = " ".join(" ".join(spoken).split())[:ECHO_LONG]
                if reading or len(text) > ECHO_NOTICE:
                    # Long (read from here in a page, a whole window): to be read by scrolling, not a notice
                    # that covers everything for minutes.
                    self.braille.reading(text)
                else:
                    duration = min(60.0, max(self.braille.message_duration, len(text) / 8))
                    self.braille.message(text, time.perf_counter(), duration)

    def _assistant_answer(self, text: str) -> None:
        """The text of an assistant answer, which arrives in sentences while the voice says it: on the bar
        the whole answer up to now, without moving whoever is already reading."""
        now = time.perf_counter()
        text = " ".join(str(text).split())[:5000]
        if not text:
            return
        self.voice.last_text = text   # Kokoro answers do not go through the voice's say: remembered here
        if self._assistant[0] and now - self._assistant[1] < 15:
            text = f"{self._assistant[0]} {text}"[:20000]
        self._assistant = (text, now)
        self.braille.reading(text, resume=True)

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

    def _choice(self, name: str, role: int, t: float) -> None:
        """Windows says something was chosen, right after a key (see focus.what_is_the_choice)."""
        what = focus.what_is_the_choice(role, (self._last_element or {}).get("tipo"))
        if what == "scheda":
            self._tab = (name, t)
        elif what == "voce":
            self._spoken_choice, self._read = (name, t), None  # in place of the field's line

    def _suggestion(self) -> None:
        """The suggestion chosen with the arrows under a field: the focus stayed in the field, so it is said."""
        (name, t), self._spoken_choice = self._spoken_choice, None
        log.info("Choice: %s", said(name))
        self.voice.say(name, since=self._key_at if t - self._key_at < 1.0 else t)

    def _focus(self, d: dict, t: float) -> None:
        self._verify = 0.0
        self._typing.end()  # the word typed from the braille keyboard ends where it was
        self._formats = None    # another element: the formatting is asked again
        self._spoken_choice = None  # the focus moved: the chosen item is said by it
        self._said_suggestion = None  # back in a search field, its first result is said again
        self._nav = None  # object navigation restarts from where the focus goes
        self._focus_module(d)
        if self.module.on_focus(d, _foreground()):
            self._last_element, self._last_at = d, t
            return  # the focus was moved by the reader navigating in the page: it has already said it
        if d.get("tipo") == 50010 or (d.get("tipo") == 50032 and d.get("classe") == "Popup"):
            return  # the menu bar, or the window that hosts a modern menu: right after the item arrives
        if same(d, self._last_element) and t - self._last_at < 0.3 and states(d) == states(self._last_element):
            return  # the same event arrived twice
        if (same(d, self._last_element, rectangle=False) and states(d) == states(self._last_element)
                and d.get("posizione") == self._last_element.get("posizione")
                and (t - self._last_at < WHILE_APPEARING or focus.same_element(d, self._last_element))):
            # The same element moving: a menu that appears with an animation, a panel that
            # closes by sliding (quick settings). It is not a new element.
            self._last_element = d
            return
        self._selected = ""   # another element: its selection has not been said
        since = self._key_at if t - self._key_at < 1.0 else t
        window = _foreground()
        if self._protected and window == self._window:
            return  # an administrator window already warned about: its empty panes would only add noise
        text = phrase(d)
        if self._col_focus:  # the Grillo page that has just appeared: before what has the focus
            page, self._col_focus = self._col_focus[0], None
            # The focus on the page's label, which is named like the title: already said, it is not repeated.
            text = page if page.startswith(f"{text}. ") else f"{page.rstrip('. ')}. {text}"
        context = ""
        if window != self._window:
            self._window = window
            question = _dialog_texts(window, d)
            if question:
                text = " ".join([s if s[-1] in ".?!…" else s + "." for s in question] + [text])
                self._dialog_at = time.perf_counter()
            title = _title(window)
            if title and title != d.get("nome"):
                text = f"{title}. {text}"
                context = title
            why = key_guard.protection(window)
            protected = _window_pid(window) if why else 0
            if protected and protected == self._protected:
                # Another window of the program already warned about (Task Manager opens one, then another).
                self._last_element, self._last_at = d, t
                return
            self._protected = protected
            if protected:
                text = _protected_warning(title, why)  # in place of the rest: what UI Automation gives there is empty
        tab, self._tab = self._tab, None
        if (tab and t - tab[1] < AFTER_CHANGE and d.get("tipo") != _TAB and tab[0] != d.get("nome")):
            text = _("tab {name}. {text}").format(name=tab[0], text=text)  # Ctrl+Tab: which page we ended up in
        self._last_element, self._last_at = d, t
        log.info("Focus: %s", said(text))
        self.voice.say(text, since=since)
        # After speaking: the line where the cursor is, to say what Backspace deletes.
        self._line = self.module.line_and_position(d) if self.module.follows_bar_cursor(d) else None
        # On the bar: in a field the line with the cursor, otherwise the element.
        if not self._line_to_braille():
            self._element_to_braille(d, with_header=True, context=context)

    def _menu(self, d: dict, t: float) -> None:
        """An item of a classic menu (see menu.py): it arrives already described by the Windows event."""
        self._verify = 0.0
        self._nav = None
        u = self._last_element
        in_page = bool(platform.MAC and d.get("di_pagina") and not self._menu_up)  # an element as the others
        if platform.MAC:
            self._deferred = None
        if platform.MAC and not in_page:
            if self.keys is not None:
                self.keys.quick_ones = None  # the focus can stay on the page, but the keys are the menu's
            if self.web is not None:
                self.web.expect_focus()  # after the menu, the button the page had just reached is said again
            if not (u and u.get("menu")):
                self._under_menu = u
        if (u and u.get("menu") and t - self._last_at < 0.3
                and all(u.get(k) == d.get(k) for k in ("nome", "posizione", "hwnd", "di_menu", "abilitato"))):
            return  # the same event arrived twice
        since = self._key_at if t - self._key_at < 1.0 else t
        self._last_element, self._last_at, self._line = d, t, None
        text = phrase(d)
        log.info("Menu: %s", said(text))
        self.voice.say(text, since=since)
        self._element_to_braille(d)
        if in_page:  # after its name: the page says the mode
            self._focus_module(d)
            self.module.on_focus(d, _foreground())

    def _key(self, vk: int, ch: str, t: float, ctrl: bool = False, shift: bool = False, alt: bool = False,
               from_bar: bool = False) -> None:
        if not from_bar:
            self._typing.end()   # the PC keyboard: the braille keyboard's word is finished
        if ctrl and vk in (0x42, 0x49, 0x55):
            self._formats = None     # Ctrl+B, I, U: the line's formatting changes, the text does not
        self._key_at, self._vk = t, vk
        self._read = None
        selecting = shift and vk in _MOVES and vk != 0x2E
        if not selecting and vk not in CTRL | SHIFT | ALT | WIN and not (ctrl and vk in _KEEP_SELECTION):
            self._selected = ""   # typing, moving or cutting: the selection is gone
        at_cursor = bool(self._last_element) and self.module.reads_at_cursor(self._last_element)
        if not ch and vk in _MOVES and at_cursor:
            # With Shift the arrows select: the selection is said, not what is at the cursor.
            self._read = (_SELECTION if selecting else _MOVES[vk][0 if ctrl else 1], t)
        elif ctrl and not shift and not alt and vk == 0x41 and at_cursor:
            self._read = (_SELECTION, t)   # Ctrl+A: what is now selected
        self.module.key(vk, self._read[0] if self._read else None)
        if self._fields and vk not in CTRL | SHIFT | ALT | WIN:   # a modifier alone changes nothing
            self._after_key(vk, ctrl, shift, alt, t)
        if vk in CTRL:
            return  # Ctrl alone is "silence", already done
        # (also in a LibreOffice paragraph you type, even though for UI Automation it is not a field: see Module.can_write)
        writes = bool(self._last_element) and self.module.can_write(self._last_element)
        if ch:
            echo = writes or self.module.echoes_shortcuts()
            if self._last_element and self._last_element.get("password"):
                self.voice.say(_("star"), since=t, remember=False)
            elif ch.isalnum():
                self._word += ch
                if self.character_echo and echo:
                    self.voice.say(character(ch), since=t, remember=False)
            else:
                word, self._word = self._word, ""
                if word and self.word_echo and echo:
                    self.voice.say(word, since=t, written=True, remember=False)
                elif self.character_echo and echo:
                    self.voice.say(character(ch), since=t, remember=False)
            if writes:
                if self._line is not None:  # the line copy follows what is typed
                    r, p = self._line
                    self._line = (r[:p] + ch + r[p:], p + 1)
                    self._line_to_braille()
                return  # in a field the value changes at every letter: it must not be reread
        elif vk == 0x08:
            # Backspace. Reading the character from the document before it disappears would mean stopping the
            # key until the app responds. If it was just typed it is already known; if not, after the key the
            # line is compared with the earlier copy (see _cursor and _deleted).
            password = bool(self._last_element) and self._last_element.get("password")
            if self._word and writes and self.character_echo and not password:
                self.voice.say(character(self._word[-1]), since=t, remember=False)
                if self._line is not None and self._line[1] > 0:
                    r, p = self._line
                    self._line = (r[:p - 1] + r[p:], p - 1)
                    self._line_to_braille()
            elif writes and self.character_echo and not password and self._line is not None:
                self._read = (_DELETED, t)
            self._word = self._word[:-1]
        else:
            self._word = ""
            if vk not in _MOVES:
                self._line = None  # Enter, Tab, paste...: the line copy is no longer valid
        self._verify = t + AFTER_KEY

    def _lock_key(self, vk: int, on: bool, t: float) -> None:
        """Caps Lock, Num Lock or Scroll Lock pressed: how they are now."""
        text = lock_state(vk, on)
        self.voice.say(text, since=t)
        self.braille.message(text, time.perf_counter())

    def _by_mouse(self, t: float) -> bool:
        """Whether a text selection that changes at time t, with no reading waiting, comes from the mouse: its button
        is held (a drag), or the user did something within a second that was not a key (a double click is over
        before the event). Without this a program that moves its own cursor (a console) would be asked every time."""
        return _primary_button_down() or (t - self._input_at > MOUSE_QUIET and _idle_ms() < 1000)

    def _mouse_selection(self, t: float) -> None:
        """The text selection changes with the mouse button held, or with no key for a while (a double click): it is
        read once the button is let go."""
        self._mouse_sel = t

    def _selection_by_mouse(self, now: float) -> None:
        if _primary_button_down():
            self._mouse_sel = now   # still dragging: wait for the release
            return
        self._mouse_sel = 0.0
        if not self._last_element or not self.module.reads_at_cursor(self._last_element):
            return
        chosen = self.module.selection(self._last_element) or ""
        by_dialog = now - self._dialog_at < DIALOG_QUIET  # not the mouse: it would silence the dialog's question
        if chosen and chosen != self._selected and not by_dialog:
            self.voice.say(selection_words(chosen, True), written=True)
            self._line_and_selection_to_braille()
        self._selected = chosen   # a click that takes the selection away says nothing, as in NVDA

    # --- the consequences of a key (consequences.py) ------------------------------------------------

    def _note_spoken(self, text: str) -> None:
        """Something the reader has just said (see say_with_echo): a consequence does not say it again."""
        self._spoken.append(text)

    def _after_key(self, vk: int, ctrl: bool, shift: bool, alt: bool, t: float) -> None:
        """A key in a program whose module watches fields: once they settle, a declared command says what changed;
        any other key only takes the new values as the "before" of the next command. A new key cancels the wait."""
        self._consequence_gen += 1
        if self._settler is not None and self._settle_read is not None:
            self._stable = {**self._stable, **self._settle_read}   # the wait cut short: what it last read is the newest "before"
        self._settler, self._settle_read, self._settle_next = Settler(self._stable, t), None, None
        self._confirmed = False
        self._spoken.clear()
        kind = self.module.command_kind(vk, ctrl, shift, alt) or ""
        self._q.put(("conseguenza", self._consequence_gen, kind, t))

    def _consequence(self, generation: int, kind: str, t: float) -> None:
        """Reads the watched fields after the key of time t, until they settle (two equal readings, different from
        before) or SETTLE_MAX passes. kind: the command declared by the module, "" for any other key (silent)."""
        if generation != self._consequence_gen or self._settler is None:
            return  # another key came after, or the fields changed
        self._settle_next = None
        now = time.perf_counter()
        # A field that cannot be read this time keeps its last value: a missed reading is not a change.
        after = {**self._stable, **snapshot(self._fields)}
        self._settle_read = after
        # Still as before CONFIRM_AFTER after the key: the program has had time to move them (the first reading comes
        # before it has even seen the key, so stopping there would leave a stale "before" for the next command).
        quiet = after == self._stable and now - t >= CONFIRM_AFTER - 1e-9
        if quiet and not kind:
            self._settler = self._settle_read = None   # another key, and nothing moved: no need to keep reading
            return
        if quiet and not self._confirmed and self.module.confirms(kind):
            # A command that changes nothing watched (a split): it is confirmed with the fields as they are. The
            # reading goes on in silence: a slow undo that lands later must still become the new "before".
            self._confirmed = True
            self._say_consequence(kind, self._stable, after, t)
        result = self._settler.step(after, now)
        if result is None:
            self._settle_next = (now + SETTLE_STEP, generation, kind, t)
            return
        before, self._stable = self._stable, {**self._stable, **after}
        self._settler = self._settle_read = None
        if result is False or not kind or self._confirmed:
            return  # nothing settled in time (better silent than a value halfway), not a command, or already said
        # A value the reader has just said (the focus that moved, a changed name) is not said again.
        heard = " ".join(self._spoken)
        shown = {k: v for k, v in after.items() if not (k in changed(before, after) and _already_said(v, heard))}
        if not changed(before, shown):
            return
        self._say_consequence(kind, before, shown, t)

    def _say_consequence(self, kind: str, before: Snapshot, shown: Snapshot, t: float) -> None:
        """Says (voice and braille) what the module makes of the command, or the generic sentence."""
        phrase = self.module.consequence(kind, before, shown)
        if phrase is None:
            phrase = generic_phrase(self._fields, before, shown)
        if not phrase:
            return
        log.info("Consequence (%s): %s", kind, said(phrase))
        self.voice.say(phrase, interrupt=False, since=t)
        self.braille.message(phrase, time.perf_counter())

    def _focus_now(self) -> dict | None:
        """The element that has the focus: what UI Automation says, refined by its program's module
        (for a Java window Windows gives only the frame: the Java module asks the bridge)."""
        d = events.focus_now()
        if not d:
            return d
        window = _foreground()
        return self.app_modules.for_device(d, window).focus_now(d, window)

    def _say_suggestion(self, d: dict) -> bool:
        """Up or Down in a field that controls a list of results (Windows Search): the focus stays in the field
        and its text becomes the suggestion, but what was chosen is the selected result. True if one was found."""
        item = events.suggestion()
        if not item:
            return False
        self._last_element = d  # the field's new text is that of the result: it is not said as a change
        if not same(item, self._said_suggestion):
            self._said_suggestion = item
            log.info("Suggestion: %s", said(phrase(item)))
            self.voice.say(phrase(item), since=self._key_at)
        return True

    def _focus_module(self, d: dict) -> None:
        """The announced focus is d: its module becomes the reader's, and the previous one, if it is another,
        learns that the focus has left it (the web page leaves browse mode). Only here and only for the
        announced focus: a command that asks for the focus to read it does not change module."""
        window = _foreground()
        m = self.app_modules.for_device(d, window)
        other_module = m is not self.module
        if other_module:
            self.module.released()
            self.module = m
        if other_module or window != self._fields_window:
            # The fields the module watches in this window, and their values now: the "before" of the next command.
            self._fields_window = window
            self._fields = self.module.fields(window)
            self._stable = snapshot(self._fields)
            self._settler = self._settle_read = self._settle_next = None   # a pending wait belongs to the old fields

    def _menu_java(self, d: dict, t: float) -> None:
        """An item of a Java menu: it arrives already described by the bridge (see java.py)."""
        self._focus(d, t)

    def _secure_desktop(self, on: bool) -> None:
        """The input desktop became (on) or stopped being (not on) the secure desktop of a Windows prompt. The copy of
        Grillo that reads the prompt needs the braille bar: it is handed over, silently, and taken back after (the
        search retries by itself, as for a bar unplugged and plugged back). On return the focus is said again."""
        if on:
            if self.bars is not None:
                try:
                    self.bars.stop()
                except Exception as error:
                    log.error("The braille bar search did not stop: %s", type(error).__name__)
                finally:
                    self.bars = None
                    self._bar_released = True
                self.braille.connect(None)
            return
        if self._bar_released:
            self._bar_released = False
            if read("braille.enabled") and self.bars is None:
                self.bars = braille_hid.Finder(self._q.put, read("braille.cursor_blink"),
                                               vendors=read("braille.manufacturer_drivers"),
                                               exclude={read("board.port")}, driver=read("braille.driver"),
                                               port=read("braille.port"), brltty=read("braille.brltty"))
        self._window = 0
        self._last_element = None
        self._look_again()

    def _look_again(self) -> None:
        """After a key without a focus change: a tick, a value or an item may have changed."""
        if self.module.menu_open(self._last_element):
            return  # with a menu open UI Automation stays on the bar or the box (or Java where it was): the item said counts
        if platform.MAC and self.with_voiceover:
            return  # VoiceOver reads, and the keys are its own
        asked = time.perf_counter()
        d = self._focus_now()
        window = _foreground()
        if platform.MAC:
            self._leave_page(window)  # also when the new window does not say its focus yet
            if (self._menu_up and (self._last_element or {}).get("menu")
                    and same(d, self._under_menu, rectangle=False)):
                return  # a menu is open and its item has been said: the app still gives what it was opened from
        why = key_guard.protection(window) if not d and window != self._window else None
        if why:
            # A protected window that does not even give its focus: the warning all the same.
            self._window, pid = window, _window_pid(window)
            if pid != self._protected:
                self._protected = pid
                self.voice.say(_protected_warning(_title(window), why), since=self._key_at)
            return
        if not d:
            # The application does not respond (it is starting, it is busy): it retries for a while, instead of
            # staying silent until another event arrives.
            now = time.perf_counter()
            self._mute_since = self._mute_since or now
            hung = events.hung()
            if hung or events.stalled():
                window = events.behind_ghost(window)
                if self._late_since[0] != window:
                    self._late_since = (window, asked)
                silence = now - self._late_since[1]
                if not hung and silence < NO_ANSWER:
                    self._verify = now + 0.1  # one slow answer is not enough: it may be starting
                    return
                if window != self._stalled:
                    self._stalled = window
                    self.voice.say(_stalled_warning(_title(window)), since=self._key_at)
                # Looking at a hung program costs nothing, and the focus is said when it is back. Otherwise every look
                # costs the whole wait: only until Windows has had the time to say that it is hung (5 s).
                if hung or silence < 2 * NO_ANSWER:
                    self._verify = now + HUNG_LOOK
                return
            self._late_since = (0, 0.0)
            if now - self._mute_since < NO_ANSWER:
                self._verify = now + 0.1
            return
        self._mute_since, self._late_since = 0.0, (0, 0.0)
        if self._stalled:
            if self._stalled == window:
                self._last_element = None  # the program is back: where you are is said again
            self._stalled = 0
        u = self._last_element
        if (u and u.get("classe_menu") == menu.DROPDOWN and d.get("tipo") == _COMBO_BOX
                and " ".join(str(d.get("valore") or "").split()) == u.get("nome")):
            self._last_element = d  # the chosen item has already been said: the box, which now has that value, is not reread
            return
        if (d.get("paragrafo") and u and u.get("paragrafo") and d.get("rid") and d.get("rid") == u.get("rid")):
            self._last_element = d  # the same paragraph, changed by typing or deleting: it is not reread
            return
        if not same(d, self._last_element):
            now = time.perf_counter()
            # Elements that usually do not stay: a window that opens or closes, the box between one
            # item and the next of its open drop-down (see focus.py). They are said only if the focus stays there;
            # the whole desktop never, but we keep looking until Windows can answer better.
            desktop = focus.root(d)
            # On macOS an item of a menu: its own notification is coming, with its place in the menu (_menu).
            item = platform.MAC and d.get("tipo") == menu.MENU_ITEM
            late = platform.MAC and self._value_late(d)
            if desktop or focus.is_passing(d) or focus.is_returning(self._last_element, d) or item or late:
                if not (self._deferred and same(d, self._deferred[0])):
                    self._deferred = (d, now)
                since = now - self._deferred[1]
                if desktop:
                    if since < NO_ANSWER:
                        self._verify = now + 0.1
                    return
                delay = LATE_VALUE if late else PASSING_DELAY
                if since < delay:
                    self._verify = self._deferred[1] + delay
                    if late:  # the page takes its keys back all the same
                        self._focus_module(d)
                        self.module.on_focus(d, window)
                    return
            self._deferred = None
            self._focus(d, now)
            return
        self._deferred = None
        if self._vk in (0x26, 0x28) and d.get("tipo") == _FIELD and self._say_suggestion(d):
            return
        # Even if the element is the same: a browser window comes to the front after its focus
        # has already been announced, and the page must be hooked all the same.
        self._focus_module(d)
        self.module.on_focus(d, _foreground())
        if self._spun_value(d):
            return
        before = states(self._last_element) if not self.module.reads_at_cursor(d) else states(d)
        new_ones = changes(d, [s for s in states(d) if s not in before], self._vk in _ARROWS)
        self._last_element = d
        if new_ones:
            if platform.MAC and self._pressed and self._pressed.rid == d.get("rid"):
                self._pressed = None  # said here
            log.info("Changed: %s", said(new_ones))
            self.voice.say(", ".join(new_ones), since=self._key_at)
            if not self.braille.with_cursor():
                self._element_to_braille(d)  # the new tick or value also on the bar

    def _value_late(self, d: dict) -> bool:
        """macOS: an item of a menu has been chosen, and the drop-down button d does not have its value (yet). It covers
        also a choice in the menu bar with the focus on a drop-down button: that one never gets the value, and is said
        after LATE_VALUE."""
        u = self._last_element
        return bool(u and u.get("menu") and not u.get("di_pagina") and self._vk != VK["esc"]
                    and d.get("tipo") == _COMBO_BOX
                    and " ".join(str(d.get("valore") or "").split()) != u.get("nome"))

    def _spun_value(self, d: dict) -> bool:
        """A field whose whole value changed with up or down (WinForms NumericUpDown and DomainUpDown, a
        field with arrows beside it): the new value is said. In a field the change of value is otherwise
        not said (writing has its echo), and the caret does not move. True if it was said."""
        u = self._last_element
        if (self._vk not in _VALUE_KEYS or d.get("tipo") != _FIELD or not u or u.get("tipo") != _FIELD
                or d.get("password") or not d.get("ha_valore")):
            return False
        new = " ".join(str(d.get("valore") or "").split())
        old = " ".join(str(u.get("valore") or "").split())
        if new == old:
            return False
        if not self._single_line_value(d):
            if old:
                return False   # a text on several lines that changed by itself: the arrow reads its line
            # An empty field that the arrow filled (the last message of a chat), after the line was read as empty.
            new = " ".join((self.module.text_at_cursor(d, events.LINE) or new).split())[:_VALUE_MAX]
        self._last_element, self._read = d, None   # the line of the cursor is this value: not said again
        log.info("Value changed: %s", said(new))
        self.voice.say(new or _("empty"), since=self._key_at)
        # The caret does not move, so no event brings the new line to the bar (as in _focus).
        self._line = self.module.line_and_position(d) if self.module.follows_bar_cursor(d) else None
        if not self._line_to_braille():
            self._element_to_braille(d)
        return True

    # --- web pages (web.py) ---------------------------------------------------------------------

    def _index(self, hwnd: int, index) -> None:
        if self.web is None:
            return
        focus = events.focus_now()
        if platform.MAC and (self.with_voiceover or self.module.menu_open(self._last_element)):
            focus = None  # the keys are VoiceOver's, or the menu's: the page takes them back at the next look
        self.web.ready_flag(hwnd, index, focus)
        if platform.MAC:
            self._look_for_page(hwnd)

    def _look_for_page(self, hwnd: int) -> None:
        """macOS: the reading of window hwnd has ended. If the window in front still has no page, the focus is looked at
        again: while a page is read the request for another one is dropped. The window just read without finding a page
        is tried once more only: it may have none."""
        p, front = self.web, _foreground()
        if p._in_progress:
            return  # only the start of the page, or it is already being read again
        again = hwnd != front or self._without_page != front
        if not again or (p.index is not None and p.index.hwnd == front):
            self._without_page = 0
            return
        self._without_page = front if hwnd == front else 0
        self._q.put(("guarda", time.perf_counter()))

    def _leave_page(self, window: int = 0) -> None:
        """macOS: the page gives its keys back to the app, unless it is the one of `window`."""
        p = self.web
        if p is not None and p.inside and (p.index is None or p.index.hwnd != window):
            p.outside()

    def _window_in_front(self, window: int) -> None:
        """macOS, from the notifications' threads: `window` has come in front (0: one of another app). The letters go
        back to the app at once, even if the reader's thread is waiting for an answer; then it looks at the focus."""
        index = self.web.index
        if index is None or index.hwnd != window:
            self._keys_to_app()  # also if they are the app's: a look at the old page may be about to take them

    def _field_in_focus(self, identity: int) -> None:
        """macOS, from the notifications' thread: the focus is on a text field (Cmd+L: the address bar). What is typed
        goes to it at once, unless it was the page that moved there (E, F): then the letters are still the page's."""
        if self.keys.quick_ones and not self.web.moved_by_us((identity,)):
            self._keys_to_app()

    def _menu_over(self, opened: bool) -> None:
        """macOS, from the notifications' thread: a menu has opened, and the keys are its own even if the focus stays
        on the page; or it has closed, and the focus is looked at again."""
        self._menu_up = self.web.held = opened
        if opened:
            self.keys.quick_ones = None
        else:
            self._q.put(("guarda", time.perf_counter()))

    def _keys_to_app(self) -> None:
        """The page gives its keys back now; the look that follows gives them again to the page, if they are its own."""
        self.keys.quick_ones = None
        self._q.put(("guarda", time.perf_counter()))

    # --- protected fields on macOS (mac/keys.py, on_secure) -------------------------------------------

    def _keys_secured(self) -> None:
        """Secure input has gone on: no key reaches Grillo any more. It is said once, after the name of the field."""
        self._secure_since = time.perf_counter()
        self._look_again()  # the notification of the field may still be on its way
        self._say_secured()

    def _say_secured(self) -> None:
        """Says who has the keys, once the password field has been said or has been waited for enough (an app that does
        not say its focus); nothing if secure input has gone off meanwhile."""
        from .mac.keys import secure_input

        self._secure_look = 0.0
        if self.with_voiceover or not secure_input():
            return
        now = time.perf_counter()
        if not (self._last_element or {}).get("password") and now - self._secure_since < SECURE_WAIT:
            self._secure_look = now + SECURE_EVERY
            return
        self.voice.say(_("Protected field: macOS keeps the keys for itself. Grillo's commands do not work until you "
                         "leave it with Tab."), interrupt=False)

    def _quick(self, ctrl_alt: bool, shift: bool, vk: int, t: float) -> None:
        """A key without the Grillo key that in a web page goes to the reader (H, K, arrows, Enter...). What
        is said also goes on the bar, as a line to read: it is where we arrived in the page."""
        self._with_echo(lambda: self._quick_web(ctrl_alt, shift, vk, t), reading=True)

    def _quick_web(self, ctrl_alt: bool, shift: bool, vk: int, t: float) -> None:
        if self.web is None:
            return
        self._key_at, self._read, self._word = t, None, ""
        self._pressed = None
        self.voice.origin = t
        to_activate = self.web.quick(ctrl_alt, shift, vk, t)
        if to_activate is not None:
            self._nav = to_activate
            before = _describe(to_activate) if platform.MAC else None  # once pressed, it may have changed already
            self.object_activate()
            if before and self._active and self._active[0] == self._key_at:  # pressed
                self._follow_press(to_activate, before)
            # In a page the confirmation is what the page does (a link opens, a
            # message appears): "Fatto" ("Done") would be said on top, and would cover that very message.
            self._silent = True

    def _follow_press(self, element, d: dict) -> None:
        """macOS: an element of the page (d: its card before) has been pressed. The new state of a check box or a
        radio button is looked for, as not every browser notifies it (Chrome)."""
        if not d.get("ha_spunta") and d.get("tipo") != _RADIO:
            return
        when, self._active = self._active[0], None  # _after_press in place of _activated
        self._pressed, self._pressed_look = Pressed(element, d["rid"], states(d), when), when + PRESSED_EVERY
        self.web.expect_focus((d["rid"],))  # the focus that goes there does not say it: only its new state is said

    def _after_press(self) -> None:
        """Says the new state of the element just pressed, if a look at the focus has not said it already."""
        pressed, last = self._pressed, self._last_element or {}
        has_focus = last.get("rid") == pressed.rid
        if self._last_at > pressed.when and not has_focus:
            self._pressed = None  # the page has moved the focus elsewhere: that is what was said
            return
        d = _describe(pressed.element)
        new_ones = [s for s in states(d) if s not in pressed.before]
        now = time.perf_counter()
        if not new_ones and now - pressed.when < PRESSED_WAIT:
            self._pressed_look = now + PRESSED_EVERY
            return
        self._pressed = None
        if not new_ones:
            return
        if has_focus:
            self._last_element = d  # the next look at the focus finds nothing new
        log.info("Pressed: %s", said(new_ones))
        # In the queue: if meanwhile the page announced something, it must not be cut.
        self.voice.say(", ".join(new_ones), interrupt=False, since=pressed.when)

    def change_mode(self) -> None:
        in_menu = platform.MAC and self.module.menu_open(self._last_element)
        if (platform.MAC and self.web.held and not in_menu and not events.menu_open()
                and not events.menu_on_screen()):
            # A menu has closed without saying it: the keys of the page are off, and what is asked for is browse mode.
            self._menu_up = self.web.held = False
            self.signals.forget_menus()
            self.web.typing = True
        self.web.change()
        if in_menu:
            self.keys.quick_ones = None  # the mode is for after the menu: now the keys are its own

    # --- the rotor (Grillo+Alt+arrows; the modes are in rotor.py) -----------------------------------

    def rotor_context(self) -> str:
        """"web" in a page in browse mode, "testo" where you type, otherwise "altro"."""
        return self.module.rotor_context(self._last_element or {}, _foreground())

    def rotor_right(self) -> None:
        self._rotor_turn(+1)

    def rotor_left(self) -> None:
        self._rotor_turn(-1)

    def rotor_up(self) -> None:
        self._rotor_move(True)

    def rotor_down(self) -> None:
        self._rotor_move(False)

    def _rotor_turn(self, step: int) -> None:
        self.rotor.context(self.rotor_context())
        mode = self.rotor.run(step)
        value = self._rotor_value(mode)
        self.voice.say(f"{mode.name}, {value}" if value else mode.name)
        self._rotor_show(value)

    def _rotor_move(self, up: bool) -> None:
        """Up and down in the chosen mode. The settings say the new value (or the lock, and that is all);
        in the page and in the text only what we arrive at is said."""
        self.rotor.context(self.rotor_context())
        mode = self.rotor.chosen()
        t = time.perf_counter()
        if mode.key in _ROTOR_SETTINGS:
            getattr(self, commands.method(_ROTOR_SETTINGS[mode.key][0 if up else 1]))()
            self._rotor_show(self._rotor_value(mode))
        elif mode.key in _ROTOR_WEB:
            self._key_at, self._read, self._word = t, None, ""
            self.web.from_rotor(_ROTOR_WEB[mode.key], up, t)
            self._rotor_show()
        else:
            arrows, ctrl, unit = _ROTOR_TEXT[mode.key]
            vk = arrows[0 if up else 1]
            # The key sent is "fake" and the reader does not see it: here we do what _key does for a
            # real arrow, before sending it (the cursor event may arrive at once), including telling the
            # module which key it is (in LibreOffice it decides what to say if the cursor changes paragraph).
            self._key_at, self._vk, self._word = t, vk, ""
            self._read = (unit, t) if self.module.reads_at_cursor(self._last_element or {}) else None
            self.module.key(vk, self._read[0] if self._read else None)
            self._rotor_arrow(vk, ctrl)
            self._rotor_show()

    def _rotor_arrow(self, vk: int, ctrl: bool) -> None:
        """Sends an arrow to the application. If the user still holds Alt (Grillo+Alt+arrow), first Alt up,
        preceded by a neutral key so the application does not open the menu bar; from the touchpad gestures
        there is no Alt and the arrow goes alone. All "fake" keys: the hook lets them through without counting them
        (see keys.Keys._key)."""
        if not command_gate.input_allowed():
            return
        if platform.MAC:
            _mac_tap(vk, ctrl)
            return

        down = self.keys._down
        if any(a in down for a in ALT):  # the user's Alt, as the hook sees it
            _key_event(_NEUTRAL)
            _key_event(_NEUTRAL, _KEY_UP)
            _key_event(0x12, _KEY_UP)
        if ctrl:
            _key_event(0x11)
        _key_event(vk, _EXTENDED)
        _key_event(vk, _EXTENDED | _KEY_UP)
        if ctrl:
            _key_event(0x11, _KEY_UP)

    def _rotor_value(self, mode: Mode) -> str:
        """The current value of a mode that is a setting ("3", "100", "attivo" (on)); "" for the others."""
        if mode.key == "velocita":
            return str(self.voice.speed)
        if mode.key == "volume":
            return str(self.voice.volume)
        if mode.setting:
            return _("on") if getattr(self, _ECHO_ATTRIBUTES.get(mode.key, mode.key)) else _("off")
        return ""

    def _rotor_show(self, value: str = "") -> None:
        """The interface's disc: the context's modes, the chosen one and its value."""
        if self.channel:
            valid = self.rotor.valid()
            self.channel.send({"t": "rotore", "a": "interfaccia", "modi": [m.name for m in valid],
                               "scelto": valid.index(self.rotor.chosen()), "valore": value})

    # --- touchpad mode (Grillo+Shift+T; touchpad.py and gestures.py) ---------------------------

    def touchpad_mode(self) -> None:
        """Enters or exits. The fingers arrive from the touchpad thread in the queue (_fingers) and the gestures are done here."""
        if self.touchpad is not None:
            self._exit_touchpad()
            return
        why = _("Touchpad mode is not available on the Mac yet") if platform.MAC else touchpad.available()
        if why:
            self.voice.say(why)
            return
        # The events carry their own touchpad: an old one (from a mode already finished) does not turn off the new one.
        tp = touchpad.Touchpad(lambda d, t: self._q.put(("dita", d, t)),
                               lambda: self._q.put(("esci_touchpad", tp)))
        try:
            tp.turn_on()
        except Exception:
            log.exception("Touchpad mode did not start")
            self.voice.say(_("Touchpad mode did not start"))
            return
        self.touchpad, self._gestures = tp, Gestures(self._gesture)
        self.keys.on_esc = lambda: self._esc_touchpad(tp)
        self._touchpad_show(True)
        self.voice.say(_("Rotor on the touchpad, the mouse is frozen too. Escape to leave"))
        if read("general.sounds"):
            self.voice.sound("rotore")

    def _esc_touchpad(self, tp: "touchpad.Touchpad") -> None:
        """Esc in touchpad mode, from the hook thread: the mouse is unblocked at once (even if the
        reader's thread is stuck on an unresponsive application), the rest goes through the queue."""
        tp.active = False
        self._q.put(("esci_touchpad", tp))

    def _turn_off_touchpad(self) -> bool:
        """Turns off touchpad mode if it is on (key, Esc, its thread crashing, closing)."""
        tp, self.touchpad, self._gestures = self.touchpad, None, None
        self.keys.on_esc = None
        if tp is None:
            return False
        tp.turn_off()
        self._touchpad_show(False)
        return True

    def _touchpad_show(self, active: bool) -> None:
        """The interface keeps the "Rotor" label while touchpad mode is on."""
        if self.channel:
            self.channel.send({"t": "touchpad", "a": "interfaccia", "attivo": active})

    def _exit_touchpad(self, tp: "touchpad.Touchpad | None" = None) -> None:
        if tp is not None and tp is not self.touchpad:
            return  # an Esc or a crash of a touchpad mode already finished
        if self._turn_off_touchpad():
            self.voice.say(_("Normal touchpad"))

    def _fingers(self, fingers: dict, t: float) -> None:
        g = self._gestures  # only once: the mode may turn off meanwhile
        if g:
            g.frame(fingers, t)

    def _gesture(self, name: str) -> None:
        """A recognized gesture (gestures.py): does what the keys do, as in VoiceOver."""
        t = time.perf_counter()
        self.voice.origin = t
        log.info("Gesture: %s", name)
        if name == "tocco_due":
            self.voice.silence()  # like Ctrl alone
        elif name in _ROTOR_GESTURES:
            self._with_echo(getattr(self, commands.method(_ROTOR_GESTURES[name])))
        elif name in _PAGE_GESTURES and self.rotor_context() == "web":
            self._quick(False, False, _PAGE_GESTURES[name], t)  # like the real key in the page
        elif name in _OBJECT_GESTURES:
            self._with_echo(getattr(self, commands.method(_OBJECT_GESTURES[name])))

    # --- commands (Grillo key + ...) ------------------------------------------------------------

    def _command(self, ctrl: bool, shift: bool, vk: int, t: float, alt: bool = False) -> None:
        name = self.commands.get(commands.key(ctrl, shift, vk, alt))
        if name:
            log.info("Command: %s", name[0])
            self._run_command(commands.method(name[0]), t, True)

    def _run_command(self, method: str, t: float, counted: bool) -> None:
        """Runs a command of the reader (keyboard, braille keys, channel). counted: the presses in a row of the
        same method count (a reading command pressed again spells); the assistant's channel always counts 1."""
        if self.with_voiceover and method != "hand_to_voiceover":
            return  # with VoiceOver on, Grillo only waits for Grillo+F5 (from the keyboard, the bar or the channel)
        self.voice.origin = t  # the delay is counted from the key, not from when the sentence is ready
        if self.secure and not command_gate.secure_allowed(method):
            log.info("Command refused on the secure desktop: %s", method)
            self._secure_refusal()
            return
        self._presses = (self._press_counter.press(method, t, read("keyboard.repeat_time") / 1000)
                         if counted else 1)
        try:
            self._with_echo(getattr(self, method))
        finally:
            self._presses = 1

    def _secure_refusal(self) -> None:
        """What a command, or a key of the bar, that does not go on the secure desktop says."""
        self.voice.say(_(command_gate.SECURE_REFUSAL))

    def _spell_mode(self) -> str:
        """What the command being run does at this press: "read", "spell" or "phonetic"."""
        return spelling.mode(self._presses, read("keyboard.spell_first_press"),
                             read("keyboard.phonetic_second_press"))

    def _read_or_spell(self, text: str | None, empty: str, prefix: str = "", written: bool = True,
                       element: dict | None = None) -> None:
        """Says text (with prefix in front) or, pressed again, spells it. Without text, says empty.
        element: the one the text belongs to (a password field is not spelled), None for a window title."""
        if not text:
            self.voice.say(empty, written=written)
            return
        how = self._spell_mode()
        if how == "read":
            self.voice.say(prefix + text, written=written)
        else:
            self._spell(text, how == "phonetic", element)

    def _spell(self, text: str, phonetic: bool, element: dict | None = None) -> None:
        """Says text letter by letter, a piece at a time, slower and with a pause after each one.
        On the bar goes the text, once (not the pieces). element: the one being spelled; a password field
        is never spelled."""
        if element and element.get("password"):
            self.voice.say(_("password field, it is not spelled"))
            return
        if len(text) > spelling.MAX_LENGTH:
            self.voice.say(_("Too long to spell"))
            self.voice.say(text, interrupt=False, written=True)
            return
        marked = spelling.pieces_marked(text, current_language(), phonetic, read("reader.spelling_alphabet"),
                                        _spelling_symbols())
        beep = read("reader.capital_beep")
        how = {"raw": True, "written": True, "remember": False, "speed_offset": read("reader.spelling_rate"),
               "pause_ms": read("reader.spelling_pause")}
        eco, self._eco = self._eco, None  # the pieces do not go to the bar one by one: the text goes there
        try:
            gen = None
            for i, (piece, capital) in enumerate(marked):
                self.voice.say(piece, interrupt=i == 0, generation=gen, beep="maiuscola" if beep and capital else None,
                               **how)
                if i == 0:
                    gen = self.voice.generation()   # the first one silenced the reading: the others follow it
        finally:
            self._eco = eco
        if eco is not None:
            eco.append(text)

    def read_focus(self) -> None:
        d = self._focus_now()
        self._last_element = d or self._last_element
        if not d:
            self.voice.say(_("No element has focus"))
        elif self._spell_mode() == "read":
            self.voice.say(phrase(d))
        else:
            self._spell_element(d)

    def _spell_element(self, d: dict) -> None:
        """Spells an element's name (its label if it has one), or its value if it has no name."""
        name = LABELS.name(d) or d.get("nome") or ""
        text = name or ("" if d.get("password") else str(d.get("valore") or ""))  # never a password's value
        self._spell(text, self._spell_mode() == "phonetic", d)

    def read_title(self) -> None:
        self._read_or_spell(_title(_front_window(self.secure)), _("Untitled window"), written=False)

    def where_am_i(self) -> None:
        d = self._focus_now()
        title = _title(_front_window(self.secure)) or _("untitled window")
        self.voice.say(f"{title}. {phrase(d)}" if d else title)

    def read_window(self) -> None:
        window = _front_window(self.secure)
        self.voice.say(_title(window) or _("Untitled window"))
        self._window_generation = self.voice.generation()  # a key pressed meanwhile also silences the rest
        # In the background: with thousands of elements (a full folder) reading them all takes seconds, and
        # meanwhile the reader must keep answering to keys.
        self._in_background(lambda hwnd: (hwnd, _window_phrases(hwnd)), window, event="finestra_letta")
        n = self._open_request
        timer = threading.Timer(SLOW_READING, lambda: self._q.put(("lettura_lenta", n, time.perf_counter())))
        timer.daemon = True
        timer.start()

    def _secure_start(self) -> None:
        """The copy on the secure desktop is ready: the prompt as Grillo+B reads it (title, then text, program,
        publisher, buttons read in the background, as read_window: a UI Automation call that hangs does not stop the
        keys), then the element with the focus (_secure_window).
        Nothing interrupts: the focus event may already be saying the first sentence the person hears, and the
        reading is queued after it."""
        window = _front_window(True)
        self._window_generation = self.voice.generation()   # a key pressed meanwhile silences the rest
        self._secure_title = _title(window) or _("Untitled window")
        self.voice.say(self._secure_title, interrupt=False, generation=self._window_generation)
        self._in_background(lambda hwnd: (hwnd, _window_phrases(hwnd)), window, event="protetto_finestra")

    def _secure_window(self, n: int, was_read: tuple[int, list[str]] | str, t: float) -> None:
        """The prompt read (see _secure_start): said as Grillo+B says it, then the focus, also on the bar.
        No phrase twice: not the title already said, not a text right after itself with its role (a link's own
        text child), not the focus right after the same last phrase (it still goes to the bar)."""
        last = self._secure_title
        if not isinstance(was_read, str):
            window, texts = was_read
            texts = _secure_phrases(self._secure_title, texts)
            was_read = (window, texts)
            last = texts[-1] if texts else last
        else:
            last = was_read
        self._window_read(n, was_read, t)
        if n != self._open_request:
            return   # meanwhile a command asked for something else: the focus is not said on top of it
        d = self._focus_now()
        if d:
            self._last_element = d
            text = phrase(d)
            if _normalised(text) != _normalised(last):
                self.voice.say(text, interrupt=False, generation=self._window_generation)
            self._element_to_braille(d)

    def _slow_reading(self, n: int, t: float) -> None:
        """Grillo+B is taking long (an MMC console, a full folder): after the title, silence would seem the end."""
        if n == self._open_request and self._window_done != n:
            self.voice.say(_("Reading the window"), interrupt=False, generation=self._window_generation)

    def _window_read(self, n: int, was_read: tuple[int, list[str]] | str, t: float) -> None:
        self._window_done = n
        if n != self._open_request:
            return  # in the meantime something else was asked
        # As if it were still the command: what is said also goes on the bar, to be read by scrolling.
        self._with_echo(lambda: self._say_window(was_read), reading=True)

    def _say_window(self, was_read: tuple[int, list[str]] | str) -> None:
        if isinstance(was_read, str):  # the reading failed: it says so
            self.voice.say(was_read, interrupt=False)
            return
        window, texts = was_read
        for text in texts:
            self.voice.say(text, interrupt=False, generation=self._window_generation)
        if len(texts) < understand.TOO_FEW:
            # The window exposes nothing (a remote app, a hand-drawn program): instead
            # of silence the texts are read from the pixels.
            self._ocr(window)

    def read_ocr(self) -> None:
        self.voice.say(_("Reading from the screen"))
        self._ocr(_foreground())

    def _ocr(self, window: int) -> None:
        if self.secure:
            return   # no OCR on the secure desktop: nothing reads the pixels there

        def work(hwnd: int) -> str:
            try:
                lines = understand.ocr_text(hwnd)
            except Exception as e:
                log.warning("OCR failed: %s", e)
                return _("I can't read the screen.")
            return "\n".join(lines) or _("I can't see any text on the screen.")

        self._in_background(work, window)

    # --- smart features (understand.py): lens, in a separate thread ------------------------------

    def _in_background(self, work, window: int, t: float | None = None, event: str = "risposta") -> None:
        """work(window) in a separate thread; the result returns in the reader's thread as
        (event, request number, result, instant). Only the last request counts."""
        self._open_request += 1
        n, t = self._open_request, t or self.voice.origin or time.perf_counter()

        def run() -> None:
            try:
                answer = work(window)
            except Exception:
                log.exception("Error in a background job")
                answer = _("Something went wrong.")
            self._q.put((event, n, answer, t))

        threading.Thread(target=run, name="capire", daemon=True).start()

    def _answer(self, n: int, text: str, t: float) -> None:
        if n != self._open_request:
            return  # in the meantime something else was asked
        # In the queue, not over what is being listened to; by sentences, so Ctrl stops them at once.
        for f in (f.strip() for f in _PHRASES.split(text)):
            if f:
                self.voice.say(f, interrupt=False, since=t)
        self.braille.reading(" ".join(text.split()) or _("empty"))   # a description, OCR: to be read by scrolling

    def describe_screen(self) -> None:
        self.voice.say(_("Looking at the screen"))
        if self.assistant_alive:
            return self._understand_remote("descrivi")
        self._in_background(lambda hwnd: understand.describe(hwnd, self.web), _foreground())

    def summarize(self) -> None:
        self.voice.say(_("Summarizing"))
        if self.assistant_alive:
            return self._understand_remote("riassumi")
        self._in_background(lambda hwnd: understand.summarize(hwnd, self.web), _foreground())

    def _understand_remote(self, kind: str) -> None:
        """With the whole Grillo: the reader collects the material, the assistant asks the model."""
        def work(hwnd: int) -> str:
            if kind == "descrivi":
                data = {"titolo": understand.title(hwnd), "immagine": understand._image(hwnd)}
            else:
                written, __ = understand.text(hwnd, self.web)
                if not written.strip():
                    return _("There is no text here to summarize.")
                data = {"titolo": understand.title(hwnd), "testo": written}
            r = self.channel.ask({"t": "capire", "a": "assistente", "tipo": kind, **data}, wait=200)
            return (r or {}).get("testo") or _("The assistant did not answer.")

        self._in_background(work, _foreground())

    def ask(self) -> None:
        if self._question_waiting():
            return
        self._find, self._typing_for = "", "domanda"
        self._take_keys()
        if self.assistant_alive:
            self.voice.say(_("Question for the assistant. Type and press Enter."))
        else:
            self.voice.say(_("Question about the screen. Type and press Enter."))

    # --- the assistant, with the whole Grillo (core.py) -----------------------------------------

    def _has_assistant(self) -> bool:
        if self.channel and self.assistant_alive:
            return True
        self.voice.say(_("The assistant is not on"))
        return False

    def talk_to_assistant(self) -> None:
        """Grillo+V held: the assistant listens until V is released."""
        if not self._has_assistant():
            return
        self.voice.silence()  # the microphone must not hear Grillo's voice
        self._speaking = True
        self._assistant = ("", 0.0)   # a new question: the answer that arrives is new, not the continuation
        self.channel.send({"t": "talk", "a": "assistente", "s": "down"})

    def _release(self, vk: int, t: float) -> None:
        if vk == VK["v"] and self._speaking:
            self._speaking = False
            self.channel.send({"t": "talk", "a": "assistente", "s": "up"})

    def repeat_answer(self) -> None:
        if self._has_assistant():
            self.channel.send({"t": "ripeti", "a": "assistente"})

    def cancel(self) -> None:
        if self._has_assistant():
            self.voice.silence()
            self.channel.send({"t": "cancel", "a": "assistente"})
            self.voice.say(_("Stopping the assistant"))

    def update(self) -> None:
        if not (self.channel and self.ui_alive):
            self.voice.say(_("Updates only work when Grillo is started normally"))
            return
        if self._question_waiting():
            return
        self.voice.say(_("Checking for updates"))
        self.channel.send({"t": "aggiorna", "a": "supervisore"})

    def menu(self) -> None:
        if not (self.channel and self.ui_alive):
            self.voice.say(_("The Grillo menu is not available"))
            return
        self.channel.send({"t": "apri", "a": "interfaccia", "cosa": "menu"})

    def _speak_with_focus(self, text: str) -> None:
        """The text of a Grillo page that appears (the wizard). Said alone, the focus that
        arrives right after on the new page would silence it: the focus says it, before the element. If the
        focus does not move (it stays on Next), it is said alone after COL_FOCUS."""
        text = " ".join(str(text).split())
        if not text:
            return
        if self._col_focus:
            self._without_focus()  # the earlier page did not get its focus: it is said now
        self._col_focus = (text, time.perf_counter())
        self._announced[text] = (time.perf_counter(), "grillo")  # the same text also arrives as a Qt announcement

    def _without_focus(self) -> None:
        text, self._col_focus = self._col_focus[0], None
        log.info("Page: %s", said(text))
        self.voice.say(text, interrupt=False)

    def _channel(self, msg: dict) -> None:
        """A channel message that touches the screen or the keys: it arrives in the reader's thread."""
        t = msg.get("t")
        if t == "parla_col_focus":
            self._speak_with_focus(msg.get("testo", ""))
        elif t == "conferma":
            self._ask_confirm(msg.get("testo", ""))
        elif t == "conferma_chiusa":
            if self._confirm_asked is not None:
                self._end_question()
                self.braille.close_message()
                self.voice.say(_("Confirmed") if msg.get("ok") else _("Time is up, I did nothing")
                             if msg.get("scaduta") else _("Cancelled"), force=True)
        elif t == "contesto?":
            self.channel.reply(msg, **self.context())
        elif t == "comando":
            name = msg.get("nome", "")
            if name in {c[0] for c in COMMANDS.values()} and name not in ("close", "talk_to_assistant"):
                log.info("Command from the channel: %s", name)
                method = commands.method(name)
                if not command_gate.allowed(method, elevation.has_ui_access(), elevation.foreground_elevated):
                    # With uiAccess, over an administrator's app, what arrives from the channel does not act.
                    self.voice.say(_("In apps started as administrator, give this command from the keyboard."))
                    return
                # The command runs here, in this thread and to the end: the ContextVar reaches whatever it
                # calls (the places that generate input ask command_gate.input_allowed()).
                token = command_gate.from_channel.set(True)
                try:
                    self._run_command(method, time.perf_counter(), False)
                finally:
                    command_gate.from_channel.reset(token)

    def _ask_confirm(self, text: str) -> None:
        """A risky assistant action: the question is said at once and S or N is awaited. Then the keys go back to who
        had them (the chart exploration, the review...): not to an earlier question, which this one replaces."""
        if self._confirm_asked is None:
            self._capture_after = self.keys.capture
        self._confirm_asked = time.perf_counter()
        self._confirm_text = text
        self.keys.capture = lambda vk, ch: self._q.put(("tasto_conferma", vk, time.perf_counter()))
        self.voice.say(_("Confirmation needed. {question}. Press Y for yes, N for no.").format(question=text),
                     force=True)
        # Also on the bar, until it is answered (s or n also from the braille keyboard).
        self.braille.message(_("{question} y/n").format(question=text), time.perf_counter(), duration=0)

    def _confirm_key(self, vk: int, t: float) -> None:
        if self._confirm_asked is None:
            return
        if t - self._confirm_asked < 0.4:
            return  # pressed before hearing the question: it does not count
        if vk in (VK["s"], VK["y"]):  # Italian S and English Y count the same
            ok = True
        elif vk in (VK["n"], VK["esc"]):
            ok = False
        else:
            self.voice.say(_("{question}. Press Y for yes, N for no.").format(
                question=getattr(self, "_confirm_text", "")), force=True)  # repeats the question
            return
        self._end_question()
        self.braille.close_message()
        self.voice.say(_("Confirmed") if ok else _("Cancelled"), force=True)
        self.channel.send({"t": "confirm", "a": "assistente", "v": ok, "src": "nucleo"})

    def _end_question(self) -> None:
        self._confirm_asked = None
        self.keys.capture, self._capture_after = self._capture_after, None

    def _question_waiting(self) -> bool:
        """A question is open, and says so: Y and N are its own, a command that takes the keys would swallow them."""
        if self._confirm_asked is None:
            return False
        self.voice.say(_("A question is waiting: answer it first, then try again"), force=True)
        return True

    def _take_keys(self) -> None:
        """From now on every key goes to _capture, or once the open question is answered."""
        def capture(vk: int, ch: str) -> None:
            self._q.put(("cattura", vk, ch, time.perf_counter()))

        if self._confirm_asked is None:
            self.keys.capture = capture
        else:
            self._capture_after = capture

    def _leave_keys(self) -> None:
        """The end of _take_keys: the keys go back to the app. Those of an open question stay its own."""
        if self._confirm_asked is None:
            self.keys.capture = None
        else:
            self._capture_after = None

    def context(self) -> dict:
        """What the reader already knows: window, focus and, in a web page, the headings and where we are."""
        window = _foreground()
        d = self._focus_now()
        out = {"finestra": _title(window), "focus": phrase(d) if d else ""}
        p, index = self.web, self.web.index
        if index is not None and index.hwnd == window:
            voices = index.voices
            out["pagina"] = {"titolo": index.title, "modalita": "scrittura" if p.typing else "navigazione",
                             "titoli": [p._spoken(v) for v in voices if v.level][:40],
                             "qui": p._spoken(voices[p.cursor]) if 0 <= p.cursor < len(voices) else ""}
        return out

    def read_position(self) -> None:
        now = time.monotonic()
        level = 2 if now - self._position_asked < DOUBLE_PRESS else 1
        self._position_asked = now
        self.voice.say(self.module.report(level) or _("No position in this program"))

    def read_status_bar(self) -> None:
        self.voice.say(events.status_bar(_foreground()) or _("No status bar"))

    def read_selection(self) -> None:
        if self.secure and self._refuse_password():
            return   # on the secure desktop nothing of a password field, not even with the reading commands
        text = self.module.selection(self._last_element or {})
        if text is None:
            self.voice.say(_("The selection cannot be read here"), written=True)
            return
        if text.isspace():
            self.voice.say(selection_words(text, True), written=True)
            return
        text = text.strip()[:READ_SELECTION]
        if text and self._spell_mode() == "read":
            self.voice.say(_("Selected: {text}").format(text=text), written=True)
        else:
            self._read_or_spell(text, _("No selection"), element=self._last_element)   # spelled: only the selected text

    def read_line(self) -> None:
        if self.secure and self._refuse_password():
            return
        text = self.module.text_at_cursor(self._last_element or {}, events.LINE)
        if text is None:
            self.voice.say(_("There is no text to read here"), written=True)
        else:
            self._read_or_spell(text.strip(), _("empty"), element=self._last_element)

    def _refuse_password(self) -> bool:
        """True (and says so) when the element with the cursor is a password field: nothing of it is read or spelled."""
        if (self._last_element or {}).get("password"):
            self.voice.say(_("password field, it is not spelled"))
            return True
        return False

    def read_word(self) -> None:
        text = self.module.text_at_cursor(self._last_element or {}, events.WORD)
        if text is None:
            self.voice.say(_("There is no text to read here"), written=True)
        elif not self._refuse_password():
            self._read_or_spell(text.strip(), _("empty"), element=self._last_element)

    def read_character(self) -> None:
        c = self.module.text_at_cursor(self._last_element or {}, events.CHARACTER)
        if c is None:
            self.voice.say(_("There is no text to read here"), written=True)
            return
        if self._refuse_password():
            return
        c = (spelling.graphemes(c) or [""])[0]   # an emoji with its skin tone, a letter with its accent
        if not c:
            self.voice.say(_("empty"), written=True)
            return
        how = spelling.character_mode(self._presses)
        if how == "read":
            self.voice.say(_("new line") if c in "\r\n" else character(c), written=True)
        elif how == "code":
            self.voice.say(spelling.character_code(c[0]), written=True)
        else:
            self._spell(c, True, self._last_element)

    def spell_last(self) -> None:
        text = self.voice.last_text
        if not text:
            self.voice.say(_("Nothing to spell"))
        else:
            self._spell(text, self._presses >= 2)

    def read_from_here(self) -> None:
        if self.module.read_from_here():
            return  # for example in a web page: it is read from the element where we arrived
        text = events.text_from_here()
        if text is None:
            return self.read_window()  # without real text, "everything" is the window
        phrases = [f.strip() for f in _PHRASES.split(text) if f.strip()]
        # On the bar goes the sentence the voice is saying, when it starts to say it (synchronized continuous reading).
        if not self.voice.activate:
            # Voice off (Grillo+S): on the bar all the text, to be read by scrolling.
            self.braille.reading(" ".join(phrases) or _("empty"))
            return
        gen = self.voice.generation()
        on_start = ((lambda f: lambda: self._q.put(("lettura_al_braille", f, gen))) if self.braille.display
                  else (lambda f: None))
        if phrases:
            self.braille.reading(phrases[0])
        self.voice.say(phrases[0] if phrases else _("empty"), written=True)
        for f in phrases[1:]:
            self.voice.say(f, interrupt=False, written=True, on_start=on_start(f))

    def _reading_to_braille(self, phrase: str, gen: int) -> None:
        if gen == self.voice.generation():   # the reading was not interrupted in the meantime
            self.braille.reading(phrase)

    # object navigation: Shift + arrows, without moving the focus

    def _object(self):
        if self._nav is None:
            self._nav = events.focus_element()
        return self._nav

    def _go(self, toward: str, nothing: str) -> None:
        here = self._object()
        new = events.walk(here, toward) if here is not None else None
        if new is None:
            self.voice.say(nothing)
            return
        self._nav = new
        d = events.describe(new)
        self.voice.say(phrase(d))
        self._element_to_braille(d)

    def object_next(self) -> None:
        self._go("dx", _("No next element"))

    def object_previous(self) -> None:
        self._go("sx", _("No previous element"))

    def object_parent(self) -> None:
        self._go("su", _("No container"))

    def object_first_child(self) -> None:
        self._go("giu", _("Nothing inside"))

    def object_current(self) -> None:
        here = self._object()
        if here is None:
            self.voice.say(_("No element"))
            return
        d = events.describe(here)
        if self._spell_mode() == "read":
            self.voice.say(phrase(d))
        else:
            self._spell_element(d)
        self._element_to_braille(d)

    def object_activate(self) -> None:
        here = self._object()
        if here is None or not events.activate(here):
            self.voice.say(_("I can't activate it"))
            return
        # The result is said in a moment (_activated): the tick needs time to change,
        # and if activating moves the focus there, the focus already announces it.
        self._active = (time.perf_counter(), states(_describe(here)))
        self._silent = False
        # It counts as a key: if the focus moves onto the spot before the state changes, the change
        # that arrives right after must be said all the same.
        self._key_at = self._active[0]
        self._verify = self._key_at + AFTER_KEY

    def _activated(self) -> None:
        (when, before), self._active = self._active, None
        if self._last_at > when or self._nav is None:
            return
        self._nav = events.aggiorna(self._nav)
        d = _describe(self._nav)
        after = states(d)
        if same(d, self._last_element):
            # It also has the focus, so the change is also seen by the check after the key: it is said by
            # whoever arrives first, only once.
            spoken = after != before and states(self._last_element) == after
            self._last_element = d
            if spoken:
                return
        changed = ", ".join(s for s in after if s not in before)
        if not changed and self._silent:
            return
        # In the queue: if meanwhile the application announced something, it must not be cut.
        self.voice.say(changed or _("Done"), interrupt=False, since=when)

    # learned labels and images (phase D)

    def _element_here(self) -> dict | None:
        """The element where we arrived (object navigation, otherwise the focus), described."""
        here = self._object()
        return events.describe(here) if here is not None else None

    def label(self) -> None:
        if self._question_waiting():
            return
        d = self._element_here()
        if not d:
            self.voice.say(_("No element"))
            return
        self._to_label = d
        self._find, self._typing_for = "", "etichetta"
        self._take_keys()
        current = LABELS.name(d)
        self.voice.say(_("Name for {element}.").format(element=phrase(d)) + " " + (
            _("Type the new name, or just Enter to remove the current one.") if current
            else _("Type and press Enter.")))

    def vision_label(self) -> None:
        d = self._element_here()
        if not d or len(d.get("rect") or ()) != 4:
            self.voice.say(_("No element to look at"))
            return
        self.voice.say(_("Asking the model for the name"))
        role = ROLES.get(d.get("tipo"), "")
        self._open_request += 1
        n = self._open_request

        def run() -> None:
            try:
                image = understand.region_image(d["rect"])
                if self.assistant_alive and self.channel:
                    r = self.channel.ask({"t": "capire", "a": "assistente", "tipo": "nome", "ruolo": role,
                                            "immagine": image}, wait=120)
                    name = (r or {}).get("testo", "")
                else:
                    name = understand.name_from(role, image)
            except Exception:
                log.exception("Name from vision failed")
                name = ""
            self._q.put(("proposta_nome", n, d, name))

        threading.Thread(target=run, name="capire", daemon=True).start()

    def _proposed_name(self, n: int, d: dict, name: str) -> None:
        if n != self._open_request:
            return
        if not name:
            self.voice.say(_("The model does not know what it is. Press Grillo plus E to type the name yourself."))
            return
        self._proposal, self._typing_for = (d, name), "proposta"
        self._take_keys()
        self.voice.say(_("Suggested name: {name}. Enter to save it, Escape to leave it.").format(name=name))

    def describe_image(self) -> None:
        d = self._element_here()
        if not d or len(d.get("rect") or ()) != 4:
            self.voice.say(_("No element to look at"))
            return
        self.voice.say(_("Looking at the image"))
        window = _foreground()

        def work(hwnd: int) -> str:
            image, title = understand.region_image(d["rect"]), understand.title(hwnd)
            if self.assistant_alive and self.channel:
                r = self.channel.ask({"t": "capire", "a": "assistente", "tipo": "immagine", "titolo": title,
                                        "immagine": image}, wait=200)
                return (r or {}).get("testo") or _("The assistant did not answer.")
            return understand.describe_image_from(title, image)

        self._in_background(work, window)

    # screen review: windows made only of pixels, made navigable (review.py)

    def review(self) -> None:
        if self._question_waiting():
            return
        window = _foreground()
        self.voice.say(_("Reviewing the screen"))
        self._open_request += 1
        n = self._open_request

        def run() -> None:
            try:
                rect = review.area(window)
                elements = review.read(rect, with_roles=True)
            except Exception:
                log.exception("Screen review failed")
                rect, elements = None, None
            self._q.put(("revisione_pronta", n, window, rect, elements))

        threading.Thread(target=run, name="revisione", daemon=True).start()

    def _review_ready(self, n: int, window: int, rect, elements) -> None:
        if n != self._open_request:
            return
        if elements is None:
            self.voice.say(_("I can't read the screen"))
            return
        if not elements:
            self.voice.say(_("I can't find anything on the screen"))
            return
        if _foreground() != window:
            self.voice.say(_("The window has changed: screen review cancelled"))
            return
        self._rev = (window, rect, elements, review.lines(elements))
        self._rev_i = 0
        self._find, self._typing_for = "", "revisione"
        self._take_keys()
        self.voice.say(ngettext("Screen review, {n} element. Arrow keys to move, Enter to click, Escape to leave.",
                              "Screen review, {n} elements. Arrow keys to move, Enter to click, Escape to leave.",
                              len(elements)).format(n=len(elements)))
        self.voice.say(self._review_phrase(0), interrupt=False)

    def _review_phrase(self, i: int) -> str:
        __, rect, elements, __ = self._rev
        e = elements[i]
        if e.text:
            # The role from the rules (roles.py), when one is sure; plain text does not say it.
            if not e.role or e.role == "testo":
                return e.text
            from .roles import spoken_role, spoken_state

            return ", ".join(p for p in (e.text, spoken_role(e.role), spoken_state(e.state) if e.state else "") if p)
        # An icon is recognized better by the text next to it than by its position.
        cx, cy = e.center
        h = e.rect[3] - e.rect[1]
        near = [s for s in elements if s.text and abs(s.center[1] - cy) <= max(h, s.rect[3] - s.rect[1])
                  and min(abs(s.rect[0] - e.rect[2]), abs(e.rect[0] - s.rect[2])) <= 3 * max(h, 16)]
        if near:
            s = min(near, key=lambda s: abs(s.center[0] - cx))
            order = _("{kind}, before {text}") if s.center[0] > cx else _("{kind}, after {text}")
            return order.format(kind=_review_kind(e), text=s.text)
        return f"{_review_kind(e)}, {review.zone(e.rect, rect)}"

    def _go_review(self, i: int, nothing: str = "") -> None:
        __, __, elements, __ = self._rev
        if not 0 <= i < len(elements):
            self.voice.say(nothing or (_("Start") if i < 0 else _("End")))
            return
        self._rev_i = i
        self.voice.say(self._review_phrase(i))

    def _exit_review(self, spoken: str = "") -> None:
        self._leave_keys()
        self._rev = None
        if spoken:
            self.voice.say(spoken)

    def _review_key(self, vk: int, ch: str) -> None:
        window, __, elements, line = self._rev
        if vk == 0x1B:
            return self._exit_review(_("Screen review closed"))
        if _foreground() != window:
            return self._exit_review(_("The window has changed: screen review closed"))
        i = self._rev_i
        shift, ctrl = bool(self.keys._down & SHIFT), bool(self.keys._down & CTRL)
        if vk in (VK["giu"], VK["destra"]) or (vk == VK["tab"] and not shift):
            self._go_review(i + 1)
        elif vk in (VK["su"], VK["sinistra"]) or vk == VK["tab"]:
            self._go_review(i - 1)
        elif vk == VK["inizio"]:
            self._go_review(0)
        elif vk == VK["fine"]:
            self._go_review(len(elements) - 1)
        elif vk == VK["paggiu"]:  # the first thing of the next line
            self._go_review(next((j for j in range(i, len(elements)) if line[j] > line[i]), len(elements)),
                          _("Last line"))
        elif vk == VK["pagsu"]:  # the first thing of the previous line (or of this one, if not at the start)
            r = line[i] - 1 if i == 0 or line[i - 1] != line[i] else line[i]
            self._go_review(next((j for j in range(len(elements)) if line[j] == r), -1), _("First line"))
        elif vk in (VK["invio"], 0x5D):  # Enter: click; Shift+Enter: double click; menu key: right
            e = elements[i]
            why = review.click(e, window, how_many=2 if shift else 1, right=vk == 0x5D)
            if why:
                return self.voice.say(why)
            # We exit: after the click you type in the app (a field) or the screen changes.
            mouse_click = _("Double click on") if shift else _("Right click on") if vk == 0x5D else _("Click on")
            self._exit_review(f"{mouse_click} {self._review_phrase(i)}")
        elif vk == VK["spazio"] and not ctrl:  # only the mouse over: for the suggestions that appear
            if not command_gate.input_allowed():
                return
            _move_mouse(*elements[i].center)
            self.voice.say(_("Mouse moved here"))
        elif ch and ch.strip():  # a letter: the next text that starts like that
            c = ch.lower()
            n = len(elements)
            j = next((k % n for k in range(i + 1, i + 1 + n) if elements[k % n].text.lower().startswith(c)), None)
            if j is None:
                self.voice.say(_("Nothing starts with {letter}").format(letter=character(ch)))
            else:
                self._go_review(j)

    # chart exploration: the Task Manager charts point by point (chart_mode.py), with Grillo's own measures

    def explore_chart(self) -> None:
        if self._question_waiting():
            return
        window = _foreground()
        self._meter_tick()  # Task Manager in front: the meter starts now, not at the next look
        # The window decides the module: the last element may come from another program that claims by class.
        module = self.app_modules.for_device(None, window)
        found = module.charts_here(self._last_element or {}, window)
        if not found or not found[0]:  # not the Performance tab, or a page without charts
            self.voice.say(_("I can't find a chart here"))
            return
        charts, long_charts, start = found
        if not chart_mode.has_data(charts) and not self._meter_ready():
            self.voice.say(_("No data yet, try again in a second"))
            return
        # With the meter working and still no data the page is not measurable: the explorer says so.
        explorer = chart_mode.Explorer(charts, start, long_charts)
        self._chart = (explorer, window, module)
        self._find, self._typing_for = "", "grafico"
        self._take_keys()
        self._say_chart(explorer.opening())

    def _meter_ready(self) -> bool:
        """Whether the meter has taken its first real sample: a key with two values (the first reading of the
        rates is only their baseline). Before that "no data" means "not yet", after it "not measurable"."""
        meter = self._meter
        return meter is not None and any(len(meter.history(k)) >= 2 for k in meter.keys())

    def _say_chart(self, phrases: list[str]) -> None:
        for i, text in enumerate(phrases):
            self.voice.say(text, interrupt=i == 0)

    def _exit_chart(self, spoken: str = "") -> None:
        self._leave_keys()
        self._chart = None
        if spoken:
            self.voice.say(spoken)

    def _chart_key(self, vk: int) -> None:
        explorer, window, module = self._chart
        if _foreground() != window:
            return self._exit_chart(_("The window has changed: exploration closed"))
        reply = explorer.key(vk, bool(self.keys._down & SHIFT))
        phrases = reply.phrases
        if reply.copy is not None and not _to_clipboard(reply.copy):
            phrases = [_("I can't copy the data")]
        if reply.refresh:
            found = module.charts_here(self._last_element or {}, window)
            if not found or not found[0]:
                return self._exit_chart(_("I can't find a chart here"))
            phrases = explorer.replace(found[0], found[1])
        if reply.leave:
            self._exit_chart()
        self._say_chart(phrases)

    def _meter_turn(self, now: float) -> None:
        """From the reader's loop: the meter is looked at when the foreground window changes and every
        METER_EVERY seconds (MeterControl starts and stops it)."""
        window = _foreground()
        if window != self._meter_window or now - self._meter_at >= METER_EVERY:
            self._meter_window, self._meter_at = window, now
            self._meter_tick()

    def _watch_turn(self, now: float) -> None:
        """From the reader's loop, every WATCH_EVERY seconds: what the programs did by themselves (Module.watch)."""
        if now - self._watch_at < WATCH_EVERY:
            return
        self._watch_at = now
        for m in self.app_modules.app_modules:
            try:
                texts = m.watch(now)
                for text in texts:
                    self.voice.say(text, interrupt=False)
                if texts:   # together: on the bar a second notice would cover the first
                    self.braille.message(", ".join(texts), time.perf_counter())
            except Exception:
                log.exception("Module %s: watch", m.name)

    def _meter_tick(self) -> None:
        from .app_modules import taskmgr
        from .system_meter import Meter, MeterControl

        always = bool(read("reader.chart_meter_always"))
        foreground = programs.for_window(_foreground())
        if self._meter_control is None:
            if not always and foreground != "taskmgr":
                return  # never needed yet: nothing is made
            self._meter = Meter()
            self._meter_control = MeterControl(self._meter)
            for m in self.app_modules.app_modules:
                if isinstance(m, taskmgr.TaskManagerModule):
                    m.meter = self._meter
        self._meter_control.tick(foreground, taskmgr.alive(), always, time.monotonic())

    # spoken search: it is typed to the reader, not into the document

    def find(self) -> None:
        if self._question_waiting():
            return
        self._find, self._typing_for = "", "cerca"
        self._take_keys()
        self.voice.say(_("Search. Type and press Enter."))

    def _capture(self, vk: int, ch: str, t: float) -> None:
        self.voice.origin = t
        if self._typing_for == "revisione":
            if self._rev:
                self._review_key(vk, ch)
            else:
                self._leave_keys()
            return
        if self._typing_for == "grafico":
            if self._chart:
                self._with_echo(lambda: self._chart_key(vk))  # the phrases also on the bar
            else:
                self._leave_keys()
            return
        if self._typing_for == "proposta":  # the vision proposed a name: Enter saves it, Esc does not
            if vk in (0x0D, 0x1B):
                self._leave_keys()
                d, name = self._proposal
                if vk == 0x0D and LABELS.set(d, name):
                    self.voice.say(_("Label saved: {name}").format(name=name))
                else:
                    self.voice.say(_("Label not saved"))
            return
        if vk == 0x1B:
            self._leave_keys()
            self.voice.say({"cerca": _("Search cancelled"), "etichetta": _("Label cancelled")}.get(
                self._typing_for, _("Question cancelled")))
        elif vk == 0x0D and self._typing_for == "etichetta":
            self._leave_keys()
            name = self._find.strip()
            if not LABELS.set(self._to_label, name):
                self.voice.say(_("I can't recognize this element: label not saved"))
            else:
                self.voice.say(_("Label saved: {name}").format(name=name) if name else _("Label removed"))
        elif vk == 0x0D and self._typing_for == "domanda":
            self._leave_keys()
            question = self._find.strip()
            if not question:
                self.voice.say(_("Question cancelled"))
                return
            if self.assistant_alive and self.channel:
                # With the whole Grillo the question goes to the assistant, which can also act (with confirmation).
                self.voice.say(_("Asking the assistant"))
                self.channel.send({"t": "typed", "a": "assistente", "msg": question})
                return
            self.voice.say(_("Looking for the answer"))
            self._in_background(lambda hwnd: understand.reply(hwnd, question, self.web), _foreground(), t)
        elif vk == 0x0D:
            self._leave_keys()
            if not self._find:
                self.voice.say(_("Search cancelled"))
                return
            text = self._find
            # In the background, like read_window: the search looks at all the window's elements.
            self._in_background(lambda hwnd: events.find(hwnd, text), _foreground(), t,
                                event="ricerca_fatta")
        elif vk == 0x08:
            self._find = self._find[:-1]
            self.voice.say(self._find or _("empty"))
        elif ch:
            self._find += ch
            self.voice.say(character(ch))

    def _search_done(self, n: int, found_ones: list | str, t: float) -> None:
        if n != self._open_request:
            return
        self._with_echo(lambda: self._say_search(found_ones))  # the result also on the bar, like a command

    def _say_search(self, found_ones: list | str) -> None:
        if isinstance(found_ones, str):
            self.voice.say(found_ones)
            return
        self._found, self._found_index = found_ones, -1
        if found_ones:
            self.find_next()
        else:
            self.voice.say(_("No element with {text}").format(text=self._find))

    def _result(self, step: int) -> None:
        if not self._found:
            self.voice.say(_("No search made"))
            return
        self._found_index = (self._found_index + step) % len(self._found)
        self._nav = self._found[self._found_index]
        self.voice.say(_("{item}, {number} of {total}").format(
            item=phrase(events.describe(self._nav)), number=self._found_index + 1, total=len(self._found)))

    def find_next(self) -> None:
        self._result(+1)

    def find_previous(self) -> None:
        self._result(-1)

    def read_time(self) -> None:
        self.voice.say(hour())

    def apply_setting(self, key: str, value) -> None:
        """Puts into practice the value of a reader setting: used by this module (keys and rotor)
        and by the core (when the interface changes it)."""
        if key == "reader.rate":
            self.voice.speed = value
            self.voice.change_speed(0)  # redoes the short sentences at the new speed
        elif key == "reader.volume":
            self.voice.volume = value
        elif key == "keyboard.echo_characters":
            self.character_echo = value
        elif key == "keyboard.echo_words":
            self.word_echo = value

    def _settings_changed(self, keys: set[str]) -> None:
        """The interface changed some settings (whole Grillo, from the core): applies at once those
        that allow it. In the reader's thread, like everything else that touches its state."""
        settings.SETTINGS.reload()
        for key in ("reader.rate", "reader.volume", "keyboard.echo_characters", "keyboard.echo_words"):
            if key in keys:
                self.apply_setting(key, read(key))
        if "keyboard.grillo_key" in keys:
            self.keys.change_key(read("keyboard.grillo_key"))
        # general.language is applied at restart (by the supervisor): here it changes nothing yet.
        if keys & {"reader.spelling_alphabet", "reader.spelling_rate", "general.language"}:
            self._prepare_voice()
        if "web.reread_after" in keys:
            web.OLD_VALUE = read("web.reread_after")
        if keys & {"dizionario", "reader.english_words"} and self.voice.pronunciation is not None:
            self.voice.pronunciation.load()
        if "tasti" in keys:
            self.commands = commands.active_ones()
        if any(k.startswith("braille.") for k in keys):
            self._braille_settings({k for k in keys if k.startswith("braille.")})
        if "etichette" in keys:
            LABELS.load()
        log.info("Settings applied: %s", ", ".join(sorted(keys)) or "-")

    def read_again(self, unit: int, t: float) -> None:
        """Asks to read at the cursor (character, word, line, the selection) as after an arrow: for the
        modules, when the cursor got where the reader did not expect it (another paragraph)."""
        self._read = (unit, t)

    def _keyboard_restored(self) -> None:
        """Windows had unhooked the keyboard hook and the guard put it back (key_guard.py)."""
        self.voice.say(_("Grillo's keyboard works again."), interrupt=False, force=True)

    def _exit(self) -> None:
        """"esci" (quit) from the supervisor (whole Grillo), taken from the queue."""
        self.close(from_outside=True)

    def change_setting(self, key: str, value):
        """Saves a setting changed from the keys or the rotor, applies it and notifies the interface.
        Returns the saved value; None if the IT policies fix it (and says so).
        Without a user file (--reader in tests) it just applies it."""
        try:
            v = settings.SETTINGS.set(key, value)
        except settings.Locked as e:
            self.voice.say(str(e))
            return None
        except RuntimeError:
            v = settings.SCHEMA[key].convert(value)[0]
        self.apply_setting(key, v)
        if self.channel:
            self.channel.send({"t": "impostazioni_cambiate", "a": "interfaccia", "chiavi": [key]})
            # The supervisor too (the copy for the secure desktop): the rate and the volume from the keys
            self.channel.send({"t": "impostazioni_cambiate", "a": "supervisore", "chiavi": [key]})
        return v

    def speed_of(self, step: int) -> int | None:
        """Changes the speed (from -10 to 10) and saves it; returns the current one, None if blocked."""
        lo, hi = SPEED
        return self.change_setting("reader.rate", max(lo, min(hi, self.voice.speed + step)))

    def volume_of(self, step: int) -> int | None:
        """Changes the volume (from 10 to 100) and saves it; returns the current one, None if blocked."""
        lo, hi = VOLUME
        if self.secure:
            lo = max(lo, secure_settings.MIN_VOLUME)   # the copy on the UAC prompt never goes too low to hear
        return self.change_setting("reader.volume", max(lo, min(hi, self.voice.volume + step)))

    def eco(self, which_one: str, on: bool | None = None) -> bool | None:
        """The echo of "characters" or "words": turns it on or off (without an argument, it flips it) and saves it.
        Returns how it is now, None if blocked."""
        if on is None:
            on = not getattr(self, _ECHO_ATTRIBUTES[f"eco_{which_one}"])
        return self.change_setting({"caratteri": "keyboard.echo_characters", "parole": "keyboard.echo_words"}[which_one], on)

    def faster(self) -> None:
        if (v := self.speed_of(+1)) is not None:
            self.voice.say(_("Rate {value}").format(value=v))

    def slower(self) -> None:
        if (v := self.speed_of(-1)) is not None:
            self.voice.say(_("Rate {value}").format(value=v))

    def louder(self) -> None:
        if (v := self.volume_of(+10)) is not None:
            self.voice.say(_("Volume {value}").format(value=v))

    def quieter(self) -> None:
        if (v := self.volume_of(-10)) is not None:
            self.voice.say(_("Volume {value}").format(value=v))

    def change_character_echo(self) -> None:
        if (v := self.eco("caratteri")) is not None:
            self.voice.say(_("Character echo on") if v else _("Character echo off"))

    def change_word_echo(self) -> None:
        if (v := self.eco("parole")) is not None:
            self.voice.say(_("Word echo on") if v else _("Word echo off"))

    def change_voice(self) -> None:
        if self.voice.activate:
            self.voice.say(_("Speech off"))
            self.voice.wait_for(3)
        self.voice.activate = not self.voice.activate
        if self.voice.activate:
            self.voice.say(_("Speech on"))

    def hand_to_voiceover(self) -> None:
        """macOS: turns VoiceOver on and keeps Grillo silent (keys and voice), for the windows Grillo cannot read;
        pressed again, turns VoiceOver off and Grillo speaks again."""
        if not platform.MAC:
            return
        from .mac import safety

        if self._voiceover_switch is not None and self._voiceover_switch.is_alive():
            return  # the last press is still under way
        on = not self.with_voiceover
        if on:
            self.voice.say(_("VoiceOver on. Grillo plus F5 to come back to Grillo."), force=True)
        else:
            self.with_voiceover = False

        def switch() -> None:
            # VoiceOver can take seconds to start or stop: not on the reader's thread, which must keep turning.
            try:
                safety.voiceover(on)
                done = True
            except Exception:
                log.exception("VoiceOver not turned %s", "on" if on else "off")
                done = False
            self._q.put(("voiceover_fatto", on, done))

        self._voiceover_switch = threading.Thread(target=switch, name="voiceover", daemon=True)
        self._voiceover_switch.start()

    def _voiceover_switched(self, on: bool, done: bool) -> None:
        """The end of hand_to_voiceover's switch, back on the reader's thread."""
        if on and done:
            self.with_voiceover = True
            self._leave_page()
        elif on:
            self.voice.say(_("VoiceOver could not be turned on."), force=True)
        elif done:
            self.voice.say(_("Grillo speaks again."), force=True)
            self._verify = time.perf_counter()  # the focus may have moved, and a page takes its keys back
        else:
            self.voice.say(_("VoiceOver could not be turned off: two voices will overlap."), force=True)

    def help(self) -> None:
        """Opens the commands window, divided by topic and with the keys to change. Without an interface
        (the reader alone, or the interface crashed) it says them aloud, one after the other."""
        if self.channel and self.ui_alive:
            self.channel.send({"t": "apri", "a": "interfaccia", "cosa": "comandi"})
            return
        self.voice.say(_("Reader commands, with the Grillo key held down."))
        for method, key, what in self.commands.values():
            if key and method != "help":  # duplicates (the same command on a second key) are not repeated
                self.voice.say(f"{key}: {what}.", interrupt=False)
        for argument, where, listing, __ in commands.WITHOUT_GRILLO:
            self.voice.say(f"{argument}. {where}", interrupt=False)
            for keys, what in listing:
                self.voice.say(f"{keys}: {what}.", interrupt=False)

    def close(self, from_outside: bool = False) -> None:
        if self.channel and not from_outside:
            # Whole Grillo: everything closes, and by mistake it would be serious (it is the only screen reader
            # running). A second Grillo+Q within 3 seconds is needed.
            now = time.monotonic()
            if now - self._exit_at > 3:
                self._exit_at = now
                self.voice.say(_("To close Grillo, press Grillo plus Q again"))
                return
            self.channel.send({"t": "esci", "a": "supervisore"})  # the supervisor sends us "esci" back
            return
        if self.closing.is_set():
            return  # already under way (from the queue, and from the core if the reader's thread seemed stuck)
        self.closing.set()
        # It frees NVDA's service and JAWS's name. In a thread of its own: if a receiver is
        # starting right now the closing would wait, and the supervisor gives 3 seconds in all.
        threading.Thread(target=self.receivers.close, name="ricevitori-chiudi", daemon=True).start()
        self._turn_off_touchpad()  # first of all: the mouse never stays stuck
        if self._meter is not None:
            self._meter.stop(wait=False)
        if self.bars:
            self.bars.stop()  # the bar is left free for another reader
        self.voice.say(_("Grillo closed") if self.channel else _("Reader closed"))
        self.voice.wait_for(2 if self.channel else 3)  # the supervisor gives everyone 3 seconds to close
        self.keys.close()
        self.closed.set()


def _to_clipboard(text: str) -> bool:
    """Copies the text to the clipboard (as the assistant's write_clipboard does); False if it cannot."""
    try:
        import pyperclip

        pyperclip.copy(text)
        return True
    except Exception:
        log.exception("Copy to the clipboard failed")
        return False


# The window of the UAC prompt (Windows 10 22H2): found by its class when Windows gives no foreground window.
_PROMPT_CLASS = "Credential Dialog Xaml Host"


def _front_window(secure: bool) -> int:
    """The foreground window. On the secure desktop (secure) Windows gives none to the copy (GetForegroundWindow is
    0): there the top window of the element with the focus, or else the UAC prompt by its class."""
    window = _foreground()
    if window or not secure or not WINDOWS:
        return window
    hwnd = (events.focus_now() or {}).get("hwnd")
    if hwnd:
        root = user32.GetAncestor(hwnd, 2)  # GA_ROOT
        if root:
            return root
    return user32.FindWindowW(_PROMPT_CLASS, None) or 0


def _window_pid(hwnd: int) -> int:
    if not WINDOWS:
        return desktop.pid(hwnd)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _stalled_warning(title: str) -> str:
    """For a program that does not answer: without this the user hears silence and does not know why."""
    return _("{app} is not responding").format(app=title) if title else _("The program is not responding")


def _protected_warning(title: str, why: str | None = "administrator") -> str:
    """For a window Windows protects from Grillo (key_guard.protection): there Grillo hears no key and
    UI Automation gives almost nothing, so without this the user hears silence and does not know why.
    A program with uiAccess (Magnifier, Quick Assist) is not "as administrator": it says how Grillo can read it."""
    if why == "ui_access":
        return _("{title}: app protected by Windows. Grillo reads it only when installed for all users and used "
                 "from an administrator account; Alt+Tab to leave it.").format(title=title or _("This window"))
    return _("{title}: administrator window. Grillo cannot hear the keys or read it here; "
             "Alt+Tab to leave it.").format(title=title or _("This window"))


def _window_phrases(window: int) -> list[str]:
    """The sentences of the whole window, in order, without repeating the same one twice in a row (in the background)."""
    out: list[str] = []
    for d in events.descendants(window):
        # Without a name for UI Automation but with a learned label (Grillo+E): it is read all the same.
        if not (d["nome"] or LABELS.name(d)) or d.get("tipo") in _CONTAINERS:
            continue
        text = phrase(d)
        if not out or text != out[-1]:
            out.append(text)
    return out


def _normalised(text: str) -> str:
    """For comparing two phrases: case and spaces do not count."""
    return " ".join(str(text).split()).casefold()


def _secure_phrases(title: str, texts: list[str]) -> list[str]:
    """The prompt's phrases (_secure_window) without one said twice: the title (already said), and a text equal
    to the previous phrase, or to the previous phrase without its last ", <role>" part (the link "Mostra altri
    dettagli, collegamento" followed by its own text "Mostra altri dettagli")."""
    out: list[str] = []
    said = _normalised(title)
    for text in texts:
        t = _normalised(text)
        if not t or (said and t == said):
            continue
        if out:
            before = _normalised(out[-1])
            if t == before or (", " in before and t == before.rsplit(", ", 1)[0]):
                continue
        out.append(text)
    return out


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


def reader_present(yes: bool) -> bool:
    """Tells Windows whether a screen reader is running, and returns how it was before.

    Some applications (browsers, Office) expose all their content only if they know it.
    It is a system setting that stays even after closing: whoever turns it on must put it back
    as it was (it may already be on for another reader). macOS has no such flag: False, nothing changed."""
    if not WINDOWS:
        return False
    before = wintypes.BOOL()
    user32.SystemParametersInfoW(0x0046, 0, ctypes.byref(before), 0)
    user32.SystemParametersInfoW(0x0047, int(yes), None, 2)
    return bool(before.value)


def _other_readers() -> list[str]:
    import psutil

    # On the Mac the other reader is VoiceOver: Grillo turns it off at the start, but it can be turned on again.
    known = {"voiceover": "VoiceOver"} if platform.MAC else {"nvda.exe": "NVDA", "narrator.exe": _("Narrator"),
                                                             "jfw.exe": "JAWS"}
    return sorted({known[p.info["name"].lower()] for p in psutil.process_iter(["name"])
                   if (p.info["name"] or "").lower() in known})


def _reader_lock(folder=None):
    """Outside Windows, the single reader is a lock on reader.lock in the data folder (not grillo.lock, which the
    whole Grillo holds while the reader runs as its core): the system releases it when the process ends, even if it
    crashes. The open file, or None if another reader holds it."""
    import fcntl

    from .install_mode import data_dir

    f = open((folder or data_dir()) / "reader.lock", "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def main(with_channel: bool = False) -> None:
    """The reader alone (python -m grillo --reader: no keys or network needed), or the core
    of the whole Grillo (with_channel: started by the supervisor, see core.py)."""
    if with_channel:
        from .core import channel_key_present
        from .core_launch import EXIT_NO_CHANNEL

        if not channel_key_present():
            raise SystemExit(EXIT_NO_CHANNEL)
    if not WINDOWS:
        main.lock = _reader_lock()  # lives as long as the process
        if main.lock is None:
            print(_("The Grillo reader is already open."))
            return
    else:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        main.mutex = kernel32.CreateMutexW(None, False, "Local\\GrilloLettore")  # lives as long as the process
        if ctypes.get_last_error() == 183:
            print(_("The Grillo reader is already open."))
            return
    if not platform.MAC:
        _serve(with_channel, [])
        return
    from .mac import startup

    notes: list[str] = []  # what the start has to tell, said with the greeting (the voice is not ready before)
    session = startup.begin(notes.append)  # permissions, VoiceOver off, Caps Lock remapped, the guardian
    try:
        _serve(with_channel, notes, session)
    finally:
        session.end()


def _wait_closed(closed: threading.Event, seconds: float) -> bool:
    """Waits up to seconds for the reader to close. On macOS the main thread turns the run loop meanwhile: the
    notifications of the app in front (NSWorkspace) and of the keyboard layout arrive only there."""
    if not platform.MAC:
        return closed.wait(seconds)
    from Foundation import NSDate, NSRunLoop

    end = time.monotonic() + seconds
    NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(seconds))
    rest = end - time.monotonic()  # a run loop with nothing to run returns at once
    return closed.wait(rest) if rest > 0 else closed.is_set()


def _serve(with_channel: bool, notes: list[str], session=None) -> None:
    """The reader from its start to its exit. notes: sentences to say after the greeting. session: macOS, the
    guardian's beat (mac/startup.py), which from now on follows the reader's thread."""
    before = reader_present(True)
    if not platform.MAC:  # NVDA, JAWS and the touchpad gestures are Windows things
        try:
            receivers.remove_registration()  # the leftovers of a crash: JAWS's name with nobody behind it
        except Exception:
            log.exception("The JAWS registration left from before was not removed")
        try:
            touchpad.reset_if_needed()  # Grillo crashed in touchpad mode: the Windows gestures come back
        except Exception:
            log.exception("The touchpad gestures left from before were not restored")
    # GRILLO_ALSO_INJECTED=1: only for the live tests, which drive the reader with keys posted by a program.
    reader = Reader(also_injected=platform.MAC and os.environ.get("GRILLO_ALSO_INJECTED") == "1")
    if session is not None:
        from .mac import startup

        session.alive = startup.alive(reader)
        session.handed_over = startup.handed_over(reader)
    if not platform.MAC:
        _watch_secure_desktop(reader)
    core = None
    if with_channel:
        from .core import Core

        core = Core(reader)
    ready_flag, end = False, time.monotonic() + 15
    while not reader.closed.is_set() and time.monotonic() < end:  # also "esci" while it is getting ready
        if reader.ready_flag(0.2):
            ready_flag = True
            break
    if not ready_flag and not reader.closed.is_set():
        log.error("The reader did not start fully: see the log")
        error_signal()
    if core:
        core.ready_flag()
    if reader.closed.is_set():
        reader_present(before)
        return
    others = _other_readers() if read("general.warn_other_readers") else []
    if not with_channel:
        greeting = _("Grillo reader on. Press Grillo plus 1 for commands.")
    elif os.environ.get("GRILLO_RESTARTED"):
        greeting = _("The Grillo reader has restarted.")
    else:
        greeting = _("Grillo is on. Press Grillo plus 1 for commands, plus N for the menu.")
    if platform.MAC:
        greeting += " " + _("The Grillo key is {key}.").format(key=reader.keys.grillo_name)
    if not getattr(reader.keys, "ok", True):
        greeting = _("Warning: the Grillo keyboard is not working. Close Grillo and open it again.")
    if others:
        greeting += " " + ngettext("{names} is also open: two voices will overlap.",
                                 "{names} are also open: two voices will overlap.",
                                 len(others)).format(names=_(" and ").join(others))
    reader.voice.say(" ".join([greeting] + notes))
    print(_("Grillo reader on. Grillo key ({key}) + 1: commands; + Q: close.").format(key=reader.keys.grillo_name))
    try:
        known, last = set(others), time.monotonic()
        while not _wait_closed(reader.closed, 0.5):
            if time.monotonic() - last > 30 and read("general.warn_other_readers") and not reader.with_voiceover:
                last = time.monotonic()
                try:  # another reader opened after Grillo: it is said once, not at every round
                    new_ones = set(_other_readers()) - known
                    if new_ones:
                        known |= new_ones
                        reader.voice.say(ngettext(
                            "{names} has also been opened: two voices will overlap.",
                            "{names} have also been opened: two voices will overlap.",
                            len(new_ones)).format(names=_(" and ").join(sorted(new_ones))), force=True)
                except Exception:
                    log.debug("Check for other readers failed", exc_info=True)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            reader._turn_off_touchpad()
        except Exception:
            log.exception("Touchpad mode not turned off")
        last = threading.Thread(target=reader.receivers.close, name="ricevitori-chiudi", daemon=True)
        last.start()
        last.join(1.0)  # usually it is already done by close(); anyway we do not hang here
        reader_present(before)


def _watch_secure_desktop(reader: "Reader") -> None:
    """The user's reader, installed for all users with the Windows prompts reading on: it hands the braille bar over
    while the secure desktop is in front (Reader._secure_desktop). A failure here is logged and never stops Grillo."""
    try:
        from . import ease_of_access, input_desktop, install_mode

        if (install_mode.all_users() and read("reader.secure_desktop")
                and ease_of_access.registered(settings.ROOT)):
            def give_back() -> None:   # the watch died: a bar handed over must not stay dead
                reader._q.put(("desktop_protetto", False))   # after any "on" already queued: same order

            input_desktop.DesktopWatch(lambda on: reader._q.put(("desktop_protetto", on)), on_end=give_back).start()
    except Exception:
        log.exception("The watch of the secure desktop did not start")


def main_secure() -> int:
    """The reduced reader of the copy on the secure desktop (secure_desktop.run, secure_mode already active). Its
    own mutex (secure_desktop.take_mutex): the user's Grillo, in the same session, holds Local\\GrilloLettore. No reader_present, receivers,
    touchpad or greeting: as soon as it is ready, the prompt and its focus (_secure_start); then it waits for the
    secure desktop to go away (or MAX_LIFE). Returns the exit code."""
    from . import input_desktop, secure_desktop

    if secure_desktop.take_mutex():   # Local\GrilloProtetto, open to SYSTEM only
        secure_desktop.log.info("Another copy is already running")
        return 0

    def still_secure() -> bool:
        return input_desktop.input_desktop_name() == input_desktop.WINLOGON

    reader = Reader(secure=True)
    ready, end = False, time.monotonic() + 15
    while not reader.closed.is_set() and time.monotonic() < end and still_secure():
        if reader.ready_flag(0.2):
            ready = True
            break
    if ready:
        secure_desktop.log.info("Ready in %.2f s", time.monotonic() - secure_desktop.started_at)
    else:
        secure_desktop.log.warning("Not ready after %.2f s", time.monotonic() - secure_desktop.started_at)
    reader._q.put(("protetto_inizio",))
    reason = secure_desktop.until_done(reader.closed, still_secure, lambda: _secure_close(reader))
    secure_desktop.log.info("End: %s", reason)
    return secure_desktop.EXIT_FAILED if reason == "errore" else 0


def _secure_close(reader: Reader) -> None:
    """The end of the copy on the secure desktop: the bar left at once to the user's Grillo, the voice silent, no
    "Reader closed" (the user is back on his desktop). The process ends right after (secure_desktop._end), so a bar
    that does not close within a second is not waited for."""
    reader.closing.set()
    reader.voice.silence()
    if reader.bars:
        leaving = threading.Thread(target=reader.bars.stop, name="barra-lascia", daemon=True)
        leaving.start()
        leaving.join(1.0)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    main()
