# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Dal testo alle celle braille: liblouis se c'è, altrimenti la tabella a 8 punti in Python.

Un traduttore è una funzione testo -> (celle, da_testo, a_testo), come vuole braille.Braille: le celle
sono numeri (punto 1 = bit 0 ... punto 8 = bit 7), da_testo[i] è la cella del carattere i, a_testo[j]
il carattere della cella j.

liblouis (LGPL-2.1-or-later) sta in nativo\\liblouis: la DLL e solo le tabelle italiane e inglesi con
quello che includono. Arriva con l'installatore e non con gli aggiornamenti del solo codice (aggiorna.py rifiuta
le DLL): per questo c'è la tabella di riserva (braille_tabella.py, generata da quella a 8 punti di
liblouis), che fa un carattere, una cella.

liblouis non regge chiamate da più thread: si traduce solo dal thread del lettore.
"""

import ctypes
import logging
import re
import sys
from pathlib import Path

from .braille_tabella import PUNTI

log = logging.getLogger("grillo.barra")

CARTELLA = Path(__file__).resolve().parents[1] / "nativo" / "liblouis"
TABELLE = {"it-it-comp6": "it-it-comp6.utb", "it-it-comp8": "it-it-comp8.utb",
           "en-ueb-g1": "en-ueb-g1.ctb", "en-us-comp8": "en-us-comp8.ctb"}
RISERVA = "grillo8"
SCONOSCIUTO = PUNTI.get("?", 0x22)
_DOTS_IO, _LOU_DOTS = 4, 0x8000
_NO_UNDEFINED = 128
# Nel braille italiano a 6 punti «à» e «[» hanno la stessa cella (1-2-3-5-6), «ì» e «/» anche (3-4), e liblouis
# tornando indietro sceglie il simbolo. Dopo una lettera, nella stessa parola, è la lettera accentata («città»,
# «lunedì»); all'inizio di una parola resta il simbolo.
_ACCENTATE_6 = {"[": "\u00e0", "/": "\u00ec"}
_DOPO_LETTERA = re.compile(r"(?<=[^\W\d_])[\[/]")   # noUndefined: una cella sconosciuta non diventa «\\456/» nel testo


def tabella_8_punti(testo: str) -> tuple[list[int], list[int], list[int]]:
    """La tabella di riserva: un carattere, una cella. I caratteri braille (U+2800-28FF) passano così come
    sono; quelli che la tabella non ha diventano un punto interrogativo."""
    celle = []
    for c in testo:
        o = ord(c)
        celle.append(o - 0x2800 if 0x2800 <= o <= 0x28FF else PUNTI.get(c, SCONOSCIUTO))
    posizioni = list(range(len(testo)))
    return celle, posizioni, posizioni[:]


def _al_contrario() -> dict[int, str]:
    """Dai punti al carattere, per la tabella di riserva: dove più caratteri hanno gli stessi punti vale prima
    quello ASCII stampabile, poi le lettere e cifre, poi il codice più basso."""
    out: dict[int, str] = {}
    for c, p in sorted(PUNTI.items(), key=lambda kv: (not (" " <= kv[0] <= "~"), not kv[0].isalnum(), ord(kv[0]))):
        out.setdefault(p, c)
    return out


_INDIETRO = _al_contrario()


def indietro_8_punti(celle: list[int]) -> str:
    """Dalle celle al testo con la tabella di riserva: una cella, un carattere. Una cella che la tabella non
    ha diventa il carattere braille Unicode con quei punti, come fa liblouis con braille-patterns."""
    return "".join(_INDIETRO.get(c & 0xFF) or chr(0x2800 + (c & 0xFF)) for c in celle)


tabella_8_punti.indietro = indietro_8_punti


class Louis:
    """liblouis con una tabella. ctypes sulla DLL: niente modulo louis, che non ha un pacchetto pip."""

    def __init__(self, tabella: str, cartella: Path = CARTELLA):
        self._dll = ctypes.CDLL(str(cartella / "liblouis.dll"))
        self._dll.lou_version.restype = ctypes.c_char_p
        self._dll.lou_charSize.restype = ctypes.c_int
        self.versione = self._dll.lou_version().decode("ascii", "replace")
        dimensione = self._dll.lou_charSize()
        self._wchar = {2: ctypes.c_uint16, 4: ctypes.c_uint32}[dimensione]
        # Percorso assoluto: LOUIS_TABLEPATH messo da Python non arriva a una DLL di MinGW (altro runtime C).
        self.sei_punti = tabella == "it-it-comp6"
        self.tabella = str(cartella / "tables" / TABELLE[tabella]).encode("mbcs" if sys.platform == "win32" else "utf-8")
        self._dll.lou_getTable.restype = ctypes.c_void_p
        if not self._dll.lou_getTable(self.tabella):
            raise OSError(f"liblouis non carica la tabella {TABELLE[tabella]}")
        log.info("liblouis %s con %s", self.versione, TABELLE[tabella])

    def __call__(self, testo: str) -> tuple[list[int], list[int], list[int]]:
        if not testo:
            return [], [], []
        if self._wchar is ctypes.c_uint16:
            # Una DLL a 16 bit conta i caratteri fuori dal piano base come due: si sostituiscono, così le
            # posizioni restano quelle della stringa Python.
            testo = "".join(c if ord(c) < 0x10000 else "?" for c in testo)
        n = len(testo)
        ingresso = (self._wchar * n)(*map(ord, testo))
        spazio = n * 4 + 16
        uscita = (self._wchar * spazio)()
        da_testo = (ctypes.c_int * n)()
        a_testo = (ctypes.c_int * spazio)()
        lin, lout = ctypes.c_int(n), ctypes.c_int(spazio)
        ok = self._dll.lou_translate(self.tabella, ingresso, ctypes.byref(lin), uscita, ctypes.byref(lout), None,
                                     None, da_testo, a_testo, None, _DOTS_IO)
        if not ok:
            raise OSError("lou_translate non riuscita")
        m = lout.value
        celle = [uscita[j] & 0xFF if uscita[j] & _LOU_DOTS else SCONOSCIUTO for j in range(m)]
        return celle, [min(da_testo[i], max(0, m - 1)) for i in range(n)], [a_testo[j] for j in range(m)]

    def indietro(self, celle: list[int]) -> str:
        """Dalle celle scritte sulla tastiera della barra al testo (lou_backTranslateString)."""
        if not celle:
            return ""
        n = len(celle)
        ingresso = (self._wchar * n)(*[_LOU_DOTS | (c & 0xFF) for c in celle])
        spazio = n * 8 + 16
        uscita = (self._wchar * spazio)()
        lin, lout = ctypes.c_int(n), ctypes.c_int(spazio)
        ok = self._dll.lou_backTranslateString(self.tabella, ingresso, ctypes.byref(lin), uscita, ctypes.byref(lout),
                                               None, None, _DOTS_IO | _NO_UNDEFINED)
        if not ok:
            raise OSError("lou_backTranslateString non riuscita")
        testo = "".join(map(chr, uscita[:lout.value]))
        return _DOPO_LETTERA.sub(lambda m: _ACCENTATE_6[m.group()], testo) if self.sei_punti else testo


def nome_tabella(nome: str) -> str:
    """La tabella scelta nelle impostazioni; «» (la predefinita) è quella della lingua di Grillo."""
    from .languages import profile

    return nome or profile().braille_table


def scegli(nome: str, cartella: Path = CARTELLA):
    """(traduttore, descrizione) per la tabella scelta nelle impostazioni («»: quella della lingua). Se
    liblouis non c'è o non parte, la tabella di riserva, e lo si scrive nel diario."""
    nome = nome_tabella(nome)
    if nome in TABELLE:
        try:
            return Louis(nome, cartella), f"liblouis, {TABELLE[nome]}"
        except Exception as e:
            log.warning("liblouis non disponibile (%s): uso la tabella a 8 punti di riserva", e)
    return tabella_8_punti, "tabella a 8 punti di riserva"
