# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The per-language profile (grillo/languages): speech recognition, phonemes, voices, braille table, the
grammar and the examples of the spoken commands. The Italian data must stay exactly as it was."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from grillo import i18n, route
from grillo.languages import LanguageProfile, profile

ROOT = Path(__file__).resolve().parent.parent

# The grammar of the spoken commands as it was in grillo/instrada.py before the profiles (0.1.19).
LEGACY_PHRASES = {
    "leggi il titolo|che finestra e|in che finestra sono|titolo della finestra": "leggi_titolo",
    "dove sono|dove mi trovo": "dove_sono",
    "che ore sono|che ora e|dimmi l ora|che giorno e oggi|che giorno e": "leggi_ora",
    "leggi la finestra|leggi tutta la finestra|leggi tutto": "leggi_finestra",
    "leggi da qui|continua a leggere|leggi da qui in poi": "leggi_da_qui",
    "leggi la selezione|cosa ho selezionato|che cosa ho selezionato": "leggi_selezione",
    "leggi la barra di stato|barra di stato": "leggi_stato",
    "leggi la riga|che riga e": "leggi_riga",
    "descrivi la schermata|descrivi lo schermo|cosa c e sullo schermo|che cosa c e sullo schermo": "descrivi_schermata",
    "riassumi|riassumi la pagina|riassumi la schermata|fammi un riassunto": "riassumi",
    "parla piu veloce|piu veloce|voce piu veloce": "piu_veloce",
    "parla piu lento|parla piu piano|piu lento|voce piu lenta": "piu_lento",
    "parla piu forte|voce piu forte|alza la voce": "piu_forte",
    "voce piu bassa|abbassa la voce": "piu_piano",
    "ripeti|ripeti la risposta|cosa hai detto": "ripeti_risposta",
}


@pytest.fixture
def english():
    i18n.set_language("en")
    try:
        yield
    finally:
        i18n.set_language("it")


def test_italian_profile_matches_legacy():
    assert i18n.current_language() == "it"
    assert profile("it").command_phrases == LEGACY_PHRASES
    for phrases, command in LEGACY_PHRASES.items():
        for phrase in phrases.split("|"):
            assert route.grammar(phrase) == command, phrase
    # As people say them: accents, punctuation, «Grillo» and «per favore» around.
    assert route.grammar("Grillo, che ore sono?") == "leggi_ora"
    assert route.grammar("che finestra è per favore") == "leggi_titolo"
    assert route.grammar("what time is it") is None


def test_english_commands(english):
    assert route.grammar("what time is it") == "leggi_ora"
    assert route.grammar("Where am I?") == "dove_sono"
    assert route.grammar("read the title") == "leggi_titolo"
    assert route.grammar("Grillo, what's the time please") == "leggi_ora"
    assert route.grammar("che ore sono") is None
    assert (route.command("open notepad") or route.BRAIN) == route.BRAIN


def test_profiles_same_commands():
    it, en = profile("it"), profile("en")
    assert set(it.command_phrases.values()) == set(en.command_phrases.values())
    assert list(it.command_examples) == list(en.command_examples)
    assert set(it.command_examples) == set(it.command_phrases.values())
    for command, examples in it.command_examples.items():
        assert len(en.command_examples[command]) == len(examples), command
    assert route.BRAIN not in it.command_examples and it.assistant_examples and en.assistant_examples
    # Every phrase of the grammar is unique within a language: one phrase, one command.
    for p in (it, en):
        phrases = [f for group in p.command_phrases for f in group.split("|")]
        assert len(phrases) == len(set(phrases)), p.code


def test_profiles_are_complete():
    for code in i18n.LANGUAGES:
        p = profile(code)
        assert isinstance(p, LanguageProfile) and p.code == code
        assert p.whisper == code and p.stem_length >= 3 and p.kokoro_voices and p.piper_voice
        assert p.yes_words and p.no_words and not (p.yes_words & p.no_words)
    assert (profile("it").phonemizer, profile("en").phonemizer) == ("it", "en-us")
    assert (profile("it").sapi_lcid, profile("en").sapi_lcid) == ("410", "409")
    assert profile("it").kokoro_voices == ("if_sara", "im_nicola")
    assert profile("en").kokoro_voices == ("af_heart", "am_michael")
    assert profile() is profile("it")


def test_the_yes_and_no_of_the_settings_file_are_the_same_as_before():
    from grillo import settings

    assert settings._YES == {"si", "sì", "1", "true", "on", "yes", "vero"}
    assert settings._NO == {"no", "0", "false", "off", "falso"}


