# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The logs do not keep the user's texts, unless the user asks for it (security.log_texts)."""

import ast
from pathlib import Path

import pytest

from grillo import private_log, settings

GRILLO = Path(__file__).resolve().parent.parent / "grillo"


@pytest.fixture
def texts(monkeypatch):
    def choose(on):
        monkeypatch.setattr(private_log, "read", lambda key: on if key == "security.log_texts" else None)
    return choose


def test_a_text_becomes_its_length(texts):
    texts(False)
    assert str(private_log.said("hunter2")) == "<7 characters>"
    assert "hunter2" not in repr(private_log.said(["hunter2", "x"]))
    texts(True)
    assert str(private_log.said("hunter2")) == "hunter2"


def test_a_long_text_is_cut(texts):
    texts(True)
    assert str(private_log.said("a" * 500, 80)) == "a" * 80


def test_off_by_default():
    assert settings.SCHEMA["security.log_texts"].default is False


def test_the_assistant_logs_no_text(texts, monkeypatch, caplog):
    from conftest import import_or_skip

    llm = import_or_skip("grillo.llm")
    texts(False)
    monkeypatch.setitem(llm.tools.TOOLS, "write_text", {**llm.tools.TOOLS["write_text"], "rischioso": False,
                                                       "fn": lambda text: f"Wrote {text}"})
    monkeypatch.setattr(llm, "_WATCH", {})
    brain = llm.Brain(None, confirm=lambda text: False, on_tool=lambda name: None)
    with caplog.at_level("DEBUG"):
        brain._run_tool("write_text", '{"text": "hunter2"}')
        brain._create_plan(["scrivere hunter2"])
        brain._step_done("fatto hunter2")
    assert "write_text" in caplog.text and "hunter2" not in caplog.text


# What holds a text of the user or of the screen, in the calls to the log.
_TEXTS = {"text", "answer", "question", "phrase", "new_ones", "goal", "target", "remark", "args", "title", "result",
          "outcome", "new", "label", "name"}


def _bare(node) -> set[str]:
    """The names of _TEXTS used in an argument outside said() and len()."""
    if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("said", "len"):
        return set()
    found = {node.id} & _TEXTS if isinstance(node, ast.Name) else set()
    if isinstance(node, ast.Attribute):
        found = {node.attr} & {"text", "title", "reasoning", "name"} if not isinstance(node.value, ast.Call) else set()
    if isinstance(node, ast.Call):
        found = {getattr(node.func, "id", getattr(node.func, "attr", ""))} & {"phrase", "label", "_plan_prompt"}
    return found.union(*(_bare(child) for child in ast.iter_child_nodes(node)))


# The calls whose name is that of something of Grillo (a command, a voice, a display, a file, a setting), from how the
# message starts: not a text.
_NOT_TEXTS = ("Starting", "Start file", "%s from %s to %s", "Outcome for", "Cannot remove an entry", "Display", "Write to display",
              "%s: must be", "%s unreadable", '%s, "%s": %s', "Baum", "Brailliant", "Help Tech", "Process %s", "Voice %s",
              "Reader command", "Found %s", "Cannot open %s", "The display %s", "Driver %s", "Copied the voice",
              "The voice %s", "Label %s", "Tool %s", "Result %s", "Error in %s", "Cannot see the effect of %s",
              "Notification %s of app", "Model list", "Gesture", "Command", "Piper %s", "Downloading %s",
              "Finished", "The report was not prepared", "Local decider", "Models", "Module %s", "Review", "Setting", "The settings for")


def test_no_log_call_writes_a_text_as_it_is():
    wrong = []
    for file in sorted(GRILLO.rglob("*.py")):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and getattr(node.func.value, "id", "") == "log"):
                continue
            first = getattr(node.args[0], "value", "") if node.args else ""
            names = set().union(*(_bare(a) for a in node.args))
            if names and not str(first).startswith(_NOT_TEXTS) and file.name != "settings.py":
                wrong.append(f"{file.relative_to(GRILLO)}:{node.lineno}: {names}")
    assert wrong == []
