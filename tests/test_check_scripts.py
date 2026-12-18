# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The scripts tools/check_*.py that need neither the keyboard nor the network pass: here they run with the tests, so they
do not fall behind the code. Each one runs in a process of its own, as from the command line."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


@pytest.mark.parametrize("script", [
    "check_settings", "check_updates", "check_startup",
    pytest.param("check_windows", marks=WINDOWS), pytest.param("check_unified", marks=WINDOWS),
])
def test_the_script_passes(script, tmp_path):
    for library in {"check_updates": ["nacl"], "check_windows": ["PySide6.QtWidgets"]}.get(script, []):
        pytest.importorskip(library)
    temp = tmp_path / "temp"
    temp.mkdir()
    r = subprocess.run([sys.executable, str(ROOT / "tools" / f"{script}.py")], cwd=ROOT, capture_output=True, timeout=240,
                       env={**os.environ, "PYTHONIOENCODING": "utf-8", "TMPDIR": str(temp), "TEMP": str(temp),
                            "TMP": str(temp)})
    out = r.stdout.decode("utf-8", "replace")
    wrong = [line for line in out.splitlines() if line.startswith("NO")]
    assert r.returncode == 0, "\n".join(wrong) or r.stderr.decode("utf-8", "replace")[-3000:]
    # the folders of check_unified and check_windows go away at the end: every run of the tests left two behind
    assert not [f.name for f in temp.iterdir() if f.name.startswith(("grillo-unica-", "grillo-finestre-"))]
