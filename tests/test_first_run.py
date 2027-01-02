# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The first start of this version (grillo/first_run.py): whoever has Grillo keeps the voices and the assistant of
before, a new install keeps the Windows voices, and the boxes of the installer become settings, once."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from grillo import download_voices, first_run, install_mode, model_files, settings

THREE = ("reader.engine", "assistant.voice_engine", "general.start_assistant")
OLD = {"reader.engine": "piper", "assistant.voice_engine": "kokoro", "general.start_assistant": True}


class FakeVault(settings.Credentials):
    def read(self, key):
        return ""

    def write(self, key, value):
        raise AssertionError("no key is written here")


def _settings(tmp_path, user=None, policies=None) -> settings.Settings:
    if user is not None:
        (tmp_path / "settings.json").write_text(json.dumps({"values": user}), encoding="utf-8")
    files = []
    if policies is not None:
        (tmp_path / "policies.json").write_text(json.dumps(policies), encoding="utf-8")
        files.append(tmp_path / "policies.json")
    return settings.Settings(tmp_path / "settings.json", files, {}, FakeVault())


def _saved(tmp_path) -> dict:
    f = tmp_path / "settings.json"
    return json.loads(f.read_text(encoding="utf-8"))["values"] if f.exists() else {}


@pytest.fixture
def disk(monkeypatch, tmp_path):
    """What is on the disk, faked: the groups found and where, the Piper voice of Grillo's language, the install mode."""
    state = SimpleNamespace(found={}, piper=False, all_users=False, root=tmp_path / "app", data=tmp_path / "data")
    monkeypatch.setattr(install_mode, "ROOT", state.root)
    monkeypatch.setattr(install_mode, "all_users", lambda root=None: state.all_users)
    monkeypatch.setattr(model_files, "find", lambda group: state.found.get(group))
    seen = []

    def present(voice, where):
        seen.append((voice["nome"], where))
        return state.piper

    monkeypatch.setattr(download_voices, "present", present)
    state.seen = seen
    return state


def _everything(disk, where=None) -> None:
    where = where or disk.root / "modelli"
    disk.found = {g: where for g in model_files.GROUPS}
    disk.piper = True


def test_whoever_has_the_models_keeps_piper_kokoro_and_the_assistant(tmp_path, disk):
    _everything(disk)
    spec = _settings(tmp_path)
    assert first_run.keep_old_defaults(spec) == [*THREE, "general.old_defaults_kept"]
    assert {k: spec.value(k) for k in THREE} == OLD and spec.value("general.old_defaults_kept") is True
    assert {k: spec.origin(k) for k in THREE} == dict.fromkeys(THREE, "utente")
    assert _saved(tmp_path) == {**OLD, "general.old_defaults_kept": True}
    # The Piper voice of Grillo's language (the tests speak Italian), looked for in the install.
    assert disk.seen == [("it_IT-paola-medium", disk.root / "modelli" / "piper")]
    assert first_run.keep_old_defaults(spec) == []
    assert first_run.keep_old_defaults(_settings(tmp_path)) == []   # once per account: the mark is in the file


@pytest.mark.parametrize("origin", ["utente", "criteri", "bloccata"])
def test_a_choice_or_a_policy_is_not_touched(tmp_path, disk, origin):
    _everything(disk)
    chosen = {"reader.engine": "sapi5", "assistant.voice_engine": "reader", "general.start_assistant": False}
    if origin == "utente":
        spec = _settings(tmp_path, user=chosen)
    else:
        spec = _settings(tmp_path, policies={"defaults" if origin == "criteri" else "locked": chosen})
    assert first_run.keep_old_defaults(spec) == ["general.old_defaults_kept"]
    assert {k: (spec.value(k), spec.origin(k)) for k in THREE} == {k: (v, origin) for k, v in chosen.items()}


def test_a_first_install_keeps_the_new_defaults(tmp_path, disk):
    spec = _settings(tmp_path)
    assert first_run.keep_old_defaults(spec) == ["general.old_defaults_kept"]
    assert {k: spec.origin(k) for k in THREE} == dict.fromkeys(THREE, "predefinita")
    assert _saved(tmp_path) == {"general.old_defaults_kept": True}


