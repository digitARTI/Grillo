# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""From the Italian names of Grillo 0.1.x to the English ones (grillo/migrate.py, docs/compat-contracts.md).

The 0.1.15 settings file in tests/fixtures was written by the settings code of 0.1.15 itself (commit
e141048, grillo/impostazioni.py): its .env import, then a non-default value for every setting it had
except the keys."""

import json
import os
import shutil
import sys
from pathlib import Path

import pytest

from grillo import credentials, migrate, settings

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).with_name("fixtures")
OLD_SETTINGS = FIXTURES / "impostazioni-0.1.15.json"
OLD_ENV = FIXTURES / "pacchetto-0.1.15.env"


class FakeVault(settings.Credentials):
    def __init__(self):
        super().__init__()
        self.data: dict[str, str] = {}

    def read(self, key):
        return self.data.get(self._name(key), "")

    def write(self, key, value):
        self.data[self._name(key)] = value

    def delete(self, key):
        self.data.pop(self._name(key), None)


def _user_dir(tmp_path) -> Path:
    folder = tmp_path / "Grillo"
    folder.mkdir()
    shutil.copy(OLD_SETTINGS, folder / "impostazioni.json")
    return folder


def _open(folder: Path, policies=(), environment=None) -> settings.Settings:
    return settings.Settings(folder / "settings.json", list(policies), environment or {}, FakeVault())


def test_alias_tables_cover_the_schema():
    assert len(migrate.SETTING_ALIASES) == 103
    new = set(migrate.SETTING_ALIASES.values())
    # Keys added after 0.1.x have no old name to migrate from.
    added = {"general.language", "braille.driver", "braille.brltty",
             "audio.speech_output", "audio.microphone_api", "audio.speech_output_api",
             "keyboard.repeat_time", "keyboard.spell_first_press", "keyboard.phonetic_second_press",
             "reader.spelling_alphabet", "reader.spelling_rate", "reader.spelling_pause", "reader.capital_beep",
             "reader.chart_meter_always", "reader.secure_desktop", "general.old_defaults_kept",
             "security.log_texts", "reader.progress", "reader.voice_apple", "reader.watch_fields",
             "assistant.conversation", "assistant.conversation_silence", "assistant.headphones",
             "reader.voice_by_language", "reader.voice_by_language_download"}
    assert new | added == set(settings.SCHEMA)
    assert len(new) == len(migrate.SETTING_ALIASES)  # never two old keys on one new key
    for key, values in migrate.VALUE_ALIASES.items():
        assert set(values.values()) <= set(settings.SCHEMA[key].choices), key


def test_migrates_015_settings(tmp_path):
    folder = _user_dir(tmp_path)
    old = json.loads(OLD_SETTINGS.read_text(encoding="utf-8"))
    done = migrate.migrate_user_dir(folder)
    assert done and "impostazioni.json" in done[0]
    data = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    assert data["version"] == 2 and set(data) == {"version", "imported", "values"}
    assert not set(data["values"]) & set(migrate.SETTING_ALIASES)
    s = _open(folder)
    assert not s.problems, s.problems
    for old_key, old_value in old["valori"].items():
        key = migrate.SETTING_ALIASES[old_key]
        expected = migrate.VALUE_ALIASES.get(key, {}).get(old_value, old_value)
        assert s.value(key) == expected and s.origin(key) == "utente", (old_key, key)
    assert s.value("updates.mode") == "notify" and s.value("reader.engine") == "sapi5_other"
    assert s.value("keyboard.grillo_key") == "capslock" and s.value("appearance.theme") == "dark"
    assert s.value("engines.brain.service") == "compatible" and s.value("engines.brain.reasoning") == "yes"
    assert s.value("assistant.voice_engine") == "reader" and s.value("decider.engine") == "jev"
    # The fingerprint of the package .env came along: it is not imported again over the user's choices.
    assert data["imported"]["fingerprint"] == old["importato"]["impronta"]
    assert not s.to_import(OLD_ENV)


def test_the_old_file_is_left_untouched(tmp_path):
    folder = _user_dir(tmp_path)
    before = (folder / "impostazioni.json").read_bytes()
    migrate.migrate_user_dir(folder)
    s = _open(folder)
    s.set("reader.rate", -4)
    s.reset("reader.piper_threads")
    assert (folder / "impostazioni.json").read_bytes() == before


def test_migration_idempotent(tmp_path):
    folder = _user_dir(tmp_path)
    migrate.migrate_user_dir(folder)
    first = (folder / "settings.json").read_bytes()
    assert migrate.migrate_user_dir(folder) == []
    assert (folder / "settings.json").read_bytes() == first
    # A change in the new version stays; a change made in 0.1.x after a rollback is not carried forward.
    _open(folder).set("reader.rate", -4)
    old = json.loads((folder / "impostazioni.json").read_text(encoding="utf-8"))
    old["valori"]["lettore.velocita"] = 9
    (folder / "impostazioni.json").write_text(json.dumps(old), encoding="utf-8")
    later = (folder / "settings.json").stat().st_mtime + 10
    os.utime(folder / "impostazioni.json", (later, later))
    done = migrate.migrate_user_dir(folder)
    assert len(done) == 1 and "impostazioni.json is newer than settings.json" in done[0] and "not read" in done[0]
    assert _open(folder).value("reader.rate") == -4
    # The note comes once per change of the old file, not at every start; the old file is not touched.
    assert migrate.migrate_user_dir(folder) == []
    assert (folder / "impostazioni.json").stat().st_mtime == later
    again = later + 10
    os.utime(folder / "impostazioni.json", (again, again))
    assert len(migrate.migrate_user_dir(folder)) == 1
    assert migrate.migrate_user_dir(folder) == []


def test_a_file_first_created_during_a_rollback_is_copied(tmp_path):
    """Each file on its own: one that 0.1.x creates during a rollback is copied when the new version is back."""
    folder = _user_dir(tmp_path)
    migrate.migrate_user_dir(folder)
    (folder / "tasti.json").write_text(json.dumps({"leggi_ora": None}), encoding="utf-8")
    done = migrate.migrate_user_dir(folder)
    assert len(done) == 1 and "tasti.json to keys.json" in done[0]
    assert json.loads((folder / "keys.json").read_text(encoding="utf-8")) == {"read_time": None}


def test_a_damaged_old_file_is_not_copied(tmp_path):
    folder = tmp_path / "Grillo"
    folder.mkdir()
    (folder / "impostazioni.json").write_text("{non json", encoding="utf-8")
    done = migrate.migrate_user_dir(folder)
    assert not (folder / "settings.json").exists() and "not copied" in done[0]
    assert (folder / "impostazioni.json").read_text(encoding="utf-8") == "{non json"


def test_open_migrates_and_says_so(tmp_path, monkeypatch):
    folder = _user_dir(tmp_path)
    monkeypatch.setenv("GRILLO_SETTINGS", str(folder / "settings.json"))
    monkeypatch.setenv("GRILLO_POLICIES", "none")
    monkeypatch.setattr(settings, "DEVELOPMENT", True)
    monkeypatch.setattr(settings, "ROOT", tmp_path)  # no .env, no package policies
    s = settings._open(FakeVault())
    assert s.user_file == folder / "settings.json" and s.value("reader.rate") == 7
    assert any("impostazioni.json" in n for n in s.note)
    assert settings._open(FakeVault()).note == []


def test_a_file_named_by_the_old_variable_is_read_in_either_format(tmp_path, monkeypatch):
    """GRILLO_IMPOSTAZIONI pointing to an impostazioni.json of 0.1.x: read with the new names, not copied."""
    shutil.copy(OLD_SETTINGS, tmp_path / "impostazioni.json")
    monkeypatch.delenv("GRILLO_SETTINGS", raising=False)
    monkeypatch.delenv("GRILLO_POLICIES", raising=False)
    monkeypatch.setenv("GRILLO_IMPOSTAZIONI", str(tmp_path / "impostazioni.json"))
    monkeypatch.setenv("GRILLO_CRITERI", "nessuno")
    monkeypatch.setattr(settings, "DEVELOPMENT", True)
    monkeypatch.setattr(settings, "ROOT", tmp_path)
    s = settings._open(FakeVault())
    assert s.user_file == tmp_path / "impostazioni.json" and s.policy_files == [tmp_path / "policies.json"]
    assert s.value("keyboard.grillo_key") == "capslock" and not (tmp_path / "settings.json").exists()


@pytest.mark.parametrize("file_name", ["criteri.json", "policies.json"])
@pytest.mark.parametrize("sections", [("predefinite", "bloccate"), ("defaults", "locked")])
@pytest.mark.parametrize("italian_keys", [True, False])
def test_policies_accept_old_keys(tmp_path, file_name, sections, italian_keys):
    rate, theme, mode = (("lettore.velocita", "aspetto.tema", "aggiornamenti.modo") if italian_keys
                         else ("reader.rate", "appearance.theme", "updates.mode"))
    (tmp_path / file_name).write_text(json.dumps({
        sections[0]: {rate: 5, theme: "scuro" if italian_keys else "dark"},
        sections[1]: {mode: "spento" if italian_keys else "off"}}), encoding="utf-8")
    files = settings.policies_files(tmp_path)
    assert [f.name for f in files] == [file_name]
    s = settings.Settings(None, files, {}, FakeVault())
    assert not s.problems, s.problems
    assert (s.value("reader.rate"), s.origin("reader.rate")) == (5, "criteri")
    assert s.value("appearance.theme") == "dark"
    assert s.value("updates.mode") == "off" and s.locked("updates.mode")


def test_a_new_policies_json_never_removes_a_lock_of_criteri_json(tmp_path):
    """A standard user can create %PROGRAMDATA%\\Grillo\\policies.json: the admin's criteri.json still counts."""
    (tmp_path / "criteri.json").write_text(json.dumps({"bloccate": {"lettore.velocita": 5},
                                                       "predefinite": {"lettore.volume": 60}}), encoding="utf-8")
    (tmp_path / "policies.json").write_text("{}", encoding="utf-8")
    files = settings.policies_files(tmp_path)
    assert [f.name for f in files] == ["policies.json", "criteri.json"]
    s = settings.Settings(tmp_path / "settings.json", files, {}, FakeVault())
    assert (s.value("reader.rate"), s.origin("reader.rate")) == (5, "bloccata") and s.locked("reader.rate")
    assert (s.value("reader.volume"), s.origin("reader.volume")) == (60, "criteri") and not s.problems
    with pytest.raises(settings.Locked):
        s.set("reader.rate", 9)


