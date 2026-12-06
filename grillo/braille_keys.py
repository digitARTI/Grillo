# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""I tasti della barra braille: che cosa fa ogni combinazione, e la scrittura dalla tastiera braille.

Una combinazione (braille_hid.Gesto) si scrive come i nomi dei tasti in ordine alfabetico uniti da «+»,
per esempio «punto1+spazio», «avanti», «joystick_centro». I tasti di instradamento non stanno nella mappa:
li gestisce il lettore (cursore, avvisi, modalità studio).

Le azioni:
- «barra:avanti», «barra:indietro»: scorrono la barra; «barra:studio» accende e spegne la modalità studio;
- «tasti:<combinazione>»: tasti mandati all'applicazione, come «tasti:maiusc+tab», «tasti:alt+tab»;
- «comando:<nome>»: un comando di Grillo, con il nome del metodo che si vede in commands.py (per esempio
  «comando:leggi_focus», «comando:leggi_titolo»).

La mappa di base segue quella di NVDA per le barre HID; braille_tasti.json, accanto alle impostazioni, la
cambia: {"combinazione": "azione"} aggiunge o sostituisce, {"combinazione": null} toglie.

Le combinazioni di soli punti che non sono nella mappa si scrivono (Scrittura): la tastiera braille della
barra scrive come la tastiera del PC. Spazio da solo è lo spazio, punto 7 da solo cancella, punto 8 da
solo è Invio (come in NVDA).
"""

import json
import logging
from pathlib import Path
from typing import Callable

log = logging.getLogger("grillo.barra")

DOTS = tuple(f"punto{i}" for i in range(1, 9))

BASE: dict[str, str] = {
    "avanti": "barra:avanti", "indietro": "barra:indietro",
    "joystick_su": "tasti:su", "dpad_su": "tasti:su", "bilanciere_su": "tasti:su",
    "joystick_giu": "tasti:giu", "dpad_giu": "tasti:giu", "bilanciere_giu": "tasti:giu",
    "joystick_sinistra": "tasti:sinistra", "dpad_sinistra": "tasti:sinistra",
    "joystick_destra": "tasti:destra", "dpad_destra": "tasti:destra",
    "joystick_centro": "tasti:invio", "dpad_centro": "tasti:invio", "bilanciere_premuto": "tasti:invio",
    # Come la mappa HID di NVDA (hidBrailleStandard.py).
    "punto1+spazio": "tasti:su", "punto4+spazio": "tasti:giu",
    "punto3+spazio": "tasti:sinistra", "punto6+spazio": "tasti:destra",
    "punto1+punto3+spazio": "tasti:maiusc+tab", "punto4+punto6+spazio": "tasti:tab",
    "punto1+punto3+punto4+spazio": "tasti:alt", "punto1+punto5+spazio": "tasti:esc",
    "punto3+punto4+spazio": "tasti:win", "punto1+punto4+punto5+spazio": "tasti:win+d",
    "punto2+punto3+punto4+punto5+spazio": "tasti:alt+tab",
    "punto1+punto2+punto3+punto4+punto5+punto6+spazio": "comando:leggi_da_qui",
    "punto1+punto3+punto4+punto5+spazio": "comando:menu",
    "punto7": "tasti:backspace", "punto8": "tasti:invio",
    # I tasti che arrivano da BRLTTY (braille_brlapi.py) con il loro nome.
    "tasto_tab": "tasti:tab", "tasto_backspace": "tasti:backspace", "tasto_esc": "tasti:esc",
    "tasto_inizio": "tasti:inizio", "tasto_fine": "tasti:fine", "tasto_canc": "tasti:canc",
    # Di Grillo: s come studio.
    "punto2+punto3+punto4+spazio": "barra:studio",
}

BAR_ACTIONS = {"avanti", "indietro", "studio"}

# I tasti per nome, con il codice virtuale e se sono «estesi» (frecce, Inizio, Fine...: servono a Windows
# per non confonderli con quelli del tastierino).
KEYS = {"maiusc": (0x10, False), "ctrl": (0x11, False), "alt": (0x12, False), "win": (0x5B, True),
         "tab": (0x09, False), "invio": (0x0D, False), "esc": (0x1B, False), "backspace": (0x08, False),
         "spazio": (0x20, False), "canc": (0x2E, True), "ins": (0x2D, True), "inizio": (0x24, True),
         "fine": (0x23, True), "pagsu": (0x21, True), "paggiu": (0x22, True), "su": (0x26, True),
         "giu": (0x28, True), "sinistra": (0x25, True), "destra": (0x27, True), "applicazioni": (0x5D, True),
         **{f"f{i}": (0x6F + i, False) for i in range(1, 13)},
         **{c: (ord(c.upper()), False) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}


def key(keys) -> str:
    return "+".join(sorted(keys))


def only_dots(keys) -> bool:
    return bool(keys) and all(t in DOTS for t in keys)


def dots(keys) -> int:
    """I punti di una combinazione di soli punti, come cella (punto 1 = bit 0)."""
    return sum(1 << (int(t[5:]) - 1) for t in keys if t in DOTS)


def combination(text: str) -> list[tuple[int, bool]] | None:
    """«maiusc+tab» -> [(codice, esteso), ...]; None se un tasto non si conosce."""
    names = [n.strip().lower() for n in text.split("+") if n.strip()]
    if not names or any(n not in KEYS for n in names):
        return None
    return [KEYS[n] for n in names]


def validate(action, commands: set[str]) -> str | None:
    """Perché un'azione non va (None se va)."""
    if not isinstance(action, str) or ":" not in action:
        return "an action is written \"barra:...\", \"tasti:...\" or \"comando:...\""
    kind, what = action.split(":", 1)
    if kind == "barra":
        return None if what in BAR_ACTIONS else f"\"{what}\" is not a display action ({', '.join(sorted(BAR_ACTIONS))})"
    if kind == "tasti":
        return None if combination(what) else f"unknown keys in \"{what}\""
    if kind == "comando":
        return None if what in commands else f"\"{what}\" is not a Grillo command"
    return f"unknown action type \"{kind}\""


def key_map(f: Path | None, commands: set[str], base: dict[str, str] = BASE) -> dict[str, str]:
    """La mappa di base con le scelte dell'utente (braille_tasti.json). Quello che non va si scarta con una
    riga nel diario della barra; il resto vale."""
    out = {k: v for k, v in base.items() if v.split(":", 1)[0] != "comando" or v.split(":", 1)[1] in commands}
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
            out[k] = action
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
