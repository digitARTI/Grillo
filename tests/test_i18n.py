# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests for the language layer (grillo/i18n.py) and the Italian catalog."""

import re
import string
import subprocess
import sys
from pathlib import Path

import pytest

from grillo import i18n

ROOT = Path(__file__).resolve().parent.parent
PO_IT = ROOT / "grillo" / "locale" / "it" / "LC_MESSAGES" / "grillo.po"


@pytest.fixture(autouse=True)
def _fresh_language():
    """Each test decides the language again; afterwards the next caller does too (conftest forces it)."""
    i18n._reset()
    yield
    i18n._reset()


def test_english_returns_source():
    i18n.set_language("en")
    assert i18n.current_language() == "en"
    assert i18n._("Hello") == "Hello"
    assert i18n._("Grillo is ready") == "Grillo is ready"


def test_italian_uses_catalog():
    i18n.set_language("it")
    assert i18n.current_language() == "it"
    assert i18n._("Grillo is ready") == "Grillo è pronto"
    assert i18n._("Not in the catalog") == "Not in the catalog"


def test_ngettext_italian():
    i18n.set_language("it")
    assert i18n.ngettext("{n} item", "{n} items", 1).format(n=1) == "1 elemento"
    assert i18n.ngettext("{n} item", "{n} items", 2).format(n=2) == "2 elementi"
    i18n.set_language("en")
    assert i18n.ngettext("{n} item", "{n} items", 1) == "{n} item"
    assert i18n.ngettext("{n} item", "{n} items", 2) == "{n} items"


def test_unknown_language_rejected():
    with pytest.raises(ValueError):
        i18n.set_language("de")
    assert i18n.LANGUAGES == ("en", "it")


@pytest.mark.parametrize("langid, expected", [(0x0410, "it"), (0x0810, "it"), (0x0407, "en"), (0x0409, "en")])
def test_windows_language(monkeypatch, langid, expected):
    monkeypatch.setattr(i18n, "_ui_language", lambda: langid)
    assert i18n.windows_language() == expected


def test_windows_language_without_windows(monkeypatch):
    def no_windows():
        raise AttributeError("windll")

    monkeypatch.setattr(i18n, "_ui_language", no_windows)
    assert i18n.windows_language() == "en"


def test_env_beats_setting(monkeypatch, impostazioni_tmp):
    impostazioni_tmp.imposta("general.language", "it")
    monkeypatch.setenv("GRILLO_LANGUAGE", "en")
    assert i18n.current_language() == "en"
    i18n._reset()
    monkeypatch.delenv("GRILLO_LANGUAGE")
    assert i18n.current_language() == "it"


def test_setting_auto_follows_windows(monkeypatch, impostazioni_tmp):
    monkeypatch.delenv("GRILLO_LANGUAGE", raising=False)
    monkeypatch.setattr(i18n, "_ui_language", lambda: 0x0410)
    assert impostazioni_tmp.valore("general.language") == "auto"
    assert i18n.current_language() == "it"
    i18n._reset()
    monkeypatch.setattr(i18n, "_ui_language", lambda: 0x0409)
    assert i18n.current_language() == "en"


def test_language_setting_schema():
    from grillo.impostazioni import SCHEMA

    imp = SCHEMA["general.language"]
    assert (imp.tipo, imp.predefinito, imp.categoria, imp.processo) == ("testo", "auto", "generale", "supervisore")
    assert imp.scelte == ("auto", "en", "it")
    assert imp.nomi_scelte == ("Automatica (lingua di Windows)", "English", "Italiano")


_PERCENT = re.compile(r"%(?:\([^)]*\))?[-#0 +]*(?:\d+|\*)?(?:\.(?:\d+|\*))?[a-zA-Z%]")


def _fields(text: str) -> set[str]:
    """The str.format fields and the % fields of a message, the way Python fills them."""
    found = {f"{{{name}}}" for _, name, _, _ in string.Formatter().parse(text) if name is not None}
    found |= {m for m in _PERCENT.findall(text) if m != "%%"}
    return found


def _po_entries():
    from babel.messages.pofile import read_po

    with PO_IT.open("rb") as f:
        catalog = read_po(f)
    return [m for m in catalog if m.id]


def test_catalog_placeholders_match():
    entries = _po_entries()
    assert entries
    for m in entries:
        if isinstance(m.id, tuple):
            expected = _fields(m.id[0]) | _fields(m.id[1])
            for s in m.string:
                assert _fields(s) == expected, (m.id, s)
        else:
            assert _fields(m.string) == _fields(m.id), (m.id, m.string)


def test_mo_is_compiled():
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "i18n.py"), "check"],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
