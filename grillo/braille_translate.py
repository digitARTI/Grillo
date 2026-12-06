# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Dal testo alle celle braille: liblouis se c'è, altrimenti la tabella a 8 punti in Python.

Un traduttore è una funzione testo -> (celle, da_testo, a_testo), come vuole braille.Braille: le celle
sono numeri (punto 1 = bit 0 ... punto 8 = bit 7), da_testo[i] è la cella del carattere i, a_testo[j]
il carattere della cella j.

liblouis (LGPL-2.1-or-later) sta in nativo\\liblouis: la DLL e solo le tabelle italiane e inglesi con
quello che includono. Arriva con l'installatore e non con gli aggiornamenti del solo codice (aggiorna.py rifiuta
le DLL): per questo c'è la tabella di riserva (braille_table.py, generata da quella a 8 punti di
liblouis), che fa un carattere, una cella.

liblouis non regge chiamate da più thread: si traduce solo dal thread del lettore.
"""

import ctypes
import logging
import re
import sys
from pathlib import Path

from .braille_table import DOTS

log = logging.getLogger("grillo.barra")

FOLDER = Path(__file__).resolve().parents[1] / "nativo" / "liblouis"
TABLES = {"it-it-comp6": "it-it-comp6.utb", "it-it-comp8": "it-it-comp8.utb",
           "en-ueb-g1": "en-ueb-g1.ctb", "en-us-comp8": "en-us-comp8.ctb"}
FALLBACK = "grillo8"
UNKNOWN = DOTS.get("?", 0x22)
_DOTS_IO, _LOU_DOTS = 4, 0x8000
_NO_UNDEFINED = 128
# Nel braille italiano a 6 punti «à» e «[» hanno la stessa cella (1-2-3-5-6), «ì» e «/» anche (3-4), e liblouis
# tornando indietro sceglie il simbolo. Dopo una lettera, nella stessa parola, è la lettera accentata («città»,
# «lunedì»); all'inizio di una parola resta il simbolo.
_ACCENTED_6 = {"[": "\u00e0", "/": "\u00ec"}
_AFTER_LETTER = re.compile(r"(?<=[^\W\d_])[\[/]")   # noUndefined: una cella sconosciuta non diventa «\\456/» nel testo


def table_8_dots(text: str) -> tuple[list[int], list[int], list[int]]:
    """La tabella di riserva: un carattere, una cella. I caratteri braille (U+2800-28FF) passano così come
    sono; quelli che la tabella non ha diventano un punto interrogativo."""
    cells = []
    for c in text:
        o = ord(c)
        cells.append(o - 0x2800 if 0x2800 <= o <= 0x28FF else DOTS.get(c, UNKNOWN))
    positions = list(range(len(text)))
    return cells, positions, positions[:]


def _reversed() -> dict[int, str]:
    """Dai punti al carattere, per la tabella di riserva: dove più caratteri hanno gli stessi punti vale prima
    quello ASCII stampabile, poi le lettere e cifre, poi il codice più basso."""
    out: dict[int, str] = {}
    for c, p in sorted(DOTS.items(), key=lambda kv: (not (" " <= kv[0] <= "~"), not kv[0].isalnum(), ord(kv[0]))):
        out.setdefault(p, c)
    return out


_BACKWARD = _reversed()


def back_8_dots(cells: list[int]) -> str:
    """Dalle celle al testo con la tabella di riserva: una cella, un carattere. Una cella che la tabella non
    ha diventa il carattere braille Unicode con quei punti, come fa liblouis con braille-patterns."""
    return "".join(_BACKWARD.get(c & 0xFF) or chr(0x2800 + (c & 0xFF)) for c in cells)


table_8_dots.back = back_8_dots


class Louis:
    """liblouis con una tabella. ctypes sulla DLL: niente modulo louis, che non ha un pacchetto pip."""

    def __init__(self, table: str, folder: Path = FOLDER):
        self._dll = ctypes.CDLL(str(folder / "liblouis.dll"))
        self._dll.lou_version.restype = ctypes.c_char_p
        self._dll.lou_charSize.restype = ctypes.c_int
        self.version = self._dll.lou_version().decode("ascii", "replace")
        size = self._dll.lou_charSize()
        self._wchar = {2: ctypes.c_uint16, 4: ctypes.c_uint32}[size]
        # Percorso assoluto: LOUIS_TABLEPATH messo da Python non arriva a una DLL di MinGW (altro runtime C).
        self.six_dots = table == "it-it-comp6"
        self.table = str(folder / "tables" / TABLES[table]).encode("mbcs" if sys.platform == "win32" else "utf-8")
        self._dll.lou_getTable.restype = ctypes.c_void_p
        if not self._dll.lou_getTable(self.table):
            raise OSError(f"liblouis cannot load table {TABLES[table]}")
        log.info("liblouis %s con %s", self.version, TABLES[table])

    def __call__(self, text: str) -> tuple[list[int], list[int], list[int]]:
        if not text:
            return [], [], []
        if self._wchar is ctypes.c_uint16:
            # Una DLL a 16 bit conta i caratteri fuori dal piano base come due: si sostituiscono, così le
            # posizioni restano quelle della stringa Python.
            text = "".join(c if ord(c) < 0x10000 else "?" for c in text)
        n = len(text)
        intake = (self._wchar * n)(*map(ord, text))
        space = n * 4 + 16
        output = (self._wchar * space)()
        from_text = (ctypes.c_int * n)()
        to_text = (ctypes.c_int * space)()
        lin, lout = ctypes.c_int(n), ctypes.c_int(space)
        ok = self._dll.lou_translate(self.table, intake, ctypes.byref(lin), output, ctypes.byref(lout), None,
                                     None, from_text, to_text, None, _DOTS_IO)
        if not ok:
            raise OSError("lou_translate failed")
        m = lout.value
        cells = [output[j] & 0xFF if output[j] & _LOU_DOTS else UNKNOWN for j in range(m)]
        return cells, [min(from_text[i], max(0, m - 1)) for i in range(n)], [to_text[j] for j in range(m)]

    def back(self, cells: list[int]) -> str:
        """Dalle celle scritte sulla tastiera della barra al testo (lou_backTranslateString)."""
        if not cells:
            return ""
        n = len(cells)
        intake = (self._wchar * n)(*[_LOU_DOTS | (c & 0xFF) for c in cells])
        space = n * 8 + 16
        output = (self._wchar * space)()
        lin, lout = ctypes.c_int(n), ctypes.c_int(space)
        ok = self._dll.lou_backTranslateString(self.table, intake, ctypes.byref(lin), output, ctypes.byref(lout),
                                               None, None, _DOTS_IO | _NO_UNDEFINED)
        if not ok:
            raise OSError("lou_backTranslateString failed")
        text = "".join(map(chr, output[:lout.value]))
        return _AFTER_LETTER.sub(lambda m: _ACCENTED_6[m.group()], text) if self.six_dots else text


def table_name(name: str) -> str:
    """La tabella scelta nelle impostazioni; «» (la predefinita) è quella della lingua di Grillo."""
    from .languages import profile

    return name or profile().braille_table


def choose(name: str, folder: Path = FOLDER):
    """(traduttore, descrizione) per la tabella scelta nelle impostazioni («»: quella della lingua). Se
    liblouis non c'è o non parte, la tabella di riserva, e lo si scrive nel diario."""
    name = table_name(name)
    if name in TABLES:
        try:
            return Louis(name, folder), f"liblouis, {TABLES[name]}"
        except Exception as e:
            log.warning("liblouis non disponibile (%s): uso la tabella a 8 punti di riserva", e)
    return table_8_dots, "tabella a 8 punti di riserva"
