# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Compila l'installatore di Grillo (installatore\grillo.iss) con Inno Setup.

    .venv\Scripts\python tools\crea_installatore.py VERSIONE [--origine dist\Grillo]

VERSIONE è quella della release senza la «v» (per esempio 0.2.0). L'origine è il pacchetto fatto da
tools\crea_pacchetto.py. Il risultato è dist\installatore\Grillo-Setup-VERSIONE.exe, non firmato: la firma
si fa dopo, dalla build della release (.github/workflows/rilascio.yml). Serve Inno Setup 6
(`winget install JRSoftware.InnoSetup`); il compilatore si cerca nel PATH e nelle cartelle di installazione.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMITE = 2 * 2**30 - 64 * 2**20  # un asset di release non supera 2 GiB: qui un margine di 64 MiB


def trova_iscc() -> str | None:
    if shutil.which("iscc"):
        return shutil.which("iscc")
    for base in (os.environ.get("LOCALAPPDATA"), os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        if base:
            for sotto in ("Programs\\Inno Setup 6", "Inno Setup 6"):
                p = Path(base) / sotto / "ISCC.exe"
                if p.is_file():
                    return str(p)
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("versione")
    ap.add_argument("--origine", type=Path, default=ROOT / "dist" / "Grillo")
    a = ap.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+", a.versione):
        print("La versione ha la forma 1.2.3")
        return 1
    origine = a.origine.resolve()
    if not (origine / "Installa Grillo.cmd").exists() or not (origine / "python" / "pythonw.exe").exists():
        print(f"{origine} non è un pacchetto di Grillo: costruiscilo prima con tools\\crea_pacchetto.py")
        return 1
    iscc = trova_iscc()
    if not iscc:
        print("Non trovo Inno Setup 6 (ISCC.exe). Installalo con: winget install JRSoftware.InnoSetup")
        return 1
    uscita = ROOT / "dist" / "installatore"
    uscita.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([iscc, f"/DVersione={a.versione}", f"/DOrigine={origine}", str(ROOT / "installatore" / "grillo.iss")])
    exe = uscita / f"Grillo-Setup-{a.versione}.exe"
    if r.returncode or not exe.is_file():
        print("La compilazione non è riuscita.")
        return r.returncode or 1
    dimensione = exe.stat().st_size
    print(f"Pronto: {exe} ({dimensione / 2**30:.2f} GiB), non firmato.")
    if dimensione > LIMITE:
        print(f"ATTENZIONE: GitHub accetta asset di al massimo 2 GiB e questo ne ha {dimensione / 2**30:.2f}. "
              "Va ridotto (per esempio i modelli più grandi scaricati al primo avvio) prima di pubblicarlo.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
