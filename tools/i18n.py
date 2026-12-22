# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Translation catalogs of Grillo (see grillo/i18n.py). Needs Babel (requirements-dev.txt).

    python tools/i18n.py extract   # messages in _() and ngettext() under grillo/ -> grillo/locale/grillo.pot
    python tools/i18n.py update    # extract, then bring every <lang>/LC_MESSAGES/grillo.po in line with it
    python tools/i18n.py compile   # every grillo.po -> grillo.mo (the .mo files are committed)
    python tools/i18n.py check     # exit 1 if a .mo differs from its .po, if a message has no translation
                                   # or is fuzzy, or if a message in the code is missing from a .po

The usual round: wrap the English text in _(), run update, translate the new entries in grillo.po
(remove any «fuzzy» flag after checking it), run compile, commit .po and .mo together.
"""

import argparse
import gettext
import io
import sys
from datetime import datetime, timezone
from pathlib import Path

from babel.messages.catalog import Catalog
from babel.messages.extract import extract_from_file
from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po, write_po

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "grillo"
LOCALE = SOURCE / "locale"
POT = LOCALE / "grillo.pot"
TRANSLATED = ("it",)  # every language but English, which is the source
KEYWORDS = {"_": None, "N_": None, "ngettext": (1, 2), "pgettext": ((1, "c"), 2)}  # N_: marked, translated later with _()
# The .po files carry no POT-Creation-Date, so Babel would put "now" in every .mo it writes: a fixed
# date keeps the committed .mo identical when the .po has not changed.
MO_DATE = datetime(2026, 1, 1, tzinfo=timezone.utc)
HEADER = """\
# {title}
# Copyright (C) 2026 digitARTI
# This file is distributed under the same license as Grillo (GPL-3.0-or-later).
# Made by tools/i18n.py: translate the msgstr entries, leave the rest to the tool.
#"""


def _new_catalog(lang: str | None = None) -> Catalog:
    title = "Translations template for Grillo." if lang is None else f"{lang} translations for Grillo."
    return Catalog(locale=lang, project="Grillo", copyright_holder="digitARTI", charset="utf-8",
                   msgid_bugs_address="https://github.com/digitARTI/Grillo/issues",
                   last_translator="digitARTI", language_team=lang or "", fuzzy=False,
                   header_comment=HEADER.format(title=title))


def po_path(lang: str) -> Path:
    return LOCALE / lang / "LC_MESSAGES" / "grillo.po"


def mo_path(lang: str) -> Path:
    return LOCALE / lang / "LC_MESSAGES" / "grillo.mo"


def sources() -> list[Path]:
    """The .py files under grillo/, without caches and hidden files (such as the ._name.py that
    macOS adds when it copies to other disks or archives)."""
    return sorted(p for p in SOURCE.rglob("*.py")
                  if not p.name.startswith(".") and not any(d.startswith(".") or d == "__pycache__"
                                                            for d in p.relative_to(SOURCE).parts[:-1]))


def extract_catalog() -> Catalog:
    catalog = _new_catalog()
    for path in sources():
        where = path.relative_to(ROOT).as_posix()
        for lineno, message, comments, context in extract_from_file(
                "python", str(path), KEYWORDS, comment_tags=("Translators:",), strip_comment_tags=True):
            catalog.add(message, None, [(where, lineno)], auto_comments=comments, context=context)
    return catalog


def _write_po(path: Path, catalog: Catalog) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    # Files without line numbers: moving code does not change the catalogs.
    write_po(buf, catalog, sort_output=True, include_lineno=False, ignore_obsolete=True, width=100)
    # No POT-Creation-Date either: with the same messages, regenerating gives the same files.
    lines = [line for line in buf.getvalue().splitlines(keepends=True)
             if not line.startswith(b'"POT-Creation-Date:')]
    path.write_bytes(b"".join(lines))


def _read_po(path: Path, lang: str | None = None) -> Catalog:
    with path.open("rb") as f:
        return read_po(f, locale=lang)