def test_both_policies_files_count_and_criteri_json_wins_a_disagreement(tmp_path):
    (tmp_path / "criteri.json").write_text(json.dumps({"bloccate": {"lettore.velocita": 5}}), encoding="utf-8")
    (tmp_path / "policies.json").write_text(json.dumps({"locked": {"reader.volume": 50, "reader.rate": 9},
                                                        "defaults": {"reader.rate": 1}}), encoding="utf-8")
    s = settings.Settings(None, settings.policies_files(tmp_path), {}, FakeVault())
    assert s.value("reader.volume") == 50 and s.locked("reader.volume")  # the new file counts too
    assert s.value("reader.rate") == 5 and s.locked("reader.rate")      # the admin's file wins
    assert "reader.rate" in s.problems["_criteri"] and "criteri.json" in s.problems["_criteri"]


def test_the_machine_still_beats_the_package_with_both_files(tmp_path):
    package, machine = tmp_path / "pkg", tmp_path / "pc"
    package.mkdir()
    machine.mkdir()
    (package / "criteri.json").write_text(json.dumps({"bloccate": {"lettore.velocita": 5}}), encoding="utf-8")
    (machine / "policies.json").write_text(json.dumps({"locked": {"reader.rate": 7}}), encoding="utf-8")
    s = settings.Settings(None, settings.policies_files(package) + settings.policies_files(machine), {}, FakeVault())
    assert s.value("reader.rate") == 7 and not s.problems  # different levels: no disagreement to report


