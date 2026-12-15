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
    python312.dll is loaded, on the file named by GRILLO_PROVA_FILE, with Program Files from HKLM or from
    GRILLO_PROVA_ROOT (root=) (the real path needs SYSTEM on Winlogon). Its exit code: 0 or 132."""
    out = tmp_path_factory.mktemp("prova") / "grillo_protetto_prova.exe"
    done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(COMPILE), "-Prova",
                           "-Uscita", str(out)], capture_output=True, text=True, timeout=600)
    if "vcvars64.bat not found" in done.stdout + done.stderr:
        pytest.skip("MSVC is not installed")
    assert done.returncode == 0 and out.is_file(), done

    def check(path: Path | None, root: Path | None = None, install: Path | None = None) -> int:
        env = {**os.environ}
        for name in ("GRILLO_PROVA_FILE", "GRILLO_PROVA_ROOT", "GRILLO_PROVA_INSTALL"):
            env.pop(name, None)
        if path is not None:
            env["GRILLO_PROVA_FILE"] = str(path)
        if root is not None:
            env["GRILLO_PROVA_ROOT"] = str(root)
        if install is not None:   # the whole step 6 on an install: python312.dll and the other code (I2)
            env["GRILLO_PROVA_INSTALL"] = str(install)
        return subprocess.run([str(out)], env=env, capture_output=True, timeout=30).returncode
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
        expected = 0 if elevation.admin_only(str(path)) else USER_CAN_CHANGE
        assert path_check(path) == expected, path
    assert any(path_check(path) == 0 for path in files)


def test_launcher_refuses_what_is_outside_program_files_or_behind_a_link(path_check, tmp_path):
    system = Path(os.environ["SystemRoot"]) / "System32" / "kernel32.dll"
    assert path_check(system) == USER_CAN_CHANGE   # protected, but not Program Files: not where Grillo installs
    from grillo import elevation

    assert elevation.admin_only(str(system)) is False
    files = _program_files_files()
    if not files:
        pytest.skip("no known file in Program Files")
    link = tmp_path / "giunzione"
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(files[0].parent)], capture_output=True)
    assert made.returncode == 0, made
    try:
        assert path_check(link / files[0].name) == USER_CAN_CHANGE   # the user could point the link elsewhere
        assert elevation.admin_only(str(link / files[0].name)) is False
    finally:
        os.rmdir(link)
    assert path_check(tmp_path / "missing.dll") == USER_CAN_CHANGE
    assert elevation.admin_only(str(tmp_path / "missing.dll"), program_files=str(tmp_path)) is False


# --- the rule on a tree of the test's, the same for the launcher (C) and elevation.admin_only (Python) ----------

SYSTEM, ADMINS, USERS, EVERYONE = "S-1-5-18", "S-1-5-32-544", "S-1-5-32-545", "S-1-1-0"
TRUSTED_INSTALLER = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"
CREATOR_OWNER = "S-1-3-0"


@pytest.fixture
def tree(tmp_path):
    """root\\sub\\python312.dll, standing in for Program Files\\Grillo\\python: the test sets owner and DACL of each
    (protected, no inheritance). A SYSTEM or TrustedInstaller owner needs SeRestorePrivilege (the administrator of
    the tests): enabled in this process only, put back at the end, when owner and rights go back to the current
    user so pytest can delete. Yields set(path, owner, entries) and the three paths."""
    win32security = pytest.importorskip("win32security")
    import ntsecuritycon as n
    import win32api

    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(),
                                           win32security.TOKEN_ADJUST_PRIVILEGES | win32security.TOKEN_QUERY)
    restore = win32security.LookupPrivilegeValue(None, n.SE_RESTORE_NAME)
    before = win32security.AdjustTokenPrivileges(token, False, [(restore, n.SE_PRIVILEGE_ENABLED)])
    if win32api.GetLastError():
        pytest.skip("SeRestorePrivilege not available: SYSTEM cannot be set as owner")
    me = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
    root = tmp_path / "root"
    sub = root / "sub"
    sub.mkdir(parents=True)
    dll = sub / "python312.dll"
    dll.write_bytes(b"MZ")
    flags = win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION | \
        win32security.PROTECTED_DACL_SECURITY_INFORMATION

    def set_(path, owner, entries):
        """entries: (SID text, mask, ACE flags) allowed, or None for a NULL DACL; owner: SID text."""
        dacl = None
        if entries is not None:
            dacl = win32security.ACL()
            for sid, mask, ace_flags in entries:
                dacl.AddAccessAllowedAceEx(win32security.ACL_REVISION_DS, ace_flags, mask,
                                           win32security.ConvertStringSidToSid(sid))
        win32security.SetNamedSecurityInfo(str(path), win32security.SE_FILE_OBJECT, flags,
                                           win32security.ConvertStringSidToSid(owner), None, dacl, None)

    read = n.FILE_GENERIC_READ | n.FILE_GENERIC_EXECUTE
    good = [(SYSTEM, n.FILE_ALL_ACCESS, 0), (ADMINS, n.FILE_ALL_ACCESS, 0), (TRUSTED_INSTALLER, n.FILE_ALL_ACCESS, 0),
            (USERS, read, 0)]

    def all_good():
        for path, owner in ((root, TRUSTED_INSTALLER), (sub, ADMINS), (dll, SYSTEM)):
            set_(path, owner, good)
    all_good()
    try:
        yield set_, good, all_good, (root, sub, dll), win32security.ConvertSidToStringSid(me)
    finally:
        try:
            for path in (dll, sub, root):
                set_(path, win32security.ConvertSidToStringSid(me), [(win32security.ConvertSidToStringSid(me),
                                                                      n.FILE_ALL_ACCESS, 0)])
        finally:
            win32security.AdjustTokenPrivileges(token, False, before)


def _both(path_check, root, dll) -> int:
    """The verdict of the launcher and of elevation.admin_only, which must agree: 0 or 132."""
    from grillo import elevation

    c = path_check(dll, root)
    python = elevation.admin_only(str(dll), program_files=str(root))
    assert (c == 0) is python, (c, python)
    return c


def test_admin_only_tree_passes(path_check, tree):
    _set, _good, _all_good, (root, _sub, dll), _me = tree
    assert _both(path_check, root, dll) == 0


def test_admin_only_ignores_inherit_only_creator_owner_and_deny(path_check, tree):
    """An inherit-only CREATOR OWNER (as on Program Files: only an administrator creates in an admin-only folder) and
    a deny ACE do not count."""
    import ntsecuritycon as n
    import win32security

    set_, good, _all_good, (root, sub, dll), _me = tree
    set_(root, TRUSTED_INSTALLER, good + [(CREATOR_OWNER, n.GENERIC_ALL, n.OBJECT_INHERIT_ACE | n.CONTAINER_INHERIT_ACE
                                                                          | n.INHERIT_ONLY_ACE)])
    dacl = win32security.ACL()
    # (a deny of everything to Everyone would deny reading the security too: that fails, as any error does)
    dacl.AddAccessDeniedAce(win32security.ACL_REVISION_DS, n.FILE_WRITE_DATA | n.DELETE,
                            win32security.ConvertStringSidToSid(USERS))
    for sid, mask, _flags in good:
        dacl.AddAccessAllowedAce(win32security.ACL_REVISION_DS, mask, win32security.ConvertStringSidToSid(sid))
    win32security.SetNamedSecurityInfo(str(dll), win32security.SE_FILE_OBJECT, win32security.DACL_SECURITY_INFORMATION
                                       | win32security.PROTECTED_DACL_SECURITY_INFORMATION, None, None, dacl, None)
    assert _both(path_check, root, dll) == 0


MODIFY = 0x1301BF


@pytest.mark.parametrize("where, ace_flags", [("sub", "CI IO"), ("sub", "OI IO"), ("sub", "OI CI IO"),
                                              ("root", "OI IO"), ("root", "CI IO")])
def test_admin_only_refuses_an_inherit_only_change_right_for_users(path_check, tree, where, ace_flags):
    """Users:(CI)(IO)(M) on the DLL's folder: the DLL and the chain look fine, but Lib, DLLs and site-packages would
    get a real Modify ACE. What a folder hands down counts as what it gives."""
    import ntsecuritycon as n

    set_, good, _all_good, (root, sub, dll), _me = tree
    bits = {"OI": n.OBJECT_INHERIT_ACE, "CI": n.CONTAINER_INHERIT_ACE, "IO": n.INHERIT_ONLY_ACE}
    flags = 0
    for word in ace_flags.split():
        flags |= bits[word]
    path, owner = {"sub": (sub, ADMINS), "root": (root, TRUSTED_INSTALLER)}[where]
    set_(path, owner, good + [(USERS, MODIFY, flags)])
    assert _both(path_check, root, dll) == USER_CAN_CHANGE


def test_admin_only_accepts_an_inherit_only_read_for_users(path_check, tree):
    import ntsecuritycon as n

    set_, good, _all_good, (root, sub, dll), _me = tree
    set_(sub, ADMINS, good + [(USERS, n.GENERIC_READ | n.GENERIC_EXECUTE,
                               n.OBJECT_INHERIT_ACE | n.CONTAINER_INHERIT_ACE | n.INHERIT_ONLY_ACE)])
    assert _both(path_check, root, dll) == 0


def _users_may(mask):
    import ntsecuritycon as n

    return {"write": n.FILE_GENERIC_WRITE, "generic write": n.GENERIC_WRITE, "generic all": n.GENERIC_ALL,
            "attributes": n.FILE_WRITE_ATTRIBUTES, "ea": n.FILE_WRITE_EA, "delete": n.DELETE, "dac": n.WRITE_DAC,
            "owner": n.WRITE_OWNER, "delete child": n.FILE_DELETE_CHILD}[mask]


@pytest.mark.parametrize("where", ["root", "sub", "dll"])
@pytest.mark.parametrize("right", ["write", "generic write", "generic all", "attributes", "ea", "delete", "dac",
                                   "owner", "delete child"])
def test_admin_only_refuses_a_change_right_for_users(path_check, tree, where, right):
    set_, good, _all_good, (root, sub, dll), _me = tree
    path = {"root": root, "sub": sub, "dll": dll}[where]
    owner = {"root": TRUSTED_INSTALLER, "sub": ADMINS, "dll": SYSTEM}[where]
    set_(path, owner, good + [(USERS, _users_may(right), 0)])
    expected = 0 if (where == "dll" and right == "delete child") else USER_CAN_CHANGE   # a file holds nothing
    assert _both(path_check, root, dll) == expected


@pytest.mark.parametrize("where", ["root", "sub", "dll"])
def test_admin_only_refuses_an_owner_that_is_not_admin(path_check, tree, where):
    set_, good, _all_good, (root, sub, dll), me = tree
    set_({"root": root, "sub": sub, "dll": dll}[where], me, good)   # the owner can always change the rights
    assert _both(path_check, root, dll) == USER_CAN_CHANGE
    set_({"root": root, "sub": sub, "dll": dll}[where], USERS, good)
    assert _both(path_check, root, dll) == USER_CAN_CHANGE


def test_admin_only_refuses_a_null_dacl_and_an_applying_creator_owner(path_check, tree):
    import ntsecuritycon as n
    import win32security

    set_, good, all_good, (root, sub, dll), _me = tree
    set_(sub, ADMINS, None)
    assert _both(path_check, root, dll) == USER_CAN_CHANGE
    all_good()
    # SetNamedSecurityInfo turns a CREATOR OWNER ACE that applies into one for the owner: SetFileSecurity keeps it
    dacl = win32security.ACL()
    for sid, mask, _flags in good + [(CREATOR_OWNER, n.FILE_GENERIC_READ, 0)]:
        dacl.AddAccessAllowedAce(win32security.ACL_REVISION_DS, mask, win32security.ConvertStringSidToSid(sid))
    sd = win32security.SECURITY_DESCRIPTOR()
    sd.SetSecurityDescriptorDacl(1, dacl, 0)
    win32security.SetFileSecurity(str(dll), win32security.DACL_SECURITY_INFORMATION, sd)
    assert _both(path_check, root, dll) == USER_CAN_CHANGE
    all_good()
    set_(dll, SYSTEM, good + [("S-1-3-4", n.FILE_GENERIC_READ, 0)])   # OWNER RIGHTS
    assert _both(path_check, root, dll) == USER_CAN_CHANGE


def test_admin_only_refuses_what_is_outside_the_root(path_check, tree, tmp_path):
    _set, _good, _all_good, (root, sub, dll), _me = tree
    assert _both(path_check, sub / "nothing", dll) == USER_CAN_CHANGE   # not under that root
    assert _both(path_check, root, sub / "missing.dll") == USER_CAN_CHANGE


def test_program_files_and_folders_under_it_pass_read_only(path_check):
    """The real C:\\Program Files and folders Windows made under it (owned by TrustedInstaller or Administrators),
    only read: the default ACL, with its inherit-only CREATOR OWNER, passes in C and in Python."""
    from grillo import elevation

    base = Path(os.environ.get("ProgramW6432") or os.environ["ProgramFiles"])
    names = ["Windows NT", "Windows NT/Accessories", "Common Files", "Windows Defender", "Windows Mail",
             "Internet Explorer"]
    folders = [base / name for name in names if (base / name).is_dir()]
    if not folders:
        pytest.skip("no known folder in Program Files")
    assert path_check(base) == 0 and elevation.admin_only(str(base)) is True
    verdicts = {folder: (path_check(folder), elevation.admin_only(str(folder))) for folder in folders}
    for folder, (c, python) in verdicts.items():
        assert (c == 0) is python, folder
    assert any(python for _c, python in verdicts.values()), verdicts


@pytest.fixture
def install(tree):
    """A whole install under the fake Program Files of tree: Grillo\\python (python312.dll, python3.dll,
    vcruntime140.dll, vcruntime140_1.dll, Lib\\site-packages, DLLs), Grillo\\grillo\\__main__.py, Grillo\\nativo; every
    folder and file admin-only. Yields set_, good, the fake Program Files and the install folder."""
    set_, good, _all_good, (root, sub, dll), me = tree
    grillo = root / "Grillo"
    files = ["python/python312.dll", "python/python3.dll", "python/vcruntime140.dll", "python/vcruntime140_1.dll",
             "grillo/__main__.py"]
    folders = ["python", "python/Lib", "python/Lib/site-packages", "python/DLLs", "grillo", "nativo"]
    made = [grillo] + [grillo / f for f in folders] + [grillo / f for f in files]
    for path in made:
        if path.suffix:
            path.write_bytes(b"MZ")
        else:
            path.mkdir()
    for path in made:
        set_(path, ADMINS, good)
    try:
        yield set_, good, root, grillo
    finally:
        for path in reversed(made):
            if path.exists():   # some tests remove a part
                set_(path, me, [(me, 0x1F01FF, 0)])


def _whole(path_check, root, grillo) -> int:
    """The launcher's whole step 6 and secure_desktop.code_trusted, which must agree."""
    from grillo import secure_desktop

    c = path_check(None, root, install=grillo)
    python = secure_desktop.code_trusted(grillo, program_files=str(root))
    assert (c == 0) is python, (c, python)
    return c


