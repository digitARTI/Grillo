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

# The core (grillo.__main__) needs psutil, which the GitHub tests do not install: without it these tests skip.
pytest.importorskip("psutil")

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

ROOT = Path(__file__).resolve().parents[1]
WRAPPER = "_944DE083_8FB8_45CF_BCB7_C477ACB2F897_0_1_0"   # the module comtypes generates for UIAutomationCore.dll

# In a process of its own: an installation (sys.prefix) whose comtypes\gen is empty and cannot be written, as in
# Program Files, so comtypes falls back to the user's cache, here in tmp_path. Then the core starts up to the import
# of comtypes.gen.UIAutomationClient.
SCRIPT = r'''
import importlib.util, os, sys
inst, site, appdata, root, mode, ui_access = sys.argv[1:7]
sys.prefix = sys.exec_prefix = inst
sys.path[:0] = [site, root]
import comtypes
assert os.path.dirname(comtypes.__file__).startswith(site), comtypes.__file__
spec = importlib.util.spec_from_file_location(
    "comtypes.client._code_cache", os.path.join(os.path.dirname(comtypes.__file__), "client", "_code_cache.py"))
cache = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = cache
spec.loader.exec_module(cache)
if mode == "read-only":
    cache._is_writeable = lambda path: False  # comtypes\gen of the installation: not writable
elif mode == "missing":                       # no comtypes\gen in the installation, and it cannot be created there
    real_mkdir = os.mkdir
    def mkdir(path, *a, **k):
        if os.path.basename(str(path)) == "gen":
            raise PermissionError(13, "Access is denied", str(path))
        return real_mkdir(path, *a, **k)
    os.mkdir = mkdir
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


def _install(tmp_path, mode="read-only", plant=True):
    """The installation (comtypes\\gen: "read-only" with only __init__.py, "missing", or "written" with only
    __init__.py and really not writable), the user's cache (planted modules that leave a signal) and the command."""
    inst = tmp_path / "inst"
    site = inst / "Lib" / "site-packages"
    source = Path(importlib.util.find_spec("comtypes").origin).parent
    shutil.copytree(source, site / "comtypes", ignore=shutil.ignore_patterns("__pycache__"))
    gen = site / "comtypes" / "gen"
    shutil.rmtree(gen, ignore_errors=True)  # a fresh install of comtypes has no gen yet
    if mode != "missing":
        gen.mkdir()
        (gen / "__init__.py").write_text("# comtypes.gen package, directory for generated files.\n", encoding="utf-8")
    appdata = tmp_path / "appdata"
    planted = appdata / "Python" / f"Python{sys.version_info[0]}{sys.version_info[1]}" / "comtypes_cache"
    appdata.mkdir()
    signal = tmp_path / "signal.txt"
    if plant:
        planted.mkdir(parents=True)
        for name in ("UIAutomationClient", WRAPPER, "__init__"):
            (planted / f"{name}.py").write_text(f"open({str(signal)!r}, 'a').write({name!r} + '\\n')\n", encoding="utf-8")
    script = tmp_path / "start.py"
    script.write_text(SCRIPT, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("GRILLO_", "PYTHON"))}
    env.update(APPDATA=str(appdata), GRILLO_MUTE="1")
    return [sys.executable, str(script), str(inst), str(site), str(appdata), str(ROOT), mode], env, signal, planted


@pytest.fixture
def setup(tmp_path):
    return _install(tmp_path)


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


def test_with_ui_access_and_no_gen_folder_the_core_still_reads(tmp_path):
    """An installation without comtypes\\gen, as the packages before tools/create_package.py generated it: comtypes
    makes a "memory-only" package whose only folder is the user's cache, and with that dropped GetModule failed with
    IndexError (comtypes\\client\\_generate.py, g.__path__[0])."""
    command, env, signal, planted = _install(tmp_path, mode="missing")
    done = subprocess.run(command + ["1"], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert "IndexError" not in done.stderr, done.stderr
    assert done.returncode == 0 and "ROOT" in done.stdout, (done.stdout, done.stderr)
    assert not signal.exists()


@pytest.fixture
def denied(tmp_path):
    """comtypes\\gen of the installation that this user really cannot write (os.access still says it can)."""
    command, env, signal, planted = _install(tmp_path, mode="written", plant=False)
    gen = tmp_path / "inst" / "Lib" / "site-packages" / "comtypes" / "gen"
    sid = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True,
                         check=True).stdout.strip().split(",")[-1].strip('"')
    subprocess.run(["icacls", str(gen), "/deny", f"*{sid}:(OI)(CI)(WD,AD,WA,WEA,DC)"], capture_output=True, check=True)
    yield command, env, planted, gen
    subprocess.run(["icacls", str(gen), "/remove:d", f"*{sid}", "/T"], capture_output=True)


def test_without_ui_access_a_gen_folder_it_cannot_write_sends_comtypes_to_the_cache(denied, tmp_path):
    """The package's comtypes\\gen in Program Files, for the fallback core or the assistant: comtypes believes it
    can write there (os.access), so Grillo sends it to the user's cache as comtypes itself would."""
    command, env, planted, gen = denied
    assert os.access(gen, os.W_OK)
    done = subprocess.run(command + ["0"], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0 and "ROOT" in done.stdout, (done.stdout, done.stderr)
    assert (planted / "UIAutomationClient.py").is_file()
    assert sorted(p.name for p in gen.glob("*.py")) == ["__init__.py"]   # nothing generated there


def test_create_package_generates_what_the_package_check_wants(tmp_path):
    for name in ("dotenv", "PIL", "packaging"):
        pytest.importorskip(name)
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import create_package
        import package_check
    finally:
        sys.path.remove(str(ROOT / "tools"))
    package = tmp_path / "pkg"
    site = package / package_check.COMTYPES_GEN.parent.parent
    source = Path(importlib.util.find_spec("comtypes").origin).parent
    shutil.copytree(source, site / "comtypes", ignore=shutil.ignore_patterns("__pycache__", "gen"))
    assert package_check.comtypes_problem(package)
    create_package.generate_comtypes(Path(sys.executable), site)
    assert package_check.comtypes_problem(package) is None
    assert not (site / "comtypes" / "gen" / "__pycache__").exists()


def test_with_ui_access_and_the_package_gen_no_cache_in_the_profile(denied, tmp_path):
    """With the package's comtypes\\gen (tools/create_package.py) comtypes does not even create the user's cache:
    its own check (os.access) finds the folder writable, and the core with uiAccess then generates in memory."""
    command, env, planted, gen = denied
    done = subprocess.run(command + ["1"], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0 and "ROOT" in done.stdout, (done.stdout, done.stderr)
    assert not planted.exists() and not (tmp_path / "appdata" / "Python").exists()
    assert sorted(p.name for p in gen.glob("*.py")) == ["__init__.py"]
