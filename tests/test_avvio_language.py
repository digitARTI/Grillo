# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The language chosen by avvio.py (standard library only, before the grillo package is in place)."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import avvio  # noqa: E402


@pytest.fixture
def environment(tmp_path, monkeypatch):
    monkeypatch.delenv("GRILLO_LANGUAGE", raising=False)
    monkeypatch.setenv("GRILLO_IMPOSTAZIONI", str(tmp_path / "impostazioni.json"))
    monkeypatch.setenv("GRILLO_CRITERI", str(tmp_path / "criteri.json"))
    monkeypatch.setattr(avvio, "ROOT", tmp_path)
    monkeypatch.setattr(avvio, "_windows_it", lambda: False)
    return tmp_path


def _user(environment, value):
    (environment / "impostazioni.json").write_text(json.dumps({"valori": {"general.language": value}}))


def test_the_environment_wins(environment, monkeypatch):
    _user(environment, "it")
    monkeypatch.setenv("GRILLO_LANGUAGE", "en")
    assert avvio.language() == "en"


@pytest.mark.parametrize("value", ["it", "en"])
def test_the_setting_counts(environment, value):
    _user(environment, value)
    assert avvio.language() == value


def test_auto_segue_windows(environment, monkeypatch):
    _user(environment, "auto")
    assert avvio.language() == "en"
    monkeypatch.setattr(avvio, "_windows_it", lambda: True)
    assert avvio.language() == "it"


def test_without_a_file_it_follows_windows(environment, monkeypatch):
    assert avvio.language() == "en"
    monkeypatch.setattr(avvio, "_windows_it", lambda: True)
    assert avvio.language() == "it"


def test_unreadable_file(environment, monkeypatch):
    (environment / "impostazioni.json").write_text("{non json")
    assert avvio.language() == "en"
    (environment / "impostazioni.json").write_text("[1, 2]")
    assert avvio.language() == "en"
    (environment / "impostazioni.json").write_text(json.dumps({"valori": 5}))
    assert avvio.language() == "en"


def test_blocked_policies_win(environment):
    _user(environment, "en")
    (environment / "criteri.json").write_text(json.dumps({"bloccate": {"general.language": "it"}}))
    assert avvio.language() == "it"


def test_default_policies_only_if_the_user_does_not_choose(environment):
    (environment / "criteri.json").write_text(json.dumps({"predefinite": {"general.language": "it"}}))
    assert avvio.language() == "it"
    _user(environment, "en")
    assert avvio.language() == "en"


@pytest.mark.parametrize("language, expected", [
    ("it", "Grillo è aggiornato alla versione 1.2."),
    ("en", "Grillo is updated to version 1.2."),
])
def test_startup_texts(environment, monkeypatch, language, expected):
    monkeypatch.setenv("GRILLO_LANGUAGE", language)
    assert avvio.message("aggiornato", version="1.2") == expected


def test_avvio_marks_the_language_it_sets(environment, monkeypatch):
    monkeypatch.setattr(avvio, "_already_open", lambda: True)
    monkeypatch.setattr(avvio.runpy, "run_module", lambda *a, **k: None)
    monkeypatch.setattr(sys, "argv", ["avvio"])
    monkeypatch.delenv("GRILLO_LANGUAGE_FROM_LAUNCHER", raising=False)
    monkeypatch.delenv("GRILLO_LANGUAGE", raising=False)
    avvio.main()
    import os
    assert os.environ["GRILLO_LANGUAGE"] == "en" and os.environ["GRILLO_LANGUAGE_FROM_LAUNCHER"] == "1"
    monkeypatch.delenv("GRILLO_LANGUAGE_FROM_LAUNCHER")
    monkeypatch.setenv("GRILLO_LANGUAGE", "it")
    avvio.main()
    assert "GRILLO_LANGUAGE_FROM_LAUNCHER" not in os.environ


def test_the_avvio_relaunch_like_the_supervisor_one():
    assert avvio.restart_environment({"GRILLO_LANGUAGE": "en", "GRILLO_LANGUAGE_FROM_LAUNCHER": "1", "A": "x"}) == {"A": "x"}
    assert avvio.restart_environment({"GRILLO_LANGUAGE": "it", "A": "x"}) == {"GRILLO_LANGUAGE": "it", "A": "x"}
