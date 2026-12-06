# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Generates grillo/braille_table.py from liblouis's Italian 8-dot table (it-it-comp8.utb).

It is the fallback table, in pure Python, for when liblouis is not there: an update of the code
alone does not bring the DLLs (see aggiorna.py). Only what a computer braille table
really does is kept: one character, one cell. The multi-cell rules and the context ones stay
with liblouis.

Usage: python tools/generate_braille_table.py <liblouis tables folder> [it-it-comp8.utb]

The liblouis table is LGPL-2.1-or-later: the data, converted here into a Grillo module, pass
to the GPL-3.0-or-later as the LGPL allows (section 3), with the authors' names in the header.
"""

import re
import sys
from pathlib import Path

_OPERATIONS = {"space", "punctuation", "digit", "letter", "lowercase", "uppercase", "litdigit", "sign", "math"}
_SKIP = {"braille-patterns.cti"}  # i caratteri braille U+2800-28FF passano da soli in braille_tabella


def character(s: str) -> str | None:
    if s == "\\s":
        return " "
    if s == "\\t":
        return "\t"
    if s == "\\\\":
        return "\\"
    m = re.fullmatch(r"\\[xy]([0-9a-fA-F]{4,8})", s)
    if m:
        return chr(int(m.group(1), 16))
    return s if len(s) == 1 else None


def dots(s: str) -> int | None:
    if "-" in s:
        return None  # several cells: it is not computer braille
    if s == "0":
        return 0
    if not re.fullmatch(r"[1-8]+", s):
        return None
    return sum(1 << (int(d) - 1) for d in set(s))


def read(folder: Path, name: str, out: dict[str, int], authors: list[str]) -> None:
    for line in (folder / name).read_text(encoding="utf-8").splitlines():
        if line.startswith("#  Copyright"):
            authors.append(f"{name}: {line[3:].strip()}")
        parts = line.split("#", 1)[0].split() if not line.lstrip().startswith("#") else []
        while parts and parts[0] in ("noback", "nofor"):
            parts = parts[1:]
        if len(parts) >= 2 and parts[0] == "include":
            if parts[1] not in _SKIP:
                read(folder, parts[1], out, authors)
            continue
        if len(parts) < 3 or parts[0] not in _OPERATIONS:
            continue
        c, p = character(parts[1]), dots(parts[2])
        if c is not None and p is not None and c not in out:  # the first definition counts, as in liblouis
            out[c] = p


def main(argv: list[str]) -> None:
    folder = Path(argv[1])
    name = argv[2] if len(argv) > 2 else "it-it-comp8.utb"
    out: dict[str, int] = {}
    authors: list[str] = []
    read(folder, name, out, authors)
    lines = [
        "# SPDX-License-Identifier: GPL-3.0-or-later",
        "# Copyright (C) 2026 digitARTI",
        f'"""Braille informatico italiano a 8 punti, in Python puro: generato da tools/generate_braille_table.py',
        f"a partire da {name} di liblouis 3.40 (LGPL-2.1-or-later, qui sotto GPL-3.0-or-later). Non si",
        "modifica a mano.",
        "",
        "Autori della tabella di liblouis:",
        *[f"- {a}" for a in dict.fromkeys(authors)],
        "",
        "PUNTI: carattere -> punti della cella (punto 1 = bit 0 ... punto 8 = bit 7).",
        '"""',
        "",
        "PUNTI = {",
    ]
    for c, p in sorted(out.items()):
        lines.append(f"    {c!r}: 0x{p:02X},")
    lines.append("}")
    Path(__file__).resolve().parents[1].joinpath("grillo", "braille_table.py").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(out)} caratteri")


if __name__ == "__main__":
    main(sys.argv)