@pytest.mark.parametrize("where", ["app", "data"])
@pytest.mark.parametrize("old_model, piper_counts", [
    (None, False), ("whisper", True), ("kokoro", True), ("classificatore", True), ("decisore", True)])
def test_for_all_users_piper_alone_is_not_an_old_install(tmp_path, disk, old_model, piper_counts, where):
    """In an all-users install the new version puts Piper in Program Files when any account asks for it: a second
    account must not inherit that choice. Only a model of the old package next to it says the install is old: in
    the install, or in the account's data folder, where the move from a per-user install leaves them."""
    disk.all_users, disk.piper = True, True
    if old_model:
        disk.found[old_model] = (disk.root if where == "app" else disk.data) / "modelli"
    spec = _settings(tmp_path)
    written = first_run.keep_old_defaults(spec)
    assert ("reader.engine" in written) is piper_counts
    assert spec.value("reader.engine") == ("piper" if piper_counts else settings.SCHEMA["reader.engine"].default)


def test_for_all_users_the_models_of_the_account_count(tmp_path, disk):
    """Kokoro and Whisper in the account's own data folder keep the assistant's defaults, and Piper's too."""
    disk.all_users, disk.piper = True, True
    disk.found = {"kokoro": disk.data / "modelli", "whisper": disk.data / "modelli"}
    spec = _settings(tmp_path)
    assert first_run.keep_old_defaults(spec) == [*THREE, "general.old_defaults_kept"]


def test_an_administrator_moving_to_all_users_keeps_the_piper_reader(tmp_path, disk, monkeypatch):
    """The state RemovePerUserInstall leaves (installatore/grillo.iss): Piper copied to Program Files, the other models
    of the old package kept in %LOCALAPPDATA%\\Grillo\\modelli. The first start keeps reading with Piper, and the
    downloads do not ask for that voice again."""
    from grillo import model_fetch
    from grillo.languages import profile

    disk.all_users, disk.piper = True, True
    disk.found = {g: disk.data / "modelli" for g in model_files.GROUPS}
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "win32")
    spec = _settings(tmp_path)
    assert first_run.prepare(spec) is False   # no choices file: a move, not a first install
    assert {k: spec.value(k) for k in THREE} == OLD
    assert {k: spec.origin(k) for k in THREE} == dict.fromkeys(THREE, "utente")   # kept, also when a default changes
    wanted = model_fetch.wanted(spec.value, profile().piper_voice)
    assert "piper:" + profile().piper_voice in wanted and "kokoro" in wanted and "whisper" in wanted


def test_a_new_account_of_an_all_users_install_inherits_nothing(tmp_path, disk, monkeypatch):
    """Piper in Program Files, asked for by another account; this account's data folder is empty."""
    disk.all_users, disk.piper = True, True
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "win32")
    spec = _settings(tmp_path)
    assert first_run.prepare(spec) is False
    assert {k: spec.origin(k) for k in THREE} == dict.fromkeys(THREE, "predefinita")


def _choices(tmp_path, assistant=False, piper=False, kokoro=False, engine="", voice="", **other) -> Path:
    f = tmp_path / first_run.CHOICES
    f.write_text(json.dumps({"versione": 1, "assistente": assistant, "piper": piper, "kokoro": kokoro,
                             "motore": engine, "voce": voice, **other}, ensure_ascii=False), encoding="utf-8")
    return f


@pytest.mark.parametrize("boxes, engine, piper, on", [
    ((False, False, False), None, None, False), ((True, False, False), "reader", None, True),
    ((True, True, False), "piper", None, True), ((True, False, True), "kokoro", None, True),
    ((True, True, True), "kokoro", "it_IT-paola-medium", True)])
