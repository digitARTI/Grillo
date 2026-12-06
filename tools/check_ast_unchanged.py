# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Check that a change only touches comments and docstrings.

    python tools/check_ast_unchanged.py <base_ref> [file ...]

Compares the AST of every file with the one at <base_ref>, docstrings left out. Exit 1 and list the
files if anything else changed (code, names, strings). A file that does not exist at <base_ref> is
skipped. Without files: every grillo/**/*.py.
"""

import ast
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def dump_without_docstrings(source: str) -> str:
    """The AST of the source as text, with module, class and function docstrings removed."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if (body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                node.body = body[1:] or [ast.Pass()]
    return ast.dump(tree)


def same_code(old: str, new: str) -> bool:
    """True if the two sources differ at most in comments and docstrings."""
    return dump_without_docstrings(old) == dump_without_docstrings(new)


def _base_source(base_ref: str, rel: str) -> str | None:
    result = subprocess.run(["git", "show", f"{base_ref}:{rel}"], cwd=ROOT, capture_output=True)
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8")


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    base_ref, files = argv[0], argv[1:]
    paths = [Path(f) for f in files] or sorted((ROOT / "grillo").rglob("*.py"))
    changed = []
    for path in paths:
        path = path if path.is_absolute() else Path.cwd() / path
        rel = path.resolve().relative_to(ROOT).as_posix()
        old = _base_source(base_ref, rel)
        if old is None:
            continue
        if not same_code(old, path.read_text(encoding="utf-8")):
            changed.append(rel)
    for rel in changed:
        print(f"code changed: {rel}")
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