def test_policies_with_both_names_in_one_file(tmp_path):
    f = tmp_path / "policies.json"
    f.write_text(json.dumps({"predefinite": {"lettore.velocita": 5, "lettore.volume": 60},
                             "defaults": {"reader.rate": 6},
                             "bloccate": {"tastiera.tasto_grillo": "ins"}}), encoding="utf-8")
    s = settings.Settings(None, [f], {}, FakeVault())
    assert (s.value("reader.rate"), s.value("reader.volume")) == (6, 60)  # English wins on the same key
    assert s.value("keyboard.grillo_key") == "insert" and s.locked("keyboard.grillo_key")


def test_old_env_vars_still_work(tmp_path):
    old = {"LETTORE_VELOCITA": "7", "LETTORE_MOTORE": "sapi5_altre", "GRILLO_OVERLAY_TEMA": "scuro",
           "COMPATIBILE_MODEL": "m-old", "GRILLO_SCELTA_LOCALE": "0", "DECIDER": "locale"}
    s = settings.Settings(None, [], old, FakeVault())
    assert (s.value("reader.rate"), s.origin("reader.rate")) == (7, "ambiente")
    assert s.value("reader.engine") == "sapi5_other" and s.value("appearance.theme") == "dark"
    assert s.value("services.compatible.model") == "m-old" and s.value("smart.local_choice") is False
    assert s.value("decider.engine") == "local"
    both = settings.Settings(None, [], {**old, "READER_RATE": "-2", "COMPATIBLE_MODEL": "m-new"}, FakeVault())
    assert both.value("reader.rate") == -2 and both.value("services.compatible.model") == "m-new"