def test_the_boxes_become_settings(tmp_path, boxes, engine, piper, on):
    # Values left by an old install of the user: the boxes win over them.
    old = {"general.start_assistant": not on, "assistant.voice_engine": "piper" if engine == "kokoro" else "kokoro",
           "assistant.voice_piper": "en_US-ljspeech-medium"}
    spec = _settings(tmp_path, user=old)
    f = _choices(tmp_path, *boxes)
    assert first_run.apply_choices(spec, f) is on
    assert not f.exists()
    saved = _saved(tmp_path)
    assert saved["general.start_assistant"] is on
    assert saved["assistant.voice_engine"] == (engine or old["assistant.voice_engine"])
    assert saved["assistant.voice_piper"] == (piper or old["assistant.voice_piper"])
    assert "reader.engine" not in saved   # no engine in the file: the reader keeps the default


def test_a_locked_policy_wins_over_the_boxes(tmp_path):
    spec = _settings(tmp_path, policies={"locked": {"general.start_assistant": False, "reader.engine": "sapi5"}})
    f = _choices(tmp_path, True, False, True, "onecore", "Microsoft Elsa - Italian (Italy)")
    assert first_run.apply_choices(spec, f) is False   # the assistant cannot start: nothing to download
    assert _saved(tmp_path) == {"assistant.voice_engine": "kokoro",
                                "reader.voice_onecore": "Microsoft Elsa - Italian (Italy)"}
    assert spec.value("general.start_assistant") is False and spec.value("reader.engine") == "sapi5"


@pytest.mark.parametrize("engine", ["onecore", "sapi5", "sapi5_other"])
def test_the_voice_chosen_in_the_installer(tmp_path, engine):
    spec = _settings(tmp_path, user={"reader.engine": "piper"})
    first_run.apply_choices(spec, _choices(tmp_path, engine=engine, voice="Microsoft Elsa - Italian (Italy)"))
    key = {"onecore": "reader.voice_onecore", "sapi5": "reader.voice_sapi5", "sapi5_other": "reader.voice_sapi5_other"}
    assert _saved(tmp_path) == {"general.start_assistant": False, "reader.engine": engine,
                                key[engine]: "Microsoft Elsa - Italian (Italy)"}


@pytest.mark.parametrize("name", ["Élise d'Aosta", 'Voce "x"', "a\\b", "x" * 101])
def test_voice_names(tmp_path, name):
    spec = _settings(tmp_path)
    first_run.apply_choices(spec, _choices(tmp_path, engine="sapi5_other", voice=name))
    assert spec.value("reader.engine") == "sapi5_other"
    if name == "Élise d'Aosta":
        assert spec.value("reader.voice_sapi5_other") == name
    else:
        assert spec.origin("reader.voice_sapi5_other") == "predefinita"


@pytest.mark.parametrize("content", [
    b"{not json", b"\xff\xfe{}", b"[]", b"null",
    json.dumps({"versione": 1, "assistente": "yes", "piper": False, "kokoro": False, "motore": "", "voce": ""}).encode(),
    json.dumps({"versione": 2, "assistente": True, "piper": False, "kokoro": False, "motore": "", "voce": ""}).encode(),
    json.dumps({"versione": 1, "assistente": True, "piper": False, "kokoro": False, "motore": "espeak",
                "voce": ""}).encode(),
    json.dumps({"versione": 1, "assistente": True, "piper": False, "kokoro": False, "motore": "",
                "voce": 5}).encode(),
    json.dumps({"versione": 1, "assistente": True, "piper": False, "kokoro": False}).encode(),
    json.dumps({"versione": 1, "assistente": True, "piper": False, "kokoro": False, "motore": "",
                "voce": "", "x": "y" * 4096}).encode(),
    b"[" * 100000,
])
def test_a_broken_file_is_thrown_away(tmp_path, content):
    spec = _settings(tmp_path)
    f = tmp_path / first_run.CHOICES
    f.write_bytes(content)
    assert first_run.apply_choices(spec, f) is False
    assert not f.exists() and _saved(tmp_path) == {}


def test_no_file_no_change(tmp_path):
    spec = _settings(tmp_path)
    assert first_run.apply_choices(spec, tmp_path / first_run.CHOICES) is False
    assert _saved(tmp_path) == {}


