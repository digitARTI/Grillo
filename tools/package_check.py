# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The check of a package folder, shared by tools/create_package.py (which builds it) and tools/publish_release.py."""

from pathlib import Path

LAUNCHER = "grillo_lettore.exe"
LAUNCHER_TWIN = "grillo_lettore_prova.exe"   # same program with uiAccess="false": only the tests use it


def package_problem(package: Path) -> str | None:
    """Why the package folder (tools/create_package.py) cannot go into the installer, or None: it must carry the reader
    launcher as python\\grillo_lettore.exe and never its test twin, which would ship a launcher without the permission
    (or a test binary) to everybody."""
    if not (package / "python" / LAUNCHER).is_file():
        return f"The package has no python\\{LAUNCHER}: the all-users install could not read apps started as administrator."
    twins = sorted(p.relative_to(package) for p in package.rglob(LAUNCHER_TWIN))
    if twins:
        return f"The package carries the test twin of the launcher ({', '.join(map(str, twins))}): remove it."
    return None
