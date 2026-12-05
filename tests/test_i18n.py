# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests for the language layer (grillo/i18n.py) and the Italian catalog."""

import os
import re
import string
import subprocess
import sys
import threading
import types
from pathlib import Path

import pytest

from grillo import i18n

ROOT = Path(__file__).resolve().parent.parent
PO_IT = ROOT / "grillo" / "locale" / "it" / "LC_MESSAGES" / "grillo.po"


@pytest.fixture(autouse=True)
def _fresh_language(monkeypatch):
    """Each test decides the language again; afterwards the next caller does too (conftest forces it).
    Each test has its own lock, so a deadlocked thread fails its test instead of hanging the rest."""
    monkeypatch.setattr(i18n, "_lock", threading.Lock())
    i18n._reset()
    yield
    monkeypatch.setattr(i18n, "_lock", threading.Lock())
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


def _in_thread(fn, timeout=5.0):
    """fn() in another thread; fails instead of hanging if it deadlocks."""
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("v", fn()), daemon=True)
    t.start()
    t.join(timeout)
    assert not t.is_alive(), "deadlock: _() called while deciding the language"
    return out["v"]


class _SettingsBeingImported(types.ModuleType):
    """A grillo.impostazioni whose import is still running: reading IMPOSTAZIONI calls _() (as schema
    labels will) and then fails, as a partially initialized module does."""

    def __init__(self, seen):
        super().__init__("grillo.impostazioni")
        self._seen = seen

    def __getattr__(self, name):
        if name == "IMPOSTAZIONI":
            self._seen.append(i18n._("Grillo is ready"))
        raise AttributeError(name)


def test_nested_call_during_import_neither_deadlocks_nor_memoizes(monkeypatch):
    monkeypatch.delenv("GRILLO_LANGUAGE", raising=False)
    monkeypatch.setattr(i18n, "_ui_language", lambda: 0x0410)
    seen = []
    monkeypatch.setitem(sys.modules, "grillo.impostazioni", _SettingsBeingImported(seen))
    assert _in_thread(lambda: i18n._("Grillo is ready")) == "Grillo è pronto"  # Windows language, for now
    assert seen == ["Grillo è pronto"]
    assert i18n._language is None and i18n._translations is None  # not final: decided again next time


def test_nested_call_from_valore_neither_deadlocks_nor_memoizes(monkeypatch, impostazioni_tmp):
    monkeypatch.delenv("GRILLO_LANGUAGE", raising=False)
    monkeypatch.setattr(i18n, "_ui_language", lambda: 0x0409)  # Windows in English
    impostazioni_tmp.imposta("general.language", "it")
    seen = []
    real = impostazioni_tmp.valore

    def valore(key):
        seen.append((i18n._("Grillo is ready"), i18n.current_language()))
        return real(key)

    monkeypatch.setattr(impostazioni_tmp, "valore", valore)
    assert _in_thread(i18n.current_language) == "it"
    assert seen == [("Grillo is ready", "en")]  # the nested calls got the Windows language
    assert i18n._language == "it"  # the outer decision is the one memorized
    assert i18n._("Grillo is ready") == "Grillo è pronto"


def test_not_final_then_memoized(monkeypatch, impostazioni_tmp):
    monkeypatch.delenv("GRILLO_LANGUAGE", raising=False)
    monkeypatch.setattr(i18n, "_ui_language", lambda: 0x0409)
    impostazioni_tmp.imposta("general.language", "it")
    real_module = sys.modules["grillo.impostazioni"]
    monkeypatch.setitem(sys.modules, "grillo.impostazioni", types.ModuleType("grillo.impostazioni"))
    assert i18n.current_language() == "en"  # settings unreadable: the Windows language...
    assert i18n._language is None  # ...not memorized
    monkeypatch.setitem(sys.modules, "grillo.impostazioni", real_module)
    assert i18n.current_language() == "it"  # settings readable now: decided and memorized
    assert i18n._language == "it"
    monkeypatch.setattr(i18n, "_decide", lambda: pytest.fail("decided twice"))
    assert i18n._("Grillo is ready") == "Grillo è pronto"


def test_language_setting_schema():
    from grillo.impostazioni import SCHEMA

    imp = SCHEMA["general.language"]
    assert (imp.tipo, imp.predefinito, imp.categoria, imp.processo) == ("testo", "auto", "generale", "supervisore")
    assert imp.scelte == ("auto", "en", "it")
    assert imp.nomi_scelte == ("Automatic (Windows language)", "English", "Italiano")  # N_(): not yet translated
    # As shown (the tests speak Italian): the language names stay in their own language.
    assert imp.testi_scelte() == ("Automatica (lingua di Windows)", "English", "Italiano")
    assert "Grillo starts" in imp.aiuto and "prossimo avvio" in imp.testo_aiuto()


_SHOW_SETTINGS = """
from grillo import impostazioni as I
s = I.SCHEMA
print(s["generale.avvia_lettore"].testo_etichetta())
print(s["servizi.ollama.chiave"].testo_etichetta())
print(s["motori.vista.modello"].testo_etichetta())
print(s["servizi.openai.indirizzo"].testo_aiuto())
print("|".join(s["general.language"].testi_scelte()))
print(I.nome_categoria("motori"))
print(I.nome_servizio("lmstudio"))
"""


@pytest.mark.parametrize("language, expected", [
    ("it", ["Avvia il lettore di schermo", "Chiave di Ollama, sul PC", "Modello (vista)",
            "Vuoto: https://api.openai.com/v1.", "Automatica (lingua di Windows)|English|Italiano",
            "Motori dell'assistente", "LM Studio, sul PC"]),
    ("en", ["Start the screen reader", "Key for Ollama, on the PC", "Model (vision)",
            "Empty: https://api.openai.com/v1.", "Automatic (Windows language)|English|Italiano",
            "Assistant engines", "LM Studio, on the PC"]),
])
def test_settings_shown_in_the_language_of_a_fresh_process(language, expected):
    """The schema is built while grillo.impostazioni is imported, before the language is final: its texts
    are only marked (N_) and translated when shown, so a new process shows them in its language."""
    env = {**os.environ, "GRILLO_LANGUAGE": language, "GRILLO_IMPOSTAZIONI": "nessuno",
           "GRILLO_CRITERI": "nessuno", "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, "-c", _SHOW_SETTINGS], cwd=ROOT, env=env, capture_output=True,
                       text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == expected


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


@pytest.mark.parametrize("language, expected", [("it", "Avvia il lettore di schermo"),
                                                ("en", "Start the screen reader")])
def test_settings_shown_in_the_language_of_the_setting(tmp_path, language, expected):
    """Without GRILLO_LANGUAGE the language comes from general.language, which can be read only after the
    schema is built: the labels still follow it."""
    f = tmp_path / "impostazioni.json"
    f.write_text('{"versione": 1, "valori": {"general.language": "%s"}}' % language, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "GRILLO_LANGUAGE"}
    env.update(GRILLO_IMPOSTAZIONI=str(f), GRILLO_CRITERI="nessuno", PYTHONIOENCODING="utf-8")
    code = "from grillo import impostazioni as I; print(I.SCHEMA['generale.avvia_lettore'].testo_etichetta())"
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True,
                       encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == expected