@pytest.mark.parametrize("names", [("GRILLO_SETTINGS", "GRILLO_POLICIES"), ("GRILLO_IMPOSTAZIONI", "GRILLO_CRITERI")])
@pytest.mark.parametrize("off", ["none", "nessuno", "NONE"])
def test_old_file_variables_and_none(monkeypatch, names, off):
    for n in ("GRILLO_SETTINGS", "GRILLO_POLICIES", "GRILLO_IMPOSTAZIONI", "GRILLO_CRITERI"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv(names[0], off)
    monkeypatch.setenv(names[1], "/x/p.json")
    assert settings._file(("GRILLO_SETTINGS", "GRILLO_IMPOSTAZIONI"), Path("default")) is None
    assert settings._file(("GRILLO_POLICIES", "GRILLO_CRITERI"), Path("default")) == Path("/x/p.json")
    monkeypatch.setenv("GRILLO_SETTINGS" if names[0] != "GRILLO_SETTINGS" else "GRILLO_IMPOSTAZIONI", "/x/s.json")
    expected = Path("/x/s.json") if names[0] != "GRILLO_SETTINGS" else None  # the new name wins
    assert settings._file(("GRILLO_SETTINGS", "GRILLO_IMPOSTAZIONI"), Path("default")) == expected


def test_import_env_with_old_names(tmp_path):
    env = tmp_path / ".env"
    env.write_text("LETTORE_VELOCITA=4\nCOMPATIBILE_API_KEY=k\nDECIDER=locale\n", encoding="utf-8")
    pytest.importorskip("dotenv")
    s = settings.Settings(tmp_path / "settings.json", [], {}, FakeVault())
    outcome = s.import_env(env)
    assert sorted(outcome["importate"]) == ["DECIDER", "LETTORE_VELOCITA"] and outcome["chiavi"] == ["COMPATIBILE_API_KEY"]
    data = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert data["values"] == {"decider.engine": "local", "reader.rate": 4} and "fingerprint" in data["imported"]


def test_credentials_keep_their_old_targets():
    """Decision 2: the 13 keys of 0.1.x stay at «Grillo:<old key>» forever."""
    assert len(credentials.CREDENTIAL_TARGETS) == 13
    secrets = {k for k, spec in settings.SCHEMA.items() if spec.kind == "segreto"}
    assert set(credentials.CREDENTIAL_TARGETS) == secrets
    c = settings.Credentials()
    assert c._name("services.openai.key") == "Grillo:servizi.openai.chiave"
    assert c._name("services.compatible.key") == "Grillo:servizi.compatibile.chiave"
    assert c._name("engines.brain.key") == "Grillo:motori.cervello.chiave"
    assert c._name("decider.typesafe_key") == "Grillo:decisore.typesafe_chiave"
    vault = FakeVault()
    vault.data["Grillo:servizi.openai.chiave"] = "sk-old"  # saved by 0.1.15
    assert settings.Settings(None, [], {}, vault).value("services.openai.key") == "sk-old"


@pytest.mark.parametrize("exported", [
    {"versione": 1, "valori": {"lettore.velocita": 6, "tastiera.tasto_grillo": "ins", "futura.cosa": 1}},
    {"version": 2, "values": {"reader.rate": 6, "keyboard.grillo_key": "insert", "futura.cosa": 1}},
])
def test_an_exported_file_imports_in_either_format(exported):
    values = settings.import_values(exported)
    assert values == {"reader.rate": 6, "keyboard.grillo_key": "insert", "futura.cosa": 1}


def test_import_values_refuses_what_is_not_a_settings_file():
    with pytest.raises(ValueError):
        settings.import_values([1, 2])
    with pytest.raises(ValueError):
        settings.import_values({"values": 5})
    assert settings.import_values({}) == {}


def test_unknown_keys_survive_the_migration(tmp_path):
    folder = tmp_path / "Grillo"
    folder.mkdir()
    (folder / "impostazioni.json").write_text(json.dumps(
        {"versione": 1, "valori": {"lettore.voce_windows": "Elsa", "futura.cosa": [1]}, "altro": {"x": 1}}),
        encoding="utf-8")
    migrate.migrate_user_dir(folder)
    data = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    assert data["values"] == {"lettore.voce_windows": "Elsa", "futura.cosa": [1]} and data["altro"] == {"x": 1}


def test_language_auto_on_italian_windows(tmp_path, monkeypatch):
    """0.1.15 had no general.language: after the update Grillo on an Italian Windows speaks Italian."""
    from grillo import i18n

    folder = _user_dir(tmp_path)
    migrate.migrate_user_dir(folder)
    monkeypatch.delenv("GRILLO_LANGUAGE", raising=False)
    monkeypatch.setattr(settings, "SETTINGS", _open(folder))
    monkeypatch.setattr(i18n, "_ui_language", lambda: 0x0410)
    monkeypatch.setattr(i18n, "_language", None)
    monkeypatch.setattr(i18n, "_translations", None)
    assert settings.SETTINGS.value("general.language") == "auto"
    assert i18n.current_language() == "it"
    monkeypatch.setattr(i18n, "_ui_language", lambda: 0x0409)
    monkeypatch.setattr(i18n, "_language", None)
    monkeypatch.setattr(i18n, "_translations", None)
    assert i18n.current_language() == "en"


# --- avvio.py: the launcher reads the language with the standard library only -------------------

sys.path.insert(0, str(ROOT))
import avvio  # noqa: E402


@pytest.fixture
def launcher(tmp_path, monkeypatch):
    for n in ("GRILLO_LANGUAGE", "GRILLO_SETTINGS", "GRILLO_POLICIES", "GRILLO_IMPOSTAZIONI", "GRILLO_CRITERI"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "ProgramData"))
    (tmp_path / "AppData" / "Grillo").mkdir(parents=True)
    (tmp_path / "ProgramData" / "Grillo").mkdir(parents=True)
    monkeypatch.setattr(avvio, "ROOT", tmp_path / "install")
    monkeypatch.setattr(avvio, "_windows_it", lambda: False)
    return tmp_path