def test_the_whole_install_passes(path_check, install):
    _set, _good, root, grillo = install
    assert _whole(path_check, root, grillo) == 0


@pytest.mark.parametrize("part", ["python/Lib", "python/Lib/site-packages", "python/DLLs", "grillo", "nativo",
                                  "python/python3.dll", "python/vcruntime140.dll", "python/vcruntime140_1.dll",
                                  "grillo/__main__.py", "python/python312.dll"])
def test_the_whole_install_refuses_a_part_users_can_change(path_check, install, part):
    """Code loaded as SYSTEM outside python312.dll's chain: nativo is added to the DLL folders, grillo is imported
    before Python's own check runs, Lib and DLLs are the library. Each must be admin-only, or 132."""
    set_, good, root, grillo = install
    set_(grillo / part, ADMINS, good + [(USERS, MODIFY, 0)])
    assert _whole(path_check, root, grillo) == USER_CAN_CHANGE


@pytest.mark.parametrize("part", ["nativo", "python/python3.dll", "python/vcruntime140.dll",
                                  "python/vcruntime140_1.dll"])
def test_the_whole_install_without_an_optional_part(path_check, install, part):
    import shutil as _shutil

    _set, _good, root, grillo = install
    target = grillo / part
    if target.is_dir():
        _shutil.rmtree(target)
    else:
        target.unlink()
    assert _whole(path_check, root, grillo) == 0


@pytest.mark.parametrize("part", ["python/Lib", "python/Lib/site-packages", "python/DLLs", "grillo"])
def test_the_whole_install_needs_the_library_and_grillo(path_check, install, part):
    import shutil as _shutil

    _set, _good, root, grillo = install
    _shutil.rmtree(grillo / part)
    assert _whole(path_check, root, grillo) == USER_CAN_CHANGE


def test_the_real_install_layout_passes_if_present(path_check):
    """C:\\Program Files\\Grillo, when installed for all users: what the copy on the prompt checks."""
    from grillo import elevation

    base = Path(os.environ.get("ProgramW6432") or os.environ["ProgramFiles"]) / "Grillo"
    files = [base / "python" / "python312.dll", base / "grillo" / "__main__.py"]
    if not all(path.is_file() for path in files):
        pytest.skip("no install for all users")
    assert all(elevation.admin_only(str(path)) for path in files)
    assert path_check(files[0]) == 0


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
