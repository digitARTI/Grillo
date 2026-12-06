# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the list of Windows voices: the pure logic runs everywhere, the real list only on Windows."""

import sys

import pytest

from grillo import voices as v

ELSA = {"nome": "Microsoft Elsa - Italian (Italy)", "lingua": "410"}
ELSA_DESKTOP = {"nome": "Microsoft Elsa Desktop - Italian (Italy)", "lingua": "410"}
ZIRA = {"nome": "Microsoft Zira Desktop - English (United States)", "lingua": "409"}
ANNA = {"nome": "Anna - tedesco", "lingua": "407"}


def test_the_first_choice_is_the_default():
    assert v.choices([ZIRA, ELSA])[0] == ("", "Predefinita: la prima voce italiana")


def test_first_the_italian_ones_then_the_others_in_alphabetical_order():
    names = [value for value, _ in v.choices([ZIRA, ANNA, ELSA_DESKTOP, ELSA])[1:]]
    assert names == [ELSA["nome"], ELSA_DESKTOP["nome"], ANNA["nome"], ZIRA["nome"]]


def test_the_same_voice_in_two_places_appears_once():
    assert len(v.choices([ZIRA, dict(ZIRA), ELSA])) == 3


def test_a_chosen_voice_that_no_longer_exists_stays_in_the_list():
    s = v.choices([ELSA], "Loquendo Paola")
    assert s[-1] == ("Loquendo Paola", "Loquendo Paola (non trovata)") and v.index(s, "Loquendo Paola") == len(s) - 1


def test_the_index_follows_the_saved_value_even_if_it_is_part_of_the_name():
    s = v.choices([ZIRA, ELSA_DESKTOP, ELSA], "zira")
    assert s[v.index(s, "zira")][0] == ZIRA["nome"] and len(s) == 4
    assert v.index(s, "") == 0


def test_find_prefers_the_exact_name_to_the_piece():
    names = [ELSA_DESKTOP["nome"], ELSA["nome"]]
    assert v.locate(names, "Microsoft Elsa - Italian (Italy)") == 1
    assert v.locate(names, "elsa") == 0 and v.locate(names, "") is None and v.locate(names, "paola") is None


# --- the engines: OneCore, Microsoft SAPI5, custom SAPI5 -----------------------------------

ELSA_ONECORE = {**ELSA, "famiglia": "onecore"}
ELSA_SAPI = {**ELSA_DESKTOP, "famiglia": "sapi5"}
LOQUENDO = {"nome": "Loquendo Paola", "lingua": "410", "famiglia": "sapi5_other"}


def test_the_family_comes_from_the_registry_and_the_vendor():
    assert v.family(0, "Microsoft") == "onecore"
    assert v.family(1, "Microsoft") == "sapi5" and v.family(2, " microsoft ") == "sapi5"
    assert v.family(1, "Nuance") == "sapi5_other" and v.family(2, "") == "sapi5_other"


def test_every_engine_lists_only_its_voices():
    all_ones = [ELSA_ONECORE, ELSA_SAPI, LOQUENDO]
    assert [n for n, _ in v.choices(all_ones, family="onecore")[1:]] == [ELSA["nome"]]
    assert [n for n, _ in v.choices(all_ones, family="sapi5")[1:]] == [ELSA_DESKTOP["nome"]]
    assert [n for n, _ in v.choices(all_ones, family="sapi5_other")[1:]] == ["Loquendo Paola"]
    assert len(v.choices(all_ones)) == 4  # without a family: all of them, as before


class FakeSettings:
    def __init__(self, **user):
        self.user = dict(user)

    def raw_user(self, k):
        return self.user.get(k)

    def user_keys(self):
        return list(self.user)

    def set(self, k, value):
        self.user[k] = value

    def forget(self, k):
        self.user.pop(k, None)


def test_the_previous_voice_goes_in_its_engine():
    spec = FakeSettings(**{"reader.engine": "windows", "lettore.voce_windows": "Loquendo"})
    assert v.migrate(spec, [ELSA_ONECORE, LOQUENDO]) == ["reader.voice_sapi5_other", "reader.engine"]
    assert spec.user == {"reader.engine": "sapi5_other", "reader.voice_sapi5_other": "Loquendo"}


def test_with_piper_the_previous_voice_stays_as_fallback_and_the_engine_does_not_change():
    spec = FakeSettings(**{"reader.engine": "piper", "lettore.voce_windows": "Elsa Desktop"})
    v.migrate(spec, [ELSA_ONECORE, ELSA_SAPI])
    assert spec.user == {"reader.engine": "piper", "reader.voice_sapi5": "Elsa Desktop"}


def test_a_previous_voice_that_no_longer_exists_goes_to_onecore():
    spec = FakeSettings(**{"lettore.voce_windows": "Sparita"})
    assert v.migrate(spec, [ELSA_ONECORE]) == ["reader.voice_onecore"] and spec.user == {"reader.voice_onecore": "Sparita"}


