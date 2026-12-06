# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Builds Grillo's installer (installatore\grillo.iss) with Inno Setup.

    .venv\Scripts\python tools\create_installer.py VERSION [--source dist\Grillo]

VERSION is the release's, without the «v» (for example 0.2.0). The source is the package made by
tools\create_package.py. The result is dist\installatore\Grillo-Setup-VERSION.exe, unsigned: signing
is done afterwards, from the release build (.github/workflows/rilascio.yml), which publishes the unsigned one
as Grillo-Setup-VERSION-unsigned.exe. Inno Setup 6 is needed
(`winget install JRSoftware.InnoSetup`); the compiler is looked for in PATH and in the install folders.
"""

import argparse

from cliflags import add_flag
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
    add_flag(ap, "--source", "--origine", type=Path, default=ROOT / "dist" / "Grillo", dest="origin")
    a = ap.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+", a.version):
        print("The version has the form 1.2.3")
        return 1
    origin = a.origin.resolve()
    if not (origin / "Install Grillo.cmd").exists() or not (origin / "python" / "pythonw.exe").exists():
        print(f"{origin} is not a Grillo package: build it first with tools\\create_package.py")
        return 1
    iscc = find_iscc()
    if not iscc:
        print("Cannot find Inno Setup 6 (ISCC.exe). Install it with: winget install JRSoftware.InnoSetup")
        return 1
    output = ROOT / "dist" / "installatore"
    output.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([iscc, f"/DVersion={a.version}", f"/DSource={origin}", str(ROOT / "installatore" / "grillo.iss")])
    exe = output / f"Grillo-Setup-{a.version}.exe"
    if r.returncode or not exe.is_file():
        print("The build failed.")
        return r.returncode or 1
    size = exe.stat().st_size
    print(f"Ready: {exe} ({size / 2**30:.2f} GiB), unsigned.")
    if size > LIMIT:
        print(f"WARNING: GitHub accepts assets of at most 2 GiB and this one is {size / 2**30:.2f}. "
              "It must be reduced (for example the larger models downloaded on first start) before publishing.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
