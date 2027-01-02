# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""From text to braille cells: liblouis if it is there, otherwise the 8-dot table in Python.

A translator is a function text -> (cells, from_text, to_text), as braille.Braille wants: the cells
are numbers (dot 1 = bit 0 ... dot 8 = bit 7), from_text[i] is the cell of character i, to_text[j]
the character of cell j.

liblouis (LGPL-2.1-or-later) lives in nativo\\liblouis: the DLL, the dylib of macOS and only the Italian and English tables with
what they include. It comes with the installer and not with the code-only updates (aggiorna.py refuses
DLLs): that is why there is the fallback table (braille_table.py, generated from liblouis's 8-dot
one), which does one character, one cell.

liblouis does not handle calls from several threads: translation happens only on the reader's thread.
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
LIBRARY = "liblouis.dylib" if sys.platform == "darwin" else "liblouis.dll"
FALLBACK = "grillo8"
UNKNOWN = DOTS.get("?", 0x22)
_DOTS_IO, _LOU_DOTS = 4, 0x8000
_NO_UNDEFINED = 128
# In 6-dot Italian braille "à" and "[" have the same cell (1-2-3-5-6), "ì" and "/" too (3-4), and liblouis,
# translating back, picks the symbol. After a letter, in the same word, it is the accented letter ("città",
# "lunedì"); at the start of a word the symbol stays.
_ACCENTED_6 = {"[": "\u00e0", "/": "\u00ec"}
_AFTER_LETTER = re.compile(r"(?<=[^\W\d_])[\[/]")   # noUndefined: an unknown cell does not become "\\456/" in the text


def table_8_dots(text: str) -> tuple[list[int], list[int], list[int]]:
    """The fallback table: one character, one cell. Braille characters (U+2800-28FF) pass through as
    they are; those the table does not have become a question mark."""
    cells = []
    for c in text:
        o = ord(c)
        cells.append(o - 0x2800 if 0x2800 <= o <= 0x28FF else DOTS.get(c, UNKNOWN))
    positions = list(range(len(text)))
    return cells, positions, positions[:]


def _reversed() -> dict[int, str]:
    """From dots to character, for the fallback table: where several characters have the same dots, the first
    is the printable ASCII one, then letters and digits, then the lowest code."""
    out: dict[int, str] = {}
    for c, p in sorted(DOTS.items(), key=lambda kv: (not (" " <= kv[0] <= "~"), not kv[0].isalnum(), ord(kv[0]))):
        out.setdefault(p, c)
    return out


_BACKWARD = _reversed()


def back_8_dots(cells: list[int]) -> str:
    """From cells to text with the fallback table: one cell, one character. A cell the table does not
    have becomes the Unicode braille character with those dots, as liblouis does with braille-patterns."""
    return "".join(_BACKWARD.get(c & 0xFF) or chr(0x2800 + (c & 0xFF)) for c in cells)


table_8_dots.back = back_8_dots


class Louis:
    """liblouis with a table. ctypes on the DLL: no louis module, which has no pip package."""

    def __init__(self, table: str, folder: Path = FOLDER):
        self._dll = ctypes.CDLL(str(folder / LIBRARY))
        self._dll.lou_version.restype = ctypes.c_char_p
        self._dll.lou_charSize.restype = ctypes.c_int
        self.version = self._dll.lou_version().decode("ascii", "replace")
        size = self._dll.lou_charSize()
        self._wchar = {2: ctypes.c_uint16, 4: ctypes.c_uint32}[size]
        # Absolute path: LOUIS_TABLEPATH set by Python does not reach a MinGW DLL (another C runtime).
        self.six_dots = table == "it-it-comp6"
        self.table = str(folder / "tables" / TABLES[table]).encode("mbcs" if sys.platform == "win32" else "utf-8")
        self._dll.lou_getTable.restype = ctypes.c_void_p
        if not self._dll.lou_getTable(self.table):
            raise OSError(f"liblouis cannot load table {TABLES[table]}")
        log.info("liblouis %s with %s", self.version, TABLES[table])

    def __call__(self, text: str) -> tuple[list[int], list[int], list[int]]:
        if not text:
            return [], [], []
        if self._wchar is ctypes.c_uint16:
            # A 16-bit DLL counts characters outside the base plane as two: they are replaced, so the
            # positions stay those of the Python string.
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
        """From the cells written on the bar's keyboard to text (lou_backTranslateString)."""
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
    """The table chosen in the settings; "" (the default) is the one for Grillo's language."""
    from .languages import profile

    return name or profile().braille_table


def choose(name: str, folder: Path = FOLDER):
    """(translator, description) for the table chosen in the settings ("": the one for the language). If
    liblouis is not there or does not start, the fallback table, and this is written to the log."""
    name = table_name(name)
    if name in TABLES:
        try:
            return Louis(name, folder), f"liblouis, {TABLES[name]}"
        except Exception as e:
            log.warning("liblouis not available (%s): using the 8-dot fallback table", e)
    return table_8_dots, "8-dot fallback table"
