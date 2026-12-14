# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Elevation and uiAccess detection: Windows is required (python -m pytest tests/test_elevation_windows.py)."""

import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


def test_has_ui_access_false_for_normal_python():
    elevation = pytest.importorskip("grillo.elevation")
    assert elevation.has_ui_access() is False
    assert elevation.has_ui_access() is False  # from memory


def test_foreground_elevated_returns_bool_or_none():
    elevation = pytest.importorskip("grillo.elevation")
    assert elevation.foreground_elevated() in (True, False, None)


def test_trusted_file_system32():
    elevation = pytest.importorskip("grillo.elevation")
    root = os.environ["SystemRoot"]
    assert elevation.trusted_file(os.path.join(root, "System32", "kernel32.dll")) is True


def test_untrusted_file_in_user_folder(tmp_path):
    elevation = pytest.importorskip("grillo.elevation")
    dll = tmp_path / "windowsaccessbridge-64.dll"
    dll.write_bytes(b"MZ")
    assert elevation.trusted_file(str(dll)) is False


def test_untrusted_junction_into_user_folder(tmp_path, monkeypatch):
    """A path that looks like it is under a root but resolves outside: creating a junction inside Windows needs
    rights the tests do not have, so the resolution is simulated (elevation._resolve)."""
    elevation = pytest.importorskip("grillo.elevation")
    outside = tmp_path / "UAccCOM.dll"
    outside.write_bytes(b"MZ")
    looks_inside = os.path.join(os.environ["SystemRoot"], "System32", "grillo_fake", "UAccCOM.dll")
    real = elevation._resolve
    monkeypatch.setattr(elevation, "_resolve", lambda p: str(outside) if p == looks_inside else real(p))
    assert elevation.trusted_file(looks_inside) is False


def test_real_junction_is_resolved(tmp_path):
    """A real junction in a user folder that points into System32: what counts is where it leads."""
    elevation = pytest.importorskip("grillo.elevation")
    link = tmp_path / "link"
    target = os.path.join(os.environ["SystemRoot"], "System32")
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), target], capture_output=True)
    if done.returncode:
        pytest.skip(f"mklink /J failed: {done.stderr!r}")
    try:
        assert elevation._resolve(str(link / "kernel32.dll")).lower() == os.path.join(target, "kernel32.dll").lower()
        assert elevation.trusted_file(str(link / "kernel32.dll")) is True
    finally:
        os.rmdir(link)


def test_untrusted_outside_roots():
    elevation = pytest.importorskip("grillo.elevation")
    assert elevation.trusted_file(os.path.join(os.getcwd(), "avvio.py")) is False
    assert elevation.trusted_file(r"C:\Tests\nothing_here.dll") is False
    assert elevation.trusted_file("") is False


def test_trusted_file_missing_file_is_false():
    elevation = pytest.importorskip("grillo.elevation")
    assert elevation.trusted_file(os.path.join(os.environ["SystemRoot"], "System32", "no_such_grillo.dll")) is False


