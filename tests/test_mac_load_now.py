# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""PyObjC loads a framework's function the first time it is asked for, and that loading is not safe between threads:
two threads asking for the same new function at once make one of them fail (KeyError in objc._lazyimport). Seen live:
the reader's first look at an app failed on AXUIElementCreateApplication. The macOS modules load their functions at
import, on one thread."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")

MAC = Path(__file__).resolve().parent.parent / "grillo" / "mac"
MODULES = {"ax": "ApplicationServices", "events": "ApplicationServices", "keys": "Quartz", "keyboard": "Quartz",
           "keymap": "Quartz"}


def _called(module: str) -> set[str]:
    """The framework functions the module calls (AS.AXSomething(, Q.CGSomething()."""
    return set(re.findall(r"\b(?:AS|Q)\.((?:AX|CG|CF)[A-Za-z]+)\(", (MAC / f"{module}.py").read_text("utf-8")))


def test_the_mac_modules_load_their_framework_functions_at_import():
    # A fresh interpreter: in this one other tests have already asked for them.
    code = ("import importlib, json, sys\n"
            f"modules = {MODULES!r}\n"
            "for m in modules: importlib.import_module('grillo.mac.' + m)\n"
            "print(json.dumps({fw: sorted(vars(sys.modules[fw])) for fw in set(modules.values())}))\n")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60,
                          cwd=MAC.parent.parent)
    assert done.returncode == 0, done.stderr
    loaded = {fw: set(names) for fw, names in json.loads(done.stdout.strip().splitlines()[-1]).items()}
    missing = {m: sorted(_called(m) - loaded[fw]) for m, fw in MODULES.items()}
    assert all(_called(m) for m in MODULES)  # the scan finds them at all
    assert missing == {m: [] for m in MODULES}
