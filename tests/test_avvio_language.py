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
    monkeypatch.setenv("GRILLO_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("GRILLO_POLICIES", str(tmp_path / "policies.json"))
    monkeypatch.setattr(avvio, "ROOT", tmp_path)
    monkeypatch.setattr(avvio, "_windows_it", lambda: False)
    return tmp_path


def _user(environment, value):
    (environment / "settings.json").write_text(json.dumps({"values": {"general.language": value}}))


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
    (environment / "settings.json").write_text("{non json")
    assert avvio.language() == "en"
    (environment / "settings.json").write_text("[1, 2]")
    assert avvio.language() == "en"
    (environment / "settings.json").write_text(json.dumps({"values": 5}))
    assert avvio.language() == "en"


def test_blocked_policies_win(environment):
    _user(environment, "en")
    (environment / "policies.json").write_text(json.dumps({"locked": {"general.language": "it"}}))
    assert avvio.language() == "it"


def test_default_policies_only_if_the_user_does_not_choose(environment):
    (environment / "policies.json").write_text(json.dumps({"defaults": {"general.language": "it"}}))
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


def _tree(folder: Path) -> dict:
    return {str(p.relative_to(folder)): (p.stat().st_mtime_ns, p.is_dir() or p.read_bytes())
            for p in sorted(folder.rglob("*"))}


def test_avvio_does_not_write_when_all_users(environment, monkeypatch):
    """All-users install: the folder belongs to the system task. avvio.py does not apply, put back or recover; it
    only says the outcome the restarting Grillo names."""
    root, programdata = environment / "Grillo", environment / "ProgramData"
    (root / "grillo.vecchia").mkdir(parents=True)  # no grillo\: per user it would be put back
    (root / "all-users.json").write_text("{}", encoding="utf-8")
    state = programdata / "Grillo" / "stato"
    state.mkdir(parents=True)
    (state / "in_prova.json").write_text(json.dumps({"versione": "1.1", "avvii": 5, "fallita": True}))
    (state / "pronto.json").write_text(json.dumps({"versione": "1.2"}))
    (state / "esiti").mkdir()
    wanted = "0b6f2c4e-8d1a-4b3c-9e7f-1a2b3c4d5e6f"
    (state / "esiti" / f"S-1-5-21-1-2-3-1001.{wanted}.json").write_text(
        json.dumps({"esito": "applicato", "versione": "1.1", "id": wanted}))
    monkeypatch.setattr(avvio, "_user_sid", lambda: "S-1-5-21-1-2-3-1001")
    monkeypatch.setattr(avvio, "ROOT", root)
    monkeypatch.setenv("PROGRAMDATA", str(programdata))
    monkeypatch.setenv("GRILLO_LANGUAGE", "en")
    monkeypatch.delenv("GRILLO_NOTICE", raising=False)
    monkeypatch.setattr(avvio, "_already_open", lambda: False)
    monkeypatch.setattr(avvio, "_update", lambda: pytest.fail("aggiorna.py loaded in an all-users install"))
    monkeypatch.setattr(avvio.runpy, "run_module", lambda *a, **k: None)
    monkeypatch.setattr(sys, "argv", ["avvio"])
    before = (_tree(root), _tree(programdata))
    monkeypatch.setenv("GRILLO_OUTCOME", wanted)
    avvio.main()
    assert (_tree(root), _tree(programdata)) == before
    import os
    assert os.environ.pop("GRILLO_NOTICE") == "Grillo is updated to version 1.1."
    assert "GRILLO_OUTCOME" not in os.environ  # not passed on to the children
    monkeypatch.setenv("GRILLO_OUTCOME", "6c1d2e3f-4a5b-4c6d-8e9f-0a1b2c3d4e5f")  # not this restart's: nothing said
    avvio.main()
    assert "GRILLO_NOTICE" not in os.environ
    monkeypatch.setenv("GRILLO_OUTCOME", "..\\..\\x")  # not an id: no path made from it
    avvio.main()
    assert "GRILLO_NOTICE" not in os.environ
    avvio.main()  # an ordinary start
    assert "GRILLO_NOTICE" not in os.environ and (_tree(root), _tree(programdata)) == before


def test_avvio_all_users_broken_update_only_says_so(environment, monkeypatch):
    """All-users install, grillo\\ does not start: nothing goes back by itself (only an administrator does); the log
    and a message say how."""
    root, programdata, local = environment / "Grillo", environment / "ProgramData", environment / "Local"
    (root / "grillo").mkdir(parents=True)
    (root / "grillo.vecchia").mkdir()
    (root / "all-users.json").write_text("{}", encoding="utf-8")
    (programdata / "Grillo" / "arrivo").mkdir(parents=True)
    monkeypatch.setattr(avvio, "ROOT", root)
    monkeypatch.setenv("PROGRAMDATA", str(programdata))
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("GRILLO_LANGUAGE", "it")
    monkeypatch.setattr(avvio, "_already_open", lambda: False)
    monkeypatch.setattr(avvio, "_relaunch", lambda: pytest.fail("no restart"))
    monkeypatch.setattr(avvio.subprocess, "run", lambda *a, **k: pytest.fail("the system task is not asked"))
    shown = []
    monkeypatch.setattr(avvio, "_show", shown.append)

    def broken(*a, **k):
        raise ImportError("grillo rotto")
    monkeypatch.setattr(avvio.runpy, "run_module", broken)
    monkeypatch.setattr(sys, "argv", ["avvio"])
    before = (_tree(root), _tree(programdata))
    with pytest.raises(ImportError):
        avvio.main()
    assert (_tree(root), _tree(programdata)) == before
    assert shown == [avvio.TEXTS["non_parte"]["it"]] and "Grillo - versione precedente" in shown[0]
    assert avvio.TEXTS["non_parte"]["it"] in (local / "Grillo" / "logs" / "avvio.log").read_text(encoding="utf-8")