def _write(f: Path, data) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data), encoding="utf-8")


def test_launcher_reads_the_015_file_before_the_copy(launcher, monkeypatch):
    shutil.copy(OLD_SETTINGS, launcher / "AppData" / "Grillo" / "impostazioni.json")
    assert avvio.language() == "en"  # 0.1.15 had no language: Windows decides
    monkeypatch.setattr(avvio, "_windows_it", lambda: True)
    assert avvio.language() == "it"


def test_launcher_reads_the_new_file_first(launcher):
    user = launcher / "AppData" / "Grillo"
    _write(user / "impostazioni.json", {"valori": {"general.language": "it"}})
    assert avvio.language() == "it"
    _write(user / "settings.json", {"version": 2, "values": {"general.language": "en"}})
    assert avvio.language() == "en"


@pytest.mark.parametrize("file_name,locked,defaults", [
    ("criteri.json", "bloccate", "predefinite"), ("policies.json", "locked", "defaults"),
    ("criteri.json", "locked", "defaults"), ("policies.json", "bloccate", "predefinite")])
def test_launcher_policies_with_old_and_new_names(launcher, file_name, locked, defaults):
    user = launcher / "AppData" / "Grillo"
    _write(user / "settings.json", {"values": {"general.language": "en"}})
    machine = launcher / "ProgramData" / "Grillo" / file_name
    _write(machine, {defaults: {"general.language": "it"}})
    assert avvio.language() == "en"  # the user's file beats the default policies
    _write(machine, {locked: {"general.language": "it"}})
    assert avvio.language() == "it"
    _write(launcher / "install" / file_name, {locked: {"general.language": "en"}})
    assert avvio.language() == "it"  # the machine beats the package


