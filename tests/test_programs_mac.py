# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The program of a window on macOS (app_modules/programs.py): the module registry and the system meter ask it at
every focus, so it must not reach for the Windows libraries."""

import os
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")


@pytest.fixture
def programs():
    from grillo.app_modules import programs

    programs._cache.clear()
    yield programs
    programs._cache.clear()


def test_the_name_of_a_process_is_its_executable(programs):
    import psutil

    assert programs.name(os.getpid()) == os.path.basename(psutil.Process().exe()).lower()
    assert programs.name(0) == ""


def test_a_window_gives_the_program_of_its_app(programs, monkeypatch):
    from grillo.mac import ax

    monkeypatch.setattr(ax, "pid", lambda w: os.getpid() if w == 7 else 0)
    assert programs.for_window(7) == programs.name(os.getpid())
    assert programs.for_window(8) == ""  # a window number met by nobody
    assert programs.for_window(0) == ""


def test_a_mac_window_has_no_class(programs):
    assert programs.window_class_of(7) == ""
    assert programs.window_class_of(0) == ""
