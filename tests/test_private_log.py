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
          "outcome", "new", "label"}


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


# (module, name): the name of something of Grillo, not a text: a command, a voice, a program, a model, a thread.
_NOT_TEXTS = {("assistant", "name"), ("speech", "name"), ("local_decider", "name"), ("tts", "name"), ("ocr", "name"),
              ("reader", "name"), ("__main__", "args")}


@pytest.mark.parametrize("module", ["llm", "__main__", "reader", "speech", "page", "screen", "route", "assistant",
                                    "memory", "decider", "web"])
def test_no_log_call_writes_a_text_as_it_is(module):
    tree = ast.parse((GRILLO / f"{module}.py").read_text(encoding="utf-8"))
    wrong = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and getattr(node.func.value, "id", "") == "log"):
            names = set().union(*(_bare(a) for a in node.args))
            wrong += [f"{module}.py:{node.lineno}: {n}" for n in names if (module, n) not in _NOT_TEXTS]
    assert wrong == []
