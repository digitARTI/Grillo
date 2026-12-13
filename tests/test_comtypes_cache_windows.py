# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""With uiAccess comtypes must not import what it finds in the user's cache (%APPDATA%\\Python\\...\\comtypes_cache):
a normal program can write there, and the core runs at high integrity. Windows is required."""

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

ROOT = Path(__file__).resolve().parents[1]
WRAPPER = "_944DE083_8FB8_45CF_BCB7_C477ACB2F897_0_1_0"   # the module comtypes generates for UIAutomationCore.dll

# In a process of its own: an installation (sys.prefix) whose comtypes\gen is empty and cannot be written, as in
# Program Files, so comtypes falls back to the user's cache, here in tmp_path. Then the core starts up to the import
# of comtypes.gen.UIAutomationClient.
SCRIPT = r'''
import importlib.util, os, sys
inst, site, appdata, root, ui_access = sys.argv[1:6]
sys.prefix = sys.exec_prefix = inst
sys.path[:0] = [site, root]
import comtypes
assert os.path.dirname(comtypes.__file__).startswith(site), comtypes.__file__
spec = importlib.util.spec_from_file_location(
    "comtypes.client._code_cache", os.path.join(os.path.dirname(comtypes.__file__), "client", "_code_cache.py"))
cache = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = cache
spec.loader.exec_module(cache)
cache._is_writeable = lambda path: False      # comtypes\gen of the installation: not writable
cache._get_appdata_dir = lambda: appdata      # it reads the known folder, not %APPDATA%
from grillo import elevation
elevation._UI_ACCESS[:] = [ui_access == "1"]
from grillo import __main__ as grillo_main
grillo_main.prepare_core()
import comtypes.client
comtypes.client.GetModule("UIAutomationCore.dll")
from comtypes.gen.UIAutomationClient import CUIAutomation, IUIAutomation
uia = comtypes.client.CreateObject(CUIAutomation, interface=IUIAutomation)
print("ROOT", uia.GetRootElement().CurrentClassName)
'''


@pytest.fixture
def setup(tmp_path):
    inst = tmp_path / "inst"
    site = inst / "Lib" / "site-packages"
    source = Path(importlib.util.find_spec("comtypes").origin).parent
    shutil.copytree(source, site / "comtypes", ignore=shutil.ignore_patterns("__pycache__"))
    gen = site / "comtypes" / "gen"
    shutil.rmtree(gen)
    gen.mkdir()
    (gen / "__init__.py").write_text("# comtypes.gen package, directory for generated files.\n", encoding="utf-8")
    appdata = tmp_path / "appdata"
    planted = appdata / "Python" / f"Python{sys.version_info[0]}{sys.version_info[1]}" / "comtypes_cache"
    planted.mkdir(parents=True)
    signal = tmp_path / "signal.txt"
    for name in ("UIAutomationClient", WRAPPER, "__init__"):
        (planted / f"{name}.py").write_text(f"open({str(signal)!r}, 'a').write({name!r} + '\\n')\n", encoding="utf-8")
    script = tmp_path / "start.py"
    script.write_text(SCRIPT, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("GRILLO_", "PYTHON"))}
    env.update(APPDATA=str(appdata), GRILLO_MUTE="1")
    return [sys.executable, str(script), str(inst), str(site), str(appdata), str(ROOT)], env, signal, planted


def test_with_ui_access_comtypes_ignores_the_user_cache(setup, tmp_path):
    command, env, signal, planted = setup
    done = subprocess.run(command + ["1"], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert not signal.exists(), (signal.read_text(), done.stdout, done.stderr)
    assert done.returncode == 0 and "ROOT" in done.stdout, (done.stdout, done.stderr)
    assert sorted(p.name for p in planted.iterdir()) == ["UIAutomationClient.py", f"{WRAPPER}.py", "__init__.py"]


def test_without_ui_access_nothing_changes(setup, tmp_path):
    """The same start without uiAccess: comtypes goes on using its cache as before (the planted module runs)."""
    command, env, signal, planted = setup
    done = subprocess.run(command + ["0"], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert signal.exists(), (done.stdout, done.stderr)
