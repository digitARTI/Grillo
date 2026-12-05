# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Check that Italian text taken out of a file went into the Italian catalog (needs Babel).

    python tools/i18n_check_moved.py <base_ref> [file ...]

For every string literal that contains Italian text and is in <file> at <base_ref> but no longer in the
current file, the Italian catalog (grillo/locale/it/LC_MESSAGES/grillo.po) must have it as a msgstr,
placeholders aside ({name}, {}, {0}, %s, %(x)s all count as the same token, whitespace is collapsed).
Exit 1 and list the lost strings otherwise. Without files: every grillo/**/*.py.

Ignored: docstrings, arguments of _() and ngettext() (they are the new text), arguments of logging
calls (log messages become plain English, with no translation), grillo/languages/it.py. A file that
does not exist at <base_ref> (renamed or new) is skipped.

This module also holds the helpers that tests/test_no_untranslated.py shares: has_italian() and
literals().
"""

import ast
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PO = ROOT / "grillo" / "locale" / "it" / "LC_MESSAGES" / "grillo.po"
EXCLUDED = ("grillo/languages/it.py",)

_ACCENTED = "àèéìòóùÀÈÉÌÒÓÙ"
_MARKERS = ("il", "la", "della", "non", "per", "che", "sono", "una", "questo", "quando")
_ITALIAN = re.compile(
    "[" + _ACCENTED + "]|(?<!\\w)(?:" + "|".join(_MARKERS) + ")(?!\\w)", re.IGNORECASE
)
_PLACEHOLDER = re.compile(r"\{[^{}]*\}|%\([^)]*\)[#0\- +]*\d*(?:\.\d+)?[a-zA-Z]|%[#0\- +]*\d*(?:\.\d+)?[a-zA-Z]")
_LOG_NAMES = {"log", "logger", "logging", "_log", "_logger", "LOG", "LOGGER"}
_TRANSLATE = {"_", "ngettext"}


def has_italian(text: str) -> bool:
    """True if the text has an accented Italian letter or one of the marker words (whole word)."""
    return _ITALIAN.search(text) is not None


def normalize(text: str) -> str:
    """Every placeholder becomes {}, runs of whitespace become one space."""
    return " ".join(_PLACEHOLDER.sub("{}", text).split())


def _name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _is_log_call(node: ast.Call) -> bool:
    f = node.func
    return isinstance(f, ast.Attribute) and _name(f.value) in _LOG_NAMES


def _is_translate_call(node: ast.Call) -> bool:
    return _name(node.func) in _TRANSLATE


def _template(node: ast.JoinedStr) -> str:
    """An f-string as a template: the literal parts, each {expr} turned into {}."""
    return "".join(
        v.value if isinstance(v, ast.Constant) else "{}" for v in node.values
    )


def literals(source: str, translated: bool = True) -> list[tuple[int, str]]:
    """(line, text) of the string literals in the source, f-strings as templates with {}.

    Left out: docstrings, arguments of logging calls and, unless `translated` is true, arguments
    of _() and ngettext(). With translated=True those are included (the text that is in the file).
    """
    tree = ast.parse(source)
    found: list[tuple[int, str]] = []

    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) \
                    and isinstance(first.value.value, str):
                docstrings.add(id(first.value))

    def visit(node: ast.AST) -> None:
        if id(node) in docstrings:
            return
        if isinstance(node, ast.Call):
            if _is_log_call(node) or (not translated and _is_translate_call(node)):
                return
        if isinstance(node, ast.JoinedStr):
            found.append((node.lineno, _template(node)))
            return
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.append((node.lineno, node.value))
            return
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(tree)
    return found


def catalog_texts(po_path: Path = PO) -> set[str]:
    """The normalized msgstr of every message in the catalog (every plural form)."""
    from babel.messages.pofile import read_po

    with open(po_path, "rb") as f:
        catalog = read_po(f)
    texts: set[str] = set()
    for message in catalog:
        if not message.id:
            continue
        strings = message.string if isinstance(message.string, (tuple, list)) else (message.string,)
        texts.update(normalize(s) for s in strings if s)
    return texts


def find_lost(base_source: str, current_source: str, catalog: set[str]) -> list[tuple[int, str]]:
    """Italian literals of base_source that are neither in current_source nor in the catalog."""
    kept = {normalize(t) for _, t in literals(current_source, translated=True)}
    lost = []
    for line, text in literals(base_source, translated=True):
        if not has_italian(text):
            continue
        n = normalize(text)
        if n in kept or n in catalog:
            continue
        lost.append((line, text))
    return lost


def _show(ref: str, path: str) -> str | None:
    r = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=ROOT, capture_output=True)
    if r.returncode != 0:
        return None
    return r.stdout.decode("utf-8")


def _default_files() -> list[str]:
    files = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "grillo").rglob("*.py"))
    return [f for f in files if f not in EXCLUDED]


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    ref, files = argv[0], argv[1:] or _default_files()
    catalog = catalog_texts()
    bad = 0
    for f in files:
        rel = Path(f).resolve().relative_to(ROOT).as_posix() if Path(f).is_absolute() else Path(f).as_posix()
        if rel in EXCLUDED:
            continue
        base = _show(ref, rel)
        if base is None:
            print(f"{rel}: not at {ref}, skipped")
            continue
        current = (ROOT / rel).read_text(encoding="utf-8")
        for line, text in find_lost(base, current, catalog):
            print(f"{rel}:{line}: {text!r}")
            bad += 1
    if bad:
        print(f"{bad} Italian string(s) lost: not in grillo.po")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
