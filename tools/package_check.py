# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The check of a package folder, shared by tools/create_package.py (which builds it) and tools/publish_release.py."""

import pickle
import re
from pathlib import Path

LAUNCHER = "grillo_lettore.exe"
LAUNCHER_TWIN = "grillo_lettore_prova.exe"   # same program with uiAccess="false": only the tests use it
SECURE_LAUNCHER = "grillo_protetto.exe"     # Windows starts it, as SYSTEM, for the prompts (nativo/protetto/)
COMTYPES_GEN = Path("python") / "Lib" / "site-packages" / "comtypes" / "gen"
# The modules comtypes generates for UIAutomationCore.dll, oleacc.dll and their dependency stdole2.tlb: each friendly
# module and the wrapper it imports. With uiAccess the core imports only from this folder (grillo/elevation.py).
COMTYPES_MODULES = ("UIAutomationClient", "Accessibility", "stdole")
# pywin32's cache of generated modules (win32com.gen_py): in the package, with an empty index, so that no process
# of the installation uses %TEMP%\\gen_py, and with uiAccess the core reads only from here (grillo/elevation.py).
PYWIN32_GEN = Path("python") / "Lib" / "site-packages" / "win32com" / "gen_py"
PYWIN32_INIT = "# pywin32's cache of generated modules, in the package (tools/create_package.py).\n"
# The index as gencache reads it: two pickles, the format version (1) and an empty {CLSID: typelib}. Compared byte by
# byte: the check never unpickles it.
PYWIN32_INDEX = pickle.dumps(1, protocol=2) + pickle.dumps({}, protocol=2)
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


def pywin32_problem(package: Path) -> str | None:
    """Why the package's win32com\\gen_py is not the one tools/create_package.py makes, or None."""
    gen = package / PYWIN32_GEN
    if not (gen / "__init__.py").is_file():
        return f"The package has no {PYWIN32_GEN}: pywin32 would use %TEMP%\\gen_py, which any program can write to."
    index = gen / "dicts.dat"
    if not index.is_file() or index.read_bytes() != PYWIN32_INDEX:
        return f"The package's {PYWIN32_GEN} has no empty dicts.dat: run tools/create_package.py again."
    return None


def package_problem(package: Path) -> str | None:
    """Why the package folder (tools/create_package.py) cannot go into the installer, or None: it must carry the reader
    launcher as python\\grillo_lettore.exe and never its test twin, which would ship a launcher without the permission
    (or a test binary) to everybody; the secure desktop launcher as python\\grillo_protetto.exe; no modelli\\ folder, which
    would make the installer heavy again (the models are downloaded when the person asks for them); and the comtypes
    modules and pywin32 cache the core needs with uiAccess (comtypes_problem, pywin32_problem)."""
    if not (package / "python" / LAUNCHER).is_file():
        return f"The package has no python\\{LAUNCHER}: the all-users install could not read apps started as administrator."
    if not (package / "python" / SECURE_LAUNCHER).is_file():
        return f"The package has no python\\{SECURE_LAUNCHER}: the all-users install could not read Windows prompts."
    if (package / "modelli").exists():
        return ("The package carries a modelli folder: the installer must stay light (the models are downloaded when "
                "the person asks for them). Remove it, or build the package again with tools/create_package.py.")
    twins = sorted(p.relative_to(package) for p in package.rglob(LAUNCHER_TWIN))
    if twins:
        return f"The package carries the test twin of the launcher ({', '.join(map(str, twins))}): remove it."
    return comtypes_problem(package) or pywin32_problem(package)
