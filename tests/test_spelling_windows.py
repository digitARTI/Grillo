# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Repeated presses of the reading commands: once reads, twice spells, three times spells phonetically."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


@pytest.fixture
def app_modules():
    from grillo import app_modules

    return app_modules


def _line_module(app_modules, line="Ciao", selection="Ciao"):
    m = type("ModuloFinto", (app_modules.Module,), {"name": "finto", "classes": ("Finta",)})(None)
    m.text_at_cursor = lambda d, unit: line
    m.selection = lambda d: selection
    return m


@pytest.fixture
def l(fake_reader, app_modules):
    fake_reader.module = _line_module(app_modules)
    fake_reader._last_element = {"tipo": 50004}
    return fake_reader


def _press(l, method, times, t=100.0, gap=0.1):
    for i in range(times):
        l._run_command(method, t + i * gap, True)


def test_one_press_reads(l):
    _press(l, "read_line", 1)
    assert l.voice.spoken[-1] == "Ciao"


def test_two_presses_spell(l):
    _press(l, "read_line", 2)
    assert l.voice.spoken[-5:] == ["ci", "maiuscola", "i", "a", "o"]


def test_three_presses_spell_phonetically(l):
    _press(l, "read_line", 3)
    assert l.voice.spoken[-5:] == ["Como", "maiuscola", "Imola", "Ancona", "Otranto"]


def test_the_pieces_are_said_raw_written_slower_and_not_remembered(l):
    _press(l, "read_line", 2)
    calls = l.voice.calls[-5:]
    assert calls[0][1]["interrupt"] is True and all(not kw["interrupt"] for __, kw in calls[1:])
    assert len({kw["generation"] for __, kw in calls[1:]}) == 1
    for __, kw in calls:
        assert kw["raw"] and kw["written"] and kw["remember"] is False
        assert kw["speed_offset"] == -2 and kw["pause_ms"] == 250
    assert l.voice.last_text == "Ciao"   # the first press, which read


def test_capital_beep(l, settings_tmp):
    settings_tmp.set("reader.capital_beep", True)
    _press(l, "read_line", 2)
    beeps = [(text, kw["beep"]) for text, kw in l.voice.calls[-5:]]
    assert beeps[0] == ("ci", "maiuscola") and all(b is None for __, b in beeps[1:])


def test_up_arrow_and_l_add_up(l):
    l._run_command("read_line", 100.0, True)   # up arrow and L are the same method
    l._run_command("read_line", 100.2, True)
    assert l.voice.spoken[-5:] == ["ci", "maiuscola", "i", "a", "o"]


def test_a_second_press_after_the_repeat_time_reads(l):
    l._run_command("read_line", 100.0, True)
    l._run_command("read_line", 100.0 + 0.5 + 0.1, True)
    assert l.voice.spoken == ["Ciao", "Ciao"]


def test_spell_at_the_first_press(l, settings_tmp):
    settings_tmp.set("keyboard.spell_first_press", True)
    _press(l, "read_line", 1)
    assert l.voice.spoken[-5:] == ["ci", "maiuscola", "i", "a", "o"]


def test_the_channel_never_spells(l):
    l._channel({"t": "comando", "nome": "read_line"})
    l._channel({"t": "comando", "nome": "read_line"})
    assert l.voice.spoken == ["Ciao", "Ciao"]


def test_from_the_braille_keys_it_spells(l):
    l._bar_action("command:read_line")
    l._bar_action("command:read_line")
    assert l.voice.spoken[-5:] == ["ci", "maiuscola", "i", "a", "o"]


def test_a_password_field_is_not_spelled(l):
    from grillo.i18n import _

    l._last_element = {"tipo": 50004, "password": True}
    _press(l, "read_selection", 2)
    assert l.voice.spoken[-1] == _("password field, it is not spelled")
    assert l.voice.spoken[-1] == "campo password, non si compita"


def test_too_long_to_spell_is_read(l, app_modules):
    from grillo.i18n import _

    long = "a" * 501
    l.module = _line_module(app_modules, line=long)
    _press(l, "read_line", 2)
    assert l.voice.spoken[-2:] == [_("Too long to spell"), long]


def test_tab_spells_the_name(l):
    l._focus_now = lambda: {"tipo": 50000, "nome": "OK"}
    _press(l, "read_focus", 2)
    assert l.voice.spoken[-4:] == ["o", "maiuscola", "cappa", "maiuscola"]


def test_tab_without_focus(l):
    from grillo.i18n import _

    l._focus_now = lambda: None
    _press(l, "read_focus", 2)
    assert l.voice.spoken[-1] == _("No element has focus")


