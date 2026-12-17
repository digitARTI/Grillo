# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What travels with the program besides the program: the licenses, where each binary comes from, the diagnosis."""

import hashlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
THIRD_PARTY = (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8")


def _ported():
    return [p for p in sorted((ROOT / "grillo").rglob("*.py"))
            if re.search(r"^# Ported from", p.read_text(encoding="utf-8"), re.M)]


def test_the_code_taken_from_others_is_declared():
    assert _ported()
    missing = [p.name for p in _ported() if f"`{p.relative_to(ROOT).as_posix()}`" not in THIRD_PARTY]
    assert not missing


@pytest.mark.parametrize("binary", sorted([*(ROOT / "nativo").glob("*.exe"), *(ROOT / "nativo").rglob("*.dll")]),
                         ids=lambda p: p.name)
def test_every_binary_has_its_sha256_written(binary):
    written = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "nativo").glob("*/README.md"))
    assert hashlib.sha256(binary.read_bytes()).hexdigest() in written


def test_the_package_has_the_licenses_and_the_diagnosis(tmp_path):
    import create_package

    create_package.copy_extras(tmp_path)
    assert (tmp_path / "LICENSE").is_file() and (tmp_path / "THIRD_PARTY.md").is_file()
    assert {p.name for p in (tmp_path / "licenses").iterdir()} == {p.name for p in (ROOT / "licenses").iterdir()}
    assert r"%~dp0..\python\python.exe" in (tmp_path / "tools" / "diagnosi.bat").read_text(encoding="utf-8")
    # It starts from there, without the rest of tools/.
    done = subprocess.run([sys.executable, "-E", "-s", str(tmp_path / "tools" / "diagnose_app.py"), "--help"],
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and "--seconds" in done.stdout, done.stderr
