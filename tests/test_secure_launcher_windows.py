# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""grillo_protetto.exe, the secure desktop launcher (nativo/protetto/): Windows starts it for the assistive technology
registered under ATs\\grillo. It goes on to `python -m grillo --secure-desktop` only as SYSTEM on the Winlogon
desktop; every other start (the copies Windows starts in the user's session, as the user, on the Default desktop) exits
at once with its own code, before Python loads.

The install is laid out as the package lays it out: python\\ with the launcher next to python312.dll, grillo\\ next to
python\\. The grillo here is a fake whose __main__.py writes a file: the file must never appear.
"""

import ctypes
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from ctypes import wintypes
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "nativo" / "grillo_protetto.exe"
NOT_SYSTEM, NOT_WINLOGON, USER_CAN_CHANGE = 130, 131, 132
COMPILE = ROOT / "nativo" / "protetto" / "compila.ps1"


def _install(root: Path) -> tuple[Path, Path]:
    """An install folder in root: python\\ with the launcher and the .venv base's DLLs, and a fake grillo whose
    __main__.py writes a marker. Returns the launcher's path and the marker's."""
    py = root / "python"
    py.mkdir(parents=True)
    shutil.copy2(LAUNCHER, py / LAUNCHER.name)  # first: without the program the tests fail here
    for dll in Path(sys.base_prefix).glob("*.dll"):  # python312.dll, python3.dll and the vcruntime140 it needs
        shutil.copy2(dll, py / dll.name)
    marker = root / "grillo_ran.txt"
    (root / "grillo").mkdir()
    (root / "grillo" / "__init__.py").write_text("", encoding="utf-8")
    (root / "grillo" / "__main__.py").write_text(f"open({str(marker)!r}, 'w').close()\n", encoding="utf-8")
    return py / LAUNCHER.name, marker


def test_launcher_exits_outside_system(tmp_path):
    exe, marker = _install(tmp_path / "inst")
    start = time.monotonic()
    done = subprocess.run([str(exe), "--secure-desktop"], cwd=tmp_path, capture_output=True, timeout=30)
    elapsed = time.monotonic() - start
    assert done.returncode == NOT_SYSTEM, done
    assert elapsed < 1, elapsed
    assert not marker.exists()
    assert done.stdout == b""


@pytest.fixture(scope="module")
def path_check(tmp_path_factory):
    """The test build of the launcher (compila.ps1 -Prova, never shipped): it runs only the check made before
    python312.dll is loaded, on the file named by GRILLO_PROVA_FILE, with this process's token instead of the session
    user's (the real path needs SYSTEM on Winlogon). Its exit code: 0 or 132."""
    out = tmp_path_factory.mktemp("prova") / "grillo_protetto_prova.exe"
    done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(COMPILE), "-Prova",
                           "-Uscita", str(out)], capture_output=True, text=True, timeout=600)
    if "vcvars64.bat not found" in done.stdout + done.stderr:
        pytest.skip("MSVC is not installed")
    assert done.returncode == 0 and out.is_file(), done

    def check(path: Path) -> int:
        return subprocess.run([str(out)], env={**os.environ, "GRILLO_PROVA_FILE": str(path)}, capture_output=True,
                              timeout=30).returncode
    return check


def test_launcher_refuses_a_python_the_user_can_change(path_check, tmp_path):
    """/DIR=C:\\Grillo or any folder the user can write: python312.dll could be anybody's. 132 before loading it."""
    exe, _marker = _install(tmp_path / "inst")
    assert path_check(exe.parent / "python312.dll") == USER_CAN_CHANGE


def _program_files_files() -> list[Path]:
    base = Path(os.environ.get("ProgramW6432") or os.environ["ProgramFiles"])
    names = ["Windows NT/Accessories/wordpad.exe", "Windows Defender/MpCmdRun.exe", "Windows Mail/wab.exe",
             "Internet Explorer/iexplore.exe", "Windows Media Player/wmplayer.exe"]
    return [base / name for name in names if (base / name).is_file()]


def test_launcher_accepts_what_only_the_administrators_change(path_check):
    from grillo import elevation

    files = _program_files_files()
    if not files:
        pytest.skip("no known file in Program Files")
    for path in files:
        expected = 0 if elevation.trusted_file(str(path)) else USER_CAN_CHANGE
        assert path_check(path) == expected, path
    assert any(path_check(path) == 0 for path in files)