def test_shift_s_spells_only_the_selection(l):
    _press(l, "read_selection", 2)
    assert l.voice.spoken[-5:] == ["ci", "maiuscola", "i", "a", "o"]


def test_the_typing_echo_is_not_remembered(l):
    l.voice.say("prima")
    l._last_element = {"tipo": 50004, "password": True}
    l._key(0x41, "a", 1.0)
    assert l.voice.spoken[-1] == "asterisco"
    assert l.voice.last_text == "prima"


def _explore(l, monkeypatch, d):
    from grillo import reader

    l._nav = object()   # an explored object, not the focus
    monkeypatch.setattr(reader.events, "describe", lambda here: d)
    l._element_to_braille = lambda d: None


def test_shift_o_never_spells_a_password_value(l, monkeypatch):
    from grillo.i18n import _

    _explore(l, monkeypatch, {"tipo": 50004, "password": True, "nome": "", "valore": "secret"})
    _press(l, "object_current", 2)
    assert l.voice.spoken[-1] == _("password field, it is not spelled")
    assert not any(piece in l.voice.spoken for piece in ("esse", "ti"))


def test_shift_o_spells_a_normal_object_name(l, monkeypatch):
    _explore(l, monkeypatch, {"tipo": 50000, "nome": "OK"})
    _press(l, "object_current", 2)
    assert l.voice.spoken[-4:] == ["o", "maiuscola", "cappa", "maiuscola"]


def test_t_spells_the_title_while_focus_is_in_a_password_field(l, monkeypatch):
    from grillo import reader

    l._last_element = {"tipo": 50004, "password": True}
    monkeypatch.setattr(reader, "_title", lambda hwnd: "Ciao")
    _press(l, "read_title", 2)
    assert l.voice.spoken[-5:] == ["ci", "maiuscola", "i", "a", "o"]


# --- K, Shift+K, X -------------------------------------------------------------------------------------------

def _word_module(app_modules, word="mondo", character="é"):
    m = type("ModuloFinto", (app_modules.Module,), {"name": "finto", "classes": ("Finta",)})(None)
    m.text_at_cursor = lambda d, unit: {2: word, 0: character}[unit]
    return m


@pytest.fixture
def k(fake_reader, app_modules):
    fake_reader.module = _word_module(app_modules)
    fake_reader._last_element = {"tipo": 50004}
    return fake_reader


def test_k_reads_the_word(k):
    _press(k, "read_word", 1)
    assert k.voice.spoken[-1] == "mondo"


def test_k_twice_spells_the_word(k):
    _press(k, "read_word", 2)
    assert k.voice.spoken[-5:] == ["emme", "o", "enne", "di", "o"]


def test_k_without_a_text_field(k, app_modules):
    from grillo.i18n import _

    k.module.text_at_cursor = lambda d, unit: None
    _press(k, "read_word", 1)
    assert k.voice.spoken[-1] == _("There is no text to read here")


def test_shift_k_reads_then_phonetic_then_code(k):
    from grillo import reader, spelling

    _press(k, "read_character", 1)
    assert k.voice.spoken[-1] == reader.character("é")
    _press(k, "read_character", 2, t=200.0)
    assert k.voice.spoken[-1] == "e accento acuto"
    _press(k, "read_character", 3, t=300.0)
    assert k.voice.spoken[-1] == spelling.character_code("é")


def test_shift_k_new_line(k):
    from grillo.i18n import _

    k.module.text_at_cursor = lambda d, unit: "\n"
    _press(k, "read_character", 1)
    assert k.voice.spoken[-1] == _("new line")


def test_k_and_shift_k_refuse_a_password_field_at_every_press(k):
    from grillo.i18n import _

    k._last_element = {"tipo": 50004, "password": True}
    for method in ("read_word", "read_character"):
        for n in (1, 2, 3):
            k.voice.spoken.clear()
            _press(k, method, n, t=100.0 * n + (50.0 if method == "read_character" else 0))
            assert set(k.voice.spoken) == {_("password field, it is not spelled")}, (method, n)


def test_x_spells_the_last_thing_said(k):
    k.voice.say("codice 4B")
    _press(k, "spell_last", 1)
    from grillo import spelling
    expected = spelling.pieces("codice 4B", "it", False, "traditional", __import__("grillo.reader", fromlist=["x"])._spelling_symbols())
    assert k.voice.spoken[-len(expected):] == expected
    assert k.voice.last_text == "codice 4B"


def test_x_twice_is_phonetic(k):
    k.voice.say("ciao")
    _press(k, "spell_last", 2)
    assert k.voice.spoken[-4:] == ["Como", "Imola", "Ancona", "Otranto"]


