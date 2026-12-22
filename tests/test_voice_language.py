# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The voice according to the language of a page (grillo/voice_language.py and speech.py)."""

import pytest

from grillo import model_fetch, settings, speech, voice_language


@pytest.mark.parametrize("given, expected", (
    ("en-GB", "en"), ("en_US", "en"), ("FR", "fr"), (9, "en"), (16, "it"), (12, "fr"), (0x0410, "it"),
    (0, ""), ("", ""), (None, ""), ("x-klingon", "")))
def test_the_primary_language_of_a_tag_or_a_windows_number(given, expected):
    assert voice_language.code(given) == expected


def test_the_piper_voice_of_a_language_the_catalog_first(tmp_path):
    for name in ("en_GB-aaa-low", "en_US-lessac-medium", "it_IT-paola-medium", "en_US-broken-low"):
        (tmp_path / f"{name}.onnx").write_bytes(b"x")
        if "broken" not in name:
            (tmp_path / f"{name}.onnx.json").write_text("{}")
    catalog = [v["nome"] for v in voice_language.PIPER_CATALOG["en"]]
    assert voice_language.piper_voice("en", tmp_path) == ("en_US-lessac-medium" if "en_US-lessac-medium" in catalog
                                                          else "en_GB-aaa-low")
    assert voice_language.piper_voice("fr", tmp_path) == ""


def test_only_the_page_s_words_get_its_language():
    assert voice_language.split("Read more, collegamento", "Read more", "en") == \
        [("Read more", "en"), (", collegamento", "")]
    assert voice_language.split("Chapter, titolo di livello 2", "Chapter", "en")[0] == ("Chapter", "en")
    assert voice_language.split("elemento senza nome", "", "en") == [("elemento senza nome", "")]


@pytest.fixture
def spoken(tmp_path, monkeypatch):
    """A Speaker that only queues: what it would synthesize, with an English voice on the PC."""
    values = {"reader.voice_by_language": True}
    monkeypatch.setattr(speech, "read", lambda key: values.get(key, settings.read(key)))
    s = speech.Speaker.__new__(speech.Speaker)
    s.pronunciation = lambda text, integrate=True: text.replace("download", "daunlod") if integrate else text
    s.has_voice = lambda lang: lang == "en"
    return s, values


def test_the_foreign_part_keeps_its_words_and_the_rest_is_respelled(spoken):
    s, _ = spoken
    text, parts = s._in_language("Download the file, download", "en", "Download the file", False)
    assert parts == [("Download the file", "en"), (", daunlod", "")]
    assert text == "Download the file , daunlod"


@pytest.mark.parametrize("language", ("it", "fr", ""))
def test_grillo_s_language_or_one_without_a_voice_stays_as_before(spoken, language):
    s, _ = spoken
    assert s._in_language("il download", language, "il download", False) == ("il daunlod", None)


def test_nothing_changes_with_the_setting_off(spoken):
    s, values = spoken
    values["reader.voice_by_language"] = False
    assert s._in_language("the download", "en", "the download", False) == ("the daunlod", None)


def test_with_piper_the_voice_of_the_other_language_is_asked_for(monkeypatch):
    values = {"reader.engine": "piper", "reader.voice_piper": "", "assistant.voice_piper": "",
              "reader.voice_by_language": True}
    items = model_fetch.for_reader(values.get, "it_IT-paola-medium")
    assert items[0] == "piper:it_IT-paola-medium"
    assert items[1] == model_fetch.PIPER + voice_language.PIPER_CATALOG["en"][0]["nome"]
    values["reader.voice_by_language"] = False
    assert model_fetch.for_reader(values.get, "it_IT-paola-medium") == items[:1]
    values.update({"reader.voice_by_language": True, "reader.engine": "onecore"})
    assert model_fetch.for_reader(values.get, "it_IT-paola-medium") == []


def test_a_page_s_text_is_said_by_the_voice_of_its_language():
    from grillo import web

    entry = web.Entry()
    assert entry.lang == ""
    assert web._in_language(entry, "Hello") == {}
    entry.lang = "en"
    assert web._in_language(entry, "Hello") == {"language": "en", "name": "Hello"}
    assert web._in_language(entry, "h") == {}  # a single character is said by name, which is Grillo's


def test_the_voice_thread_gives_each_piece_its_voice():
    s = speech.Speaker.__new__(speech.Speaker)

    def backup(text, v, language=""):
        yield (text, language)

    assert list(s._in_parts([("Hello", "en"), (", pulsante", "")], None, 48000, 0, backup)) == \
        [("Hello", "en"), (", pulsante", "")]


def test_a_voice_that_fails_leaves_its_piece_to_grillo_s():
    s = speech.Speaker.__new__(speech.Speaker)

    def backup(text, v, language=""):
        if language:
            raise KeyError(language)
        yield (text, language)

    assert list(s._in_parts([("Hello", "en")], None, 48000, 0, backup)) == [("Hello", "")]
