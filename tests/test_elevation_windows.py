# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Elevation and uiAccess detection: Windows is required (python -m pytest tests/test_elevation_windows.py)."""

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
