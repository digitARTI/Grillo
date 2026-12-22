# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Several actions in one reply of the model (grillo/llm.py): after one that failed, or that the person refused, the
others were planned on something that did not happen, so they are not done. Nothing touches the desktop."""

import json

import pytest

from conftest import import_or_skip

screen = import_or_skip("grillo.screen")
tools = import_or_skip("grillo.tools")
llm = import_or_skip("grillo.llm")


@pytest.fixture
def run(monkeypatch):
    """run(results, calls): the tools that really ran and the answers the model received."""
    focus = "text field «Old field»"

    def snap(*a, **k):
        return screen.Snapshot(7, "Chat", (0, 0, 9, 9), [], focus, at=llm.time.monotonic())

    monkeypatch.setattr(llm.desktop, "foreground", lambda: 7)
    monkeypatch.setattr(llm.desktop, "title", lambda w: "Chat")
    monkeypatch.setattr(llm.desktop, "exists", lambda w: True)
    monkeypatch.setattr(screen, "focused_label", lambda: focus)
    monkeypatch.setattr(screen, "prepare", lambda args: None)
    monkeypatch.setattr(screen, "observe", lambda before, wait: snap())
    monkeypatch.setattr(screen, "last", snap())
    monkeypatch.setattr(llm.provider, "arguments", lambda *a: {})
    monkeypatch.setattr(llm.Brain, "_look", lambda self: snap())
    monkeypatch.setattr(llm.Brain, "_where", lambda self: "")

    def go(results: dict, calls: list, refused: tuple = ()):
        done = []

        def fake(name):
            def fn(**args):
                done.append(name)
                out = results.get(name, "Done")
                if isinstance(out, Exception):
                    raise out
                return out
            return fn

        for name, __ in calls:
            if name in tools.TOOLS:
                monkeypatch.setitem(tools.TOOLS, name,
                                    {**tools.TOOLS[name], "fn": fake(name), "rischioso": name in refused})
        brain = llm.Brain(None, confirm=lambda text: False, on_tool=lambda name: None)
        asked = [{"id": str(i), "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
                 for i, (n, a) in enumerate(calls)]
        replies = iter([llm._Reply("", "", asked, "tool_calls"), llm._Reply("Fine", "", [], "stop")])
        monkeypatch.setattr(brain, "_complete", lambda gen, **kw: next(replies))
        brain.ask("do it")
        return done, [m["content"] for m in brain._history if m["role"] == "tool"]

    return go


CLICK, WRITE, ENTER = ("click", {"number": 5}), ("write_text", {"text": "ciao"}), ("press_keys", {"keys": "enter"})


@pytest.mark.parametrize("failure", [
    "Control [5] button «To» is no longer there in the window «Chat»: read the screen again",
    "Where [5] button «To» was there is now something else: read the screen again",
    "I cannot bring «Chat» to the foreground: I did not click",
    "In apps started as administrator the click must be given from the keyboard: I did not click",
    RuntimeError("no answer")])
def test_after_a_failed_click_nothing_is_written(run, failure):
    done, answers = run({"click": failure}, [CLICK, WRITE, ENTER])
    assert done == ["click"]
    assert len(answers) == 3 and all(a.startswith("Not done") for a in answers[1:])


def test_after_a_no_of_the_person_the_rest_is_not_done(run):
    done, answers = run({}, [CLICK, WRITE], refused=("click",))
    assert done == []
    assert "cancelled" in answers[0] and answers[1].startswith("Not done")


def test_a_click_that_changed_nothing_does_not_let_the_text_go_to_the_old_field(run):
    done, answers = run({"click": "Clicked [5] button «To» in «Chat»"}, [CLICK, WRITE])
    assert done == ["click"] and answers[1].startswith("Not done")


def test_a_click_that_changed_nothing_does_not_stop_other_clicks(run):
    """The keys of a calculator, a list: only what goes to the field with the focus depends on the click."""
    done, __ = run({"click": "Clicked [5] button «7» in «Chat»"}, [CLICK, CLICK])
    assert done == ["click", "click"]


def test_reading_goes_on_after_a_failure(run):
    done, __ = run({"click": "Control [5] is no longer there"}, [CLICK, ("read_screen", {}), WRITE])
    assert done == ["click", "read_screen"]


def test_a_step_is_not_marked_as_done_after_a_failure(run):
    __, answers = run({"click": "Control [5] is no longer there"}, [CLICK, ("step_done", {"outcome": "sent"})])
    assert answers[1].startswith("Not done")


def test_actions_that_work_are_all_done(run, monkeypatch):
    done, answers = run({"show_window": "In the foreground: «Chat»"}, [("show_window", {"title": "Chat"}), WRITE])
    assert done == ["show_window", "write_text"]
    assert not any(a.startswith("Not done") for a in answers)