def test_every_default_voice_and_table_is_shipped():
    from grillo import braille_translate, model_urls

    sys.path.insert(0, str(ROOT / "tools"))
    import download_models

    hashes = (ROOT / "modelli.sha256").read_text(encoding="utf-8")
    catalogue = {v["nome"]: v for v in model_urls.ALL_PIPER_VOICES}
    for code in i18n.LANGUAGES:
        p = profile(code)
        assert catalogue[p.piper_voice]["lingua"] == code
        assert model_urls.PIPER_CATALOG[code][0]["nome"] == p.piper_voice  # the first in the settings
        assert (braille_translate.FOLDER / "tables" / braille_translate.TABLES[p.braille_table]).is_file()
    for voice in model_urls.ALL_PIPER_VOICES:
        assert voice["lingua"] in i18n.LANGUAGES and voice["licenza"] and voice["repo"] in download_models.REVISIONS
        for key, ext in (("onnx", ".onnx"), ("json", ".onnx.json")):
            assert f"{voice['sha256'][key]}  piper/{voice['nome']}{ext}\n" in hashes


def test_every_table_and_what_it_includes_is_there():
    from grillo import braille_translate

    tables = braille_translate.FOLDER / "tables"
    todo, seen = list(braille_translate.TABLES.values()), set()
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        assert (tables / name).is_file(), name
        for line in (tables / name).read_text(encoding="utf-8").splitlines():
            if line.split()[:1] == ["include"]:
                todo.append(line.split()[1])
    assert {"en-ueb-chardefs.uti", "text_nabcc.dis"} <= seen


def test_windows_voices_of_the_language():
    from grillo.languages import is_voice_language

    assert is_voice_language("410") and is_voice_language("410;10") and is_voice_language("it-IT")
    assert not is_voice_language("409") and not is_voice_language("")
    assert is_voice_language("409", "en") and is_voice_language("809;9", "en") and not is_voice_language("410", "en")


def test_settings_lists_follow_language(english):
    from grillo import download_voices, voices

    assert voices.kokoro_voices() == [("af_heart", "Heart"), ("am_michael", "Michael")]
    assert [v for v, _ in voices.piper_choices([], "")] == ["en_US-ljspeech-medium"]
    assert [v["nome"] for v in download_voices.catalog()] == ["en_US-ljspeech-medium"]
    assert download_voices.from_catalog("it_IT-paola-medium")  # a voice of another language can still be chosen
    installed = [{"nome": "Elsa", "lingua": "410"}, {"nome": "Zira", "lingua": "409"}, {"nome": "Hazel", "lingua": "809"}]
    assert [v for v, _ in voices.choices(installed)] == ["", "Hazel", "Zira", "Elsa"]
    assert "it_IT-paola-medium" in voices.package_piper(set())  # the package has every language


def test_italian_settings_lists_as_before():
    from grillo import download_voices, voices

    assert voices.kokoro_voices() == [("if_sara", "Sara"), ("im_nicola", "Nicola")]
    assert [v["nome"] for v in download_voices.catalog()] == ["it_IT-paola-medium", "it_IT-serena-medium",
                                                            "it_IT-ugo-medium"]
    installed = [{"nome": "Zira", "lingua": "409"}, {"nome": "Elsa", "lingua": "410"}]
    assert [v for v, _ in voices.choices(installed)] == ["", "Elsa", "Zira"]


def test_local_choice_of_a_control_in_english(english):
    from grillo import choice

    options = {"1": "Reply all", "2": "Forward", "3": "Delete"}
    assert choice.choose("the Forward button", options).choice == "2"
    assert choice.choose("open the email", options).choice is None  # only generic words: the model decides


_PROBE = """
import json
from grillo import braille_translate, settings, route
from grillo.config import CONFIG
print(json.dumps({
    "piper": CONFIG.piper_voice, "kokoro": CONFIG.kokoro_voice,
    "braille": braille_translate.table_name(settings.read("braille.tabella")),
    "schema": [settings.SCHEMA[k].default for k in
               ("assistente.voce_piper", "assistente.voce_kokoro", "braille.tabella")],
    "time": route.grammar("what time is it") or route.grammar("che ore sono"),
}))
"""


