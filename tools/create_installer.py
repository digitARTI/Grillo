# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Builds Grillo's installer (installatore\grillo.iss) with Inno Setup.

    .venv\Scripts\python tools\create_installer.py VERSION [--origine dist\Grillo]

VERSION is the release's, without the «v» (for example 0.2.0). The origin is the package made by
tools\create_package.py. The result is dist\installatore\Grillo-Setup-VERSION.exe, unsigned: signing
is done afterwards, from the release build (.github/workflows/rilascio.yml). Inno Setup 6 is needed
(`winget install JRSoftware.InnoSetup`); the compiler is looked for in PATH and in the install folders.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMIT = 2 * 2**30 - 64 * 2**20  # a release asset does not exceed 2 GiB: here a 64 MiB margin


def find_iscc() -> str | None:
    if shutil.which("iscc"):
        return shutil.which("iscc")
    for base in (os.environ.get("LOCALAPPDATA"), os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        if base:
            for below in ("Programs\\Inno Setup 6", "Inno Setup 6"):
                p = Path(base) / below / "ISCC.exe"
                if p.is_file():
                    return str(p)
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("version")
    ap.add_argument("--origine", type=Path, default=ROOT / "dist" / "Grillo", dest='origin')
    a = ap.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+", a.version):
        print("La versione ha la forma 1.2.3")
        return 1
    origin = a.origin.resolve()
    if not (origin / "Installa Grillo.cmd").exists() or not (origin / "python" / "pythonw.exe").exists():
        print(f"{origin} non è un pacchetto di Grillo: costruiscilo prima con tools\\create_package.py")
        return 1
    iscc = find_iscc()
    if not iscc:
        print("Non trovo Inno Setup 6 (ISCC.exe). Installalo con: winget install JRSoftware.InnoSetup")
        return 1
    output = ROOT / "dist" / "installatore"
    output.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([iscc, f"/DVersione={a.version}", f"/DOrigine={origin}", str(ROOT / "installatore" / "grillo.iss")])
    exe = output / f"Grillo-Setup-{a.version}.exe"
    if r.returncode or not exe.is_file():
        print("La compilazione non è riuscita.")
        return r.returncode or 1
    size = exe.stat().st_size
    print(f"Pronto: {exe} ({size / 2**30:.2f} GiB), non firmato.")
    if size > LIMIT:
        print(f"ATTENZIONE: GitHub accetta asset di al massimo 2 GiB e questo ne ha {size / 2**30:.2f}. "
              "Va ridotto (per esempio i modelli più grandi scaricati al primo avvio) prima di pubblicarlo.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
