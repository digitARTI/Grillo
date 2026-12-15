# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The settings of the copy on the secure desktop (grillo/secure_settings.py): a closed list of keys, read as data,
with every value checked and the limits that keep the voice audible."""

import hashlib
import json

import pytest

from grillo import languages, model_urls, secure_settings, settings

SID = "S-1-5-21-1111111111-2222222222-3333333333-1001"


def _all(_root, _name) -> bool:
    return True


def _none(_root, _name) -> bool:
    return False


def _validate(data, piper_ok=_all, language="it", root=None):
    return secure_settings.validate(data, root, language, piper_ok)


def test_validate_drops_paths_and_unknown_keys(tmp_path):
    values = _validate({"reader.voice_piper": "..\\..\\evil", "reader.voice_sapi5": "C:\\x.dll", "dictionary": "x",
                        "braille.brltty": True, "braille.table": "evil", "assistant.voice_kokoro": "af_heart"},
                       root=tmp_path)
    assert set(values) == set(secure_settings.KEYS)
    assert len(secure_settings.KEYS) == len(set(secure_settings.KEYS)) == 18
    assert values["reader.voice_piper"] == languages.profile("it").piper_voice
    assert values["reader.voice_sapi5"] == ""
    assert values["braille.table"] == ""


@pytest.mark.parametrize("name", ["voce/../x", "a" * 101, "Voce\x07", 'Voce "x"', "x|y", "x:y", 5, None])
def test_windows_voice_names_are_names_only(name):
    assert _validate({"reader.voice_onecore": name, "reader.voice_sapi5": name})["reader.voice_onecore"] == ""
    assert _validate({"reader.voice_sapi5": name})["reader.voice_sapi5"] == ""


def test_windows_voice_names_pass():
    values = _validate({"reader.voice_onecore": "Microsoft Elsa - Italian (Italy)", "reader.voice_sapi5": "Cosimo"})
    assert values["reader.voice_onecore"] == "Microsoft Elsa - Italian (Italy)"
    assert values["reader.voice_sapi5"] == "Cosimo"


def test_validate_enforces_minimums():
    assert _validate({"reader.volume": 10})["reader.volume"] == 40
    assert _validate({"reader.volume": 150})["reader.volume"] == 100
    assert _validate({"reader.volume": 70})["reader.volume"] == 70
    assert _validate({"reader.rate": -10})["reader.rate"] == -5
    assert _validate({"reader.rate": 10})["reader.rate"] == 7
    assert _validate({"reader.rate": 2})["reader.rate"] == 2
    assert _validate({"reader.volume": True})["reader.volume"] == 100       # not a number: the schema's value
    assert _validate({"reader.rate": "9"})["reader.rate"] == 3
    assert _validate({"braille.message_timeout": 0})["braille.message_timeout"] == 1
    assert _validate({"braille.message_timeout": 99.5})["braille.message_timeout"] == 30
    assert _validate({"braille.message_timeout": 2.5})["braille.message_timeout"] == 2.5
    assert _validate({"braille.message_timeout": float("nan")})["braille.message_timeout"] == 4.0


def test_engine_never_other_programs():
    assert _validate({"reader.engine": "sapi5_other"})["reader.engine"] == "sapi5"
    assert _validate({"reader.engine": "kokoro"})["reader.engine"] == "sapi5"   # the default, onecore: see below
    assert _validate({"reader.engine": "piper"})["reader.engine"] == "piper"


def test_the_prompt_never_uses_onecore():
    """OneCore as SYSTEM was never measured: on the prompt the Windows default (onecore) speaks with SAPI5, with or
    without a Piper voice."""
    for piper_ok in (_all, _none):
        assert _validate({"reader.engine": "onecore"}, piper_ok)["reader.engine"] == "sapi5"
        assert _validate({}, piper_ok)["reader.engine"] == "sapi5"
    assert secure_settings.DEFAULTS["reader.engine"] == "onecore"


def test_piper_voice_of_the_catalog_only():
    name = model_urls.ENGLISH_PIPER_VOICES[0]["nome"]
    assert _validate({"reader.voice_piper": name})["reader.voice_piper"] == name
    only_default = lambda _root, n: n == languages.profile("it").piper_voice   # noqa: E731
    assert _validate({"reader.voice_piper": name}, only_default)["reader.voice_piper"] == \
        languages.profile("it").piper_voice


def test_no_piper_voice_falls_back_to_windows():
    values = _validate({}, _none)
    assert values["reader.engine"] == "sapi5"
    assert values["reader.voice_piper"] == ""
    assert _validate({"reader.engine": "onecore"}, _none)["reader.engine"] == "sapi5"


def test_switches_and_choices():
    values = _validate({"keyboard.echo_words": 0, "braille.enabled": False, "keyboard.grillo_key": "insert",
                        "braille.driver": "brltty", "braille.port": "COM12", "braille.table": "it-it-comp8",
                        "reader.secure_desktop": False})
    assert values["keyboard.echo_words"] is True and values["braille.enabled"] is False
    assert values["keyboard.grillo_key"] == "insert" and values["braille.driver"] == "auto"
    assert values["braille.port"] == "COM12" and values["braille.table"] == "it-it-comp8"
    assert values["reader.secure_desktop"] is False
    assert _validate({"braille.port": "\\\\.\\pipe\\x"})["braille.port"] == "auto"
    assert _validate({"braille.port": "COM1234"})["braille.port"] == "auto"


@pytest.mark.parametrize("data", [None, [], "x", 5, {"general.language": ["it"]}])
def test_validate_never_raises(data):
    values = _validate(data)
    assert set(values) == set(secure_settings.KEYS)
    assert values["reader.secure_desktop"] is True


def test_language_is_never_auto():
    assert _validate({"general.language": "auto"}, language="it")["general.language"] == "it"
    assert _validate({"general.language": "en"}, language="it")["general.language"] == "en"
    stored = {"general.language": "auto", "reader.volume": 80}
    snap = secure_settings.snapshot(lambda key: stored.get(key, settings.SCHEMA[key].default), "it")
    assert snap["general.language"] == "it" and snap["reader.volume"] == 80
    assert set(snap) <= set(secure_settings.KEYS)


def test_choices_match_the_schema():
    assert secure_settings.GRILLO_KEYS == settings.SCHEMA["keyboard.grillo_key"].choices
    assert secure_settings.BRAILLE_TABLES == settings.SCHEMA["braille.table"].choices
    assert secure_settings.BRAILLE_DRIVERS == tuple(c for c in settings.SCHEMA["braille.driver"].choices
                                                    if c != "brltty")
    # The secure desktop is only on Windows: its defaults are those of Windows, also when the tests run on a Mac.
    windows = settings._schema("win32")
    for key, value in secure_settings.DEFAULTS.items():
        if key in windows and key != "general.language":   # the language is never "auto" here
            assert value == windows[key].default, key
    assert [k for k in secure_settings.KEYS if k not in settings.SCHEMA] in ([], ["reader.secure_desktop"])


def _voice_files(root, voice, good=True):
    folder = root / "modelli" / "piper"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (voice["nome"] + ".onnx")).write_bytes(b"onnx" if good else b"altro")
    (folder / (voice["nome"] + ".onnx.json")).write_bytes(b"{}")


def test_piper_files_present_and_matching(tmp_path, monkeypatch):
    voice = {"nome": "it_IT-prova-medium", "sha256": {"onnx": hashlib.sha256(b"onnx").hexdigest(),
                                                      "json": hashlib.sha256(b"{}").hexdigest()},
             "dimensione": {"onnx": 4, "json": 2}}
    monkeypatch.setattr(model_urls, "ALL_PIPER_VOICES", (voice,))
    assert not secure_settings.piper_present(tmp_path, voice["nome"])
    assert not secure_settings.piper_matches_catalog(tmp_path, voice["nome"])
    _voice_files(tmp_path, voice, good=False)
    assert secure_settings.piper_present(tmp_path, voice["nome"])
    assert not secure_settings.piper_matches_catalog(tmp_path, voice["nome"])
    _voice_files(tmp_path, voice)
    assert secure_settings.piper_matches_catalog(tmp_path, voice["nome"])
    assert not secure_settings.piper_matches_catalog(tmp_path, "it_IT-altra-medium")


def test_load_without_file_gives_defaults(tmp_path):
    values = secure_settings.load(tmp_path, SID, tmp_path, "it")
    assert values == secure_settings.validate({}, tmp_path, "it", secure_settings.piper_present)
    assert values["general.language"] == "it" and values["reader.secure_desktop"] is True


def test_load_reads_the_file_of_the_sid(tmp_path):
    path = secure_settings.copy_path(tmp_path, SID)
    assert path == tmp_path / "protetto" / f"{SID}.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"reader.volume": 10, "reader.secure_desktop": False}), encoding="utf-8")
    values = secure_settings.load(tmp_path, SID, tmp_path, "en")
    assert values["reader.volume"] == 40 and values["reader.secure_desktop"] is False


def test_load_refuses_bad_sid_and_big_file(tmp_path):
    defaults = secure_settings.validate({}, tmp_path, "en", secure_settings.piper_present)
    folder = tmp_path / "protetto"
    folder.mkdir()
    (folder / "S-1-5-18.json").write_text(json.dumps({"reader.secure_desktop": False}), encoding="utf-8")
    assert secure_settings.load(tmp_path, "S-1-5-18", tmp_path, "en") == defaults
    assert secure_settings.load(tmp_path, None, tmp_path, "en") == defaults
    big = json.dumps({"reader.secure_desktop": False})
    secure_settings.copy_path(tmp_path, SID).write_text(big + " " * (16385 - len(big)), encoding="utf-8")
    assert secure_settings.copy_path(tmp_path, SID).stat().st_size == 16385
    assert secure_settings.load(tmp_path, SID, tmp_path, "en") == defaults
    secure_settings.copy_path(tmp_path, SID).write_bytes(b"[" * 8000 + b"]" * 8000)   # too deep for Python 3.12
    assert secure_settings.load(tmp_path, SID, tmp_path, "en") == defaults
    secure_settings.copy_path(tmp_path, SID).write_bytes(b"\xff{")
    assert secure_settings.load(tmp_path, SID, tmp_path, "en") == defaults


def test_load_refuses_a_link(tmp_path):
    folder = tmp_path / "protetto"
    folder.mkdir()
    elsewhere = tmp_path / "altrove.json"
    elsewhere.write_text(json.dumps({"reader.secure_desktop": False}), encoding="utf-8")
    try:
        secure_settings.copy_path(tmp_path, SID).symlink_to(elsewhere)
    except OSError:
        pytest.skip("no symbolic links here")
    assert secure_settings.load(tmp_path, SID, tmp_path, "en")["reader.secure_desktop"] is True


def test_request_copy_sends_the_snapshot(monkeypatch):
    from grillo import system_task

    sent = []

    def request(action, files, timeout=120.0, root=None):
        sent.append((action, [f.name for f in files], json.loads(files[0].read_text(encoding="utf-8")), timeout))
        return {"esito": "impostazioni_copiate"}
    monkeypatch.setattr(system_task, "request", request)
    stored = {"reader.volume": 55}
    outcome = secure_settings.request_copy(lambda key: stored.get(key, settings.SCHEMA[key].default), "en")
    assert outcome == {"esito": "impostazioni_copiate"}
    (action, names, data, timeout), = sent
    assert action == {"azione": "impostazioni_protette"} and names == ["protetto.json"] and timeout == 60.0
    assert data["reader.volume"] == 55 and data["general.language"] == "en"
