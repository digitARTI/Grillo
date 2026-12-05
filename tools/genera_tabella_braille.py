# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Genera grillo/braille_tabella.py dalla tabella italiana a 8 punti di liblouis (it-it-comp8.utb).

È la tabella di riserva, in Python puro, per quando liblouis non c'è: un aggiornamento del solo
codice non porta le DLL (vedi aggiorna.py). Si tiene solo quello che una tabella di braille
informatico fa davvero: un carattere, una cella. Le regole di più celle e quelle di contesto restano
a liblouis.

Uso: python tools/genera_tabella_braille.py <cartella tables di liblouis> [it-it-comp8.utb]

La tabella di liblouis è LGPL-2.1-or-later: i dati, convertiti qui in un modulo di Grillo, passano
alla GPL-3.0-or-later come la LGPL permette (sezione 3), con i nomi degli autori nell'intestazione.
"""

import re
import sys
from pathlib import Path

_OPERAZIONI = {"space", "punctuation", "digit", "letter", "lowercase", "uppercase", "litdigit", "sign", "math"}
_SALTA = {"braille-patterns.cti"}  # i caratteri braille U+2800-28FF passano da soli in braille_tabella


def carattere(s: str) -> str | None:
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


def punti(s: str) -> int | None:
    if "-" in s:
        return None  # più celle: non è braille informatico
    if s == "0":
        return 0
    if not re.fullmatch(r"[1-8]+", s):
        return None
    return sum(1 << (int(d) - 1) for d in set(s))


def leggi(cartella: Path, nome: str, out: dict[str, int], autori: list[str]) -> None:
    for riga in (cartella / nome).read_text(encoding="utf-8").splitlines():
        if riga.startswith("#  Copyright"):
            autori.append(f"{nome}: {riga[3:].strip()}")
        parti = riga.split("#", 1)[0].split() if not riga.lstrip().startswith("#") else []
        while parti and parti[0] in ("noback", "nofor"):
            parti = parti[1:]
        if len(parti) >= 2 and parti[0] == "include":
            if parti[1] not in _SALTA:
                leggi(cartella, parti[1], out, autori)
            continue
        if len(parti) < 3 or parti[0] not in _OPERAZIONI:
            continue
        c, p = carattere(parti[1]), punti(parti[2])
        if c is not None and p is not None and c not in out:  # vale la prima definizione, come in liblouis
            out[c] = p


def main(argv: list[str]) -> None:
    cartella = Path(argv[1])
    nome = argv[2] if len(argv) > 2 else "it-it-comp8.utb"
    out: dict[str, int] = {}
    autori: list[str] = []
    leggi(cartella, nome, out, autori)
    righe = [
        "# SPDX-License-Identifier: GPL-3.0-or-later",
        "# Copyright (C) 2026 digitARTI",
        f'"""Braille informatico italiano a 8 punti, in Python puro: generato da tools/genera_tabella_braille.py',
        f"a partire da {nome} di liblouis 3.40 (LGPL-2.1-or-later, qui sotto GPL-3.0-or-later). Non si",
        "modifica a mano.",
        "",
        "Autori della tabella di liblouis:",
        *[f"- {a}" for a in dict.fromkeys(autori)],
        "",
        "PUNTI: carattere -> punti della cella (punto 1 = bit 0 ... punto 8 = bit 7).",
        '"""',
        "",
        "PUNTI = {",
    ]
    for c, p in sorted(out.items()):
        righe.append(f"    {c!r}: 0x{p:02X},")
    righe.append("}")
    Path(__file__).resolve().parents[1].joinpath("grillo", "braille_tabella.py").write_text(
        "\n".join(righe) + "\n", encoding="utf-8")
    print(f"{len(out)} caratteri")


if __name__ == "__main__":
    main(sys.argv)
