# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""I tasti della barra braille: che cosa fa ogni combinazione, e la scrittura dalla tastiera braille.

Una combinazione (braille_hid.Gesto) si scrive come i nomi dei tasti in ordine alfabetico uniti da «+»,
per esempio «dot1+space», «forward», «joystick_center» (valgono anche i nomi italiani della 0.1.x,
«punto1+spazio», «avanti»: vedi gesture_name()). I tasti di instradamento non stanno nella mappa:
li gestisce il lettore (cursore, avvisi, modalità studio).

Le azioni:
- «display:forward», «display:back»: scorrono la barra; «display:study» accende e spegne la modalità studio;
- «keys:<combinazione>»: tasti mandati all'applicazione, come «keys:shift+tab», «keys:alt+tab»;
- «command:<nome>»: un comando di Grillo, con il nome del metodo che si vede in commands.py (per esempio
  «command:read_focus», «command:read_title»).
I nomi della 0.1.x («barra:avanti», «tasti:maiusc+tab», «comando:leggi_focus») valgono ancora.

La mappa di base segue quella di NVDA per le barre HID; braille_keys.json (o braille_tasti.json, il nome della
0.1.x, se braille_keys.json non c'è), accanto alle impostazioni, la cambia:
{"combinazione": "azione"} aggiunge o sostituisce, {"combinazione": null} toglie.

Le combinazioni di soli punti che non sono nella mappa si scrivono (Scrittura): la tastiera braille della
barra scrive come la tastiera del PC. Spazio da solo è lo spazio, punto 7 da solo cancella, punto 8 da
solo è Invio (come in NVDA).
"""

import json
import logging
import re
from pathlib import Path
from typing import Callable

from . import migrate

log = logging.getLogger("grillo.barra")

# Gesture, key and action names are English. The Italian names of Grillo 0.1.x («punto1+spazio»,
# «tasti:maiusc+tab», «barra:avanti», «comando:leggi_focus») are accepted forever in braille_keys.json and
# braille_tasti.json, written by hand (docs/compat-contracts.md, 9.6 and decision 4). The drivers still
# name some keys in Italian: gesture_name() turns them into the English names before anything compares them.
_WORDS = {"spazio": "space", "sinistro": "left", "destro": "right", "sinistra": "left", "destra": "right",
          "su": "up", "giu": "down", "centro": "center", "avanti": "forward", "indietro": "back",
          "bilanciere": "rocker", "premuto": "pressed", "tasto": "key", "inizio": "home", "fine": "end",
          "canc": "delete"}
# Key names in «keys:...» actions.
_KEY_WORDS = {"maiusc": "shift", "invio": "enter", "spazio": "space", "canc": "delete", "ins": "insert",
              "inizio": "home", "fine": "end", "pagsu": "pageup", "paggiu": "pagedown", "su": "up", "giu": "down",
              "sinistra": "left", "destra": "right", "applicazioni": "applications"}
_KINDS = {"barra": "display", "tasti": "keys", "comando": "command"}
_DISPLAY_WORDS = {"avanti": "forward", "indietro": "back", "studio": "study"}


def gesture_name(name: str) -> str:
    """The English name of one key of a gesture, whether it is written in English or in Italian."""
    name = name.strip()
    if name.startswith("carattere:"):
        return "char:" + name[len("carattere:"):]
    if name.startswith("char:"):
        return name
    if m := re.fullmatch(r"punto(\d)", name):
        return f"dot{m.group(1)}"
    if m := re.fullmatch(r"instradamento(\d+)_(\d+)", name):
        return f"routing{m.group(1)}_{m.group(2)}"
    return "_".join(_WORDS.get(w, w) for w in name.split("_"))


def gesture_names(keys) -> frozenset[str]:
    return frozenset(gesture_name(k) for k in keys)


def action_name(action):
    """An action with the English names (kind, display action, key names, command id); anything that is
    not an action string is returned as it is, for validate() to refuse."""
    if not isinstance(action, str) or ":" not in action:
        return action
    kind, what = action.split(":", 1)
    kind = _KINDS.get(kind, kind)
    if kind == "display":
        what = _DISPLAY_WORDS.get(what, what)
    elif kind == "keys":
        what = "+".join(_KEY_WORDS.get(n.strip().lower(), n.strip().lower()) for n in what.split("+"))
    elif kind == "command":
        what = migrate.command_id(what)
    return f"{kind}:{what}"


DOTS = tuple(f"dot{i}" for i in range(1, 9))

BASE: dict[str, str] = {
    "forward": "display:forward", "back": "display:back",
    "joystick_up": "keys:up", "dpad_up": "keys:up", "rocker_up": "keys:up",
    "joystick_down": "keys:down", "dpad_down": "keys:down", "rocker_down": "keys:down",
    "joystick_left": "keys:left", "dpad_left": "keys:left",
    "joystick_right": "keys:right", "dpad_right": "keys:right",
    "joystick_center": "keys:enter", "dpad_center": "keys:enter", "rocker_pressed": "keys:enter",
    # Come la mappa HID di NVDA (hidBrailleStandard.py).
    "dot1+space": "keys:up", "dot4+space": "keys:down",
    "dot3+space": "keys:left", "dot6+space": "keys:right",
    "dot1+dot3+space": "keys:shift+tab", "dot4+dot6+space": "keys:tab",
    "dot1+dot3+dot4+space": "keys:alt", "dot1+dot5+space": "keys:esc",
    "dot3+dot4+space": "keys:win", "dot1+dot4+dot5+space": "keys:win+d",
    "dot2+dot3+dot4+dot5+space": "keys:alt+tab",
    "dot1+dot2+dot3+dot4+dot5+dot6+space": "command:read_from_here",
    "dot1+dot3+dot4+dot5+space": "command:menu",
    "dot7": "keys:backspace", "dot8": "keys:enter",
    # I tasti che arrivano da BRLTTY (braille_brlapi.py) con il loro nome.
    "key_tab": "keys:tab", "key_backspace": "keys:backspace", "key_esc": "keys:esc",
    "key_home": "keys:home", "key_end": "keys:end", "key_delete": "keys:delete",
    # Di Grillo: s come studio (study).
    "dot2+dot3+dot4+space": "display:study",
}

BAR_ACTIONS = {"forward", "back", "study"}

# I tasti per nome, con il codice virtuale e se sono «estesi» (frecce, Inizio, Fine...: servono a Windows
# per non confonderli con quelli del tastierino).
KEYS = {"shift": (0x10, False), "ctrl": (0x11, False), "alt": (0x12, False), "win": (0x5B, True),
        "tab": (0x09, False), "enter": (0x0D, False), "esc": (0x1B, False), "backspace": (0x08, False),
        "space": (0x20, False), "delete": (0x2E, True), "insert": (0x2D, True), "home": (0x24, True),
        "end": (0x23, True), "pageup": (0x21, True), "pagedown": (0x22, True), "up": (0x26, True),
        "down": (0x28, True), "left": (0x25, True), "right": (0x27, True), "applications": (0x5D, True),
        **{f"f{i}": (0x6F + i, False) for i in range(1, 13)},
        **{c: (ord(c.upper()), False) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}


def key(keys) -> str:
    """A gesture as a map key: the English names in alphabetical order, joined by «+»."""
    return "+".join(sorted(gesture_name(k) for k in keys))


def only_dots(keys) -> bool:
    return bool(keys) and all(gesture_name(t) in DOTS for t in keys)


def dots(keys) -> int:
    """I punti di una combinazione di soli punti, come cella (punto 1 = bit 0)."""
    return sum(1 << (int(n[3:]) - 1) for n in map(gesture_name, keys) if n in DOTS)


def combination(text: str) -> list[tuple[int, bool]] | None:
    """«shift+tab» (or «maiusc+tab») -> [(codice, esteso), ...]; None se un tasto non si conosce."""
    names = [n.strip().lower() for n in text.split("+") if n.strip()]
    names = [_KEY_WORDS.get(n, n) for n in names]
    if not names or any(n not in KEYS for n in names):
        return None
    return [KEYS[n] for n in names]


def validate(action, commands: set[str]) -> str | None:
    """Perché un'azione non va (None se va)."""
    action = action_name(action)
    if not isinstance(action, str) or ":" not in action:
        return "an action is written \"display:...\", \"keys:...\" or \"command:...\""
    kind, what = action.split(":", 1)
    if kind == "display":
        return None if what in BAR_ACTIONS else f"\"{what}\" is not a display action ({', '.join(sorted(BAR_ACTIONS))})"
    if kind == "keys":
        return None if combination(what) else f"unknown keys in \"{what}\""
    if kind == "command":
        return None if what in commands else f"\"{what}\" is not a Grillo command"
    return f"unknown action type \"{kind}\""


def key_map(f: Path | None, commands: set[str], base: dict[str, str] = BASE) -> dict[str, str]:
    """La mappa di base con le scelte dell'utente (braille_keys.json, o braille_tasti.json della 0.1.x).
    Quello che non va si scarta con una riga nel diario della barra; il resto vale. Combinazioni e azioni
    si tengono con i nomi inglesi."""
    out = {key(k.split("+")): action_name(v) for k, v in base.items()}
    out = {k: v for k, v in out.items() if v.split(":", 1)[0] != "command" or v.split(":", 1)[1] in commands}
    if f is None or not f.exists():
        return out
    try:
        data = json.loads(f.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        log.warning("%s unreadable (%s): using the default display keys", f.name, e)
        return out
    if not isinstance(data, dict):
        log.warning("%s: must be a dictionary {combination: action}", f.name)
        return out
    for gesture, action in data.items():
        k = key(str(gesture).split("+"))
        if action is None:
            out.pop(k, None)
            continue
        why = validate(action, commands)
        if why:
            log.warning("%s, \"%s\": %s", f.name, gesture, why)
        else:
            out[k] = action_name(action)
    log.info("Display keys from %s", f)
    return out


class Writing:
    """La parola che si sta scrivendo dalla tastiera braille. Le celle si traducono tutte insieme a ogni cella
    nuova (un segno di maiuscola o di numero cambia la cella dopo): fra quello che si è già mandato e il testo
    nuovo, si cancella quello che è cambiato e si scrive il resto. Lo spazio chiude la parola."""

    def __init__(self, back: Callable[[list[int]], str]):
        self.back = back
        self.cells: list[int] = []
        self.sent = ""

    def _redo(self) -> tuple[int, str]:
        new = self.back(self.cells) if self.cells else ""
        common = 0
        while common < min(len(new), len(self.sent)) and new[common] == self.sent[common]:
            common += 1
        delete, write = len(self.sent) - common, new[common:]
        self.sent = new
        return delete, write

    def cell(self, dots: int) -> tuple[int, str]:
        """(quanti caratteri cancellare, testo da scrivere)."""
        self.cells.append(dots)
        return self._redo()

    def delete(self) -> tuple[int, str]:
        """Punto 7: toglie l'ultima cella della parola; fuori da una parola cancella un carattere."""
        if not self.cells:
            return 1, ""
        self.cells.pop()
        return self._redo()

    def end(self) -> None:
        """La parola è finita (spazio, Invio, un altro tasto, il focus che si sposta)."""
        self.cells, self.sent = [], ""


# --- Windows: mandare tasti e testo all'applicazione -----------------------------------------

_UP, _EXTENDED, _UNICODE = 0x0002, 0x0001, 0x0004


def _send_input(events: list[tuple[int, int, int]]) -> bool:
    """eventi: (codice virtuale, scansione, flag), con SendInput in un colpo solo."""
    import ctypes
    from ctypes import wintypes

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("_spazio", ctypes.c_byte * 32)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    arr = (INPUT * len(events))()
    for i, (vk, scan, flag) in enumerate(events):
        arr[i].type = 1   # INPUT_KEYBOARD
        arr[i].u.ki = KEYBDINPUT(vk, scan, flag, 0, 0)
    return ctypes.windll.user32.SendInput(len(events), arr, ctypes.sizeof(INPUT)) == len(events)


def press(text: str) -> bool:
    """Una combinazione come «maiusc+tab» all'applicazione. False se un tasto non si conosce."""
    import ctypes

    codes = combination(text)
    if codes is None:
        return False
    map_scan = ctypes.windll.user32.MapVirtualKeyW
    down = [(vk, map_scan(vk, 0) & 0xFF, _EXTENDED if extension else 0) for vk, extension in codes]
    up = [(vk, sc, f | _UP) for vk, sc, f in reversed(down)]
    return _send_input(down + up)


def write(text: str, delete: int = 0) -> bool:
    """Cancella quanti caratteri servono (Backspace) e scrive il testo con caratteri Unicode, come una
    tastiera che non dipende dalla lingua di Windows. False se Windows non l'ha accettato (una finestra
    aperta come amministratore non accetta tasti da un programma che non lo è)."""
    events = [(0x08, 0x0E, 0), (0x08, 0x0E, _UP)] * delete
    for ch in text:
        if ch == "\n":
            events += [(0x0D, 0x1C, 0), (0x0D, 0x1C, _UP)]
            continue
        code = ord(ch)
        unit = [code] if code < 0x10000 else [0xD800 + ((code - 0x10000) >> 10), 0xDC00 + ((code - 0x10000) & 0x3FF)]
        for u in unit:
            events += [(0, u, _UNICODE), (0, u, _UNICODE | _UP)]
    return _send_input(events) if events else True
