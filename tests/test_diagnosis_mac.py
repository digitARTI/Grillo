# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""grillo/mac/diagnosis.py: what an app gives to the reader on the Mac, without its texts. The apps are fake trees, as in
test_mac_events.py. Only on macOS (PyObjC)."""

import os
import sys
import threading
import time
from collections import Counter

import pytest

if sys.platform != "darwin":
    pytest.skip("solo su macOS", allow_module_level=True)
pytest.importorskip("ApplicationServices")

from test_mac_events import Node, fake_ax  # noqa: E402, F401

from grillo import diagnosis  # noqa: E402
from grillo.mac import ax, events  # noqa: E402
from grillo.mac import diagnosis as mac  # noqa: E402

TEXTS = ("Luisa", "segreto", "aiutino", "Segreteria", "+39", "lettera")
PID = 42


@pytest.fixture
def app(fake_ax, monkeypatch):  # noqa: F811
    """An app with a window: a field with the focus, a button and a list. Returns the Node of the app."""
    place = {"AXPosition": (0, 0), "AXSize": (50, 20)}
    field = Node("AXTextField", AXTitle="Scrivi a Luisa", AXValue="testo segreto", AXHelp="aiutino",
                 AXRoleDescription="Segreteria di Luisa", AXIdentifier="lettera", AXSelectedTextRange=(0, 0), **place)
    unknown = Node("AXSomethingNew", AXTitle="Luisa", AXRoleDescription="Segreteria", **place)
    button = Node("AXButton", AXTitle="Invia a Luisa", AXIdentifier="_NS:12", **place)
    window = Node("AXWindow", [Node("AXGroup", [field, unknown], **place), button], AXSubrole="AXStandardWindow",
                  AXTitle="Lettera a Luisa", AXPosition=(0, 0), AXSize=(500, 500))
    other = Node("AXWindow", AXTitle="Luisa", AXSubrole="AXDialog")
    a = Node("AXApplication", AXFocusedWindow=window, AXFocusedUIElement=field, AXWindows=[window, other])
    a.window, a.other, a.field = window, other, field
    numbers = {id(window): 7, id(other): 8, id(a): 9}
    monkeypatch.setattr(ax, "attrs", lambda el, names, strict=False: [el.get(n) for n in names])
    monkeypatch.setattr(ax, "app", lambda pid: a)
    monkeypatch.setattr(ax, "number", lambda pid, w: numbers.get(id(w), 7))
    monkeypatch.setattr(ax, "element", lambda n: {7: window, 8: other, 9: a}.get(n))
    monkeypatch.setattr(ax, "pid", lambda n: PID if n in (7, 8, 9) else 0)
    monkeypatch.setattr(ax, "same", lambda x, y: x is y)
    monkeypatch.setattr(mac.Mac, "program", lambda self, pid: "TextEdit" if pid == PID else "?")
    monkeypatch.setattr(mac.Mac, "version", lambda self, pid: "1.20")
    monkeypatch.setattr(mac.Mac, "processor", lambda self, pid: "arm64")
    monkeypatch.setattr(diagnosis, "WAIT_FIRST", 0.01)
    monkeypatch.setattr(diagnosis, "WAIT_SECOND", 0.01)
    return a


def photograph(pid=PID, **k):
    lines = []
    diagnosis.photograph(lines.append, pid, **k)
    return "\n".join(lines)


def test_the_photograph_of_an_app(app):
    out = photograph()
    assert "WINDOW: TextEdit (process 42), class AXWindow:AXStandardWindow, title «<15 characters>»" in out
    assert "Program version: version 1.20" in out and "Processor: arm64" in out and "administrator" not in out
    assert "class AXTextField" in out and "--- reading 2 ---" in out and "Tree: 4 elements;" in out
    assert "at the cursor: exposed, line «<13 characters>»" in out
    assert "Grillo+B would say" in out and "1 x AXWindow:AXDialog, TextEdit (42)" in out
    assert "ERROR" not in out, out
    assert [t for t in TEXTS if t in out] == []


def test_with_texts_they_are_there(app):
    assert "testo segreto" in photograph(texts=True)


def test_the_number_of_the_request_is_the_process(app):
    """The numbers of the windows (ax.number) mean nothing in another process: the reader sends the process."""
    assert mac.Mac().window(PID) == 7 and mac.Mac().window(0) == 0


def test_an_app_without_a_window_is_read_all_the_same(app):
    app.values.update(AXFocusedWindow=None, AXMainWindow=None, AXWindows=None)
    assert mac.Mac().window(PID) == 9 and mac.Mac().in_front() == 9
    assert "class AXApplication" in photograph()


def test_an_app_that_does_not_answer_is_said(app, monkeypatch):
    def hung(*a, **k):
        raise ax.Hung("AXRole")

    monkeypatch.setattr(ax, "answer", hung)
    out = photograph()
    assert "Focus: ERROR, Grillo would stay mute: Hung" in out and "ERROR in «tree»: Hung" in out


def test_a_window_behind(app, monkeypatch):
    monkeypatch.setattr(mac.Mac, "in_front", lambda self: 8)
    out = photograph()
    assert "no longer in front" in out and "Tree: 4 elements" in out and "Focus:" not in out


def test_without_text_at_the_cursor(app):
    del app.field.values["AXSelectedTextRange"]
    assert "at the cursor: NOT exposed (no AXSelectedTextRange): arrows mute" in photograph()


def test_the_card_of_the_reader_has_no_identifier_chosen_for_a_person():
    """Mail, Messages and the pages write in AXIdentifier what they want: also a phone number."""
    card = {"tipo": 50004, "classe": "AXTextField", "hwnd": 3, "id_auto": "Luisa"}
    assert diagnosis.element_card(card)["id_auto"] == "<5 characters>"
    assert diagnosis.element_card({**card, "id_auto": "_NS:12"})["id_auto"] == "_NS:12"
    assert diagnosis.element_card(card)["classe"] == "AXTextField"


def heard(names, monkeypatch):
    """The lines and the counts after these notifications, without an observer."""
    monkeypatch.setattr(events._Notifications, "__init__", lambda self: None)
    lines, changes = [], Counter()
    listener = mac.Events(mac.Mac(), lines.append, changes)
    for name, element in names:
        listener._one(name, element, None, 0.0)
    return "\n".join(lines), changes


def test_the_notifications_are_written_without_texts(app, monkeypatch):
    out, changes = heard([("AXFocusedUIElementChanged", app.field), (events._SWITCHED, None), ("AXWindowCreated", app.other),
                          ("AXValueChanged", app.field), ("AXValueChanged", app.field)], monkeypatch)
    assert "[AX] AXFocusedUIElementChanged: TextEdit (42), class AXTextField" in out
    assert "[AX] another app in front: TextEdit (42)" in out
    assert "AXWindowCreated (Grillo does not listen to it): TextEdit" in out
    assert changes == {("TextEdit", "AXValueChanged"): 2}
    assert [t for t in TEXTS if t in out] == []


def test_all_that_the_reader_hears_is_listened_to():
    assert set(events.Signals.NAMES) <= set(mac.Events.NAMES)


def test_the_recorder_on_the_mac(app, monkeypatch):
    monkeypatch.setattr(mac.Mac, "listen", lambda self, events, write, changes, texts: [])
    monkeypatch.setattr(events, "Announcements", lambda f: type("A", (), {"ready_flag": threading.Event()})())
    lines, stop = [], threading.Event()
    threading.Timer(0.6, stop.set).start()
    recorder = diagnosis.Recorder(lines.append, first=PID)
    recorder._listening = threading.current_thread()
    recorder.run(stop, 30)
    out = "\n".join(lines)
    assert out.count("WINDOW: TextEdit") == 1 and "Windows examined: 1" in out  # the first one is the one in front


def test_the_questions_leave_the_reader_as_it_was():
    """The reader would pay for a property more at every key."""
    before = list(events.FIELDS)
    diagnosis.load()
    assert events.FIELDS == before


def test_a_real_program():
    m = mac.Mac()
    assert m.program(os.getpid()).lower().startswith("python")
    assert m.processor(os.getpid()).split(",")[0] in ("arm64", "x86_64")
    assert m.program(99999999) == "?" and m.version(99999999) == "-"


def test_a_process_that_has_gone_does_not_hold_it():
    begin, lines = time.monotonic(), []
    diagnosis.diagnose_window(mac.Mac(), *diagnosis.load()[1:], lines.append, mac.Mac().window(99999999), False, stay=False)
    assert "--- reading 2 ---" in "\n".join(lines) and time.monotonic() - begin < 15