def test_a_file_that_cannot_be_deleted_is_still_applied_once(tmp_path, monkeypatch, caplog):
    spec = _settings(tmp_path)
    f = _choices(tmp_path, True)

    def refuse(self, missing_ok=False):
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "unlink", refuse)
    assert first_run.apply_choices(spec, f) is True
    assert spec.value("general.start_assistant") is True
    assert "not deleted" in caplog.text


@pytest.fixture
def mac(tmp_path, disk, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(install_mode, "data_dir", lambda root=None: disk.data)
    return disk


MARK = {"general.old_defaults_kept": True}


def test_a_new_user_of_the_mac_finds_the_assistant_off(tmp_path, mac):
    """Also with the models on the disk, and with a settings file that the import of the .env has just written."""
    _everything(mac)
    spec = _settings(tmp_path, user={"reader.rate": 3})
    assert first_run.prepare(spec) is False
    assert spec.value("general.start_assistant") is False
    assert _saved(tmp_path) == {"reader.rate": 3, **MARK}


@pytest.mark.parametrize("trace", ["guide", "log"])
def test_who_used_grillo_on_the_mac_keeps_the_assistant(tmp_path, mac, trace):
    if trace == "log":
        (mac.data / "logs").mkdir(parents=True)
        (mac.data / "logs" / "assistant.log").touch()
    user = {"general.first_start_done": True} if trace == "guide" else None
    spec = _settings(tmp_path, user=user)
    first_run.prepare(spec)
    assert spec.value("general.start_assistant") is True and spec.origin("general.start_assistant") == "utente"
    assert _saved(tmp_path) == {**(user or {}), "general.start_assistant": True, **MARK}   # the voices are not touched


def test_on_the_mac_it_is_kept_only_once(tmp_path, mac):
    """A new user who finishes the guide without the assistant does not find it on at the next start, and neither does
    who goes back to the default."""
    first_run.prepare(_settings(tmp_path))
    spec = _settings(tmp_path)
    spec.set("general.first_start_done", True)
    first_run.prepare(_settings(tmp_path))
    assert _settings(tmp_path).value("general.start_assistant") is False


def _log(mac) -> None:
    (mac.data / "logs").mkdir(parents=True)
    (mac.data / "logs" / "assistant.log").touch()


@pytest.mark.parametrize("content", ["{damaged", '["not an object"]', '{"values": []}'])
def test_after_a_damaged_file_the_assistant_stays_off(tmp_path, mac, content):
    """What the person had chosen is not known any more: nobody turns the assistant on in their place."""
    _log(mac)
    (tmp_path / "settings.json").write_text(content, encoding="utf-8")
    first_run.prepare(_settings(tmp_path))
    spec = _settings(tmp_path)
    first_run.prepare(spec)
    assert spec.value("general.start_assistant") is False
    spec.set("general.first_start_done", True)
    first_run.prepare(spec := _settings(tmp_path))
    assert spec.value("general.start_assistant") is False and _saved(tmp_path) == {"general.first_start_done": True, **MARK}


def test_also_if_another_process_found_the_damaged_file(tmp_path, mac):
    """The reader or the interface set it aside while Grillo was open: at the next start the file is a new one."""
    _log(mac)
    (tmp_path / "settings.json").write_text("{damaged", encoding="utf-8")
    _settings(tmp_path)
    _settings(tmp_path).set("general.first_start_done", True)   # a third one, which did not see the damage
    spec = _settings(tmp_path)
    first_run.prepare(spec)
    assert spec.value("general.start_assistant") is False


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_a_file_that_does_not_open_now_is_left_for_the_next_start(tmp_path, mac, monkeypatch, busy, platform):
    """Neither the mark nor the installer's choices replace it: both wait, and then apply."""
    monkeypatch.setattr(sys, "platform", platform)
    _everything(mac)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    (tmp_path / "Grillo").mkdir()
    choices = _choices(tmp_path / "Grillo", True)
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"values": {"reader.rate": 3}}), encoding="utf-8")
    busy(f)
    spec = _settings(tmp_path)
    assert first_run.prepare(spec) is False
    busy(None)
    assert _saved(tmp_path) == {"reader.rate": 3} and choices.exists()
    assert first_run.prepare(_settings(tmp_path)) is (platform == "win32")
    assert _saved(tmp_path)["reader.rate"] == 3 and _saved(tmp_path)["general.old_defaults_kept"] is True


