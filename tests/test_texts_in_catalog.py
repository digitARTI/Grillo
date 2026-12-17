# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""A text said or shown goes through gettext: written directly in the call, it would stay English in Italian. The
Italian texts left in the code are the business of test_no_untranslated.py."""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The calls whose text a person hears or sees.
CALLS = {"say", "say_now", "speak", "announce", "notify", "tell", "showMessage", "setText", "setWindowTitle",
         "setAccessibleName", "setAccessibleDescription", "setToolTip", "setPlaceholderText", "addAction", "addItem",
         "addTab", "addRow", "information", "question", "critical", "QLabel", "QPushButton", "QCheckBox",
         "QRadioButton", "QGroupBox", "QAction"}
NAMES = {"beep", "generation"}  # arguments that are names, not texts
SAME_EVERYWHERE = {"Grillo", "OK"}


def _text(node: ast.AST) -> str:
    """The text written in the code, without what is computed and without the HTML."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else ""
    if isinstance(node, ast.JoinedStr):
        return "".join(_text(v) if isinstance(v, ast.Constant) else "\0" for v in node.values)
    if isinstance(node, ast.BinOp):
        return _text(node.left) + _text(node.right)
    if isinstance(node, ast.IfExp):
        return _text(node.body) + " " + _text(node.orelse)
    return ""


def outside(source: str) -> list[tuple[int, str]]:
    found = []
    for n in ast.walk(ast.parse(source)):
        if not isinstance(n, ast.Call):
            continue
        name = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
        if name not in CALLS:
            continue
        for a in [*n.args, *[k.value for k in n.keywords if k.arg not in NAMES]]:
            text = re.sub(r"<[^>]*>|&\w+;", " ", _text(a))
            words = {w for w in re.findall(r"[^\W\d_]+", text)}
            if words - SAME_EVERYWHERE:
                found.append((n.lineno, text.replace("\0", "…").strip()))
    return found


def test_it_finds_a_text_outside_the_catalog():
    assert outside('voice.say("Page loading")') == [(1, "Page loading")]
    assert outside('voice.say(f"{n} links")') == [(1, "… links")]
    assert outside('label.setText("On" if on else _("Off"))') == [(1, "On")]
    assert not outside('voice.say(_("Page loading"), beep="maiuscola"); button.setText("OK")')


def test_every_text_said_or_shown_is_in_the_catalog():
    hits = [f"{p.relative_to(ROOT).as_posix()}:{line}: {text}" for p in sorted((ROOT / "grillo").rglob("*.py"))
            for line, text in outside(p.read_text(encoding="utf-8"))]
    assert not hits, "texts outside gettext:\n" + "\n".join(hits)
