# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Keys and text go only where the model last saw them going (grillo/llm.py): a notification or a dialog that takes
the focus in the meantime does not receive what was meant for a chat. Nothing touches the desktop."""

import pytest

from conftest import import_or_skip

screen = import_or_skip("grillo.screen")
tools = import_or_skip("grillo.tools")
llm = import_or_skip("grillo.llm")


@pytest.fixture
def desk(monkeypatch):
    """The window in front (desk.window) with the focus on desk.focus; the tools only record that they ran."""
    class Desk:
        window, focus, done = 7, "text field «Messaggio»", []

    d = Desk()
    d.done = []

    def read(hwnd=None):
        return screen.Snapshot(d.window, f"window {d.window}", (0, 0, 9, 9), [], d.focus, at=llm.time.monotonic())

    def fake(name):
        def run(**args):
            d.done.append(name)
            screen.last = read()  # as the reading of the Effect does
            return "Done"
        return run

    monkeypatch.setattr(llm.desktop, "foreground", lambda: d.window)
    monkeypatch.setattr(llm.desktop, "title", lambda w: f"window {w}")
    monkeypatch.setattr(screen, "focused_label", lambda: d.focus)
    monkeypatch.setattr(screen, "last", None)
    monkeypatch.setattr(screen, "prepare", lambda args: None)
    monkeypatch.setattr(screen, "observe", lambda before, wait: read())
    for name in ("write_text", "press_keys", "write_clipboard", "click", "read_screen"):
        monkeypatch.setitem(tools.TOOLS, name, {**tools.TOOLS[name], "fn": fake(name), "rischioso": False})
    yield d


@pytest.fixture
def brain(monkeypatch):
    b = llm.Brain(None, confirm=lambda t: True, on_tool=lambda n: None)
    monkeypatch.setattr(b, "_look", lambda: screen.last)
    return b


def test_text_goes_where_the_model_saw_the_focus(desk, brain):
    brain._run_tool("click", '{"number": 3}')
    assert not brain._run_tool("write_text", '{"text": "ciao"}').startswith("Error")
    assert desk.done == ["click", "write_text"]


@pytest.mark.parametrize("tool, args", [("write_text", '{"text": "ciao"}'), ("press_keys", '{"keys": "enter"}'),
                                        ("write_clipboard", '{"text": "ciao", "paste": true}')])
def test_another_window_in_front_receives_nothing(desk, brain, tool, args):
    brain._run_tool("click", '{"number": 3}')
    desk.window = 8
    result = brain._run_tool(tool, args)
    assert result.startswith("Error") and "window 8" in result
    assert desk.done == ["click"]


def test_another_field_with_the_focus_receives_nothing(desk, brain):
    brain._run_tool("click", '{"number": 3}')
    desk.focus = "button «Elimina»"
    result = brain._run_tool("write_text", '{"text": "ciao"}')
    assert result.startswith("Error") and "Elimina" in result
    assert desk.done == ["click"]


def test_once_told_the_model_can_write_where_the_focus_is_now(desk, brain):
    brain._run_tool("click", '{"number": 3}')
    desk.focus = "text field «Oggetto»"
    assert brain._run_tool("write_text", '{"text": "ciao"}').startswith("Error")
    assert not brain._run_tool("write_text", '{"text": "ciao"}').startswith("Error")
    assert desk.done == ["click", "write_text"]


def test_the_text_already_in_the_field_does_not_count(desk, brain):
    """What Grillo typed itself changes the content, not the field."""
    brain._run_tool("write_text", '{"text": "ciao"}')
    desk.focus = "text field «Messaggio» containing «ciao»"
    assert not brain._run_tool("write_text", '{"text": " a tutti"}').startswith("Error")
    assert desk.done == ["write_text", "write_text"]


def test_copying_without_pasting_types_nothing_and_is_not_stopped(desk, brain):
    brain._run_tool("click", '{"number": 3}')
    desk.window = 8
    assert not brain._run_tool("write_clipboard", '{"text": "ciao"}').startswith("Error")


def test_a_new_request_starts_from_where_the_user_is(desk, brain):
    """Between two requests the user may have moved: that is where they want to work."""
    brain._run_tool("click", '{"number": 3}')
    desk.window = 8
    brain._seen = None  # what _ask does at the start of a request
    assert not brain._run_tool("write_text", '{"text": "ciao"}').startswith("Error")


def test_a_reading_of_the_screen_counts_as_seen(desk, brain):
    brain._run_tool("click", '{"number": 3}')
    desk.focus = "text field «Oggetto»"
    brain._run_tool("read_screen", "{}")
    assert not brain._run_tool("write_text", '{"text": "ciao"}').startswith("Error")


def test_the_start_of_a_request_forgets_what_was_seen(desk, brain, monkeypatch):
    brain._seen = (7, "text field «Messaggio»")
    class Stop(Exception):
        pass

    def stop(text):
        raise Stop

    monkeypatch.setattr(tools, "note_said", stop)
    with pytest.raises(Stop):
        brain._ask("scrivi ciao")
    assert brain._seen is None


# --- after the yes -------------------------------------------------------------------------

@pytest.fixture
def risky(desk, brain, monkeypatch):
    """The tools ask; meanwhile(fn): what happens while the person answers yes."""
    for name in ("write_text", "press_keys", "click"):
        monkeypatch.setitem(tools.TOOLS, name, {**tools.TOOLS[name], "rischioso": True})
    monkeypatch.setattr(tools, "describe_call", lambda name, args: name)
    monkeypatch.setattr(llm.desktop, "exists", lambda w: True)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    desk.question, desk.control = "", screen.Control(3, "pulsante", "OK", (0, 0, 9, 9), None)
    monkeypatch.setattr(screen, "dialog_question", lambda w: desk.question)
    monkeypatch.setattr(screen, "_target", lambda args: ("window 7", desk.control, ""))

    def meanwhile(fn):
        monkeypatch.setattr(brain, "_confirm", lambda text: fn() or True)
    return meanwhile


def test_a_yes_does_what_was_asked(desk, brain, risky):
    risky(lambda: None)
    assert not brain._run_tool("press_keys", '{"keys": "enter"}').startswith("Error")
    assert not brain._run_tool("click", '{"number": 3}').startswith("Error")
    assert desk.done == ["press_keys", "click"]


@pytest.mark.parametrize("tool, args", [("press_keys", '{"keys": "enter"}'), ("write_text", '{"text": "a"}')])
def test_a_yes_does_not_count_for_another_field(desk, brain, risky, tool, args):
    """In the same window: the page moved the focus from the draft to the button that deletes it."""
    risky(lambda: setattr(desk, "focus", "button «Elimina»"))
    result = brain._run_tool(tool, args)
    assert result.startswith("Error") and "during the confirmation" in result
    assert desk.done == []


def test_a_yes_does_not_count_for_another_question(desk, brain, risky):
    desk.question = "Eliminare il file bozza.txt?"
    risky(lambda: setattr(desk, "question", "Eliminare definitivamente 300 file?"))
    assert brain._run_tool("click", '{"number": 3}').startswith("Error")
    assert desk.done == []


def test_a_yes_does_not_count_for_a_control_that_changed_name(desk, brain, risky):
    risky(lambda: setattr(desk, "control", screen.Control(3, "pulsante", "Elimina tutto", (0, 0, 9, 9), None)))
    assert brain._run_tool("click", '{"number": 3}').startswith("Error")
    assert desk.done == []


def test_what_is_already_written_in_the_field_does_not_count_as_a_change(desk, brain, risky):
    risky(lambda: setattr(desk, "focus", desk.focus + " containing «ciao»"))
    assert not brain._run_tool("press_keys", '{"keys": "enter"}').startswith("Error")


def test_the_control_chosen_from_words_lasts_as_long_as_the_question(monkeypatch):
    """The question is read, then there are up to two minutes to answer: the click uses the confirmed control."""
    c = screen.Control(3, "pulsante", "Invia", (0, 0, 9, 9), None)
    monkeypatch.setattr(screen.desktop, "foreground", lambda: 7)
    key = ("the send button", 7)
    monkeypatch.setattr(screen, "_resolved", {key: (screen.time.monotonic() - 200, "Posta", c, "")})
    monkeypatch.setattr(screen, "capture", lambda hwnd=None: pytest.fail("it chose again"))
    screen.keep_choice({"goal": "the send button"})
    assert screen._resolve("the send button")[1] is c
