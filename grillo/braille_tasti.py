# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""I tasti della barra braille: che cosa fa ogni combinazione, e la scrittura dalla tastiera braille.

Una combinazione (braille_hid.Gesto) si scrive come i nomi dei tasti in ordine alfabetico uniti da «+»,
per esempio «punto1+spazio», «avanti», «joystick_centro». I tasti di instradamento non stanno nella mappa:
li gestisce il lettore (cursore, avvisi, modalità studio).

Le azioni:
- «barra:avanti», «barra:indietro»: scorrono la barra; «barra:studio» accende e spegne la modalità studio;
- «tasti:<combinazione>»: tasti mandati all'applicazione, come «tasti:maiusc+tab», «tasti:alt+tab»;
- «comando:<nome>»: un comando di Grillo, con il nome del metodo che si vede in comandi.py (per esempio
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

PUNTI = tuple(f"punto{i}" for i in range(1, 9))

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

AZIONI_BARRA = {"avanti", "indietro", "studio"}

# I tasti per nome, con il codice virtuale e se sono «estesi» (frecce, Inizio, Fine...: servono a Windows
# per non confonderli con quelli del tastierino).
TASTI = {"maiusc": (0x10, False), "ctrl": (0x11, False), "alt": (0x12, False), "win": (0x5B, True),
         "tab": (0x09, False), "invio": (0x0D, False), "esc": (0x1B, False), "backspace": (0x08, False),
         "spazio": (0x20, False), "canc": (0x2E, True), "ins": (0x2D, True), "inizio": (0x24, True),
         "fine": (0x23, True), "pagsu": (0x21, True), "paggiu": (0x22, True), "su": (0x26, True),
         "giu": (0x28, True), "sinistra": (0x25, True), "destra": (0x27, True), "applicazioni": (0x5D, True),
         **{f"f{i}": (0x6F + i, False) for i in range(1, 13)},
         **{c: (ord(c.upper()), False) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}


def chiave(tasti) -> str:
    return "+".join(sorted(tasti))


def solo_punti(tasti) -> bool:
    return bool(tasti) and all(t in PUNTI for t in tasti)


def punti(tasti) -> int:
    """I punti di una combinazione di soli punti, come cella (punto 1 = bit 0)."""
    return sum(1 << (int(t[5:]) - 1) for t in tasti if t in PUNTI)


def combinazione(testo: str) -> list[tuple[int, bool]] | None:
    """«maiusc+tab» -> [(codice, esteso), ...]; None se un tasto non si conosce."""
    nomi = [n.strip().lower() for n in testo.split("+") if n.strip()]
    if not nomi or any(n not in TASTI for n in nomi):
        return None
    return [TASTI[n] for n in nomi]


def valida(azione, comandi: set[str]) -> str | None:
    """Perché un'azione non va (None se va)."""
    if not isinstance(azione, str) or ":" not in azione:
        return "un'azione si scrive «barra:…», «tasti:…» o «comando:…»"
    tipo, cosa = azione.split(":", 1)
    if tipo == "barra":
        return None if cosa in AZIONI_BARRA else f"«{cosa}» non è un'azione della barra ({', '.join(sorted(AZIONI_BARRA))})"
    if tipo == "tasti":
        return None if combinazione(cosa) else f"tasti sconosciuti in «{cosa}»"
    if tipo == "comando":
        return None if cosa in comandi else f"«{cosa}» non è un comando di Grillo"
    return f"tipo di azione sconosciuto «{tipo}»"


def mappa(f: Path | None, comandi: set[str], base: dict[str, str] = BASE) -> dict[str, str]:
    """La mappa di base con le scelte dell'utente (braille_tasti.json). Quello che non va si scarta con una
    riga nel diario della barra; il resto vale."""
    out = {k: v for k, v in base.items() if v.split(":", 1)[0] != "comando" or v.split(":", 1)[1] in comandi}
    if f is None or not f.exists():
        return out
    try:
        dati = json.loads(f.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        log.warning("%s illeggibile (%s): uso i tasti di base della barra", f.name, e)
        return out
    if not isinstance(dati, dict):
        log.warning("%s: deve essere un dizionario {combinazione: azione}", f.name)
        return out
    for gesto, azione in dati.items():
        k = chiave(str(gesto).split("+"))
        if azione is None:
            out.pop(k, None)
            continue
        perche = valida(azione, comandi)
        if perche:
            log.warning("%s, «%s»: %s", f.name, gesto, perche)
        else:
            out[k] = azione
    log.info("Tasti della barra da %s", f)
    return out


class Scrittura:
    """La parola che si sta scrivendo dalla tastiera braille. Le celle si traducono tutte insieme a ogni cella
    nuova (un segno di maiuscola o di numero cambia la cella dopo): fra quello che si è già mandato e il testo
    nuovo, si cancella quello che è cambiato e si scrive il resto. Lo spazio chiude la parola."""

    def __init__(self, indietro: Callable[[list[int]], str]):
        self.indietro = indietro
        self.celle: list[int] = []
        self.inviato = ""

    def _rifai(self) -> tuple[int, str]:
        nuovo = self.indietro(self.celle) if self.celle else ""
        comune = 0
        while comune < min(len(nuovo), len(self.inviato)) and nuovo[comune] == self.inviato[comune]:
            comune += 1
        cancella, scrivi = len(self.inviato) - comune, nuovo[comune:]
        self.inviato = nuovo
        return cancella, scrivi

    def cella(self, punti: int) -> tuple[int, str]:
        """(quanti caratteri cancellare, testo da scrivere)."""
        self.celle.append(punti)
        return self._rifai()

    def cancella(self) -> tuple[int, str]:
        """Punto 7: toglie l'ultima cella della parola; fuori da una parola cancella un carattere."""
        if not self.celle:
            return 1, ""
        self.celle.pop()
        return self._rifai()

    def fine(self) -> None:
        """La parola è finita (spazio, Invio, un altro tasto, il focus che si sposta)."""
        self.celle, self.inviato = [], ""


# --- Windows: mandare tasti e testo all'applicazione -----------------------------------------

_SU, _ESTESO, _UNICODE = 0x0002, 0x0001, 0x0004


def _invia(eventi: list[tuple[int, int, int]]) -> bool:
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

    arr = (INPUT * len(eventi))()
    for i, (vk, scan, flag) in enumerate(eventi):
        arr[i].type = 1   # INPUT_KEYBOARD
        arr[i].u.ki = KEYBDINPUT(vk, scan, flag, 0, 0)
    return ctypes.windll.user32.SendInput(len(eventi), arr, ctypes.sizeof(INPUT)) == len(eventi)


def premi(testo: str) -> bool:
    """Una combinazione come «maiusc+tab» all'applicazione. False se un tasto non si conosce."""
    import ctypes

    codici = combinazione(testo)
    if codici is None:
        return False
    mappa_scan = ctypes.windll.user32.MapVirtualKeyW
    giu = [(vk, mappa_scan(vk, 0) & 0xFF, _ESTESO if est else 0) for vk, est in codici]
    su = [(vk, sc, f | _SU) for vk, sc, f in reversed(giu)]
    return _invia(giu + su)


def scrivi(testo: str, cancella: int = 0) -> bool:
    """Cancella quanti caratteri servono (Backspace) e scrive il testo con caratteri Unicode, come una
    tastiera che non dipende dalla lingua di Windows. False se Windows non l'ha accettato (una finestra
    aperta come amministratore non accetta tasti da un programma che non lo è)."""
    eventi = [(0x08, 0x0E, 0), (0x08, 0x0E, _SU)] * cancella
    for ch in testo:
        if ch == "\n":
            eventi += [(0x0D, 0x1C, 0), (0x0D, 0x1C, _SU)]
            continue
        code = ord(ch)
        unita = [code] if code < 0x10000 else [0xD800 + ((code - 0x10000) >> 10), 0xDC00 + ((code - 0x10000) & 0x3FF)]
        for u in unita:
            eventi += [(0, u, _UNICODE), (0, u, _UNICODE | _SU)]
    return _invia(eventi) if eventi else True
