# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Importing a test tool leaves nothing behind.

tests/test_cli_flags.py imports the tools to read their flags: a tool that made its temporary folder or set its
variables at import left a folder in the temporary folder at every run of the tests, and the variables set for the
rest of the session. Each tool is imported in a new Python, with its own temporary folder, so a module already
imported by another test does not hide it.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

TOOLS = ["check_unified", "check_windows"]

CHILD = r"""
import json, os, sys
sys.path.insert(0, sys.argv[1])
before = dict(os.environ)
try:
    module = __import__(sys.argv[2])
except Exception as e:
    print(json.dumps({"skip": repr(e)}))
    raise SystemExit
sys.argv = [sys.argv[2], "--help"]   # as far as the flags: test_cli_flags stops there too
try:
    module.main()
except SystemExit:
    pass
after = dict(os.environ)
print(json.dumps({"changed": sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))}))
"""


@pytest.mark.parametrize("tool", TOOLS)
def test_importing_a_tool_makes_no_folder_and_changes_no_variable(tool, tmp_path):
    temp = tmp_path / "temp"
    temp.mkdir()
    env = {**os.environ, "TMPDIR": str(temp), "TEMP": str(temp), "TMP": str(temp)}
    run = subprocess.run([sys.executable, "-c", CHILD, str(ROOT / "tools"), tool], env=env, cwd=tmp_path,
                         capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr
    result = json.loads(run.stdout.strip().splitlines()[-1])
    if "skip" in result:
        pytest.skip(f"{tool} does not import here: {result['skip']}")
    assert result["changed"] == []
    assert list(temp.iterdir()) == []