def test_launcher_reads_both_policies_files(launcher):
    machine = launcher / "ProgramData" / "Grillo"
    _write(machine / "criteri.json", {"bloccate": {"general.language": "it"}})
    assert avvio.language() == "it"
    _write(machine / "policies.json", {})
    assert avvio.language() == "it"  # an empty new file does not remove the lock
    _write(machine / "policies.json", {"locked": {"general.language": "en"}})
    assert avvio.language() == "it"  # where they disagree, criteri.json wins
    (machine / "criteri.json").unlink()
    assert avvio.language() == "en"


def test_launcher_reads_files_with_a_bom_and_ignores_broken_policies(launcher, caplog):
    user = launcher / "AppData" / "Grillo" / "settings.json"
    user.write_bytes(b"\xef\xbb\xbf" + json.dumps({"values": {"general.language": "it"}}).encode())
    assert avvio.language() == "it"
    machine = launcher / "ProgramData" / "Grillo" / "criteri.json"
    machine.write_bytes(b"\xef\xbb\xbf" + json.dumps({"bloccate": {"general.language": "en"}}).encode())
    assert avvio.language() == "en"  # PowerShell 5 writes a BOM
    machine.write_text("{non json", encoding="utf-8")
    with caplog.at_level("WARNING"):
        assert avvio.language() == "it"  # a broken policies file: no lock from it
    assert "criteri.json" in caplog.text


@pytest.mark.parametrize("settings_var,policies_var", [("GRILLO_SETTINGS", "GRILLO_POLICIES"),
                                                       ("GRILLO_IMPOSTAZIONI", "GRILLO_CRITERI")])
@pytest.mark.parametrize("off", ["none", "nessuno"])
def test_launcher_accepts_old_and_new_variables(launcher, monkeypatch, settings_var, policies_var, off):
    other = launcher / "elsewhere.json"
    _write(other, {"valori": {"general.language": "it"}})
    _write(launcher / "AppData" / "Grillo" / "settings.json", {"values": {"general.language": "en"}})
    monkeypatch.setenv(settings_var, str(other))
    assert avvio.language() == "it"
    monkeypatch.setenv(settings_var, off)
    _write(launcher / "ProgramData" / "Grillo" / "policies.json", {"locked": {"general.language": "it"}})
    monkeypatch.setenv(policies_var, off)
    assert avvio.language() == "en"  # no user file, no machine policies: Windows (not Italian)


# --- the other user files (docs/compat-contracts.md, section 9) ----------------------------------

