# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The signature of an element for Grillo+E: on the Mac the window's frame comes from the accessibility tree."""

import sys

import pytest

from grillo import labels

mac = pytest.mark.skipif(sys.platform != "darwin", reason="solo su macOS")


@mac
def test_signature_mac_without_id(monkeypatch):
    from grillo.mac import ax

    monkeypatch.setattr(labels, "program", lambda pid: "finder")
    monkeypatch.setattr(ax, "rect", lambda w: (100, 200, 900, 800))
    d = {"pid": 42, "tipo": 50000, "classe": "AXButton", "rect": (130, 220, 24, 24)}
    assert labels.signature(d, 5) == "finder|50000|AXButton|3,2,3,3"


@mac
def test_signature_mac_default_window(monkeypatch):
    from grillo.mac import ax

    monkeypatch.setattr(labels, "program", lambda pid: "finder")
    monkeypatch.setattr(ax, "foreground", lambda: 9)
    monkeypatch.setattr(ax, "rect", lambda w: (100, 200, 900, 800) if w == 9 else (0, 0, 1, 1))
    d = {"pid": 42, "tipo": 50000, "classe": "AXButton", "rect": (130, 220, 24, 24)}
    assert labels.signature(d).endswith("|AXButton|3,2,3,3")


def test_signature_with_id_unchanged(monkeypatch):
    monkeypatch.setattr(labels, "program", lambda pid: "finder")
    assert labels.signature({"pid": 42, "tipo": 50000, "id_auto": "ok"}) == "finder|50000|id=ok"
    assert labels.signature({"pid": 0, "tipo": 1}) is None
    assert labels.signature({"pid": 42, "tipo": 1, "rect": (1, 2)}) is None
