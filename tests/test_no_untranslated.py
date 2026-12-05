# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Guard against Italian text left in the code, and tests of tools/i18n_check_moved.py."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

pytest.importorskip("babel")
import i18n_check_moved as chk  # noqa: E402

ALLOWLIST = Path(__file__).with_name("untranslated_allowlist.txt")


def _allowed() -> set[str]:
    out = set()
    for raw in ALLOWLIST.read_text(encoding="utf-8").splitlines():
        entry = raw.split("#", 1)[0].strip()
        if entry:
            out.add(entry)
    return out


def untranslated() -> list[str]:
    allowed = _allowed()
    hits = []
    for path in sorted((ROOT / "grillo").rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if rel in chk.EXCLUDED:
            continue
        for line, text in chk.literals(path.read_text(encoding="utf-8"), translated=False):
            if chk.has_italian(text) and f"{rel}:{line}" not in allowed:
                hits.append(f"{rel}:{line}: {text!r}")
    return hits


@pytest.mark.xfail(strict=False, reason="strings are converted batch by batch (tasks 4-5)")
def test_no_untranslated():
    hits = untranslated()
    assert not hits, f"{len(hits)} Italian literals outside _():\n" + "\n".join(hits)


# --- the helper and the moved-strings checker -------------------------------------------------

def test_has_italian():
    assert chk.has_italian("Già fatto")
    assert chk.has_italian("Questo è un test") and chk.has_italian("NON qui")
    assert not chk.has_italian("Nothing to see here")
    assert not chk.has_italian("pilates, lamp")  # marker words only as whole words


def test_normalize():
    assert chk.normalize("Ciao {nome}, hai %d  cose %(x)s {0} {}") == "Ciao {}, hai {} cose {} {} {}"


def lost(base, current, *msgstr):
    return chk.find_lost(base, current, {chk.normalize(m) for m in msgstr})


def test_moved_into_catalog_passes():
    base = 'x = "Non trovato"\n'
    cur = 'x = _("Not found")\n'
    assert lost(base, cur, "Non trovato") == []


def test_dropped_fails():
    base = 'x = "Non trovato"\n'
    cur = 'x = _("Not found")\n'
    assert lost(base, cur, "Altro") == [(1, "Non trovato")]


def test_literal_still_present_passes():
    base = 'x = "Non trovato"\n'
    assert lost(base, 'y = "Non trovato"\n') == []


def test_fstring_to_format_passes():
    base = 'x = f"Aperto il file {nome} per te"\n'
    cur = 'x = _("Opened file {name} for you").format(name=nome)\n'
    assert lost(base, cur, "Aperto il file {nome} per te") == []
    assert lost(base, cur, "Altro {nome}") != []


def test_docstring_change_ignored():
    base = 'def f():\n    """Fa la cosa."""\n    return 1\n'
    cur = 'def f():\n    """Does it."""\n    return 1\n'
    assert lost(base, cur) == []


def test_logging_change_ignored():
    base = 'log.info("Non riesco a leggere")\nself.log.warning(f"Non va {x}")\n'
    cur = 'log.info("Cannot read")\nself.log.warning("Not ok %s", x)\n'
    assert lost(base, cur) == []


def test_literals_skip_translated_and_docstrings():
    src = '"""Il modulo."""\n\ndef f():\n    """Non qui."""\n    a = _("Non così")\n    b = "Non è"\n'
    assert chk.literals(src, translated=False) == [(6, "Non è")]
    assert (5, "Non così") in chk.literals(src, translated=True)
