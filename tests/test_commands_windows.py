# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the commands: arguments and explanations of the "Keyboard commands" window, commands with Alt and
the rotor keys. commands imports keys, which loads user32, so Windows is required.

Run them on Windows (python -m pytest tests/test_commands_windows.py); elsewhere they are skipped.
"""

import sys
from functools import reduce
from pathlib import Path
from types import SimpleNamespace

import pytest

from grillo.i18n import _ as tr

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


@pytest.fixture(scope="module")
def c():
    return pytest.importorskip("grillo.commands")


def test_key_without_alt_is_at_three(c):
    assert c.key(False, False, 0x27) == (False, False, 0x27)
    assert c.key(False, False, 0x27, True) == (False, False, 0x27, True)


def _plus(*parts):
    """The names joined by "plus" in Grillo's language, as commands._plus does."""
    return reduce(lambda a, b: tr("{first} plus {second}").format(first=a, second=b), parts)


def test_name_with_alt(c, language):
    assert c.key_name((False, False, 0x27, True)) == _plus(tr("Alt"), tr("right arrow"))
    assert c.key_name((True, True, 0x4B, True)) == _plus(tr("Control"), tr("Shift"), tr("Alt"), "K")
    if language == "it":  # anchor: the Italian catalog
        assert c.key_name((False, False, 0x27, True)) == "Alt più freccia destra"
        assert c.key_name((True, True, 0x4B, True)) == "Control più Maiuscolo più Alt più K"
    else:
        assert c.key_name((False, False, 0x27, True)) == "Alt plus right arrow"


def test_rotor_keys(c):
    assert c.COMMANDS[(False, False, 0x27, True)][0] == "rotor_right"
    assert c.COMMANDS[(False, False, 0x25, True)][0] == "rotor_left"
    assert c.COMMANDS[(False, False, 0x26, True)][0] == "rotor_up"
    assert c.COMMANDS[(False, False, 0x28, True)][0] == "rotor_down"
    assert c.COMMANDS[(False, True, 0x54)][0] == "touchpad_mode"


def test_old_and_new_json_keys(c, tmp_path):
    f = tmp_path / "keys.json"
    f.write_text('{"read_title": [true, false, 84], "rotor_right": [false, true, 39, true]}', encoding="utf-8")
    assert c.custom(f) == {"read_title": (True, False, 84), "rotor_right": (False, True, 39, True)}
    # The Italian command ids of 0.1.x (tasti.json, decision 5) stay readable; the English one wins.
    f.write_text('{"leggi_titolo": [true, false, 84], "rotore_destra": [false, true, 39, true], "leggi_ora": null, '
                 '"rotor_right": [false, true, 40, true]}', encoding="utf-8")
    assert c.custom(f) == {"read_title": (True, False, 84), "rotor_right": (False, True, 40, True), "read_time": None}
    c.save_custom({"rotor_right": (False, True, 39, True)}, f)
    assert c.custom(f) == {"rotor_right": (False, True, 39, True)}


def test_the_reader_has_the_rotor_methods():
    reader = pytest.importorskip("grillo.reader")
    for m in ("rotor_right", "rotor_left", "rotor_up", "rotor_down", "touchpad_mode"):
        assert callable(getattr(reader.Reader, reader.commands.method(m)))



# --- the "Keyboard commands" window ---------------------------------------------------------

def test_every_command_has_an_argument(c, language):
    in_branches = [m for _, methods in c.CATEGORIES for m in methods]
    assert sorted(in_branches) == sorted(c.main())  # all of them, once only


def test_arguments_with_name_and_not_empty(c, language):
    names = [name for name, _ in c.CATEGORIES]
    assert len(names) == len(set(names)) and all(name and methods for name, methods in c.CATEGORIES)


def test_every_command_has_an_explanation(c, language):
    assert set(c.EXPLANATIONS) == set(c.main())
    for method, text in c.EXPLANATIONS.items():
        assert text.strip() and text.endswith("."), method
        assert "{" not in text, method  # no placeholder left over


# --- the window and the documentation say the same things -------------------------------------------

DOCS = {"en": Path(__file__).resolve().parent.parent / "docs" / "reader.md",
        "it": Path(__file__).resolve().parent.parent / "docs" / "it" / "lettore.md"}


def test_every_window_command_is_in_the_documentation(c, language):
    """docs/reader.md (and the Italian guide, docs/it/lettore.md) has one item per command, with the key written as
    in the window ("plus" becomes "+") and under the title of its topic: whoever adds a command must add it there
    too."""
    text = DOCS[language].read_text(encoding="utf-8")
    plus = tr("{first} plus {second}").format(first="", second="")  # " plus ", " più "
    spoken_texts = {m: d for m, d, _ in c.COMMANDS.values() if d}
    missing = []
    for argument, methods in c.CATEGORIES:
        assert f"**{argument}**" in text, argument
        section = text.split(f"**{argument}**", 1)[1].split("\n\n**", 1)[0]
        missing += [f"{argument}: {spoken_texts[m]}" for m in methods
                    if f"- **{spoken_texts[m].replace(plus, ' + ')}**:" not in section]
    assert not missing, missing


