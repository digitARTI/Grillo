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
    assert elevation._resolve(str(link / "kernel32.dll")).lower() == os.path.join(target, "kernel32.dll").lower()
    assert elevation.trusted_file(str(link / "kernel32.dll")) is True
    os.rmdir(link)


def test_untrusted_outside_roots():
    elevation = pytest.importorskip("grillo.elevation")
    assert elevation.trusted_file(os.path.join(os.getcwd(), "avvio.py")) is False
    assert elevation.trusted_file(r"C:\Tests\nothing_here.dll") is False
    assert elevation.trusted_file("") is False


def test_trusted_file_missing_file_is_false():
    elevation = pytest.importorskip("grillo.elevation")
    assert elevation.trusted_file(os.path.join(os.environ["SystemRoot"], "System32", "no_such_grillo.dll")) is False
