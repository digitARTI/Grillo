# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The package .env imported into the user's settings (grillo/settings.py, import_env): it fills only what the
user has not set, and it never gives anyone a voice of another language."""

import json
import shutil
import sys
from pathlib import Path

import pytest

from conftest import import_or_skip
from grillo import settings
from grillo.languages import profile

ROOT = Path(__file__).resolve().parent.parent
VOICES = ("assistant.voice_kokoro", "assistant.voice_piper", "reader.voice_piper", "reader.voice_onecore")


class FakeVault(settings.Credentials):
    def __init__(self):
        super().__init__("Finta:")
        self.data: dict[str, str] = {}

    def read(self, key: str) -> str:
        return self.data.get(key, "")

    def write(self, key: str, value: str) -> None:
        if value:
            self.data[key] = value
        else:
            self.data.pop(key, None)

    def delete(self, key: str) -> None:
        self.data.pop(key, None)


def _settings(tmp_path, values=None, vault=None):
    user = tmp_path / "user" / "settings.json"
    if values is not None:
        user.parent.mkdir(parents=True, exist_ok=True)
        user.write_text(json.dumps({"version": 2, "values": values}), encoding="utf-8")
    return settings.Settings(user, [], environment={}, credentials=vault or FakeVault())


def _env(tmp_path, text, name=".env"):
    f = tmp_path / "package" / name
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    return f


def test_a_new_user_gets_the_env_values(tmp_path):
    import_or_skip("dotenv")
    s = _settings(tmp_path)
    env = _env(tmp_path, "WHISPER_MODEL=medium\nDECIDER=llm\nKOKORO_VOICE=\n")
    assert s.to_import(env)
    outcome = s.import_env(env)
    assert outcome["importate"] == ["WHISPER_MODEL", "DECIDER"] and not outcome["tenute"]
    again = _settings(tmp_path)
    assert again.value("listening.whisper") == "medium" and again.origin("listening.whisper") == "utente"
    assert again.value("decider.engine") == "llm"
    # An empty variable is not a value: the voice stays the language's default.
    assert "assistant.voice_kokoro" not in again.user_keys() and not again.to_import(env)


def test_a_changed_env_does_not_undo_the_user_choice(tmp_path):
    import_or_skip("dotenv")
    s = _settings(tmp_path)
    env = _env(tmp_path, "WHISPER_MODEL=small\n")
    s.import_env(env)
    s.set("listening.whisper", "base")  # the user's choice, in the settings window
    env.write_text("WHISPER_MODEL=medium\nOCR_ENGINE=rapidocr\n", encoding="utf-8")  # the package of an update
    s = _settings(tmp_path)
    assert s.to_import(env)
    outcome = s.import_env(env)
    assert outcome["tenute"] == ["WHISPER_MODEL"] and outcome["importate"] == ["OCR_ENGINE"]
    again = _settings(tmp_path)
    assert again.value("listening.whisper") == "base"
    assert again.value("smart.ocr") == "rapidocr"  # not set by the user: the new package value
    assert not again.to_import(env)  # the new fingerprint is recorded: not imported at every start


def test_a_key_already_in_the_credentials_is_not_overwritten(tmp_path):
    import_or_skip("dotenv")
    vault = FakeVault()
    vault.data["services.openai.key"] = "the-users-key"
    s = _settings(tmp_path, vault=vault)
    outcome = s.import_env(_env(tmp_path, "OPENAI_API_KEY=a-package-key\nTYPESAFE_API_KEY=a-new-key\n"))
    assert vault.data == {"services.openai.key": "the-users-key", "decider.typesafe_key": "a-new-key"}
    assert outcome["tenute"] == ["OPENAI_API_KEY"] and outcome["chiavi"] == ["TYPESAFE_API_KEY"]


def test_the_import_by_hand_replaces(tmp_path):
    import_or_skip("dotenv")
    s = _settings(tmp_path, {"listening.whisper": "base"})
    s.import_env(_env(tmp_path, "WHISPER_MODEL=medium\n"), overwrite=True)  # python -m grillo.settings --import-env
    assert _settings(tmp_path).value("listening.whisper") == "medium"


def test_two_names_of_one_setting_as_before(tmp_path):
    # The import still takes the value of the last name of a setting it writes (old and new variable names).
    import_or_skip("dotenv")
    s = _settings(tmp_path)
    s.import_env(_env(tmp_path, "LETTORE_VELOCITA=2\nREADER_RATE=4\n"))
    assert _settings(tmp_path).value("reader.rate") == 4


@pytest.mark.parametrize("source", [".env.example", "package"])
def test_an_english_user_gets_no_italian_voice(tmp_path, monkeypatch, source):
    """The real .env.example, as it is and as tools/create_package.py turns it into the package .env."""
    import_or_skip("dotenv")
    monkeypatch.setenv("GRILLO_LANGUAGE", "en")
    if source == "package":
        import_or_skip("PIL")
        monkeypatch.syspath_prepend(str(ROOT / "tools"))
        import create_package

        dev = tmp_path / "dev"
        dev.mkdir()
        shutil.copy(ROOT / ".env.example", dev / ".env.example")  # a clone, or the CI: no .env
        monkeypatch.setattr(create_package, "ROOT", dev)
        monkeypatch.setattr(create_package, "log", lambda *a, **k: None)
        out = tmp_path / "package"
        out.mkdir()
        create_package.write_env(out)
        env = out / ".env"
    else:
        env = ROOT / ".env.example"
    s = _settings(tmp_path)
    s.import_env(env)
    s = _settings(tmp_path)
    for key in VOICES:
        assert key not in s.user_keys() and s.value(key) == ""
    en = profile("en")
    assert (s.value("assistant.voice_kokoro") or en.kokoro_voices[0]) == "af_heart"
    assert (s.value("assistant.voice_piper") or en.piper_voice).startswith("en_")
    italian = {v for v in s.all_ones().values() if isinstance(v, str) and v.startswith(("it_", "if_", "im_"))}
    assert not italian


def test_the_package_refuses_a_voice(tmp_path, monkeypatch):
    import_or_skip("dotenv")
    import_or_skip("PIL")
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    import create_package

    assert {"KOKORO_VOICE", "PIPER_VOICE", "READER_PIPER_VOICE", "READER_VOICE"} <= create_package.voice_variables()
    assert "TTS_BACKEND" not in create_package.voice_variables()
    assert create_package.pinned_voices((ROOT / ".env.example").read_text(encoding="utf-8")) == []
    dev = tmp_path / "dev"
    dev.mkdir()
    (dev / ".env").write_text("WHISPER_MODEL=small\nKOKORO_VOICE=if_sara\n# PIPER_VOICE=x\n", encoding="utf-8")
    monkeypatch.setattr(create_package, "ROOT", dev)
    monkeypatch.setattr(create_package, "log", lambda *a, **k: None)
    out = tmp_path / "package"
    out.mkdir()
    with pytest.raises(SystemExit) as e:
        create_package.write_env(out)
    assert "KOKORO_VOICE=if_sara" in str(e.value)
    assert create_package.pinned_voices((dev / ".env").read_text(encoding="utf-8")) == ["KOKORO_VOICE"]
    assert not (out / ".env").exists()
    sys.modules.pop("create_package", None)