@pytest.mark.parametrize("code, expected", [
    ("it", {"piper": "it_IT-paola-medium", "kokoro": "if_sara", "braille": "it-it-comp6"}),
    ("en", {"piper": "en_US-ljspeech-medium", "kokoro": "af_heart", "braille": "en-ueb-g1"}),
])
def test_module_constants_follow_language(code, expected, tmp_path):
    env = {**__import__("os").environ, "GRILLO_LANGUAGE": code, "GRILLO_IMPOSTAZIONI": "nessuno",
           "GRILLO_CRITERI": "nessuno"}
    for name in ("PIPER_VOICE", "KOKORO_VOICE"):
        env.pop(name, None)
    r = subprocess.run([sys.executable, "-c", _PROBE], capture_output=True, text=True, encoding="utf-8",
                       cwd=ROOT, env=env)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert {k: out[k] for k in expected} == expected
    assert out["schema"] == ["", "", ""]  # the language's default, decided when used
    assert out["time"] == "leggi_ora"


def test_a_user_file_with_the_old_explicit_defaults_keeps_working(settings_tmp):
    from grillo import braille_translate

    settings_tmp.set("assistente.voce_piper", "it_IT-paola-medium")
    settings_tmp.set("braille.tabella", "it-it-comp6")
    assert settings_tmp.value("assistente.voce_piper") == "it_IT-paola-medium"
    assert braille_translate.table_name(settings_tmp.value("braille.tabella")) == "it-it-comp6"
    assert braille_translate.table_name("") == "it-it-comp6" and braille_translate.table_name("grillo8") == "grillo8"


@pytest.mark.parametrize("code, account", [("it", "accàunt"), ("en", "account")])
def test_english_words_are_respelled_only_for_an_italian_voice(code, account, tmp_path, monkeypatch):
    from grillo import dictionary, settings

    monkeypatch.setattr(dictionary, "file", lambda: tmp_path / "dizionario.json")
    monkeypatch.setattr(settings, "read", lambda key: True)  # lettore.parole_inglesi on (the default)
    i18n.set_language(code)
    try:
        pronunciation = dictionary.Pronunciation()  # the real built-in list, risorse/pronuncia_inglese.json
        assert pronunciation("Apple account") == ("eppol accàunt" if code == "it" else "Apple account")
        assert pronunciation("account") == account
    finally:
        i18n.set_language("it")
    assert [profile(c).respell_english_words for c in ("it", "en")] == [True, False]


class _FakeOcrEngine:
    available: set[str] = set()
    asked: list[str] = []

    @classmethod
    def try_create_from_language(cls, language):
        cls.asked.append(language.tag)
        return f"engine {language.tag}" if language.tag in cls.available else None

    @classmethod
    def try_create_from_user_profile_languages(cls):
        cls.asked.append("profile")
        return "engine profile"


def _fake_ocr_modules(monkeypatch):
    """grillo.ocr with fake WinRT modules (and a fake PIL where there is none, as in the CI)."""
    import types

    language = types.SimpleNamespace(Language=lambda tag: types.SimpleNamespace(tag=tag))
    monkeypatch.setitem(sys.modules, "winrt.windows.globalization", language)
    monkeypatch.setitem(sys.modules, "winrt.windows.media.ocr", types.SimpleNamespace(OcrEngine=_FakeOcrEngine))
    try:
        import PIL  # noqa: F401
    except ImportError:
        image = types.SimpleNamespace(Image=object)
        monkeypatch.setitem(sys.modules, "PIL", types.SimpleNamespace(Image=image, ImageGrab=None))
    monkeypatch.delitem(sys.modules, "grillo.ocr", raising=False)
    from grillo import ocr

    return ocr


@pytest.mark.parametrize("code, tag", [("it", "it-IT"), ("en", "en-US")])
def test_ocr_asks_the_language_of_grillo_first(code, tag, monkeypatch):
    ocr = _fake_ocr_modules(monkeypatch)
    i18n.set_language(code)
    try:
        _FakeOcrEngine.available, _FakeOcrEngine.asked = {"it-IT", "en-US"}, []
        monkeypatch.setattr(ocr, "_engine", None)
        assert ocr.language() == tag and ocr._get_engine() == f"engine {tag}"
        # Without that language pack: the languages of the Windows user, as before.
        _FakeOcrEngine.available, _FakeOcrEngine.asked = set(), []
        monkeypatch.setattr(ocr, "_engine", None)
        assert ocr._get_engine() == "engine profile" and _FakeOcrEngine.asked == [tag, "profile"]
    finally:
        i18n.set_language("it")
