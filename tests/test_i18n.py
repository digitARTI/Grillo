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


def test_env_beats_setting(monkeypatch, settings_tmp):
    settings_tmp.set("general.language", "it")
    monkeypatch.setenv("GRILLO_LANGUAGE", "en")
    assert i18n.current_language() == "en"
    i18n._reset()
    monkeypatch.delenv("GRILLO_LANGUAGE")
    assert i18n.current_language() == "it"


def test_setting_auto_follows_windows(monkeypatch, settings_tmp):
    monkeypatch.delenv("GRILLO_LANGUAGE", raising=False)
    monkeypatch.setattr(i18n, "_ui_language", lambda: 0x0410)
    assert settings_tmp.value("general.language") == "auto"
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
    """A grillo.settings whose import is still running: reading IMPOSTAZIONI calls _() (as schema
    labels will) and then fails, as a partially initialized module does."""

    def __init__(self, seen):
        super().__init__("grillo.settings")
        self._seen = seen

    def __getattr__(self, name):
        if name == "SETTINGS":
            self._seen.append(i18n._("Grillo is ready"))
        raise AttributeError(name)


def test_nested_call_during_import_neither_deadlocks_nor_memoizes(monkeypatch):
    monkeypatch.delenv("GRILLO_LANGUAGE", raising=False)
    monkeypatch.setattr(i18n, "_ui_language", lambda: 0x0410)
    seen = []
    monkeypatch.setitem(sys.modules, "grillo.settings", _SettingsBeingImported(seen))
    assert _in_thread(lambda: i18n._("Grillo is ready")) == "Grillo è pronto"  # Windows language, for now
    assert seen == ["Grillo è pronto"]
    assert i18n._language is None and i18n._translations is None  # not final: decided again next time


def test_nested_call_from_value_neither_deadlocks_nor_memoizes(monkeypatch, settings_tmp):
    monkeypatch.delenv("GRILLO_LANGUAGE", raising=False)
    monkeypatch.setattr(i18n, "_ui_language", lambda: 0x0409)  # Windows in English
    settings_tmp.set("general.language", "it")
    seen = []
    real = settings_tmp.value

    def value(key):
        seen.append((i18n._("Grillo is ready"), i18n.current_language()))
        return real(key)

    monkeypatch.setattr(settings_tmp, "value", value)
    assert _in_thread(i18n.current_language) == "it"
    assert seen == [("Grillo is ready", "en")]  # the nested calls got the Windows language
    assert i18n._language == "it"  # the outer decision is the one memorized
    assert i18n._("Grillo is ready") == "Grillo è pronto"


def test_not_final_then_memoized(monkeypatch, settings_tmp):
    monkeypatch.delenv("GRILLO_LANGUAGE", raising=False)
    monkeypatch.setattr(i18n, "_ui_language", lambda: 0x0409)
    settings_tmp.set("general.language", "it")
    real_module = sys.modules["grillo.settings"]
    monkeypatch.setitem(sys.modules, "grillo.settings", types.ModuleType("grillo.settings"))
    assert i18n.current_language() == "en"  # settings unreadable: the Windows language...
    assert i18n._language is None  # ...not memorized
    monkeypatch.setitem(sys.modules, "grillo.settings", real_module)
    assert i18n.current_language() == "it"  # settings readable now: decided and memorized
    assert i18n._language == "it"
    monkeypatch.setattr(i18n, "_decide", lambda: pytest.fail("decided twice"))
    assert i18n._("Grillo is ready") == "Grillo è pronto"


def test_language_setting_schema():
    from grillo.settings import SCHEMA

    spec = SCHEMA["general.language"]
    assert (spec.kind, spec.default, spec.category, spec.process) == ("testo", "auto", "generale", "supervisore")
    assert spec.choices == ("auto", "en", "it")
    assert spec.choice_names == ("Automatic (system language)", "English", "Italiano")  # N_(): not yet translated
    # As shown (the tests speak Italian): the language names stay in their own language.
    assert spec.choice_texts() == ("Automatica (lingua del sistema)", "English", "Italiano")
    assert "Grillo starts" in spec.help and "prossimo avvio" in spec.help_text()


_SHOW_SETTINGS = """
from grillo import settings as I
s = I.SCHEMA
print(s["general.start_reader"].label_text())
print(s["services.ollama.key"].label_text())
print(s["engines.vision.model"].label_text())
print(s["services.openai.url"].help_text())
print("|".join(s["general.language"].choice_texts()))
print(I.category_name("motori"))
print(I.service_name("lmstudio"))
"""


@pytest.mark.parametrize("language, expected", [
    ("it", ["Avvia il lettore di schermo", "Chiave di Ollama, sul PC", "Modello (vista)",
            "Vuoto: https://api.openai.com/v1.", "Automatica (lingua del sistema)|English|Italiano",
            "Motori dell'assistente", "LM Studio, sul PC"]),
    ("en", ["Start the screen reader", "Ollama, on the PC: key", "Model (vision)",
            "Empty: https://api.openai.com/v1.", "Automatic (system language)|English|Italiano",
            "Assistant engines", "LM Studio, on the PC"]),
])
def test_settings_shown_in_the_language_of_a_fresh_process(language, expected):
    """The schema is built while grillo.settings is imported, before the language is final: its texts
    are only marked (N_) and translated when shown, so a new process shows them in its language."""
    env = {**os.environ, "GRILLO_LANGUAGE": language, "GRILLO_SETTINGS": "none",
           "GRILLO_POLICIES": "none", "PYTHONIOENCODING": "utf-8"}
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
    f = tmp_path / "settings.json"
    f.write_text('{"version": 2, "values": {"general.language": "%s"}}' % language, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "GRILLO_LANGUAGE"}
    env.update(GRILLO_SETTINGS=str(f), GRILLO_POLICIES="none", PYTHONIOENCODING="utf-8")
    code = "from grillo import settings as I; print(I.SCHEMA['general.start_reader'].label_text())"
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True,
                       encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == expected


def test_braille_names_are_translated(language):
    from grillo.i18n import _

    on = _("{name} on {port}").format(name="Baum", port="COM3")
    assert on == ("Baum su COM3" if language == "it" else "Baum on COM3")
    assert _("braille display") == ("barra braille" if language == "it" else "braille display")


@pytest.mark.parametrize("prefs, expected", [({"AppleLanguages": ["it-IT", "en-US"]}, "it"),
                                             ({"AppleLanguages": ["en-GB"]}, "en"),
                                             ({"AppleLocale": "it_CH"}, "it"), ({}, "en")])
def test_mac_language_is_the_first_of_the_mac(prefs, expected, tmp_path, monkeypatch):
    import plistlib

    folder = tmp_path / "Library" / "Preferences"
    folder.mkdir(parents=True)
    (folder / ".GlobalPreferences.plist").write_bytes(plistlib.dumps(prefs))
    monkeypatch.setattr(i18n.Path, "home", lambda: tmp_path)
    assert i18n.mac_language() == expected


def test_mac_language_without_preferences_is_english(tmp_path, monkeypatch):
    monkeypatch.setattr(i18n.Path, "home", lambda: tmp_path)
    assert i18n.mac_language() == "en"
