# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""grillo_lettore.exe, the launcher of the core (nativo/lettore/): it starts only `grillo --core`, isolated.

The tests use grillo_lettore_prova.exe, the same program with uiAccess="false" in its manifest (no signature, no
secure folder needed). The install is laid out as the package lays it out (tools/create_package.py): python\\ with
the launcher next to python312.dll, the Lib of the .venv's base (without LIB_SKIP) and its DLLs, no ._pth; grillo\\
next to python\\. Lib is copied once per session and each install reaches it through a junction. Its
site-packages holds grillo.pth, as in the package, and a .pth that adds the .venv's site-packages in place of
the libraries the package copies.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

# The core (grillo.__main__) needs psutil, which the GitHub tests do not install: without it these tests skip.
pytest.importorskip("psutil")

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "nativo" / "grillo_lettore_prova.exe"
REAL_DLL = ROOT / "nativo" / "liblouis" / "liblouis.dll"  # loads without side effects: the stand-in DLL
WAIT = 60
SOURCE = (ROOT / "nativo" / "lettore" / "grillo_lettore.c").read_text(encoding="utf-8")


def _source_list(name: str) -> set[str]:
    """A NULL-terminated list of names in the launcher's source (KEEP, GRILLO), upper-cased like os.environ."""
    body = re.search(rf"\*{name}\[\] = \{{(.*?)\}};", SOURCE, re.S).group(1)
    return {n.upper() for n in re.findall(r'L"([^"]+)"', body)}


GRILLO_VARS = _source_list("GRILLO")
REBUILT = {n.upper() for n in ("SystemRoot", "windir", "SystemDrive", "COMSPEC", "PATH", "PATHEXT", "ProgramFiles",
                               "ProgramFiles(x86)", "ProgramW6432", "CommonProgramFiles", "CommonProgramFiles(x86)",
                               "CommonProgramW6432", "ProgramData", "ALLUSERSPROFILE", "PUBLIC")}
KEPT = _source_list("KEEP") | GRILLO_VARS | REBUILT


@pytest.fixture(scope="session")
def shared_lib(tmp_path_factory) -> Path:
    """The package's python\\Lib, once per session."""
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        from create_package import LIB_SKIP
    finally:
        sys.path.remove(str(ROOT / "tools"))
    base = Path(sys.base_prefix) / "Lib"
    lib = tmp_path_factory.mktemp("python") / "Lib"
    shutil.copytree(base, lib, ignore=lambda d, names: [n for n in names if Path(d) == base and n in LIB_SKIP])
    site = lib / "site-packages"
    site.mkdir()
    (site / "grillo.pth").write_text("../../..\n", encoding="utf-8")  # as create_package.copy_libraries
    venv_site = Path(sys.prefix) / "Lib" / "site-packages"  # its .pth files too (pywin32)
    (site / "venv.pth").write_text(f"import site; site.addsitedir({str(venv_site)!r})\n", encoding="utf-8")
    return lib


def _install(root: Path, lib: Path, code: str | None = None) -> Path:
    """An install folder in root: python\\ with the launcher, and grillo\\ (the repo's, or a package whose
    __main__.py is code). Returns the launcher's path."""
    py = root / "python"
    py.mkdir(parents=True)
    shutil.copy2(LAUNCHER, py / "grillo_lettore_prova.exe")  # first: without the program the tests fail here
    base = Path(sys.base_prefix)
    for dll in base.glob("*.dll"):  # python312.dll, python3.dll and the vcruntime140 it needs
        shutil.copy2(dll, py / dll.name)
    import _winapi

    _winapi.CreateJunction(str(lib), str(py / "Lib"))
    _winapi.CreateJunction(str(base / "DLLs"), str(py / "DLLs"))
    if code is None:
        shutil.copytree(ROOT / "grillo", root / "grillo", ignore=shutil.ignore_patterns("__pycache__"))
    else:
        (root / "grillo").mkdir()
        (root / "grillo" / "__init__.py").write_text("", encoding="utf-8")
        (root / "grillo" / "__main__.py").write_text(code, encoding="utf-8")
    return py / "grillo_lettore_prova.exe"