def test_keys_without_grillo_are_in_the_documentation(c, language):
    text = DOCS[language].read_text(encoding="utf-8")
    missing = []
    for argument, _, listing, _ in c.WITHOUT_GRILLO:
        assert f"**{argument}**" in text, argument
        section = text.split(f"**{argument}**", 1)[1].split("\n\n**", 1)[0]
        missing += [f"{argument}: {keys}" for keys, _ in listing if f"- **{keys}**: " not in section]
    assert not missing, missing


def test_every_branch_without_grillo_has_voices(c, language):
    assert [r[0] for r in c.WITHOUT_GRILLO][0] == tr("Web pages, without the Grillo key")
    if language == "it":  # anchor: the Italian catalog
        assert [r[0] for r in c.WITHOUT_GRILLO][0].startswith("Pagine web")
    for argument, where, listing, _ in c.WITHOUT_GRILLO:
        assert argument and where.endswith(".") and listing, argument
        assert all(keys and what for keys, what in listing), argument


def test_argument_of(c, language):
    assert c.argument_of("read_title") == tr("Reading")
    assert c.argument_of("rotor_down") == tr("Rotor")
    assert c.argument_of("non_esiste") is None

# --- Alt held after a command -------------------------------------------------------------------

GRILLO, ALT, RIGHT, FAKE = 0x2D, 0x12, 0x27, 0x10


@pytest.fixture
def keys(monkeypatch):
    module = pytest.importorskip("grillo.keys")
    sent = []
    monkeypatch.setattr(module, "user32", SimpleNamespace(
        keybd_event=lambda vk, scan, flags, extra: sent.append((vk, flags))))
    t = module.Keys.__new__(module.Keys)  # without a hook: _key is called by hand
    commands = []
    t.on_key = lambda vk, ch: None
    t.on_command = lambda *a: commands.append(a)
    t.on_quick, t.quick_ones, t.also_injected, t.capture, t.on_release, t.on_esc = None, None, False, None, None, None
    t.grillo, t.grillo_name = module.GRILLO_KEYS["insert"]
    t._down, t._grillo, t._used, t._swallowed, t._last_stroke, t._leave = set(), 0, False, set(), (0, 0.0), 0

    def press(vk, down, flags=0):
        return t._key(down, SimpleNamespace(vk=vk, flags=flags, scan=0))
    return t, press, commands, sent


def test_command_with_alt_sends_the_neutral_key_at_once(keys):
    # While the command's key is swallowed (Alt still down): the application sees Alt down, the neutral key,
    # then Alt up, and does not open the menu bar. Nothing more is sent when Alt is released: from the hook
    # it would arrive after Alt up, too late.
    t, press, commands, sent = keys
    assert press(GRILLO, True) and not press(ALT, True)        # Grillo swallowed, Alt passes
    assert press(RIGHT, True)
    assert commands == [(False, False, RIGHT, True)]
    assert sent == [(0xFF, 0), (0xFF, 2)]
    assert press(RIGHT, True)                                  # repeated: nothing new
    assert press(RIGHT, False)
    assert not press(ALT, False)                                # Alt up just passes
    assert sent == [(0xFF, 0), (0xFF, 2)]
    press(GRILLO, False)


def test_command_without_alt_does_not_send_the_neutral_key(keys):
    t, press, commands, sent = keys
    press(GRILLO, True)
    assert press(RIGHT, True) and press(RIGHT, False)
    assert commands == [(False, False, RIGHT, False)] and sent == []


def test_alt_without_command_sends_nothing(keys):
    t, press, commands, sent = keys
    press(ALT, True)
    press(ALT, False)
    assert sent == [] and commands == []


def test_alt_on_fake_passes(keys):
    t, press, commands, sent = keys
    press(GRILLO, True)
    press(ALT, True)
    press(RIGHT, True)
    assert not press(ALT, False, FAKE)                         # the Alt up that the Reader sends: it just passes
    assert ALT in t._down                                        # the user still holds Alt
    assert not press(ALT, False)
    assert sent == [(0xFF, 0), (0xFF, 2)]


def test_even_with_fakes_the_neutral_key_is_not_a_command(keys):
    # In the test benches (also_injected) the neutral key sent by the hook comes back through the hook: it is not a command.
    t, press, commands, sent = keys
    t.also_injected = True
    press(GRILLO, True)
    press(ALT, True)
    press(RIGHT, True)
    assert not press(0xFF, True, FAKE) and not press(0xFF, False, FAKE)
    assert commands == [(False, False, RIGHT, True)]
    assert 0xFF not in t._down and 0xFF not in t._swallowed