@pytest.fixture
def locked(tmp_path, monkeypatch):
    """A folder and a file in it, owned by SYSTEM, without inheritance: everyone reads, SYSTEM can do everything, and
    to `writer` (a SID, optional) the file can be written. `owner` changes the owner of the file; `high` gives it the
    High no-write-up label. The folder stands in for a root (_root_of).
    Setting SYSTEM as owner needs SeRestorePrivilege (the administrator of the tests): enabled in this process only,
    and put back as it was at the end. At the end owner and rights go back to the current user, so pytest can delete."""
    elevation = pytest.importorskip("grillo.elevation")
    win32security = pytest.importorskip("win32security")
    import ntsecuritycon as n
    import win32api

    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(),
                                           win32security.TOKEN_ADJUST_PRIVILEGES | win32security.TOKEN_QUERY)
    try:
        restore = win32security.LookupPrivilegeValue(None, n.SE_RESTORE_NAME)
        before = win32security.AdjustTokenPrivileges(token, False, [(restore, n.SE_PRIVILEGE_ENABLED)])
        if win32api.GetLastError():
            pytest.skip("SeRestorePrivilege not available: SYSTEM cannot be set as owner")
    except Exception as e:
        pytest.skip(f"SeRestorePrivilege not available: {e}")
    me = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
    system, everyone = (win32security.ConvertStringSidToSid(s) for s in ("S-1-5-18", "S-1-1-0"))
    folder = tmp_path / "root"
    folder.mkdir()
    dll = folder / "library.dll"
    dll.write_bytes(b"MZ")
    inherit = n.OBJECT_INHERIT_ACE | n.CONTAINER_INHERIT_ACE
    flags = win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION

    def protect(path, owner, entries):
        dacl = win32security.ACL()
        for sid, mask, ace_flags in entries:
            dacl.AddAccessAllowedAceEx(win32security.ACL_REVISION_DS, ace_flags, mask, sid)
        win32security.SetNamedSecurityInfo(str(path), win32security.SE_FILE_OBJECT,
                                           flags | win32security.PROTECTED_DACL_SECURITY_INFORMATION, owner, None, dacl, None)

    def lock(writer=None, owner=None, high=False):
        read = n.FILE_GENERIC_READ | n.FILE_GENERIC_EXECUTE
        protect(folder, system, [(everyone, read, inherit), (system, n.FILE_ALL_ACCESS, inherit)])
        protect(dll, owner or system, [(everyone, read, 0), (system, n.FILE_ALL_ACCESS, 0)]
                + ([(writer, n.FILE_GENERIC_WRITE | n.DELETE, 0)] if writer is not None else []))
        if high:
            sacl = win32security.ACL()
            sacl.AddMandatoryAce(win32security.ACL_REVISION_DS, 0, win32security.SYSTEM_MANDATORY_LABEL_NO_WRITE_UP,
                                 win32security.ConvertStringSidToSid("S-1-16-12288"))
            win32security.SetNamedSecurityInfo(str(dll), win32security.SE_FILE_OBJECT,
                                               win32security.LABEL_SECURITY_INFORMATION, None, None, None, sacl)
        return str(dll)

    monkeypatch.setattr(elevation, "_root_of", lambda real: str(folder))
    try:
        yield elevation, lock, token, me
    finally:
        try:
            for path in (folder, dll):
                protect(path, me, [(me, n.FILE_ALL_ACCESS, inherit if path == folder else 0)])
        finally:
            win32security.AdjustTokenPrivileges(token, False, before)


def _logon_sid(token):
    import win32security

    for sid, attributes in win32security.GetTokenInformation(token, win32security.TokenGroups):
        if attributes & 0xC0000000 == 0xC0000000:   # SE_GROUP_LOGON_ID
            return sid
    pytest.skip("no logon SID in the token")


def test_untrusted_when_a_token_group_can_write(locked):
    """The logon SID (S-1-5-5-x-y) of the current user can write the file: a normal program of that user can."""
    elevation, lock, token, me = locked
    assert elevation.trusted_file(lock(_logon_sid(token))) is False


def test_untrusted_when_local_can_write(locked):
    import win32security

    elevation, lock, token, me = locked
    local = win32security.ConvertStringSidToSid("S-1-2-0")
    if not any(sid == local for sid, _ in win32security.GetTokenInformation(token, win32security.TokenGroups)):
        pytest.skip("LOCAL is not among the groups of this token (an SSH logon is not local)")
    assert elevation.trusted_file(lock(local)) is False


def test_trusted_when_only_system_can_write(locked):
    elevation, lock, token, me = locked
    assert elevation.trusted_file(lock()) is True


def test_untrusted_when_owned_by_user(locked):
    """No ACE lets the user write, but the owner can always change the rights (implicit WRITE_DAC)."""
    elevation, lock, token, me = locked
    assert elevation.trusted_file(lock(owner=me)) is False


def test_trusted_user_owned_with_high_nowriteup_label(locked):
    """Owned by the user but labelled High no-write-up: a medium program cannot touch it, not even the rights."""
    elevation, lock, token, me = locked
    try:
        path = lock(owner=me, high=True)
    except Exception as e:   # setting a label above one's own integrity is refused
        pytest.skip(f"the High label cannot be set: {e}")
    assert elevation.trusted_file(path) is True