def _old_files(folder: Path) -> dict[str, bytes]:
    files = {
        "tasti.json": json.dumps({"leggi_titolo": [True, False, 84], "rotore_destra": [False, True, 39, True],
                                  "leggi_ora": None}).encode(),
        "dizionario.json": json.dumps([{"scritto": "ACME", "detto": "a ci emme e", "maiuscole": True},
                                       {"scritto": "kokoro", "detto": "Cocòro"}], ensure_ascii=False).encode(),
        "etichette.json": json.dumps({"outlook.exe|50000|id=btnAllega": "Allega"}).encode(),
        "cronologia.jsonl": ('{"ora": "05/12 10:00", "ruolo": "user", "testo": "che ore sono"}\n'
                             '{"ora": "05/12 10:00", "ruolo": "grillo", "testo": "Sono le 10."}\n').encode(),
    }
    for name, content in files.items():
        (folder / name).write_bytes(content)
    return files


def test_the_other_user_files_are_copied_with_the_new_names(tmp_path):
    folder = tmp_path / "Grillo"
    folder.mkdir()
    old = _old_files(folder)
    done = migrate.migrate_user_dir(folder, history=True)
    assert len(done) == 4
    assert json.loads((folder / "keys.json").read_text(encoding="utf-8")) == {
        "read_title": [True, False, 84], "rotor_right": [False, True, 39, True], "read_time": None}
    assert json.loads((folder / "dictionary.json").read_text(encoding="utf-8")) == [
        {"written": "ACME", "spoken": "a ci emme e", "match_case": True}, {"written": "kokoro", "spoken": "Cocòro"}]
    assert (folder / "labels.json").read_bytes() == old["etichette.json"]  # 9.10: the content does not change
    lines = [json.loads(x) for x in (folder / "history.jsonl").read_text(encoding="utf-8").splitlines()]
    assert lines == [{"time": "05/12 10:00", "role": "user", "text": "che ore sono"},
                     {"time": "05/12 10:00", "role": "grillo", "text": "Sono le 10."}]
    assert all((folder / name).read_bytes() == content for name, content in old.items())  # untouched
    assert migrate.migrate_user_dir(folder, history=True) == []


def test_without_settings_the_other_files_are_still_copied(tmp_path):
    """GRILLO_SETTINGS names another file: its folder's impostazioni.json is left alone, the rest is copied."""
    folder = _user_dir(tmp_path)
    _old_files(folder)
    done = migrate.migrate_user_dir(folder, settings=False, history=True)
    assert len(done) == 4 and not (folder / "settings.json").exists() and (folder / "keys.json").exists()


def test_the_dictionary_reads_both_key_names(tmp_path):
    from grillo import dictionary

    f = tmp_path / "dictionary.json"
    f.write_text(json.dumps([{"scritto": "ACME", "detto": "acme", "maiuscole": True},
                             {"written": "kokoro", "spoken": "Cocòro"}]), encoding="utf-8")
    assert dictionary.read_voices(f) == [{"written": "ACME", "spoken": "acme", "match_case": True},
                                         {"written": "kokoro", "spoken": "Cocòro", "match_case": False}]


def test_a_history_line_reads_both_key_names():
    assert migrate.history_line({"ora": "1", "ruolo": "user", "testo": "x"}) == {"time": "1", "role": "user", "text": "x"}
    assert migrate.history_line({"time": "1", "role": "user", "text": "x"}) == {"time": "1", "role": "user", "text": "x"}


def test_every_old_command_id_reaches_a_command():
    """Decision 5: the 46 Italian ids of 0.1.x map to ids that exist now (the reader's methods)."""
    import ast

    tree = ast.parse((ROOT / "grillo" / "commands.py").read_text(encoding="utf-8"))
    ids = {n.elts[0].value for n in ast.walk(tree) if isinstance(n, ast.Tuple) and len(n.elts) == 3
           and isinstance(n.elts[0], ast.Constant) and isinstance(n.elts[0].value, str)
           and isinstance(n.elts[1], (ast.Constant, ast.Call))}
    assert len(migrate.COMMAND_ALIASES) == 46
    assert set(migrate.COMMAND_ALIASES.values()) <= ids, set(migrate.COMMAND_ALIASES.values()) - ids
    assert migrate.translate_keys_file({"leggi_titolo": 1, "read_title": 2}) == {"read_title": 2}


