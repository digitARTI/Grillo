# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The input desktop and SYSTEM, on Windows (python -m pytest tests/test_input_desktop_windows.py, also over SSH)."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


def test_input_desktop_name_is_text_or_none():
    desktop = pytest.importorskip("grillo.input_desktop")
    name = desktop.input_desktop_name()
    assert name is None or (isinstance(name, str) and name)


def test_secure_in_front_is_false_for_this_process():
    """The test never runs on the secure desktop."""
    desktop = pytest.importorskip("grillo.input_desktop")
    assert desktop.secure_in_front() is False


def test_is_system_false_over_ssh():
    elevation = pytest.importorskip("grillo.elevation")
    assert elevation.is_system() is False
    assert elevation.protected_process() is False