def extract() -> Catalog:
    template = extract_catalog()
    _write_po(POT, template)
    print(f"{len(template)} messages in {POT.relative_to(ROOT)}")
    return template


def update() -> None:
    template = extract()
    for lang in TRANSLATED:
        path = po_path(lang)
        if path.exists():
            catalog = _read_po(path, lang)
            catalog.update(template)
        else:
            catalog = _new_catalog(lang)
            catalog.update(template)
        _write_po(path, catalog)
        todo = sum(1 for m in catalog if m.id and (m.fuzzy or not _translated(m)))
        print(f"{path.relative_to(ROOT)}: {len(catalog)} messages, {todo} to translate or review")


def compiled(po: Path, lang: str) -> bytes:
    """The .mo of a .po file (also used by tools/create_mac_package.py, on its copy of grillo/)."""
    catalog = _read_po(po, lang)
    catalog.creation_date = MO_DATE
    buf = io.BytesIO()
    write_mo(buf, catalog, use_fuzzy=False)
    return buf.getvalue()


def compile_all() -> None:
    for lang in TRANSLATED:
        mo_path(lang).write_bytes(compiled(po_path(lang), lang))
        print(f"{mo_path(lang).relative_to(ROOT)} compiled")


def _translated(m) -> bool:
    strings = m.string if isinstance(m.string, (tuple, list)) else (m.string,)
    return bool(strings) and all(strings)


def _expected(catalog: Catalog) -> dict:
    """What gettext should find in the .mo, keyed the way GNUTranslations keys its catalog."""
    found = {}
    for m in catalog:
        if not m.id or m.fuzzy or not _translated(m):
            continue
        base = f"{m.context}\x04" if m.context else ""
        if isinstance(m.id, (tuple, list)):
            for i, s in enumerate(m.string):
                found[(base + m.id[0], i)] = s
        else:
            found[base + m.id] = m.string
    return found


def _key(m) -> tuple[str, str | None]:
    """The first id of a message with its context: two messages with the same words and different
    contexts are two messages."""
    return (m.id[0] if isinstance(m.id, (tuple, list)) else m.id, m.context)


def check() -> int:
    problems = []
    in_code = {_key(m) for m in extract_catalog() if m.id}
    for lang in TRANSLATED:
        po, mo = po_path(lang), mo_path(lang)
        name = po.relative_to(ROOT).as_posix()
        if not po.exists():
            problems.append(f"{name} is missing: run tools/i18n.py update")
            continue
        catalog = _read_po(po, lang)
        for m in catalog:
            if not m.id:
                continue
            if m.fuzzy:
                problems.append(f"{name}: fuzzy: {m.id!r}")
            elif not _translated(m):
                problems.append(f"{name}: not translated: {m.id!r}")
        in_po = {_key(m) for m in catalog if m.id}
        for missing in sorted(in_code - in_po, key=lambda k: (k[0], k[1] or "")):
            problems.append(f"{name}: missing (run tools/i18n.py update): {missing[0]!r}"
                            + (f" in context {missing[1]!r}" if missing[1] else ""))
        if not mo.exists():
            problems.append(f"{mo.relative_to(ROOT).as_posix()} is missing: run tools/i18n.py compile")
            continue
        with mo.open("rb") as f:
            compiled = {k: v for k, v in gettext.GNUTranslations(f)._catalog.items() if k != ""}
        if compiled != _expected(catalog):
            problems.append(f"{mo.relative_to(ROOT).as_posix()} does not match {name}: run tools/i18n.py compile")
    for p in problems:
        print(p)
    if not problems:
        print("Catalogs are complete and compiled.")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("extract", "update", "compile", "check"))
    args = parser.parse_args(argv)
    if args.command == "extract":
        extract()
    elif args.command == "update":
        update()
    elif args.command == "compile":
        compile_all()
    else:
        return check()
    return 0


if __name__ == "__main__":
    sys.exit(main())
