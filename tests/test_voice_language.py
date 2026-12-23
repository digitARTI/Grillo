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
    s.pronunciation = lambda text, integrate=True, dates=True: text.replace("download", "daunlod") if integrate else text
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
    monkeypatch.setattr(model_fetch.sys, "platform", "win32")
    values = {"reader.engine": "piper", "reader.voice_piper": "", "assistant.voice_piper": "",
              "reader.voice_by_language": True, "reader.voice_by_language_download": True}
    items = model_fetch.for_reader(values.get, "it_IT-paola-medium")
    assert items[0] == "piper:it_IT-paola-medium"
    assert items[1] == model_fetch.PIPER + voice_language.PIPER_CATALOG["en"][0]["nome"]
    values["reader.voice_by_language"] = False
    assert model_fetch.for_reader(values.get, "it_IT-paola-medium") == items[:1]
    values.update({"reader.voice_by_language": True, "reader.voice_by_language_download": False})
    assert model_fetch.for_reader(values.get, "it_IT-paola-medium") == items[:1]  # refused: not asked for again
    values["reader.voice_by_language_download"] = True
    monkeypatch.setattr(model_fetch.sys, "platform", "darwin")
    assert model_fetch.for_reader(values.get, "it_IT-paola-medium") == items[:1]  # nothing downloads on the Mac
    monkeypatch.setattr(model_fetch.sys, "platform", "win32")
    values.update({"reader.engine": "onecore"})
    assert model_fetch.for_reader(values.get, "it_IT-paola-medium") == []


def test_a_page_s_text_is_said_by_the_voice_of_its_language():
    from grillo import web

    entry = web.Entry()
    assert entry.lang == ""
    assert web._in_language(entry, "Hello") == {}
    entry.lang = "en"
    assert web._in_language(entry, "Hello") == {"language": "en", "name": "Hello"}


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


def test_the_characters_of_a_page_are_named_by_grillo(monkeypatch):
    from types import SimpleNamespace

    from grillo import web

    calls = []
    page = web.Page.__new__(web.Page)
    page.voice = SimpleNamespace(say=lambda text, since=None, **language: calls.append((text, language)))
    entry = web.Entry()
    entry.lang, entry.name, entry.tab = "en", "a, b", False
    page.index = SimpleNamespace(voices=[entry])
    page.engine = SimpleNamespace(scroll_to=lambda el: None)
    entry.el = None
    page._arrive(0, 0.0, text="virgola", spelled=True)
    page._arrive(0, 0.0, text="word")
    assert calls == [("virgola", {}), ("word", {"language": "en", "name": "word"})]


def test_the_other_piper_voice_loads_without_anyone_waiting(tmp_path, monkeypatch):
    import threading

    (tmp_path / "en_US-x-medium.onnx").write_bytes(b"x")
    (tmp_path / "en_US-x-medium.onnx.json").write_text("{}")
    monkeypatch.setattr(speech, "_piper_folder", lambda: tmp_path)
    s = speech.Speaker.__new__(speech.Speaker)
    s._others, s._others_lock = {}, threading.Lock()
    release, loaded = threading.Event(), []

    def load(name):
        release.wait(5)
        loaded.append(name)
        with s._others_lock:
            s._others[name] = "voice"

    s._load_other = load
    assert s._other_piper("en") is None and s._other_piper("en") is None  # still loading: no one waits
    release.set()
    for thread in threading.enumerate():
        if thread.name == "tts-other-language":
            thread.join(5)
    assert s._other_piper("en") == "voice" and loaded == ["en_US-x-medium"]


def test_the_apple_voices_are_listed_without_anyone_waiting(monkeypatch):
    import threading

    from grillo.mac import apple_voice

    release = threading.Event()

    def listing():
        release.wait(5)
        apple_voice._by_language = {"en": "an-english-voice"}

    monkeypatch.setattr(apple_voice, "_by_language", None)
    monkeypatch.setattr(apple_voice, "_listing", None)
    monkeypatch.setattr(apple_voice, "_list_languages", listing)
    assert not apple_voice.speaks("en")
    release.set()
    apple_voice._listing.join(5)
    assert apple_voice.speaks("en") and not apple_voice.speaks("fr")


def test_dates_and_times_of_the_page_are_not_written_in_grillo_s_language(spoken):
    from grillo.dictionary import Pronunciation

    s, _ = spoken
    s.pronunciation = Pronunciation([], [])
    page = "Published 03/04/2026 at 12:30"
    _, parts = s._in_language(f"{page}, 15:05", "en", page, False)
    assert parts == [(page, "en"), (", 15 e 5", "")]  # what Grillo says around it stays in Italian


def test_the_user_s_dictionary_still_counts_in_the_page_s_words(spoken):
    from grillo.dictionary import Pronunciation

    s, _ = spoken
    s.pronunciation = Pronunciation([{"written": "ACME", "spoken": "ackmee", "match_case": True}], [])
    assert s._in_language("ACME 12:30", "en", "ACME 12:30", False)[1] == [("ackmee 12:30", "en")]


def test_a_name_with_an_object_character_is_found_in_the_sentence(monkeypatch):
    import queue

    values = {"reader.voice_by_language": True}
    monkeypatch.setattr(speech, "read", lambda key: values.get(key, settings.read(key)))
    s = speech.Speaker.__new__(speech.Speaker)
    s.__dict__.update(pronunciation=None, has_voice=lambda lang: True, activate=True, origin=None, _gen=0,
                      _stages=(0.0, None), _queue=queue.Queue(), silence_reading=lambda: None)
    name = f"Read{speech.OBJECT}more"
    s.say(f"{name}, collegamento", language="en", name=name)
    stages = s._queue.get_nowait()[4]
    assert stages["_parti"] == [("Read more", "en"), (", collegamento", "")]


def test_read_from_here_keeps_the_language_when_the_rest_of_the_page_arrives():
    from types import SimpleNamespace

    from grillo import web

    def index(lines, complete):
        i = web.Index(1, "Page")
        for n in range(lines):
            entry = web.Entry()
            entry.el, entry.rid, entry.name, entry.kind = None, (n,), f"Line {n}", 50020
            entry.level = entry.ref = 0
            entry.aria, entry.tab, entry.lang = "", False, "en"
            i.voices.append(entry)
            i.by_rid[entry.rid] = n
        i.complete, i.of_focus = complete, False
        return i

    said = []
    page = web.Page.__new__(web.Page)
    page.voice = SimpleNamespace(speak=lambda: True,
                                 say=lambda text, interrupt=True, **language: said.append((text, language)))
    page.engine = SimpleNamespace(window_title=lambda hwnd: "Page", foreground=lambda: 1)
    page.__dict__.update(roles={}, inside=True, typing=False, cursor=0, _at=0, _refused=0, document=(),
                         _suspended=None, _resume=None, index=index(2, False))
    page.read_from_here()
    page.ready_flag(1, index(4, True), None)
    assert said == [(f"Line {n}", {"language": "en", "name": f"Line {n}"}) for n in range(4)]


@pytest.mark.parametrize("platform, offered", (("win32", True), ("darwin", False)))
def test_the_setting_speaks_of_a_download_only_where_there_is_one(platform, offered):
    description = settings._schema(platform)["reader.voice_by_language"].help
    assert ("download" in description) is offered