def test_launcher_refuses_what_is_outside_program_files_or_behind_a_link(path_check, tmp_path):
    system = Path(os.environ["SystemRoot"]) / "System32" / "kernel32.dll"
    assert path_check(system) == USER_CAN_CHANGE   # protected, but not Program Files: not where Grillo installs
    files = _program_files_files()
    if not files:
        pytest.skip("no known file in Program Files")
    link = tmp_path / "giunzione"
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(files[0].parent)], capture_output=True)
    assert made.returncode == 0, made
    try:
        assert path_check(link / files[0].name) == USER_CAN_CHANGE   # the user could point the link elsewhere
    finally:
        os.rmdir(link)
    assert path_check(tmp_path / "missing.dll") == USER_CAN_CHANGE


def _powershell(script: str) -> subprocess.CompletedProcess:
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                          text=True, timeout=60)


@pytest.mark.skipif(os.environ.get("GRILLO_PROVA_SYSTEM") != "1",
                    reason="creates and removes a one-off task as SYSTEM: only with GRILLO_PROVA_SYSTEM=1, after the "
                           "user's yes")
def test_launcher_as_system_off_winlogon(tmp_path):
    """A scheduled task as SYSTEM runs off the Winlogon desktop (session 0): the launcher exits with 131."""
    exe, marker = _install(tmp_path / "inst")
    name = f"GrilloProvaProtetto-{uuid.uuid4()}"
    created = _powershell(
        f"$a = New-ScheduledTaskAction -Execute '{exe}'; "
        f"$p = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest; "
        f"Register-ScheduledTask -TaskName '{name}' -Action $a -Principal $p | Out-Null; "
        f"Start-ScheduledTask -TaskName '{name}'")
    try:
        assert created.returncode == 0, created
        result = None
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            info = _powershell(f"$i = Get-ScheduledTaskInfo -TaskName '{name}'; "
                               f"(Get-ScheduledTask -TaskName '{name}').State; $i.LastTaskResult")
            state, last = info.stdout.split()[:2]
            if state == "Ready" and last != "267011":  # 267011: SCHED_S_TASK_HAS_NOT_RUN
                result = int(last)
                break
            time.sleep(0.5)
        assert result == NOT_WINLOGON, info
        assert not marker.exists()
    finally:
        _powershell(f"Unregister-ScheduledTask -TaskName '{name}' -Confirm:$false")
    assert _powershell(f"Get-ScheduledTask -TaskName '{name}'").returncode != 0  # the task is gone


def _embedded_manifest(exe: Path) -> str:
    """The manifest in the program's resources (RT_MANIFEST, id 1), read without running it."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LoadLibraryExW.restype = wintypes.HMODULE
    kernel32.LoadLibraryExW.argtypes = (wintypes.LPCWSTR, wintypes.HANDLE, wintypes.DWORD)
    kernel32.FindResourceW.restype = wintypes.HANDLE
    kernel32.FindResourceW.argtypes = (wintypes.HMODULE, ctypes.c_void_p, ctypes.c_void_p)
    kernel32.SizeofResource.restype = wintypes.DWORD
    kernel32.SizeofResource.argtypes = (wintypes.HMODULE, wintypes.HANDLE)
    kernel32.LoadResource.restype = wintypes.HANDLE
    kernel32.LoadResource.argtypes = (wintypes.HMODULE, wintypes.HANDLE)
    kernel32.LockResource.restype = ctypes.c_void_p
    kernel32.LockResource.argtypes = (wintypes.HANDLE,)
    kernel32.FreeLibrary.argtypes = (wintypes.HMODULE,)
    # LOAD_LIBRARY_AS_DATAFILE | LOAD_LIBRARY_AS_IMAGE_RESOURCE: only the resources, no code
    module = kernel32.LoadLibraryExW(str(exe), None, 0x2 | 0x20)
    assert module, ctypes.get_last_error()
    try:
        found = kernel32.FindResourceW(module, 1, 24)  # MAKEINTRESOURCE(1), RT_MANIFEST
        assert found, ctypes.get_last_error()
        size = kernel32.SizeofResource(module, found)
        data = kernel32.LockResource(kernel32.LoadResource(module, found))
        return ctypes.string_at(data, size).decode("utf-8")
    finally:
        kernel32.FreeLibrary(module)


def test_launcher_has_no_ui_access_and_no_elevation_request():
    manifest = _embedded_manifest(LAUNCHER)
    assert 'level="asInvoker"' in manifest
    assert 'uiAccess="false"' in manifest
    # /MANIFESTUAC:NO: none added by the linker (it writes <ms_asmv3:requestedExecutionLevel ...></...>)
    assert len(re.findall(r"<(?:\w+:)?requestedExecutionLevel\b", manifest)) == 1, manifest