def _environment(tmp_path: Path, **extra: str) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GRILLO_")}
    env.update(GRILLO_CHANNEL="", GRILLO_MUTE="1")
    # The user's settings stay untouched: APPDATA and LOCALAPPDATA of their own.
    for name in ("APPDATA", "LOCALAPPDATA"):
        (tmp_path / name).mkdir(exist_ok=True)
        env[name] = str(tmp_path / name)
    env.update(extra)
    return env


def _run(exe: Path, *args: str, env: dict, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([str(exe), *args], env=env, cwd=cwd or exe.parent.parent, capture_output=True,
                          timeout=WAIT)


def _reader_log(root: Path) -> str:
    log = root / "logs" / "reader.log"
    return log.read_text(encoding="utf-8") if log.exists() else ""


def test_launcher_runs_core_flag(tmp_path, shared_lib):
    exe = _install(tmp_path / "inst", shared_lib)
    done = _run(exe, env=_environment(tmp_path))
    log = _reader_log(tmp_path / "inst")
    assert "Starting the screen reader (Grillo core)" in log, (done, log)
    assert done.returncode not in (0, 120, 121, 122, 123)  # without a channel the core cannot connect and stops


def test_launcher_ignores_arguments(tmp_path, shared_lib):
    exe = _install(tmp_path / "inst", shared_lib)
    _run(exe, "--settings", env=_environment(tmp_path))
    root = tmp_path / "inst"
    assert "Starting the screen reader (Grillo core)" in _reader_log(root)
    assert not (root / "logs" / "interface.log").exists()


def test_launcher_ignores_pythonpath(tmp_path, shared_lib):
    fake = tmp_path / "fake"
    (fake / "grillo").mkdir(parents=True)
    marker = tmp_path / "fake_loaded.txt"
    (fake / "grillo" / "__init__.py").write_text(f"open({str(marker)!r}, 'w').close()\n", encoding="utf-8")
    exe = _install(tmp_path / "inst", shared_lib)
    _run(exe, env=_environment(tmp_path, PYTHONPATH=str(fake)))
    assert not marker.exists()
    assert "Starting the screen reader (Grillo core)" in _reader_log(tmp_path / "inst")


def test_launcher_ignores_pyvenv_launcher(tmp_path, shared_lib):
    """__PYVENV_LAUNCHER__ becomes Python's executable even with -I: its ._pth and the pyvenv.cfg next to it would
    decide sys.path and the site-packages, whose .pth files run code."""
    marker = tmp_path / "evil_ran.txt"
    x = tmp_path / "x"
    evil_site = x / "Lib" / "site-packages"
    evil_site.mkdir(parents=True)
    (evil_site / "evil.pth").write_text(f"import os; open({str(marker)!r}, 'w').close()\n", encoding="utf-8")
    (x / "bin").mkdir()
    base = Path(sys.base_prefix)
    (x / "bin" / "a._pth").write_text(f"{base / 'Lib'}\n{base / 'DLLs'}\n{evil_site}\nimport site\n", encoding="utf-8")
    (x / "pyvenv.cfg").write_text(f"home = {base}\ninclude-system-site-packages = false\n", encoding="utf-8")
    exe = _install(tmp_path / "inst", shared_lib)
    done = _run(exe, env=_environment(tmp_path, __PYVENV_LAUNCHER__=str(x / "bin" / "a.exe")))
    assert not marker.exists(), done
    assert "Starting the screen reader (Grillo core)" in _reader_log(tmp_path / "inst")


# The process the launcher starts loads a DLL by name, as a library that calls LoadLibraryW("liblouis.dll")
# would, and writes what it sees. Python's ctypes.CDLL already leaves PATH out, so LoadLibraryW is called
# directly: only the launcher's SetDefaultDllDirectories keeps PATH out of it.
PROBE = """\
import ctypes, json, os, sys
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.LoadLibraryW.restype = ctypes.c_void_p
handle = k.LoadLibraryW("liblouis.dll")
with open(os.path.join(sys.path[0], "probe.json"), "w", encoding="utf-8") as f:
    json.dump({"loaded": bool(handle), "error": ctypes.get_last_error(), "argv": sys.argv[1:], "path0": sys.path[0],
               "isolated": sys.flags.isolated, "utf8": sys.flags.utf8_mode, "cwd": os.getcwd(),
               "env": dict(os.environ)}, f)
"""


def _probe(tmp_path: Path, run, **extra: str) -> dict:
    """Runs the probe with a stand-in liblouis.dll first in PATH."""
    dlls = tmp_path / "in_path"
    dlls.mkdir()
    shutil.copy2(REAL_DLL, dlls / "liblouis.dll")
    out = tmp_path / "inst" / "probe.json"  # the probe writes it in the install folder (sys.path[0])
    env = _environment(tmp_path, PATH=f"{dlls};{os.environ.get('PATH', '')}", **extra)
    done = run(env)
    assert out.exists(), done
    return json.loads(out.read_text(encoding="utf-8"))


def _probe_launcher(tmp_path: Path, lib: Path, *args: str, cwd: Path | None = None, **extra: str) -> dict:
    """The probe through the launcher."""
    exe = _install(tmp_path / "inst", lib, PROBE)
    return _probe(tmp_path, lambda env: _run(exe, *args, env=env, cwd=cwd), **extra)


@pytest.mark.parametrize("argument, passed", [
    ("0f0e0d0c-0b0a-4908-8706-050403020100", True),
    ("  0f0e0d0c-0b0a-4908-8706-050403020100 ", True),
    ("0F0E0D0C-0B0A-4908-8706-050403020100", False),            # not as Python writes it
    ("0f0e0d0c-0b0a-1908-8706-050403020100", False),            # not a uuid4
    ("0f0e0d0c-0b0a-4908-8706-050403020100 --settings", False),
    ("0f0e0d0c-0b0a-4908-8706-0504030201'0", False),
    ("--start-file 0f0e0d0c-0b0a-4908-8706-050403020100", False),
])
def test_launcher_passes_only_a_uuid(tmp_path, shared_lib, argument, passed):
    """The only argument the core can get: the uuid of the start file (core_launch.py), checked by the launcher."""
    exe = _install(tmp_path / "inst", shared_lib, PROBE)
    seen = _probe(tmp_path, lambda env: subprocess.run(f'"{exe}" {argument}', env=env, cwd=tmp_path / "inst",
                                                       capture_output=True, timeout=WAIT))
    expected = ["--core", "--start-file", argument.strip()] if passed else ["--core"]
    assert seen["argv"] == expected
    grillo = {n.upper() for n in seen["env"]} & GRILLO_VARS   # _environment gives GRILLO_CHANNEL and GRILLO_MUTE
    assert grillo == (set() if passed else {"GRILLO_CHANNEL", "GRILLO_MUTE"})


def test_launcher_ignores_user_path_dll(tmp_path, shared_lib):
    seen = _probe_launcher(tmp_path, shared_lib, "--settings", PYTHONSTARTUP="x", PYTHONHOME=str(tmp_path),
                           QT_PLUGIN_PATH=str(tmp_path), OPENSSL_CONF=str(tmp_path / "x.cnf"),
                           JAVA_HOME=str(tmp_path), _PYTHON_SYSCONFIGDATA_NAME="x")
    assert not seen["loaded"] and seen["error"] == 126  # ERROR_MOD_NOT_FOUND
    assert seen["argv"] == ["--core"] and Path(seen["path0"]) == tmp_path / "inst"
    assert seen["isolated"] and seen["utf8"]
    names = {n.upper() for n in seen["env"]}
    assert not names - KEPT
    assert names & GRILLO_VARS == {"GRILLO_CHANNEL", "GRILLO_MUTE"}


def test_launcher_drops_test_only_vars(tmp_path, shared_lib):
    """The settings and policies files of the tests would get around the machine's policies."""
    seen = _probe_launcher(tmp_path, shared_lib, GRILLO_SETTINGS=str(tmp_path / "s.json"),
                           GRILLO_IMPOSTAZIONI=str(tmp_path / "s.json"), GRILLO_POLICIES="none",
                           GRILLO_CRITERI="none", GRILLO_WHATEVER="1")
    names = {n.upper() for n in seen["env"]}
    assert not names & {"GRILLO_SETTINGS", "GRILLO_IMPOSTAZIONI", "GRILLO_POLICIES", "GRILLO_CRITERI",
                        "GRILLO_WHATEVER"}
    assert "GRILLO_MUTE" in names


def test_launcher_sets_cwd_to_install(tmp_path, shared_lib):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    seen = _probe_launcher(tmp_path, shared_lib, cwd=elsewhere)
    assert Path(seen["cwd"]) == tmp_path / "inst"


def test_launcher_rebuilds_system_vars(tmp_path, shared_lib):
    fake = tmp_path / "fake_windows"
    (fake / "System32").mkdir(parents=True)
    seen = _probe_launcher(tmp_path, shared_lib, COMSPEC=str(fake / "System32" / "cmd.exe"), SystemRoot=str(fake),
                           windir=str(fake), PATHEXT=".PY;.EXE", SystemDrive="Z:", ProgramFiles=str(fake),
                           PROGRAMDATA=str(fake), ALLUSERSPROFILE=str(fake), PUBLIC=str(fake),
                           CommonProgramFiles=str(fake), **{"ProgramFiles(x86)": str(fake)})
    env = {k.upper(): v for k, v in seen["env"].items()}
    windows = os.path.realpath(os.environ["SystemRoot"])
    assert os.path.normcase(env["SYSTEMROOT"]) == os.path.normcase(windows) == os.path.normcase(env["WINDIR"])
    assert os.path.normcase(env["COMSPEC"]) == os.path.normcase(os.path.join(windows, "System32", "cmd.exe"))
    assert env["PATHEXT"].startswith(".COM;.EXE;.BAT;.CMD")
    path = [os.path.normcase(p) for p in env["PATH"].split(";")]
    assert path == [os.path.normcase(p) for p in (os.path.join(windows, "System32"), windows,
                                                   os.path.join(windows, "System32", "Wbem"),
                                                   str(tmp_path / "inst" / "nativo"))]
    assert env["SYSTEMDRIVE"].upper() == windows[:2].upper()
    import winreg

    def machine(key: str, value: str) -> str:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
            return winreg.ExpandEnvironmentStrings(winreg.QueryValueEx(k, value)[0])

    current, profiles = r"SOFTWARE\Microsoft\Windows\CurrentVersion", \
        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList"
    real = {"PROGRAMFILES": machine(current, "ProgramFilesDir"),
            "PROGRAMFILES(X86)": machine(current, "ProgramFilesDir (x86)"),
            "COMMONPROGRAMFILES": machine(current, "CommonFilesDir"),
            "PROGRAMDATA": machine(profiles, "ProgramData"), "ALLUSERSPROFILE": machine(profiles, "ProgramData"),
            "PUBLIC": machine(profiles, "Public")}
    for name, value in real.items():
        assert os.path.normcase(env[name]) == os.path.normcase(value), name
        assert str(fake).lower() not in env[name].lower()


def test_the_probe_sees_path_without_the_launcher(tmp_path, shared_lib):
    """The check on the DLL means something: with python.exe the same DLL in PATH is loaded."""
    _install(tmp_path / "inst", shared_lib, PROBE)
    seen = _probe(tmp_path, lambda env: subprocess.run(
        [sys.executable, "-I", "-c", "import runpy, sys; sys.path.insert(0, '.'); runpy.run_module('grillo', "
                                     "run_name='__main__')"], env=env, cwd=tmp_path / "inst", capture_output=True,
        timeout=WAIT))
    assert seen["loaded"]
