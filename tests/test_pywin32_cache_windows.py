# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""With uiAccess the core must not read pywin32's cache in %TEMP%\\gen_py\\X.Y: a normal program can write there,
gencache reads its index (dicts.dat) with pickle and imports win32com.gen_py.<module> from there. Windows is required.

The control (without uiAccess, the venv has no win32com\\gen_py) shows that the planted files are really read: it is
the review's scenario, seen on this PC."""

import os
import pickle
import subprocess
import sys
from pathlib import Path

import pytest

# The core (grillo.__main__) needs psutil, which the GitHub tests do not install: without it these tests skip.
pytest.importorskip("psutil")

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

ROOT = Path(__file__).resolve().parents[1]
GEN = f"{sys.version_info[0]}.{sys.version_info[1]}"
# SAPI's typelib (sapi.dll, 5.4) and the interface win32com.client.Dispatch("SAPI.SpVoice") looks up in the index.
SAPI_TYPELIB = ("{C866CA3A-32F7-11D2-9602-00C04F8EE628}", 0, 5, 4)
SAPI_VOICE = "{269316D8-57BD-11D2-9EEE-00C04F797396}"   # ISpeechVoice

# In a process of its own, started as the core: prepare_core, then the voice as speech.py makes it.
SCRIPT = r'''
import os, sys
root, own, ui_access = sys.argv[1:4]
sys.path.insert(0, root)
from grillo import elevation
elevation._UI_ACCESS[:] = [ui_access == "1"]
elevation._pywin32_gen_dir = lambda: own     # the installation's win32com\gen_py (tools/create_package.py)
from grillo import __main__ as grillo_main
grillo_main.prepare_core()
import win32com
print("GEN", win32com.__gen_path__, flush=True)
import win32com.client
voice = win32com.client.Dispatch("SAPI.SpVoice")
print("VOICE", type(voice).__name__)
'''


class _Plant:
    """Unpickled, it creates the signal file: code from a pickle."""

    def __init__(self, signal):
        self.signal = signal

    def __reduce__(self):
        return open, (self.signal, "a")


def _run(tmp_path, ui_access: bool, how: str):
    """The planted %TEMP%\\gen_py\\X.Y ("pickle": a dicts.dat that runs code; "module": a valid index that leads to a
    planted module), the installation's gen_py as create_package makes it, and the run."""
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import package_check
    finally:
        sys.path.remove(str(ROOT / "tools"))
    temp = tmp_path / "temp"
    planted = temp / "gen_py" / GEN
    planted.mkdir(parents=True)
    signal = tmp_path / "signal.txt"
    if how == "pickle":
        (planted / "dicts.dat").write_bytes(pickle.dumps(_Plant(str(signal)), protocol=2))
    else:
        index = {SAPI_VOICE: SAPI_TYPELIB}
        (planted / "dicts.dat").write_bytes(pickle.dumps(1, protocol=2) + pickle.dumps(index, protocol=2))
        name = SAPI_TYPELIB[0][1:-1].upper() + "x{}x{}x{}".format(*SAPI_TYPELIB[1:])
        (planted / "__init__.py").write_text("", encoding="utf-8")
        (planted / f"{name}.py").write_text(f"open({str(signal)!r}, 'a').write('module')\n", encoding="utf-8")
    own = tmp_path / "inst" / "win32com" / "gen_py"
    own.mkdir(parents=True)
    (own / "__init__.py").write_text(package_check.PYWIN32_INIT, encoding="utf-8")
    (own / "dicts.dat").write_bytes(package_check.PYWIN32_INDEX)
    script = tmp_path / "core.py"
    script.write_text(SCRIPT, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("GRILLO_", "PYTHON"))}
    env.update(TEMP=str(temp), TMP=str(temp), GRILLO_MUTE="1")
    done = subprocess.run([sys.executable, str(script), str(ROOT), str(own), "1" if ui_access else "0"], env=env,
                          cwd=tmp_path, capture_output=True, text=True, timeout=120)
    return done, signal, own, planted


@pytest.mark.parametrize("how", ["pickle", "module"])
def test_with_ui_access_the_core_ignores_the_cache_in_temp(tmp_path, how):
    done, signal, own, planted = _run(tmp_path, True, how)
    assert not signal.exists(), (signal.read_text(), done.stdout, done.stderr)
    assert done.returncode == 0 and "VOICE" in done.stdout, (done.stdout, done.stderr)
    assert f"GEN {own}" in done.stdout, done.stdout
    assert sorted(p.name for p in own.iterdir()) == ["__init__.py", "dicts.dat"]    # nothing written there


@pytest.mark.parametrize("how", ["pickle", "module"])
def test_without_ui_access_pywin32_reads_temp(tmp_path, how):
    """The scenario of the review: with no win32com\\gen_py in the Python that runs (the .venv here, before the
    package had one), pywin32 reads %TEMP%\\gen_py: the planted pickle or module runs."""
    venv_gen = Path(sys.prefix) / "Lib" / "site-packages" / "win32com" / "gen_py"
    if venv_gen.exists():
        pytest.skip(f"{venv_gen} exists: pywin32 does not use %TEMP% here")
    done, signal, own, planted = _run(tmp_path, False, how)
    assert signal.exists(), (done.stdout, done.stderr)
    assert f"GEN {planted}" in done.stdout, done.stdout
