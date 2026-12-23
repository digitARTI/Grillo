# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What the assistant asks Windows before it acts: whether a dialog stops the window, which control has the cursor,
whether one is inside another, all that is in the window. On real windows; no key is sent and nothing takes the
focus."""

import sys
from types import SimpleNamespace

import pytest

from real_window import real_window, with_screen

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")
EDIT, BUTTON, LABEL = "EDIT", "BUTTON", "STATIC"
MAIL = [(LABEL, "Destinatario", 0, (10, 10, 80, 20)), (EDIT, "anna@esempio.invalid", 0, (100, 10, 150, 20)),
        (LABEL, "Messaggio", 0, (10, 40, 80, 20)), (EDIT, "ciao", 0, (100, 40, 150, 20)),
        (BUTTON, "Invia", 0, (10, 70, 80, 25))]


@pytest.fixture
def screen():
    import comtypes.client

    comtypes.client.GetModule("UIAutomationCore.dll")
    from grillo import screen

    return screen


@pytest.fixture
def desktop():
    from grillo import desktop

    return desktop


def test_a_window_stopped_by_its_dialog(desktop, monkeypatch):
    import win32gui

    with real_window() as (top,):
        monkeypatch.setattr(win32gui, "GetForegroundWindow", lambda: 0)
        assert not desktop.blocked(top) and not desktop.dialog_over(top)
        win32gui.EnableWindow(top, False)
        # Whatever is in front: the dialog can have lost the front, the window stays stopped.
        assert desktop.blocked(top) and desktop.dialog_over(top)
    assert not desktop.blocked(top)  # closed: it is not a dialog that stops it


def test_a_window_that_belongs_to_another_is_over_it(desktop, monkeypatch):
    import win32con
    import win32gui

    with real_window() as (top,), real_window(title="Un'altra") as (other,):
        made = [win32gui.CreateWindow("#32770", "Dialogo", win32con.WS_POPUP, 0, 0, 50, 50, top, 0, 0, None)]
        made.append(win32gui.CreateWindow("#32770", "Secondo", win32con.WS_POPUP, 0, 0, 50, 50, made[0], 0, 0, None))
        try:
            for front, over in ((made[0], True), (made[1], True), (other, False), (top, False), (0, False)):
                monkeypatch.setattr(win32gui, "GetForegroundWindow", lambda front=front: front)
                assert desktop.dialog_over(top) is over
        finally:
            win32gui.DestroyWindow(made[1]), win32gui.DestroyWindow(made[0])


def test_one_element_inside_another(screen):
    with real_window(*MAIL) as (top, __, to, ___, body, send):
        window, field, other = (screen._uia().ElementFromHandle(h) for h in (top, to, body))
        again = screen._uia().ElementFromHandle(to)
        assert screen._holds(window, field) and screen._holds(field, again) and screen._same(field, again)
        assert not screen._holds(field, window) and not screen._holds(field, other) and not screen._same(field, other)
        assert not screen._holds(None, field) and not screen._holds(field, None) and not screen._same(None, field)


def fake_focus(screen, monkeypatch, el):
    monkeypatch.setattr(screen, "_uia", lambda: SimpleNamespace(GetFocusedElement=lambda: el))


def test_the_control_that_has_the_cursor(screen, monkeypatch):
    uia = screen._uia()
    with real_window(*MAIL) as (top, __, to, ___, body, send):
        for handle, kind, name in ((to, "campo di testo", "Destinatario"), (send, "pulsante", "Invia")):
            el = uia.ElementFromHandle(handle)
            fake_focus(screen, monkeypatch, el)
            now = screen.focused_control()
            assert (now.kind, now.name) == (kind, name) and now.rect[2] > now.rect[0] and now.element is el


@pytest.mark.parametrize("has_value, read_only, kind", [
    (True, False, "campo di testo"), (True, True, "elemento"), (False, False, "elemento")])
def test_a_document_is_a_field_only_if_it_can_be_written(screen, monkeypatch, has_value, read_only, kind):
    answers = {screen._HAS_VALUE: has_value, screen._READ_ONLY: read_only}
    fake_focus(screen, monkeypatch, SimpleNamespace(
        CurrentControlType=screen._DOCUMENT, CurrentName="Relazione\nannuale", GetCurrentPropertyValue=answers.get,
        CurrentBoundingRectangle=SimpleNamespace(left=1, top=2, right=3, bottom=4)))
    now = screen.focused_control()
    assert (now.kind, now.name, now.rect) == (kind, "Relazione annuale", (1, 2, 3, 4))


def test_a_cursor_that_nobody_tells(screen, monkeypatch):
    class Mute:
        def GetFocusedElement(self):
            raise OSError("it does not answer")

    monkeypatch.setattr(screen, "_uia", Mute)
    assert screen.focused_control() is None


@pytest.mark.skipif(not with_screen(), reason="serve Windows, con lo schermo")
def test_the_recipient_of_a_real_window(screen):
    with real_window(*MAIL) as (top, *__):
        assert screen.certain_recipients(top) == (("Destinatario", "anna@esempio.invalid"),)
    with real_window(*MAIL, (BUTTON, "Invia", 0, (10, 110, 80, 25))) as (top, *__):
        assert screen.certain_recipients(top) == ()


@pytest.mark.skipif(not with_screen(), reason="serve Windows, con lo schermo")
def test_the_reading_knows_all_the_fields(screen, monkeypatch):
    monkeypatch.setattr(screen, "MAX_CONTROLS", 1)
    with real_window(*MAIL) as (top, *__):
        snap = screen.capture(top)
        assert len(snap.controls) == 1 and snap.fields == ["Destinatario", "Messaggio"]
