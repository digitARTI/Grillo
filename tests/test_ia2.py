# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the IAccessible2 base that do not depend on Windows (grillo/ia2.py)."""

import os
import sys

from grillo import ia2


def test_ia2_attributes_are_split():
    assert ia2.attributes("Formula:A1*2;Note:;rowindextext:2;") == {"Formula": "A1*2", "Note": "", "rowindextext": "2"}
    assert ia2.attributes("") == {}


def test_in_attributes_colon_and_semicolon_are_escaped_with_a_backslash():
    assert ia2.attributes(r"a\:b:c\;d;e:f\\;") == {"a:b": "c;d", "e": "f\\"}
    assert ia2.attributes("senza;") == {}                 # a piece without ":" is not an attribute


def test_reader_units_become_ia2_boundaries():
    # The UI Automation text units (events: character 0, word 2, line 3) and the IA2 boundaries.
    assert ia2.BOUNDARIES == {0: 0, 2: 1, 3: 4}


def _tried_type_libraries(monkeypatch, ui_access):
    """Which UAccCOM.dll comtypes is asked to read, with LibreOffice in the foreground from a user folder."""
    from types import ModuleType

    from grillo import elevation

    tried = []

    def get_module(path):
        tried.append(path)
        raise OSError("not a type library")

    comtypes, client = ModuleType("comtypes"), ModuleType("comtypes.client")
    client.GetModule, comtypes.client = get_module, client
    monkeypatch.setitem(sys.modules, "comtypes", comtypes)
    monkeypatch.setitem(sys.modules, "comtypes.client", client)
    monkeypatch.setattr(ia2, "_FOLDERS", ["/trusted/LibreOffice/program"])
    monkeypatch.setattr(ia2, "_types", [])
    monkeypatch.setattr(ia2, "_tried", set())
    monkeypatch.setattr(ia2.os.path, "isfile", lambda p: True)
    monkeypatch.setattr(elevation, "has_ui_access", lambda: ui_access)
    monkeypatch.setattr(elevation, "trusted_file", lambda p: p.startswith("/trusted/"))
    monkeypatch.setattr(elevation, "_resolve", lambda p: p)
    assert ia2.types("/home/user/LibreOffice/program") is None
    return tried


def test_with_ui_access_the_program_folder_of_a_user_is_not_read(monkeypatch):
    assert _tried_type_libraries(monkeypatch, True) == [os.path.join("/trusted/LibreOffice/program", "UAccCOM.dll")]


def test_without_ui_access_the_order_is_unchanged(monkeypatch):
    assert _tried_type_libraries(monkeypatch, False) == [
        os.path.join("/home/user/LibreOffice/program", "UAccCOM.dll"),
        os.path.join("/trusted/LibreOffice/program", "UAccCOM.dll")]
