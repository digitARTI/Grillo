# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Check that Italian text taken out of a file went into the Italian catalog (needs Babel).

    python tools/i18n_check_moved.py <base_ref> [file ...]

For every string literal that contains Italian text and is in <file> at <base_ref> but no longer in the
current file, the Italian catalog (grillo/locale/it/LC_MESSAGES/grillo.po) must have it as a msgstr,
placeholders aside ({name}, {}, {0}, %s, %(x)s all count as the same token, whitespace is collapsed).
Exit 1 and list the lost strings otherwise. It also runs `tools/i18n.py check` (every _() message
must be in the .po, translated, with a fresh .mo). Without files: every grillo/**/*.py.

A literal that is still in the tree outside _() and ngettext() (any grillo/ file) is not lost: an
Italian msgid inside _() does not count. Only literals with a letter, 3+ characters, not an identifier.

Ignored: docstrings, arguments of logging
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
EXCLUDED = ("grillo/languages/it.py", "grillo/migrate.py")  # migrate.py: the Italian names of 0.1.x, on purpose

_ACCENTED = "àèéìòóùÀÈÉÌÒÓÙ"
# Whole words, case-insensitive. Left out on purpose because they are English words too:
# in, come, a, no, lo, le, da, per, un, con, mi, ci, ti, di ("Items per page", "Un-mute", "Pro and con",
# "mi/h", "CI build").
_MARKERS = (
    "il la della non che sono una questo quando sul nel nella delle dello degli dei dal alla allo "
    "gli sei uno hai ho vuoi qui cosa dove nessun nessuna nessuno tutti tutto errore apri chiudi "
    "salva annulla annullato fatto pulsante voce pagina finestra riga testo nuova nuovo ferma avvia premi "
    "leggi scegli imposta impostazioni attiva disattiva attivo attivato disattivato elenco scheda campo "
    "selezionato avanti indietro prossimo precedente copiato incolla taglia cerca trovato trovata "
    "aperto aperta chiuso chiusa lettore parla parlato").split()
_ITALIAN = re.compile(
    "[" + _ACCENTED + "]|(?<!\\w)(?:" + "|".join(_MARKERS) + ")(?!\\w)", re.IGNORECASE
)
_IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_.]*$")
_PLACEHOLDER = re.compile(r"\{[^{}]*\}|%\([^)]*\)[#0\- +]*\d*(?:\.\d+)?[a-zA-Z]|%[#0\- +]*\d*(?:\.\d+)?[a-zA-Z]")
_LOG_NAMES = {"log", "logger", "logging", "_log", "_logger", "LOG", "LOGGER", "log_bar"}
_LOG_HELPERS = {"_log_note"}  # methods that pass their message on to the log
_TRANSLATE = {"_", "N_", "ngettext", "pgettext"}  # N_(): a message marked for translation, translated later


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


_LOG_METHODS = {"debug", "info", "warning", "error", "exception", "critical", "log"}


def _is_log_call(node: ast.Call) -> bool:
    f = node.func
    if isinstance(f, ast.IfExp):  # (log.debug if x else log.warning)("...")
        return all(isinstance(b, ast.Attribute) and b.attr in _LOG_METHODS and _name(b.value) in _LOG_NAMES
                   for b in (f.body, f.orelse))
    if isinstance(f, ast.Attribute) and f.attr in _LOG_HELPERS:
        return True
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


def msgids(source: str) -> list[tuple[int, str]]:
    """(line, text) of the message ids in _() and ngettext() calls (every plural form) and of the context of pgettext()."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and _is_translate_call(node):
            name = _name(node.func)
            args = node.args[:2] if name in ("pgettext", "ngettext") else node.args[:1]  # pgettext: the context too
            for arg in args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    found.append((arg.lineno, arg.value))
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


def tree_texts(root: Path = ROOT) -> tuple[set[str], set[str]]:
    """Normalized literals of every grillo/**/*.py: (outside _() and ngettext(), anywhere)."""
    outside: set[str] = set()
    anywhere: set[str] = set()
    for path in (root / "grillo").rglob("*.py"):
        src = path.read_text(encoding="utf-8")
        outside.update(normalize(t) for _, t in literals(src, translated=False))
        anywhere.update(normalize(t) for _, t in literals(src, translated=True))
    return outside, anywhere


_CODE_LIKE = re.compile(r"\(\?|\\[a-zA-Z]")  # a regular expression: (?: ... or \s \d


def _is_message(text: str) -> bool:
    """Not an identifier, a regular expression or a path (a word with a slash, no spaces)."""
    t = text.strip()
    if len(t) < 3 or not any(c.isalpha() for c in t) or _IDENTIFIER.match(t):
        return False
    if _CODE_LIKE.search(t) or ("/" in t and " " not in t):
        return False
    return True


def find_lost(base_source: str, current_source: str, catalog: set[str],
              tree: tuple[set[str], set[str]] | None = None) -> list[tuple[int, str]]:
    """Literals of base_source (with a letter, 3+ characters, not an identifier) that are lost.

    A literal is fine if it is still a literal outside _() and ngettext(), in current_source or
    anywhere in the tree (`tree`, from tree_texts()), or if it is a msgstr of the catalog. An
    English one (no Italian text) may also still be there as an argument of _().
    """
    outside = {normalize(t) for _, t in literals(current_source, translated=False)}
    anywhere = {normalize(t) for _, t in literals(current_source, translated=True)}
    if tree:
        outside |= tree[0]
        anywhere |= tree[1]
    lost = []
    for line, text in literals(base_source, translated=True):
        if not _is_message(text):
            continue
        n = normalize(text)
        if n in outside or n in catalog:
            continue
        if not has_italian(text) and n in anywhere:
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
    tree = tree_texts()
    bad = 0
    for f in files:
        p = Path(f)
        try:
            rel = p.relative_to(ROOT).as_posix() if p.is_absolute() else p.as_posix()
        except ValueError:
            rel = p.as_posix()
        if rel in EXCLUDED:
            continue
        base = _show(ref, rel)
        if base is None:
            print(f"{rel}: not at {ref}, skipped")
            continue
        current = (ROOT / rel).read_text(encoding="utf-8")
        for line, text in find_lost(base, current, catalog, tree):
            print(f"{rel}:{line}: {text!r}")
            bad += 1
    if bad:
        print(f"{bad} string(s) lost: not in grillo.po")
    # A deleted or changed message must also be tied to the code: tools/i18n.py check fails if a
    # _() message is missing from a .po (or untranslated, fuzzy, or the .mo is stale).
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "i18n.py"), "check"], cwd=ROOT,
                       capture_output=True, text=True)
    if r.returncode:
        print("tools/i18n.py check failed:\n" + (r.stdout + r.stderr).rstrip())
    return 1 if bad or r.returncode else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