def test_an_old_damaged_copy_does_not_count_for_who_set_grillo_up_again(tmp_path, mac):
    (tmp_path / "settings.json.damaged-20260101-101010").write_text("{damaged", encoding="utf-8")
    spec = _settings(tmp_path, user={"general.first_start_done": True})
    first_run.prepare(spec)
    assert spec.value("general.start_assistant") is True


@pytest.mark.parametrize("origin", ["utente", "criteri", "bloccata"])
def test_on_the_mac_a_choice_or_a_policy_is_not_touched(tmp_path, mac, origin):
    off, done = {"general.start_assistant": False}, {"general.first_start_done": True}
    if origin == "utente":
        spec = _settings(tmp_path, user={**done, **off})
    else:
        spec = _settings(tmp_path, user=done, policies={"defaults" if origin == "criteri" else "locked": off})
    first_run.prepare(spec)
    assert (spec.value("general.start_assistant"), spec.origin("general.start_assistant")) == (False, origin)


def test_the_choices_of_the_installer_only_on_windows(tmp_path, mac, monkeypatch):
    _everything(mac)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    (tmp_path / "Grillo").mkdir()
    f = _choices(tmp_path / "Grillo", True)
    spec = _settings(tmp_path)
    assert first_run.prepare(spec) is False
    assert f.exists() and _saved(tmp_path) == MARK


def test_prepare_keeps_the_old_defaults_then_the_boxes_win(tmp_path, disk, monkeypatch):
    _everything(disk)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    (tmp_path / "Grillo").mkdir()
    f = _choices(tmp_path / "Grillo")   # no box: the assistant stays off, even with the models of before
    monkeypatch.setattr(sys, "platform", "win32")
    spec = _settings(tmp_path)
    assert first_run.choices_file() == f
    assert first_run.prepare(spec) is False
    assert not f.exists()
    assert {k: spec.value(k) for k in THREE} == {**OLD, "general.start_assistant": False}


def test_prepare_never_stops_grillo(tmp_path, disk, monkeypatch, caplog):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    (tmp_path / "Grillo").mkdir()
    _choices(tmp_path / "Grillo", True)
    monkeypatch.setattr(sys, "platform", "win32")

    def broken(group):
        raise OSError("disk gone")

    monkeypatch.setattr(model_files, "find", broken)
    spec = _settings(tmp_path)
    assert first_run.prepare(spec) is True   # the second step still runs
    assert "disk gone" in caplog.text
    assert first_run.prepare(settings.Settings(None, [], {}, FakeVault())) is False   # no user file: nothing


def test_the_supervisor_prepares_before_reading_the_settings(tmp_path, monkeypatch):
    """prepare() runs before the Supervisor reads which processes to start; its answer is kept for the downloads."""
    from grillo import supervisor

    order = []

    class FakeSupervisor:
        def __init__(self, download_asked=False, permissions_missing=None):
            order.append(("supervisor", download_asked))

        def run(self):
            return 0

    kernel32 = SimpleNamespace(CreateMutexW=lambda *a: 1)
    monkeypatch.setattr(supervisor.ctypes, "WinDLL", lambda *a, **kw: kernel32, raising=False)
    monkeypatch.setattr(supervisor.ctypes, "get_last_error", lambda: 0, raising=False)
    monkeypatch.setattr(supervisor, "_mutex", None)
    monkeypatch.setenv("APPDATA", str(tmp_path))   # on the Mac the lock is a file there
    monkeypatch.setattr("grillo.__main__.mac_permissions", lambda reader=False: None)   # no real permission asked
    monkeypatch.setattr(supervisor, "Supervisor", FakeSupervisor)
    monkeypatch.setattr(supervisor.first_run, "prepare",
                        lambda spec: order.append(("prepare", spec is settings.SETTINGS)) or True)
    assert supervisor.main() == 0
    assert order == [("prepare", True), ("supervisor", True)]
