# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What the reader says about the selection (Shift with a key, Ctrl+A, the mouse) and the lock keys (Caps Lock,
Num Lock, Scroll Lock): Windows is required, because reader.py and keys.py load it.

Run them on Windows (python -m pytest tests/test_selection_windows.py); elsewhere they are skipped.
"""

import sys
from types import SimpleNamespace

import pytest

from grillo import reader_text
from grillo.i18n import _, ngettext

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

RIGHT, LEFT, END, A, C = 0x27, 0x25, 0x23, 0x41, 0x43


@pytest.fixture(scope="module")
def reader():
    return pytest.importorskip("grillo.reader")


def selected(text):
    return _("selected {text}").format(text=text)


def unselected(text):
    return _("unselected {text}").format(text=text)


# --- only the piece that changed, as in NVDA -------------------------------------------------------------

def test_shift_and_an_arrow_say_only_the_letter_added_or_taken_away(language, reader):
    change = reader.selection_change
    assert change("", "c", True) == selected("c")
    assert change("c", "ci", True) == selected("i")
    assert change("ci", "c", False) == unselected("i")
    assert change("c", "", False) == unselected("c")
    if language == "it":
        assert change("c", "ci", True) == "selezionato i"
        assert change("ci", "c", False) == "deselezionato i"


def test_a_selection_made_backwards_grows_and_shrinks_at_its_start(language, reader):
    change = reader.selection_change
    assert change("o", "ao", False) == selected("a")       # Shift + left: the start goes back
    assert change("ao", "o", True) == unselected("a")      # Shift + right: the start comes forward again


def test_when_both_ends_fit_the_key_says_which_one_moved(language, reader):
    change = reader.selection_change
    assert change("aba", "ababa", True) == selected("ba")
    assert change("aba", "ababa", False) == selected("ab")
    assert change("ababa", "aba", True) == unselected("ab")
    assert change("ababa", "aba", False) == unselected("ba")


def test_nothing_changed_says_nothing_and_a_jump_says_all(language, reader):
    change = reader.selection_change
    assert change("ciao", "ciao", True) == ""              # Shift + right at the end of the text
    assert change("", "", True) == _("no selection")
    assert change("abc", "xyz", True) == selected("xyz")   # the selection crossed its anchor


def test_spaces_new_lines_and_long_pieces_are_said_in_words(language, reader):
    change = reader.selection_change
    assert change("ciao", "ciao ", True) == selected(reader.character(" "))
    assert change("riga", "riga\r\n", True) == selected(_("new line"))
    long = "x" * (reader_text.SAID_SELECTION + 1)
    n = len(long)
    assert change("", long, True) == ngettext("{n} character selected", "{n} characters selected", n).format(n=n)
    assert change(long, "", True) == ngettext("{n} character unselected", "{n} characters unselected", n).format(n=n)


# --- the keys in a text field ------------------------------------------------------------------------------

@pytest.fixture
def field(fake_reader, monkeypatch):
    """The fake reader in a text field whose selection the test sets in now[0]."""
    now = [""]
    monkeypatch.setattr(fake_reader.module, "reads_at_cursor", lambda d: True)
    monkeypatch.setattr(fake_reader.module, "can_write", lambda d: True)
    monkeypatch.setattr(fake_reader.module, "selection", lambda d: now[0])
    monkeypatch.setattr(fake_reader, "_line_and_selection_to_braille", lambda: None)
    fake_reader._last_element = {"nome": "Testo", "tipo": 50004, "ha_valore": True}
    return fake_reader, now


def press(l, vk, t, ctrl=False, shift=False):
    l._key(vk, "", t, ctrl=ctrl, shift=shift)
    l._cursor(t)


def test_shift_arrows_in_a_field_say_each_step(language, field):
    l, now = field
    for text, vk in (("c", RIGHT), ("ci", RIGHT), ("c", LEFT)):
        now[0] = text
        press(l, vk, 1.0, shift=True)
    assert l.voice.spoken == [selected("c"), selected("i"), unselected("i")]


def test_an_arrow_without_shift_forgets_the_selection(field):
    l, now = field
    now[0] = "ciao"
    press(l, END, 1.0, shift=True)
    l._key(RIGHT, "", 2.0)
    assert l._selected == ""


def test_ctrl_a_says_what_is_selected(language, field, reader):
    l, now = field
    now[0] = "ciao a tutti"
    l._key(A, "", 2.0, ctrl=True)
    assert l._read == (reader._SELECTION, 2.0)
    l._cursor(2.0)
    assert l.voice.spoken == [selected("ciao a tutti")]
    l._key(C, "", 3.0, ctrl=True)              # Ctrl+C: the selection stays
    assert l._selected == "ciao a tutti"
    l._key(A, "", 4.0, ctrl=True)              # all already selected: nothing new to say
    l._cursor(4.0)
    assert l.voice.spoken == [selected("ciao a tutti")]


def test_ctrl_a_outside_text_does_not_wait_for_a_selection(fake_reader, monkeypatch):
    monkeypatch.setattr(fake_reader.module, "reads_at_cursor", lambda d: False)
    fake_reader._last_element = {"nome": "Elenco", "tipo": 50008}
    fake_reader._key(A, "", 1.0, ctrl=True)
    assert fake_reader._read is None


# --- the mouse -----------------------------------------------------------------------------------------------

def test_the_mouse_selection_is_said_once_the_button_is_let_go(language, field, reader, monkeypatch):
    l, now = field
    down = [True]
    monkeypatch.setattr(reader, "_primary_button_down", lambda: down[0])
    now[0] = "parola"
    l._input_at = 0.9                                     # a key just before: the button held is what counts
    l._on_signal("cursore", 1.0)
    assert l._mouse_sel == 1.0
    assert l._q.get_nowait() == ("selezione_mouse", 1.0)
    l._on_signal("cursore", 1.05)                         # the rest of the drag does not queue it again
    assert l._q.empty()
    l._selection_by_mouse(1.2)                            # still held: it waits
    assert l.voice.spoken == [] and l._mouse_sel == 1.2
    down[0] = False
    l._selection_by_mouse(1.4)
    assert l.voice.spoken == [selected("parola")] and l._mouse_sel == 0.0
    l._mouse_selection(2.0)                               # a click on the same selection: not said again
    l._selection_by_mouse(2.2)
    assert l.voice.spoken == [selected("parola")]


def test_a_click_that_takes_the_selection_away_is_silent(field, reader, monkeypatch):
    l, now = field
    monkeypatch.setattr(reader, "_primary_button_down", lambda: False)
    l._selected = "parola"
    l._mouse_selection(1.0)
    l._selection_by_mouse(1.2)
    assert l.voice.spoken == [] and l._selected == ""


def test_right_after_a_key_a_moving_selection_is_not_the_mouse(field, reader, monkeypatch):
    l, now = field
    monkeypatch.setattr(reader, "_primary_button_down", lambda: False)
    monkeypatch.setattr(reader, "_idle_ms", lambda: 150)
    l._input_at = 1.0
    l._on_signal("cursore", 1.2)                          # the rest of a burst after a key: not the mouse
    assert l._mouse_sel == 0.0


def test_a_program_moving_its_own_cursor_is_not_the_mouse(field, reader, monkeypatch):
    l, now = field
    monkeypatch.setattr(reader, "_primary_button_down", lambda: False)
    monkeypatch.setattr(reader, "_idle_ms", lambda: 60_000)  # nobody has touched anything for a minute
    l._on_signal("cursore", 100.0)
    assert l._mouse_sel == 0.0


def test_a_double_click_is_over_before_the_event_and_still_counts(language, field, reader, monkeypatch):
    l, now = field
    monkeypatch.setattr(reader, "_primary_button_down", lambda: False)
    monkeypatch.setattr(reader, "_idle_ms", lambda: 150)  # the click, a moment ago
    l._input_at = 1.0
    now[0] = "parola"
    l._on_signal("cursore", 3.0)                          # no key for a while, button already up
    assert l._q.get_nowait() == ("selezione_mouse", 3.0)
    l._selection_by_mouse(3.2)
    assert l.voice.spoken == [selected("parola")]


# --- lock keys -------------------------------------------------------------------------------------------------

def test_the_lock_keys_say_how_they_are_now(language, fake_reader):
    for vk in (0x14, 0x90, 0x91):
        fake_reader._lock_key(vk, True, 0.0)
        fake_reader._lock_key(vk, False, 0.0)
    assert fake_reader.voice.spoken == [_("Caps Lock on"), _("Caps Lock off"), _("Num Lock on"), _("Num Lock off"),
                                        _("Scroll Lock on"), _("Scroll Lock off")]
    if language == "it":
        assert fake_reader.voice.spoken[:2] == ["Bloc Maiusc attivato", "Bloc Maiusc disattivato"]


@pytest.fixture
def keys(monkeypatch):
    module = pytest.importorskip("grillo.keys")
    state, sent, toggles = {}, [], []
    monkeypatch.setattr(module, "user32", SimpleNamespace(GetKeyState=lambda vk: state.get(vk, 0),
                                                          keybd_event=lambda vk, scan, flags, extra: sent.append(vk)))
    t = module.Keys.__new__(module.Keys)  # without a hook: _key is called by hand
    t.on_key, t.on_command = (lambda vk, ch: None), (lambda *a: None)
    t.on_quick, t.quick_ones, t.also_injected, t.capture, t.on_release, t.on_esc = None, None, False, None, None, None
    t.grillo, t.grillo_name = module.GRILLO_KEYS["insert"]
    t._down, t._grillo, t._used, t._swallowed, t._last_stroke, t._leave = set(), 0, False, set(), (0, 0.0), 0
    t._character = lambda vk, scan: ""
    t.on_toggle = lambda vk, on: toggles.append((vk, on))

    def press(vk, down, flags=0):
        return t._key(down, SimpleNamespace(vk=vk, flags=flags, scan=0))
    return t, module, press, state, toggles, sent


def test_a_lock_key_says_the_state_it_goes_to(keys):
    t, module, press, state, toggles, sent = keys
    assert not press(0x14, True)                  # it reaches the application, which turns Caps Lock on
    assert not press(0x14, True)                  # held: repeated, it changes nothing
    press(0x14, False)
    state[0x14] = 1
    press(0x14, True)
    press(0x14, False)
    press(0x90, True)
    assert toggles == [(0x14, True), (0x14, False), (0x90, True)]


def test_caps_lock_as_the_grillo_key_says_its_state_when_pressed_twice(keys):
    t, module, press, state, toggles, sent = keys
    t.grillo, t.grillo_name = module.GRILLO_KEYS["capslock"]
    assert press(0x14, True) and press(0x14, False)    # once: swallowed, it is the Grillo key
    assert toggles == []
    assert press(0x14, True) and press(0x14, False)    # twice: it does its job, and says so
    assert toggles == [(0x14, True)] and sent == [0x14, 0x14]
    assert not press(0x14, True, 0x10) and not press(0x14, False, 0x10)   # the keys sent pass, saying nothing more
    assert toggles == [(0x14, True)]
