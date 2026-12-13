# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""grillo_lettore.exe, the launcher of the core (nativo/lettore/): it starts only `grillo --core`, isolated.

The tests use grillo_lettore_prova.exe, the same program with uiAccess="false" in its manifest (no signature, no
secure folder needed). It goes into tmp_path/python/ next to a copy of the .venv's python312.dll, as the package
puts grillo_lettore.exe in python\\. tmp_path is then the install folder: a copy of grillo\\ goes next to python\\.
The package has a whole Python in python\\; here a python312._pth points it at the .venv's base and site-packages.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "nativo" / "grillo_lettore_prova.exe"
REAL_DLL = ROOT / "nativo" / "liblouis" / "liblouis.dll"  # loads without side effects: the stand-in DLL
WAIT = 60


def _install(root: Path, code: str | None = None) -> Path:
    """An install folder in root: python\\ with the launcher, and grillo\\ (the repo's, or a package whose
    __main__.py is code). Returns the launcher's path."""
    py = root / "python"
    py.mkdir(parents=True)
    shutil.copy2(LAUNCHER, py / "grillo_lettore_prova.exe")  # first: without the program the tests fail here
    base = Path(sys.base_prefix)
    for dll in base.glob("*.dll"):  # python312.dll, python3.dll and the vcruntime140 it needs
        shutil.copy2(dll, py / dll.name)
    site = Path(sys.prefix) / "Lib" / "site-packages"
    lines = [base / "Lib", base / "DLLs", site, site / "win32", site / "win32" / "lib", site / "Pythonwin"]
    (py / "python312._pth").write_text("\n".join(map(str, lines)) + "\nimport site\n", encoding="utf-8")
    if code is None:
        shutil.copytree(ROOT / "grillo", root / "grillo", ignore=shutil.ignore_patterns("__pycache__"))
    else:
        (root / "grillo").mkdir()
        (root / "grillo" / "__init__.py").write_text("", encoding="utf-8")
        (root / "grillo" / "__main__.py").write_text(code, encoding="utf-8")
    return py / "grillo_lettore_prova.exe"


def _environment(tmp_path: Path, **extra: str) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GRILLO_")}
    env.update(GRILLO_CHANNEL="", GRILLO_MUTE="1", GRILLO_SETTINGS=str(tmp_path / "impostazioni.json"))
    env.update(extra)
    return env


def _run(exe: Path, *args: str, env: dict) -> subprocess.CompletedProcess:
    return subprocess.run([str(exe), *args], env=env, cwd=exe.parent.parent, capture_output=True, timeout=WAIT)


def _reader_log(root: Path) -> str:
    log = root / "logs" / "reader.log"
    return log.read_text(encoding="utf-8") if log.exists() else ""


def test_launcher_runs_core_flag(tmp_path):
    exe = _install(tmp_path / "inst")
    done = _run(exe, env=_environment(tmp_path))
    log = _reader_log(tmp_path / "inst")
    assert "Starting the screen reader (Grillo core)" in log, (done, log)
    assert done.returncode != 0  # without a channel the core cannot connect and stops at once


def test_launcher_ignores_arguments(tmp_path):
    exe = _install(tmp_path / "inst")
    _run(exe, "--settings", env=_environment(tmp_path))
    root = tmp_path / "inst"
    assert "Starting the screen reader (Grillo core)" in _reader_log(root)
    assert not (root / "logs" / "interface.log").exists()


def test_launcher_ignores_pythonpath(tmp_path):
    fake = tmp_path / "fake"
    (fake / "grillo").mkdir(parents=True)
    marker = tmp_path / "fake_loaded.txt"
    (fake / "grillo" / "__init__.py").write_text(f"open({str(marker)!r}, 'w').close()\n", encoding="utf-8")
    exe = _install(tmp_path / "inst")
    _run(exe, env=_environment(tmp_path, PYTHONPATH=str(fake)))
    assert not marker.exists()
    assert "Starting the screen reader (Grillo core)" in _reader_log(tmp_path / "inst")


# The process the launcher starts loads a DLL by name, as a library that calls LoadLibraryW("liblouis.dll")
# would, and writes what it sees. Python's ctypes.CDLL already leaves PATH out, so LoadLibraryW is called
# directly: only the launcher's SetDefaultDllDirectories keeps PATH out of it.
PROBE = """\
import ctypes, json, os, sys
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.LoadLibraryW.restype = ctypes.c_void_p
handle = k.LoadLibraryW("liblouis.dll")
with open(os.environ["PROBE_OUT"], "w", encoding="utf-8") as f:
    json.dump({"loaded": bool(handle), "error": ctypes.get_last_error(), "argv": sys.argv[1:], "path0": sys.path[0],
               "isolated": sys.flags.isolated, "utf8": sys.flags.utf8_mode,
               "env": sorted(n for n in os.environ if n.upper().startswith(("PYTHON", "QT_")))}, f)
"""


def _probe(tmp_path: Path, run) -> dict:
    dlls = tmp_path / "in_path"
    dlls.mkdir()
    shutil.copy2(REAL_DLL, dlls / "liblouis.dll")
    out = tmp_path / "probe.json"
    env = _environment(tmp_path, PROBE_OUT=str(out), PATH=f"{dlls};{os.environ.get('PATH', '')}",
                       PYTHONSTARTUP="x", QT_PLUGIN_PATH=str(dlls), PYTHONHOME=str(dlls))
    done = run(env)
    assert out.exists(), done
    return json.loads(out.read_text(encoding="utf-8"))


def test_launcher_ignores_user_path_dll(tmp_path):
    exe = _install(tmp_path / "inst", PROBE)
    seen = _probe(tmp_path, lambda env: _run(exe, "--settings", env=env))
    assert not seen["loaded"] and seen["error"] == 126  # ERROR_MOD_NOT_FOUND
    assert seen["argv"] == ["--core"] and Path(seen["path0"]) == tmp_path / "inst"
    assert seen["isolated"] and seen["utf8"]
    assert seen["env"] == []


def test_the_probe_sees_path_without_the_launcher(tmp_path):
    """The check above means something: with python.exe the same DLL in PATH is loaded."""
    _install(tmp_path / "inst", PROBE)
    seen = _probe(tmp_path, lambda env: subprocess.run(
        [sys.executable, "-I", "-c", "import runpy, sys; sys.path.insert(0, '.'); runpy.run_module('grillo', "
                           "run_name='__main__')"], env=env, cwd=tmp_path / "inst", capture_output=True, timeout=WAIT))
    assert seen["loaded"]
