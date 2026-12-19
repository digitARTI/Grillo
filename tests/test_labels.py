# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The signature of an element for Grillo+E: on the Mac the window's frame comes from the accessibility tree."""

import sys

import pytest

from grillo import labels

mac = pytest.mark.skipif(sys.platform != "darwin", reason="solo su macOS")


def _frames(monkeypatch, frames: dict, front: int = 0):
    """The Mac's windows: number -> (left, top, right, bottom), asked as the app would answer."""
    from grillo.mac import ax

    monkeypatch.setattr(ax, "foreground", lambda: front)
    monkeypatch.setattr(ax, "element", lambda w: w if w in frames else None)
    monkeypatch.setattr(ax, "attr", lambda el, name: el if el in frames and name in ("AXPosition", "AXSize") else None)
    monkeypatch.setattr(ax, "frame", lambda p, s: frames.get(p))


@mac
def test_signature_mac_without_id(monkeypatch):
    monkeypatch.setattr(labels, "program", lambda pid: "finder")
    _frames(monkeypatch, {5: (100, 200, 900, 800)})
    d = {"pid": 42, "tipo": 50000, "classe": "AXButton", "rect": (130, 220, 24, 24)}
    assert labels.signature(d, 5) == "finder|50000|AXButton|3,2,3,3"


@mac
def test_signature_mac_default_window(monkeypatch):
    monkeypatch.setattr(labels, "program", lambda pid: "finder")
    _frames(monkeypatch, {9: (100, 200, 900, 800), 3: (0, 0, 50, 50)}, front=9)
    d = {"pid": 42, "tipo": 50000, "classe": "AXButton", "rect": (130, 220, 24, 24)}
    assert labels.signature(d).endswith("|AXButton|3,2,3,3")


@mac
def test_signature_mac_is_asked_in_time(monkeypatch, tmp_path):
    """An app that does not answer: no signature (not one that never matches), and no label saved."""
    from grillo.mac import events

    monkeypatch.setattr(labels, "program", lambda pid: "finder")
    _frames(monkeypatch, {5: (100, 200, 900, 800)})
    asked = []
    monkeypatch.setattr(events, "_ask", lambda fn, default, *a, **k: asked.append(fn) or default)
    d = {"pid": 42, "tipo": 50000, "classe": "AXButton", "rect": (130, 220, 24, 24)}
    assert labels.signature(d, 5) is None
    assert asked  # the frame is asked through the bounded question, not on the reader's thread
    store = labels.Labels(tmp_path / "labels.json")
    assert store.set(d, "Indietro") is False
    assert not (tmp_path / "labels.json").exists()


@mac
def test_signature_mac_without_a_frame(monkeypatch):
    monkeypatch.setattr(labels, "program", lambda pid: "finder")
    _frames(monkeypatch, {})
    d = {"pid": 42, "tipo": 50000, "classe": "AXButton", "rect": (130, 220, 24, 24)}
    assert labels.signature(d, 5) is None


def test_signature_given_origin(monkeypatch):
    """The window's origin, when already known (a whole window read), is not asked again."""
    monkeypatch.setattr(labels, "program", lambda pid: "finder")
    monkeypatch.setattr(labels, "window_origin", lambda w=None: pytest.fail("asked again"))
    d = {"pid": 42, "tipo": 50000, "classe": "AXButton", "rect": (130, 220, 24, 24)}
    assert labels.signature(d, origin=(100, 200)) == "finder|50000|AXButton|3,2,3,3"


def test_signature_windows_path(monkeypatch):
    """Windows: the window's rectangle from GetWindowRect, as before."""
    class User32:
        def GetForegroundWindow(self):
            return 77

        def GetWindowRect(self, hwnd, ref):
            assert hwnd == 77
            ref._obj.left, ref._obj.top = 100, 200
            return 1

    monkeypatch.setattr(labels, "WINDOWS", True)
    monkeypatch.setattr(labels, "user32", User32())
    monkeypatch.setattr(labels, "program", lambda pid: "notepad.exe")
    d = {"pid": 42, "tipo": 50000, "classe": "Button", "rect": (130, 220, 24, 24)}
    assert labels.signature(d) == "notepad.exe|50000|Button|3,2,3,3"


def test_signature_with_id_unchanged(monkeypatch):
    monkeypatch.setattr(labels, "program", lambda pid: "finder")
    assert labels.signature({"pid": 42, "tipo": 50000, "id_auto": "ok"}) == "finder|50000|id=ok"
    assert labels.signature({"pid": 0, "tipo": 1}) is None
    assert labels.signature({"pid": 42, "tipo": 1, "rect": (1, 2)}) is None


def test_a_whole_window_asks_its_origin_once(monkeypatch):
    """Grillo+B: the labels of the elements without a name use the window being read, its corner asked once."""
    reader = pytest.importorskip("grillo.reader")
    monkeypatch.setattr(labels, "program", lambda pid: "finder")
    asked = []
    monkeypatch.setattr(labels, "window_origin", lambda w=None: asked.append(w) or (100, 200))
    monkeypatch.setattr(reader.LABELS, "voices", {"finder|50000|AXButton|3,2,3,3": "Indietro",
                                                  "finder|50000|AXButton|7,2,3,3": "Avanti"})
    found = [{"nome": "", "tipo": 50000, "classe": "AXButton", "pid": 42, "rect": (130, 220, 24, 24)},
             {"nome": "", "tipo": 50000, "classe": "AXButton", "pid": 42, "rect": (162, 220, 24, 24)},
             {"nome": "", "tipo": 50000, "classe": "AXButton", "pid": 42, "rect": (500, 500, 24, 24)}]
    monkeypatch.setattr(reader.events, "descendants", lambda window: [dict(d) for d in found])
    phrases = reader._window_phrases(7)
    assert asked == [7]
    assert len(phrases) == 2 and phrases[0].startswith("Indietro") and phrases[1].startswith("Avanti")
