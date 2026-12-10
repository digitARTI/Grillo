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
