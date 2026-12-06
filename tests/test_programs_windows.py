# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the program name from a pid (app_modules/programs.py): one place for the module registry,
the web page, the labels and the braille rules. They need Windows; elsewhere they are skipped."""

import os
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


@pytest.fixture
def programs():
    from grillo.app_modules import programs  # really imported: if it is missing, the test fails instead of skipping

    return programs


def test_the_name_of_the_current_process(programs):
    assert programs.executable(os.getpid()).endswith(".exe")
    assert programs.name(os.getpid()) == programs.executable(os.getpid()).removesuffix(".exe")


def test_a_pid_that_does_not_exist_has_no_name(programs):
    assert programs.executable(0) == "" and programs.name(0) == "" and programs.for_window(0) == ""


def test_without_exe_the_name_stays_as_it_is(programs, monkeypatch):
    monkeypatch.setattr(programs, "_read", lambda pid: "soffice.bin")
    programs._cache.clear()
    assert programs.executable(7) == "soffice.bin" and programs.name(7) == "soffice.bin"


def test_the_cache_does_not_grow_beyond_so_many(programs, monkeypatch):
    monkeypatch.setattr(programs, "_read", lambda pid: f"p{pid}.exe")
    programs._cache.clear()
    for pid in range(programs.MAX_ENTRIES + 50):
        programs.executable(pid + 1)
    assert len(programs._cache) <= programs.MAX_ENTRIES + 1


def test_the_labels_keep_the_name_with_exe(programs, monkeypatch):
    from grillo import labels

    monkeypatch.setattr(programs, "_read", lambda pid: "msedge.exe")
    programs._cache.clear()
    assert labels.program(9) == "msedge.exe"


def test_the_web_module_applies_to_the_page_browsers():
    from grillo import web
    from grillo.app_modules.web import WebModule

    assert WebModule(None).programs == {b.removesuffix(".exe") for b in web.BROWSER} == {"msedge", "chrome"}
