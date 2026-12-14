# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Task Manager module on the real window. A test for the live session: it is skipped unless Task Manager
is open on the Performance tab and readable (it runs elevated, or Grillo has uiAccess), so the daily suite
skips it. It catches what the fake trees cannot: in the live test of 2026-12-14 the control view of UI
Automation hid the page containers, and Grillo+Shift+G always said there was no chart."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


def _window() -> int:
    import ctypes

    return ctypes.windll.user32.FindWindowW("TaskManagerWindow", None)


def test_the_open_performance_page_has_charts():
    from grillo.app_modules import taskmgr

    window = _window()
    if not window:
        pytest.skip("Gestione attività non è aperta")
    root = taskmgr.TaskManagerModule(None)._root(window)
    by_aid, _charts = taskmgr._scan(root)
    if "tabctrl" not in by_aid:
        pytest.skip("Gestione attività non si legge: serve un processo elevato oppure è ridotta a icona o nella vista compatta")
    if not any(a.endswith("_entry_0") or a.startswith("dashSidebar") for a in by_aid):
        pytest.skip("Gestione attività non è sulla scheda Prestazioni")
    page = taskmgr.page_charts(root, {})
    assert page is not None, "la scheda Prestazioni è aperta ma il modulo non la riconosce"
    refs, start = page
    assert refs and 0 <= start < len(refs)


def test_alive_sees_the_window():
    from grillo.app_modules import taskmgr

    if not _window():
        pytest.skip("Gestione attività non è aperta")
    assert taskmgr.alive()