def test_without_a_previous_voice_the_migration_does_nothing():
    spec = FakeSettings(**{"reader.engine": "windows"})
    assert v.migrate(spec, [ELSA_ONECORE]) == [] and spec.user == {"reader.engine": "windows"}  # the alias takes care of it


def test_the_settings_understand_the_previous_engines():
    from grillo import settings as I

    engine, assistant = I.SCHEMA["reader.engine"], I.SCHEMA["assistant.voice_engine"]
    assert engine.convert("windows")[0] == "onecore" and engine.convert("SAPI")[0] == "sapi5"
    assert engine.choices == ("piper", "onecore", "sapi5", "sapi5_other")
    assert assistant.convert("windows")[0] == "reader" and "windows" not in assistant.choices
    assert set(v.FAMILIES.values()) <= set(I.SCHEMA) and v.OLD not in I.SCHEMA


@pytest.mark.skipif(sys.platform != "win32", reason="la finestra si importa solo su Windows")
def test_every_field_depending_on_an_engine_points_to_a_choice_that_exists():
    pytest.importorskip("PySide6")  # the window is Qt: PySide6 is not there in the GitHub tests
    from grillo import settings as I
    from grillo.ui.settings_window import DEPENDS_ON

    for key, (engine, apply) in DEPENDS_ON.items():
        assert key in I.SCHEMA and apply <= set(I.SCHEMA[engine].choices), key


@pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")
def test_on_windows_there_is_at_least_one_voice_with_name_and_language():
    listing = v.listing()
    assert listing and all(e["nome"] and isinstance(e["lingua"], str) for e in listing)
    assert len({e["nome"] for e in listing}) == len(listing)


# --- the package's Piper voices ---------------------------------------------------------------

def test_the_piper_voices_are_read_with_their_name():
    lines = v.piper_choices(["it_IT-serena-medium", "it_IT-paola-medium"], "it_IT-paola-medium")
    assert lines == [("it_IT-paola-medium", "Paola"), ("it_IT-serena-medium", "Serena"),
                     ("it_IT-ugo-medium", "Ugo (da scaricare)")]
    assert v.piper_index(lines, "it_IT-serena-medium") == 1


def test_a_piper_voice_set_by_hand_stays_with_the_file_name():
    lines = v.piper_choices(["en_US-amy-low", "it_IT-ugo-medium"], "")
    assert lines[2:] == [("it_IT-ugo-medium", "Ugo"), ("en_US-amy-low", "en_US-amy-low")]


def test_for_the_reader_the_first_choice_is_the_assistant_voice():
    lines = v.piper_choices(["it_IT-paola-medium"], "", empty_one="Come la voce Piper dell'assistente")
    assert lines[0] == ("", "Come la voce Piper dell'assistente") and v.piper_index(lines, "") == 0


def test_the_missing_catalog_voices_can_be_downloaded():
    lines = v.piper_choices(["it_IT-paola-medium"], "it_IT-ugo-medium")
    assert lines == [("it_IT-paola-medium", "Paola"), ("it_IT-serena-medium", "Serena (da scaricare)"),
                     ("it_IT-ugo-medium", "Ugo (da scaricare)")] and v.piper_index(lines, "it_IT-ugo-medium") == 2


def test_a_voice_set_by_hand_that_is_missing_stays_in_the_list():
    lines = v.piper_choices(["it_IT-paola-medium"], "en_US-amy-low")
    assert lines[-1] == ("en_US-amy-low", "en_US-amy-low (non installata)")


def test_every_package_voice_has_a_pinned_revision_and_hash():
    import pathlib
    import re
    import sys

    root = pathlib.Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(root / "tools"))
    import download_models
    from grillo import model_urls

    entries = (root / "modelli.sha256").read_text(encoding="utf-8")
    names = [voice["nome"] for voice in model_urls.PIPER_VOICES]
    assert len(names) == len(set(names)) == 3 and names[0] == "it_IT-paola-medium"
    for voice in model_urls.PIPER_VOICES:
        assert re.fullmatch(r"it_IT-[a-z]+-(x_low|medium)", voice["nome"]) and voice["etichetta"] and voice["licenza"]
        assert voice["repo"] in download_models.REVISIONS
        for ext in (".onnx", ".onnx.json"):
            assert f"  piper/{voice['nome']}{ext}\n" in entries


def test_the_package_has_all_the_catalog_voices_and_the_chosen_ones():
    # Not only the voice in use: the settings let you choose Paola, Serena and Ugo, and they must all be there.
    # The package is one for all languages: the default English voice is there too.
    names = v.package_piper({"it_IT-paola-medium", ""})
    assert names == ["it_IT-paola-medium", "it_IT-serena-medium", "it_IT-ugo-medium", "en_US-ljspeech-medium"]
    assert v.package_piper({"en_US-amy-low"})[-1] == "en_US-amy-low" and len(v.package_piper({"en_US-amy-low"})) == 5


def test_the_package_uses_the_voices_list():
    import pathlib

    code = (pathlib.Path(__file__).resolve().parent.parent / "tools" / "create_package.py").read_text(encoding="utf-8")
    assert "package_piper(" in code