def test_x_spells_the_sentence_before_the_typing_echo(k):
    k.voice.say("prima")
    k._last_element = {"tipo": 50004, "password": True}
    k._key(0x41, "a", 1.0)
    k.voice.spoken.clear()
    _press(k, "spell_last", 1, t=500.0)
    assert k.voice.spoken[-5:] == ["pi", "erre", "i", "emme", "a"]


def test_x_at_startup(k):
    from grillo.i18n import _

    _press(k, "spell_last", 1)
    assert k.voice.spoken[-1] == _("Nothing to spell")


# --- final review fixes ----------------------------------------------------------------------------------------

def test_spelling_symbols_new_line_and_tab():
    from grillo import reader

    sym = reader._spelling_symbols()
    assert sym["\r"] == sym["\r\n"] == sym["\n"] == "a capo"
    assert sym["\t"] == "tabulazione"


def test_the_common_symbols_have_italian_names():
    from grillo import reader

    expected = {"~": "tilde", "^": "accento circonflesso", "`": "accento grave", "°": "gradi", "§": "paragrafo",
                "£": "sterlina", "¥": "yen", "«": "virgolette caporali aperte", "»": "virgolette caporali chiuse",
                "…": "puntini di sospensione", "–": "trattino medio", "—": "lineetta",
                "‘": "virgoletta singola aperta", "’": "apostrofo", "“": "virgolette aperte",
                "”": "virgolette chiuse", "·": "punto centrale", "•": "pallino", "©": "copyright",
                "®": "marchio registrato", "™": "trademark", " ": "spazio"}
    for c, name in expected.items():
        assert reader.CHARACTERS[c] == name, c
        assert reader.character(c) == name


def test_the_new_symbols_are_synthesized_in_advance(fake_reader):
    prepared = []
    fake_reader.voice.prepare = lambda phrases, spelling=(), spelling_offset=0: prepared.append((phrases, spelling))
    fake_reader._prepare_voice()
    phrases, pieces = prepared[-1]
    for name in ("tilde", "lineetta", "tabulazione", "marchio registrato"):
        assert name in pieces
    assert "lineetta" in phrases


def test_x_does_not_spell_the_backspace_echo(k):
    k.voice.say("prima")
    k.character_echo = True
    k._last_element = {"tipo": 50004}
    k.module.can_write = lambda d: True
    k.module.reads_at_cursor = lambda d: True
    k.module.line_and_position = lambda d: ("ab", 2)
    k._line, k._word = ("abc", 3), ""
    k._key(0x08, "", 1.0)
    k._cursor(1.0)
    assert k.voice.spoken[-1] == "c"   # the echo of the deleted character
    k.voice.spoken.clear()
    _press(k, "spell_last", 1, t=500.0)
    assert k.voice.spoken[-5:] == ["pi", "erre", "i", "emme", "a"]


def test_shift_k_twice_on_a_space_says_space(k):
    k.module.text_at_cursor = lambda d, unit: " "
    _press(k, "read_character", 2)
    assert k.voice.spoken[-1] == "spazio"


def test_shift_k_keeps_an_emoji_with_its_skin_tone(k):
    from grillo import spelling

    k.module.text_at_cursor = lambda d, unit: "👍🏽x"
    _press(k, "read_character", 1)
    assert k.voice.spoken[-1] == "👍🏽"
    _press(k, "read_character", 2, t=200.0)
    assert k.voice.spoken[-1] == "thumbs up sign"
    _press(k, "read_character", 3, t=300.0)
    assert k.voice.spoken[-1] == spelling.character_code("👍")


def test_shift_k_base_and_combining_mark(k):
    k.module.text_at_cursor = lambda d, unit: "éz"
    _press(k, "read_character", 2)
    assert k.voice.spoken[-1] == "e accento acuto"


def test_english_capital_beep_comes_before_the_word_capital(l, settings_tmp):
    from grillo import i18n

    settings_tmp.set("reader.capital_beep", True)
    i18n.set_language("en")
    try:
        _press(l, "read_line", 2)
        beeps = [(text, kw["beep"]) for text, kw in l.voice.calls[-5:]]
    finally:
        i18n.set_language("it")
    assert beeps[0] == ("capital", "maiuscola") and all(b is None for __, b in beeps[1:])
    assert [t for t, __ in beeps] == ["capital", "see", "eye", "ay", "oh"]


def test_tab_twice_on_a_password_field_refuses(l):
    from grillo.i18n import _

    l._focus_now = lambda: {"tipo": 50004, "password": True, "nome": "Password", "valore": "segreto"}
    _press(l, "read_focus", 2)
    assert l.voice.spoken[-1] == _("password field, it is not spelled")
    assert not any(p in l.voice.spoken for p in ("pi", "esse"))
