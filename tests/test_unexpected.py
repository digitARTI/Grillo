# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""An error of Grillo's own code hidden by an «except Exception» leaves a trace, once; an app that does not answer
does not."""

import ast
from pathlib import Path

import pytest

from grillo import unexpected

GRILLO = Path(__file__).resolve().parent.parent / "grillo"
# What asks the applications: here nearly every question can fail, and the answer is «nothing».
WATCHED = ["events.py", "ia2.py", "java.py", "screen.py", "web.py", "mac/ax.py", "mac/events.py",
           *sorted(p.relative_to(GRILLO).as_posix() for p in (GRILLO / "app_modules").glob("*.py"))]


def ask(error: Exception):
    try:
        raise error
    except Exception:
        unexpected.note()


@pytest.fixture(autouse=True)
def forget(monkeypatch):
    monkeypatch.setattr(unexpected, "_seen", set())


def test_our_own_error_is_written_once_without_its_text(caplog):
    for _ in range(3):
        ask(KeyError("the password on the screen"))
    assert len(caplog.records) == 1
    assert "KeyError" in caplog.text and "test_unexpected.py" in caplog.text and "ask" in caplog.text
    assert "password" not in caplog.text


def test_an_app_that_does_not_answer_leaves_no_trace(caplog):
    ask(OSError("the server is not there"))
    ask(ValueError("NULL COM pointer access"))
    assert not caplog.records


def test_outside_an_error_it_does_nothing(caplog):
    unexpected.note()
    assert not caplog.records


def _silent(tree: ast.AST):
    for function in ast.walk(tree):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for n in ast.walk(function):
            if isinstance(n, ast.ExceptHandler) and getattr(n.type, "id", "") in ("Exception", "BaseException"):
                names = {getattr(x, "id", "") for x in ast.walk(n)}
                if not names & {"log", "unexpected"} and not any(isinstance(x, ast.Raise) for x in ast.walk(n)):
                    yield n.lineno


@pytest.mark.parametrize("name", WATCHED)
def test_no_error_is_swallowed_without_a_trace(name):
    lines = sorted(set(_silent(ast.parse((GRILLO / name).read_text(encoding="utf-8")))))
    assert not lines, f"{name}: «except Exception» without log or unexpected.note() at {lines}"