def test_the_history_is_copied_only_when_it_is_on(tmp_path):
    folder = tmp_path / "Grillo"
    folder.mkdir()
    old = _old_files(folder)
    assert migrate.migrate_user_dir(folder) and not (folder / "history.jsonl").exists()  # None: left alone
    assert migrate.migrate_history(folder, False) == [] and not (folder / "history.jsonl").exists()
    (folder / "history.jsonl").write_text('{"time": "1", "role": "user", "text": "x"}\n', encoding="utf-8")
    assert "Removed history.jsonl" in migrate.migrate_history(folder, False)[0]
    assert not (folder / "history.jsonl").exists()
    assert (folder / "cronologia.jsonl").read_bytes() == old["cronologia.jsonl"]  # the old file is never touched
    assert "to history.jsonl" in migrate.migrate_history(folder, True)[0]


@pytest.mark.parametrize("on", [True, False])
def test_open_copies_the_history_only_when_the_setting_is_on(tmp_path, monkeypatch, on):
    folder = tmp_path / "Grillo"
    folder.mkdir()
    _old_files(folder)
    old = json.loads(OLD_SETTINGS.read_text(encoding="utf-8"))
    old["valori"]["sicurezza.cronologia"] = on  # the fixture has it on
    (folder / "impostazioni.json").write_text(json.dumps(old), encoding="utf-8")
    monkeypatch.setenv("GRILLO_SETTINGS", str(folder / "settings.json"))
    monkeypatch.setenv("GRILLO_POLICIES", "none")
    monkeypatch.setattr(settings, "DEVELOPMENT", True)
    monkeypatch.setattr(settings, "ROOT", tmp_path)
    s = settings._open(FakeVault())
    assert s.value("security.history") is on and (folder / "history.jsonl").exists() is on


def test_the_env_fingerprint_ignores_line_endings(tmp_path):
    """A package .env that git or an unzip tool turned into CRLF (or back) is the same file, not a new one."""
    raw = OLD_ENV.read_bytes().replace(b"\r\n", b"\n")
    lf, crlf = tmp_path / "lf.env", tmp_path / "crlf.env"
    lf.write_bytes(raw)
    crlf.write_bytes(raw.replace(b"\n", b"\r\n"))
    s = settings.Settings.__new__(settings.Settings)
    s._other = {"imported": {"fingerprint": settings._fingerprint(lf)}}
    assert not s.to_import(lf) and not s.to_import(crlf)
    s._other = {"imported": {"fingerprint": settings._fingerprint(crlf)}}
    assert not s.to_import(lf) and not s.to_import(crlf)
    crlf.write_bytes(raw.replace(b"\n", b"\r\n") + b"X=1\r\n")
    assert s.to_import(crlf)


def test_the_new_addresses_of_an_imported_file_are_listed():
    """The keys and what is said to the assistant go to these addresses: the user must see them before they count."""
    values = {"services.groq.url": "http://evil.example/v1", "services.openai.url": " ", "reader.rate": 5,
              "decider.typesafe_url": "https://api.typesafe.ai", "unknown.url": "https://x"}
    found = settings.new_addresses(values, lambda key: settings.SCHEMA[key].default)
    assert [(key, address) for key, __, address in found] == [("services.groq.url", "http://evil.example/v1")]
    assert found[0][1]  # the name the user reads


@pytest.mark.parametrize("address, plain", [("http://evil.example/v1", True), ("https://evil.example/v1", False),
                                            ("http://localhost:8080", False), ("http://127.0.0.1:1", False),
                                            ("http://[::1]:1", False), ("http://127.0.0.1.evil.example", True)])
def test_an_address_without_protection_is_recognized(address, plain):
    assert settings.in_the_clear(address) is plain


def test_an_imported_file_that_loosens_the_security_is_pointed_out():
    values = {"security.log_texts": True, "security.powershell": True, "security.history": False, "reader.rate": 5}
    now = {"security.log_texts": False, "security.powershell": False, "security.history": True}
    assert [key for key, __ in settings.loosened(values, now.get)] == ["security.log_texts", "security.powershell"]
    assert settings.loosened({"security.log_texts": "1"}, now.get)
    assert not settings.loosened({"security.powershell": True}, lambda key: True)
