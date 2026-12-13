# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The check of a package folder, shared by tools/create_package.py (which builds it) and tools/publish_release.py."""

import re
from pathlib import Path

LAUNCHER = "grillo_lettore.exe"
LAUNCHER_TWIN = "grillo_lettore_prova.exe"   # same program with uiAccess="false": only the tests use it
COMTYPES_GEN = Path("python") / "Lib" / "site-packages" / "comtypes" / "gen"
# The modules comtypes generates for UIAutomationCore.dll, oleacc.dll and their dependency stdole2.tlb: each friendly
# module and the wrapper it imports. With uiAccess the core imports only from this folder (grillo/elevation.py).
COMTYPES_MODULES = ("UIAutomationClient", "Accessibility", "stdole")
_WRAPPER = re.compile(r"^import comtypes\.gen\.(\w+) as __wrapper_module__", re.M)


def comtypes_problem(package: Path) -> str | None:
    """Why the package's comtypes\\gen is not complete (tools/create_package.py generates it), or None."""
    gen = package / COMTYPES_GEN
    if not (gen / "__init__.py").is_file():
        return f"The package has no {COMTYPES_GEN}: with uiAccess the core could not read anything."
    for name in COMTYPES_MODULES:
        friendly = gen / f"{name}.py"
        if not friendly.is_file():
            return f"The package's {COMTYPES_GEN} has no {name}.py: run tools/create_package.py again."
        wrapper = _WRAPPER.search(friendly.read_text(encoding="utf-8", errors="replace"))
        if not wrapper or not (gen / f"{wrapper.group(1)}.py").is_file():
            return f"The package's {COMTYPES_GEN} has {name}.py without its module: run tools/create_package.py again."
    return None


def package_problem(package: Path) -> str | None:
    """Why the package folder (tools/create_package.py) cannot go into the installer, or None: it must carry the reader
    launcher as python\\grillo_lettore.exe and never its test twin, which would ship a launcher without the permission
    (or a test binary) to everybody; and the comtypes modules the core needs with uiAccess (comtypes_problem)."""
    if not (package / "python" / LAUNCHER).is_file():
        return f"The package has no python\\{LAUNCHER}: the all-users install could not read apps started as administrator."
    twins = sorted(p.relative_to(package) for p in package.rglob(LAUNCHER_TWIN))
    if twins:
        return f"The package carries the test twin of the launcher ({', '.join(map(str, twins))}): remove it."
    return comtypes_problem(package)
