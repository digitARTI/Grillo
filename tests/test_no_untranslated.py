# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Guard against Italian text left in the code, and tests of tools/i18n_check_moved.py."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

pytest.importorskip("babel")
import i18n_check_moved as chk  # noqa: E402

ALLOWLIST = Path(__file__).with_name("untranslated_allowlist.txt")
MSGID_ALLOWLIST = Path(__file__).with_name("msgid_allowlist.txt")


def parse_allowlist(text: str) -> set[tuple[str, str]]:
    """Entries are  path: "literal"  # reason  (the literal as a JSON string, normalized)."""
    out = set()
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        rel, _, rest = raw.partition(": ")
        literal, _ = json.JSONDecoder().raw_decode(rest.lstrip())
        out.add((rel.strip(), literal))
    return out


def _allowed(path: Path = ALLOWLIST) -> set[tuple[str, str]]:
    return parse_allowlist(path.read_text(encoding="utf-8"))


def untranslated() -> list[str]:
    allowed = _allowed()
    hits = []
    for path in sorted((ROOT / "grillo").rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if rel in chk.EXCLUDED:
            continue
        for line, text in chk.literals(path.read_text(encoding="utf-8"), translated=False):
            if chk.has_italian(text) and (rel, chk.normalize(text)) not in allowed:
                hits.append(f"{rel}:{line}: {text!r}")
    return hits


def test_no_untranslated():
    hits = untranslated()
    assert not hits, f"{len(hits)} Italian literals outside _():\n" + "\n".join(hits)


def _log_arguments(source: str):
    """(line, text) of the string arguments of every logging call in the source."""
    import ast
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and chk._is_log_call(node):
            func = getattr(node.func, "attr", "")
            if func in ("getChild", "setLevel", "addHandler", "isEnabledFor"):
                continue
            for arg in node.args:
                for x in ast.walk(arg):
                    if isinstance(x, ast.Constant) and isinstance(x.value, str):
                        yield x.lineno, x.value


def test_log_messages_are_english():
    """Log messages (and the strings they carry) are plain English: they do not go through _()."""
    hits = []
    files = sorted((ROOT / "grillo").rglob("*.py")) + [ROOT / "avvio.py"]
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        if rel in chk.EXCLUDED:
            continue
        for line, text in _log_arguments(path.read_text(encoding="utf-8")):
            if chk.has_italian(text):
                hits.append(f"{rel}:{line}: {text!r}")
    assert not hits, f"{len(hits)} Italian log messages:\n" + "\n".join(hits)


def test_log_helpers_count_as_logging():
    src = 'log_bar.info("Non va")\nself._log_note(c, "x", "Non va")\nlogging.warning("Non va")\n'
    assert [t for _, t in _log_arguments(src)] == ["Non va", "x", "Non va", "Non va"]
    assert chk.literals(src, translated=False) == []  # none of them is a literal outside the log


def test_conditional_log_call_counts_as_logging():
    src = '(log.debug if x else log.warning)("Non va %s", e)\n'
    assert [t for _, t in _log_arguments(src)] == ["Non va %s"]
    assert chk.literals(src, translated=False) == []
    assert not chk._is_log_call(__import__("ast").parse('(f if x else g)("a")').body[0].value)


def test_msgids_are_english():
    """The message ids (in _()/ngettext() and in grillo.pot) are English: Italian goes in it.po.

    The Italian-looking generic words that excuse literals in untranslated_allowlist.txt do not apply
    here. A rare English msgid that looks Italian goes in msgid_allowlist.txt (path: "msgid"  # reason)."""
    allowed = _allowed(MSGID_ALLOWLIST)
    hits = []
    for path in sorted((ROOT / "grillo").rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if rel in chk.EXCLUDED:
            continue
        for line, text in chk.msgids(path.read_text(encoding="utf-8")):
            if chk.has_italian(text) and (rel, chk.normalize(text)) not in allowed:
                hits.append(f"{rel}:{line}: {text!r}")
    from babel.messages.pofile import read_po

    with open(ROOT / "grillo" / "locale" / "grillo.pot", "rb") as f:
        for m in read_po(f):
            ids = m.id if isinstance(m.id, (tuple, list)) else (m.id,)
            hits += [f"grillo.pot: {i!r}" for i in ids if i and chk.has_italian(i)]
            if m.context and chk.has_italian(m.context):
                hits.append(f"grillo.pot: context {m.context!r}")
    assert not hits, "Italian message ids:\n" + "\n".join(hits)


# --- the helper and the moved-strings checker -------------------------------------------------

def test_allowlist_keys_on_text_not_on_line():
    entries = parse_allowlist('# c\n\na.py: "Non è {}"  # why # more\n')
    assert entries == {("a.py", "Non è {}")}
    src = 'x = "Non è %s"\n'
    moved = "\n\n# moved down\n" + src
    for source in (src, moved):
        (line, text), = chk.literals(source, translated=False)
        assert ("a.py", chk.normalize(text)) in entries


def test_italian_pgettext_context_is_found():
    assert chk.msgids('pgettext("menu item", "checked")\npgettext("voce di menu", "checked")\n') == [
        (1, "menu item"), (1, "checked"), (2, "voce di menu"), (2, "checked")]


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


def test_italian_msgid_is_not_kept():
    base = 'x = "Non trovato"\n'
    cur = 'x = _("Non trovato")\n'
    assert lost(base, cur, "Altro") == [(1, "Non trovato")]
    assert chk.msgids('_("Non trovato")\nngettext("uno", "molti", n)\n') == [
        (1, "Non trovato"), (2, "uno"), (2, "molti")]


def test_kept_elsewhere_in_tree():
    base = 'x = "Non trovato"\n'
    tree = ({chk.normalize("Non trovato")}, set())
    assert chk.find_lost(base, "y = 1\n", set(), tree) == []


def test_every_message_is_checked_not_only_italian():
    assert lost('x = "Pulsante"\ny = "Hello there"\n', "z = 1\n") == [(1, "Pulsante"), (2, "Hello there")]
    assert lost('x = "Hello there"\n', 'x = _("Hello there")\n') == []  # English msgid kept
    assert lost('x = "utf_8.x"\ny = "ab"\nz = "123"\n', "w = 1\n") == []  # identifiers, too short, no letter


def test_reviewer_examples_are_italian():
    for s in ["Pulsante", "Fatto", "Annullato", "Nessun testo", "Copiato", "Errore", "Ferma Grillo",
              "Nuova conversazione", "Voce del lettore"]:
        assert chk.has_italian(s), s
    for s in ["Button", "Done", "Cancelled", "No text", "Copied", "Error", "Stop Grillo", "New conversation",
              "Reader voice", "Come back", "In progress", "Settings", "Items per page", "Un-mute",
              "Pro and con", "mi/h", "CI build"]:
        assert not chk.has_italian(s), s


def test_regexes_and_paths_are_not_messages():
    assert lost('r = r"^(?:per favore)\\s+"\np = "it/it_IT/{}/x"\n', "w = 1\n") == []