# --- in every language --------------------------------------------------------------------------------------

def test_the_tables_are_made_in_the_grillo_language(c, language):
    assert c.key_name(None) == tr("no key")
    assert c.main()["read_ocr"] == (False, True, 0x42)
    assert c.COMMANDS[(False, True, 0x42)] == ("read_ocr", tr("Shift plus B"),
                                              tr("the text in the window, read from the pixels"))
    assert c.CATEGORIES[0][0] == tr("Reading")
    assert c.WITHOUT_GRILLO[0][0] == tr("Web pages, without the Grillo key")
    if language == "en":
        assert c.COMMANDS[(False, True, 0x42)] == ("read_ocr", "Shift plus B",
                                                  "the text in the window, read from the pixels")
        assert c.key_name(None) == "no key"


def test_the_arguments_quoted_in_the_explanations_exist(c, language):
    titles = {r[0] for r in c.WITHOUT_GRILLO}
    quotes = ("«{}»" if language == "it" else '"{}"')
    for method in ("review", "touchpad_mode"):
        assert any(quotes.format(t) in c.EXPLANATIONS[method] for t in titles), method


# --- commands from the channel over an administrator's app (command_gate) ----------------------

class _Speaker:
    origin = 0.0

    def __init__(self):
        self.spoken = []

    def say(self, text, *a, **k):
        self.spoken.append(text)


def _reader_with_uiaccess(monkeypatch, front):
    from grillo import elevation, reader

    monkeypatch.setattr(elevation, "has_ui_access", lambda: True)
    monkeypatch.setattr(elevation, "foreground_elevated", lambda: front)
    sent = []
    for name in ("keybd_event", "mouse_event", "SetCursorPos"):
        monkeypatch.setattr(reader.user32, name, lambda *a, _n=name: sent.append(_n), raising=False)
    l = reader.Reader.for_tests(_Speaker())
    l._focus_now = lambda: None
    return l, sent


def test_channel_command_refused_when_elevated_foreground(settings_tmp, monkeypatch, language):
    from grillo import command_gate

    l, sent = _reader_with_uiaccess(monkeypatch, True)
    ran = []
    monkeypatch.setattr(l, "object_activate", lambda: ran.append(1))
    l._channel({"t": "comando", "nome": "object_activate"})
    assert not ran and not sent
    assert l.voice.spoken == [tr("In apps started as administrator, give this command from the keyboard.")]
    if language == "it":
        assert l.voice.spoken == ["Nelle app da amministratore questo comando si dà dalla tastiera."]
    # A command that only reads speaks as always.
    l.voice.spoken.clear()
    l._channel({"t": "comando", "nome": "read_focus"})
    assert l.voice.spoken == [tr("No element has focus")]
    assert not command_gate.from_channel.get()


def test_channel_command_runs_with_the_gate_when_foreground_is_not_elevated(settings_tmp, monkeypatch):
    from grillo import command_gate

    l, __ = _reader_with_uiaccess(monkeypatch, False)
    seen = []
    monkeypatch.setattr(l, "object_activate",
                        lambda: seen.append((command_gate.from_channel.get(), command_gate.input_allowed())))
    l._channel({"t": "comando", "nome": "object_activate"})
    assert seen == [(True, True)]
    assert not command_gate.from_channel.get()  # reset afterwards, even on the way out


def test_input_points_do_nothing_inside_a_refused_channel_command(settings_tmp, monkeypatch):
    from grillo import command_gate, events, review

    l, sent = _reader_with_uiaccess(monkeypatch, True)
    token = command_gate.from_channel.set(True)
    try:
        l._rotor_arrow(0x27, False)
        l._bar_arrow(0x0D)
        assert events.activate(object()) is False
        assert review.click(SimpleNamespace(center=(1, 1)), 1)  # the reason, not an empty string
    finally:
        command_gate.from_channel.reset(token)
    assert not sent


def test_web_arrive_does_not_move_focus_or_scroll_in_a_refused_channel_command(settings_tmp, monkeypatch):
    from grillo import command_gate, web

    class El:
        calls = []

        def SetFocus(self):
            self.calls.append("focus")

        def GetCurrentPattern(self, pid):
            self.calls.append("scroll")

    _reader_with_uiaccess(monkeypatch, True)
    for tab in (True, False):
        el = El()
        el.calls = []
        w = web.Page.__new__(web.Page)
        w.voice = _Speaker()
        w._announcement = lambda v: "x"
        w.index = SimpleNamespace(voices=[SimpleNamespace(el=el, tab=tab, rid=1, name="x", lang="")])
        token = command_gate.from_channel.set(True)
        try:
            w._arrive(0, 0.0)
        finally:
            command_gate.from_channel.reset(token)
        assert el.calls == []
