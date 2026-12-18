# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""A dialog that opens (reader._focus): its question is said before the element with the focus, once, and the text
the dialog selects by itself does not silence it."""

import time

import pytest

FIELD = {"nome": "Salva col nome:", "tipo": 50004, "hwnd": 8, "rid": 5, "rect": (406, 258, 200, 20),
         "ha_valore": True, "valore": "Senza nome"}


@pytest.fixture
def reader():
    return pytest.importorskip("grillo.reader")


@pytest.fixture
def dialog(fake_reader, reader, monkeypatch):
    asked = []
    monkeypatch.setattr(reader, "_foreground", lambda: 8)
    monkeypatch.setattr(reader, "_title", lambda w: "Senza nome.rtf")
    monkeypatch.setattr(reader.key_guard, "protection", lambda w: None)
    monkeypatch.setattr(reader, "_dialog_texts",
                        lambda w, d: asked.append(w) or ["Vuoi conservare il documento?", "È irreversibile"])
    fake_reader._window = 3
    fake_reader.asked = asked
    return fake_reader


def test_the_question_comes_between_the_title_and_the_focus(dialog):
    dialog._focus(dict(FIELD), time.perf_counter())
    said = dialog.voice.spoken[-1]
    assert said.startswith("Senza nome.rtf. Vuoi conservare il documento? È irreversibile. Salva col nome:")


def test_the_question_is_said_only_when_the_dialog_opens(dialog):
    dialog._focus(dict(FIELD), time.perf_counter())
    dialog._focus(dict(FIELD, nome="Tag:", rid=6), time.perf_counter())
    assert dialog.asked == [8]
    assert "conservare" not in dialog.voice.spoken[-1]


def test_the_text_a_dialog_selects_does_not_silence_the_question(dialog, reader, monkeypatch):
    monkeypatch.setattr(reader, "_primary_button_down", lambda: False)
    monkeypatch.setattr(dialog.module, "reads_at_cursor", lambda d: True)
    monkeypatch.setattr(dialog.module, "selection", lambda d: "Senza nome")
    t = time.perf_counter()
    dialog._focus(dict(FIELD), t)
    before = list(dialog.voice.spoken)
    dialog._selection_by_mouse(t + reader.MOUSE_SELECTION)
    assert dialog.voice.spoken == before and dialog._selected == "Senza nome"
    dialog._selected = ""
    dialog._selection_by_mouse(t + 5)  # later it is the user's mouse
    assert len(dialog.voice.spoken) == len(before) + 1


def test_a_dialog_with_the_focus_on_itself_says_all_its_texts(reader, monkeypatch):
    """Live test 18/12: Qt's native alert (QMessageBox on the Mac) takes the focus on its own window; with the texts
    only above the focus nothing was said but "alert, window"."""
    asked = []
    monkeypatch.setattr(reader.platform, "MAC", True)
    monkeypatch.setattr(reader.events, "dialog_texts", lambda w, above: asked.append(above) or [], raising=False)
    reader._dialog_texts(8, {"nome": "alert", "tipo": 50032, "rect": (300, 200, 400, 150)})
    reader._dialog_texts(8, dict(FIELD))
    assert asked == [None, 258]


def test_the_window_title_is_not_said_twice(dialog, reader, monkeypatch):
    monkeypatch.setattr(reader, "_dialog_texts", lambda w, d: ["Senza nome.rtf", "Vuoi conservare il documento?"])
    dialog._focus(dict(FIELD), time.perf_counter())
    assert dialog.voice.spoken[-1].count("Senza nome.rtf") == 1


def test_on_windows_the_message_of_a_dialog_is_asked_too(reader, monkeypatch):
    """Users' report 18/12: in some Windows dialogs only the buttons were said, never the message."""
    asked = []
    monkeypatch.setattr(reader.platform, "MAC", False)
    monkeypatch.setattr(reader, "WINDOWS", True)
    monkeypatch.setattr(reader.events, "dialog_texts", lambda w, above: asked.append((w, above)) or [], raising=False)
    reader._dialog_texts(8, {"nome": "OK", "tipo": 50000, "rect": (300, 240, 80, 24)})
    assert asked == [(8, 240)]
