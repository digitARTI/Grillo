# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The default module on macOS (grillo/app_modules): the text at the cursor and the open menus are asked to the Mac's
engine (grillo/mac/events.py), not to UI Automation. Seen live: the arrows in TextEdit said nothing, and every look
with a menu said crashed on ctypes.windll."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")


def test_the_default_module_reads_the_text_with_the_mac_engine(monkeypatch):
    from grillo.app_modules import Module
    from grillo.mac import events

    monkeypatch.setattr(events, "text_at_cursor", lambda unit: f"unit {unit}")
    monkeypatch.setattr(events, "line_and_position", lambda: ("ciao", 2))
    monkeypatch.setattr(events, "line_with_selection", lambda: ("ciao", 2, (0, 1)))
    monkeypatch.setattr(events, "selection", lambda: "ci")
    m = Module(None)
    assert m.text_at_cursor({}, 1) == "unit 1"
    assert m.line_and_position({}) == ("ciao", 2)
    assert m.line_with_selection({}) == ("ciao", 2, (0, 1))
    assert m.selection({}) == "ci"


def test_the_default_module_asks_the_mac_whether_a_menu_is_open(monkeypatch):
    from grillo.app_modules import Module
    from grillo.mac import events

    open_ = [True]
    monkeypatch.setattr(events, "menu_open", lambda: open_[0])
    m = Module(None)
    item = {"menu": True, "classe_menu": "AXMenu"}
    assert m.menu_open(item) is True
    open_[0] = False
    assert m.menu_open(item) is False
    assert m.menu_open({"nome": "documento"}) is False  # the last thing said was not a menu item


@pytest.mark.parametrize("program, module", [("audacity", "audacity"), ("soffice.bin", "predefinito"),
                                             ("taskmgr", "predefinito"), ("msedge", "predefinito"),
                                             ("reaper", "reaper"),
                                             ("activity monitor", "activity_monitor")])
def test_on_the_mac_the_windows_modules_never_apply(program, module):
    """LibreOffice, the console, the Task Manager and Java ask UI Automation, IAccessible2 or the Java bridge: on the
    Mac they would crash. REAPER only keeps its letters silent, which holds everywhere, and Audacity's fields have a
    reading of the Mac (tests/test_mac_audacity.py). The web pages are for
    the Mac's own browsers (tests/test_reader_web_mac.py), not for the Windows name of Edge."""
    from grillo.app_modules import Registry

    r = Registry.stock(None, window_name=lambda h: program)
    assert r.for_device({"classe": "SunAwtFrame", "java": True}, 1).name == module
