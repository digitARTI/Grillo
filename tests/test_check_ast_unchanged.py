# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from check_ast_unchanged import same_code  # noqa: E402

BASE = '''"""Module doc."""
# a comment
def f(x):
    """Doc."""
    y = x + 1  # note
    return y
'''


def test_comment_only_change_passes():
    new = BASE.replace("# a comment", "# un commento").replace("# note", "")
    assert same_code(BASE, new)


def test_docstring_only_change_passes():
    new = BASE.replace('"""Doc."""', '"""Altra doc."""').replace('"""Module doc."""', '"""Altro."""')
    assert same_code(BASE, new)


def test_code_change_fails():
    assert not same_code(BASE, BASE.replace("x + 1", "x + 2"))


def test_renamed_variable_fails():
    assert not same_code(BASE, BASE.replace("y = x", "z = x").replace("return y", "return z"))
