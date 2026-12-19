# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader's keys on macOS (grillo/mac/keys.py): the logic of the event tap, without a live tap."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")

if sys.platform == "darwin":
    import Quartz as Q

    from grillo.keys import VK
    from grillo.mac import keymap
    from grillo.mac import keys as mk

F18, T, C, RIGHT, Q_KEY = 79, 17, 8, 124, 12
CMD = 0x100000 | 0x8          # kCGEventFlagMaskCommand, left Command
OPTION = 0x80000 | 0x20       # kCGEventFlagMaskAlternate, left Option
LEFT_ARROW, RIGHT_ARROW = chr(0xF702), chr(0xF703)  # what macOS puts in the events of the arrows
# The plain characters of the US layout, so the tests do not depend on the layout of the Mac running them.
US = {0: "a", 8: "c", 12: "q", 17: "t", 1: "s"}


class Recorder:
    def __init__(self):
        self.keys, self.commands, self.toggles, self.locks = [], [], [], []


@pytest.fixture
def keys(settings_tmp, monkeypatch):
    monkeypatch.setattr(mk.Keys, "_run", lambda self: self.ready_flag.set())  # no live event tap in the tests
    monkeypatch.setattr(keymap, "plain", lambda keycode: US.get(keycode, ""))
    r = Recorder()
    state = {"on": False}
    monkeypatch.setattr(mk, "caps_lock", lambda: state["on"])

    def set_lock(on):
        r.locks.append(on)
        state["on"] = on

    monkeypatch.setattr(mk, "set_caps_lock", set_lock)
    k = mk.Keys(lambda vk, ch: r.keys.append((vk, ch)), lambda *a: r.commands.append(a))
    k.on_toggle = lambda vk, on: r.toggles.append((vk, on))
    k.ready_flag.wait(2)
    k.r = r
    return k


def test_letters_follow_the_printed_character():
    assert keymap.vk(Q_KEY, "a") == VK["a"]  # the Q position types "a" on a French keyboard
    assert keymap.vk(0, "q") == VK["q"]
    assert keymap.vk(Q_KEY, "Q") == VK["q"]


def test_special_keys_follow_their_position():
    assert keymap.vk(125, "") == VK["giu"]
    assert keymap.vk(48, "\t") == VK["tab"]
    assert keymap.vk(111, "") == VK["f12"]
    assert keymap.vk(117, "") == VK["canc"]
    assert keymap.vk(18, "&") == VK["1"]  # the digits row keeps its digits (French keyboard)


def test_symbols_follow_the_character_then_the_position():
    assert keymap.vk(47, ",") == 0xBC   # the comma, wherever it is
    assert keymap.vk(43, ",") == 0xBC
    assert keymap.vk(33, "è") == 0xDB   # not a US symbol: the key in that place
    assert keymap.vk(12, "й") == VK["q"]  # a Cyrillic layout: the letter in that place


def test_the_character_of_an_event():
    e = Q.CGEventCreateKeyboardEvent(None, 0, True)
    Q.CGEventKeyboardSetUnicodeString(e, 1, "è")
    assert keymap.character(e) == "è"
    Q.CGEventKeyboardSetUnicodeString(e, 1, LEFT_ARROW)
    assert keymap.character(e) == ""


def test_the_plain_character_of_the_layout():
    keymap.refresh()
    assert keymap.plain(0) != ""  # A on every Latin layout
    assert keymap.plain(125) == ""  # the arrows are mapped by place: not in the table


def test_grillo_plus_t_is_a_command_and_is_swallowed(keys):
    assert keys._key(True, F18, 0, "") is True
    assert keys._key(True, T, 0, "t") is True
    assert keys.r.commands == [(False, False, VK["t"], False)]
    assert keys._key(False, T, 0, "t") is True
    assert keys._key(False, F18, 0, "") is True
    assert keys.r.keys == []
    assert keys.r.locks == []


def test_a_single_grillo_press_does_nothing_two_toggle_caps_lock(keys):
    keys._key(True, F18, 0, "")
    keys._key(False, F18, 0, "")
    assert keys.r.locks == [] and keys.r.toggles == []
    keys._key(True, F18, 0, "")
    keys._key(False, F18, 0, "")
    assert keys.r.locks == [True]
    assert keys.r.toggles == [(0x14, True)]
    assert keys.r.keys == []


def test_a_command_is_not_half_of_a_double_press(keys):
    for code in (F18, T):
        keys._key(True, code, 0, "")
    for code in (T, F18):
        keys._key(False, code, 0, "")
    keys._key(True, F18, 0, "")
    keys._key(False, F18, 0, "")
    assert keys.r.locks == []


def test_cmd_keys_pass_and_are_not_characters(keys):
    assert keys._key(True, 55, CMD, "") is False   # Command down (a flags-changed event)
    assert keys._key(True, C, CMD, "c") is False
    assert keys.r.keys == [(0x5B, ""), (VK["c"], "")]


def test_plain_keys_pass_with_their_character(keys):
    assert keys._key(True, Q_KEY, 0, "q") is False
    assert keys._key(False, Q_KEY, 0, "q") is False
    assert keys._key(True, RIGHT, 0, RIGHT_ARROW) is False
    assert keys.r.keys == [(VK["q"], "q"), (VK["destra"], "")]


def test_option_is_alt_for_commands(keys):
    keys._key(True, F18, 0, "")
    assert keys._key(True, 58, OPTION, "") is False  # the modifiers pass: they compose the command
    assert keys._key(True, RIGHT, OPTION, RIGHT_ARROW) is True
    assert keys.r.commands == [(False, False, VK["destra"], True)]


def test_injected_keys_are_ignored(keys):
    assert keys._key(True, F18, 0, "", injected=True) is False
    assert keys._key(True, T, 0, "t", injected=True) is False
    assert keys.r.keys == [] and keys.r.commands == []


def test_capture_takes_every_key(keys):
    got = []
    keys.capture = lambda vk, ch: got.append((vk, ch))
    assert keys._key(True, 1, 0, "s") is True
    assert keys._key(False, 1, 0, "s") is True
    assert got == [(VK["s"], "s")] and keys.r.keys == []


def test_ctrl_is_held_for_the_capture(keys):
    # The screen review reads Ctrl from the keys held: Ctrl+Enter is its right click on the Mac.
    got = []
    keys.capture = lambda vk, ch: got.append((vk, ch, bool(keys._down & {0xA2, 0xA3})))
    keys._flags_changed(59, Q.kCGEventFlagMaskControl | 0x01, False)
    assert keys._key(True, 36, Q.kCGEventFlagMaskControl | 0x01, "\r") is True
    assert got == [(VK["invio"], "", True)]


def test_esc_goes_to_on_esc(keys):
    seen = []
    keys.on_esc = lambda: seen.append(1)
    assert keys._key(True, 53, 0, "\x1b") is True
    assert keys._key(False, 53, 0, "\x1b") is True
    assert seen == [1]


def test_quick_keys_of_the_web(keys):
    quick = []
    keys.on_quick = lambda ctrl, shift, vk, word=False: quick.append((ctrl, shift, vk))
    keys.quick_ones = frozenset({(False, VK["t"])})
    assert keys._key(True, T, 0, "t") is True
    assert keys._key(False, T, 0, "t") is True
    assert keys._key(True, T, CMD, "t") is False  # Cmd: a shortcut of the browser
    assert quick == [(False, False, VK["t"])]


def test_in_focus_mode_only_esc_is_taken(keys):
    from grillo import web

    quick = []
    keys.on_quick = lambda ctrl, shift, vk, word=False: quick.append(vk)
    keys.quick_ones = web._TYPING_KEYS
    assert keys._key(True, T, 0, "t") is False and keys._key(True, RIGHT, 0, RIGHT_ARROW) is False
    assert keys.r.keys == [(VK["t"], "t"), (VK["destra"], "")]  # they reach the app, and are echoed
    assert keys._key(True, 53, 0, "\x1b") is True and quick == [VK["esc"]]


RETURN, SPACE = 36, 49


@pytest.mark.parametrize("code", [RETURN, SPACE])
def test_enter_and_space_held_act_once_and_do_not_reach_the_page(keys, code):
    """Enter on a field turns on focus mode: its repeats must not send the form. Space must not tick and untick."""
    from grillo import web

    quick = []

    def on_quick(ctrl, shift, vk, word=False):
        quick.append(vk)
        keys.quick_ones = after

    keys.on_quick = on_quick
    for after in (web._TYPING_KEYS, web._NAVIGATION_KEYS):
        keys.quick_ones = web._NAVIGATION_KEYS
        quick.clear()
        assert [keys._key(True, code, 0, "") for _repeat in range(3)] == [True] * 3
        assert keys._key(False, code, 0, "") is True
        assert len(quick) == 1 and keys.r.keys == []


def test_a_letter_held_is_repeated_only_while_it_is_the_page_s(keys):
    from grillo import web

    quick = []
    keys.on_quick = lambda ctrl, shift, vk, word=False: quick.append(vk)
    keys.quick_ones = web._NAVIGATION_KEYS
    assert keys._key(True, T, 0, "t") and keys._key(True, T, 0, "t") and quick == [VK["t"]] * 2
    keys.quick_ones = None  # it went to the address bar
    assert keys._key(True, T, 0, "t") is True and keys.r.keys == []
    keys._key(False, T, 0, "t")
    assert keys._key(True, T, 0, "t") is False and keys.r.keys == [(VK["t"], "t")]


def test_a_press_after_a_release_not_heard_is_a_new_one(keys):
    """Enter on a password field: secure input goes on before the release, which no one hears."""
    from grillo import web

    quick = []
    keys.on_quick = lambda ctrl, shift, vk, word=False: quick.append(vk)
    keys.quick_ones = web._NAVIGATION_KEYS

    def down(repeat):
        e = _from_keyboard(RETURN, True)
        Q.CGEventSetIntegerValueField(e, Q.kCGKeyboardEventAutorepeat, repeat)
        return keys._callback(None, Q.kCGEventKeyDown, e, None)

    assert down(0) is None and down(1) is None and quick == [VK["invio"]]
    assert down(0) is None and quick == [VK["invio"]] * 2
    keys.quick_ones = None
    assert down(0) is not None  # for the app


def test_the_release_of_a_command_is_said(keys):
    released = []
    keys.on_release = released.append
    keys._key(True, F18, 0, "")
    keys._key(True, T, 0, "t")
    keys._key(False, F18, 0, "")
    assert keys._key(False, T, 0, "t") is True
    assert released == [VK["t"]]


def test_change_key_to_insert(keys):
    keys.change_key("insert")
    assert keys._key(True, 114, 0, "") is True   # Help, where Insert is on a PC keyboard
    assert keys._key(True, T, 0, "t") is True
    assert keys.r.commands == [(False, False, VK["t"], False)]
    keys._key(False, T, 0, "t")
    keys._key(False, 114, 0, "")
    assert keys._key(True, F18, 0, "") is False  # no longer the Grillo key: it reaches the app


def test_two_presses_of_another_grillo_key_send_it_once(keys, monkeypatch):
    posted = []
    monkeypatch.setattr(mk.Q, "CGEventPost", lambda where, e: posted.append(e))
    keys.change_key("insert")
    for down in (True, False, True, False):
        keys._key(down, 114, 0, "")
    assert len(posted) == 2
    assert keys._key(True, 114, 0, "", injected=True) is False   # ours: it reaches the app
    assert keys._key(False, 114, 0, "", injected=True) is False
    assert keys._key(True, 114, 0, "", injected=True) is False   # someone else's: ignored, as on Windows
    assert keys.r.keys == [] and keys.r.locks == []


def test_a_disabled_tap_is_enabled_again(keys, monkeypatch):
    enabled = []
    monkeypatch.setattr(mk.Q, "CGEventTapEnable", lambda tap, on: enabled.append((tap, on)))
    keys._tap = object()
    restored = []
    keys.on_restored = lambda: restored.append(1)
    e = Q.CGEventCreateKeyboardEvent(None, 0, True)
    assert keys._callback(None, Q.kCGEventTapDisabledByTimeout, e, None) is e
    assert enabled == [(keys._tap, True)]
    assert restored == [1]


def _from_keyboard(code, down):
    """A key event as the keyboard sends it: from the HID system, from no process."""
    e = Q.CGEventCreateKeyboardEvent(None, code, down)
    Q.CGEventSetIntegerValueField(e, Q.kCGEventSourceStateID, Q.kCGEventSourceStateHIDSystemState)
    Q.CGEventSetIntegerValueField(e, Q.kCGEventSourceUnixProcessID, 0)
    return e


def test_the_callback_swallows_a_grillo_command(keys):
    events = []
    for code, down in ((F18, True), (T, True), (T, False), (F18, False)):
        e = _from_keyboard(code, down)
        events.append(keys._callback(None, Q.kCGEventKeyDown if down else Q.kCGEventKeyUp, e, None))
    assert events == [None] * 4
    assert keys.r.commands == [(False, False, VK["t"], False)]


def test_a_key_from_a_process_is_injected(keys):
    e = _from_keyboard(T, True)
    Q.CGEventSetIntegerValueField(e, Q.kCGEventSourceUnixProcessID, 4242)
    keys._key(True, F18, 0, "")
    assert keys._callback(None, Q.kCGEventKeyDown, e, None) is e
    assert keys.r.commands == []
    e = _from_keyboard(T, True)
    Q.CGEventSetIntegerValueField(e, Q.kCGEventSourceStateID, Q.kCGEventSourceStatePrivate)
    assert keys._callback(None, Q.kCGEventKeyDown, e, None) is e
    assert keys.r.commands == []


def test_the_callback_never_reads_the_layout(settings_tmp, monkeypatch):
    monkeypatch.setattr(keymap, "_table", {})
    monkeypatch.setattr(mk.Keys, "_run", lambda self: self.ready_flag.set())
    monkeypatch.setattr(keymap._Layout, "table", lambda self: {17: "t"})
    commands = []
    k = mk.Keys(lambda vk, ch: None, lambda *a: commands.append(a))

    def no_tis(*args):
        raise AssertionError("TIS called in the tap")

    monkeypatch.setattr(keymap._Layout, "__init__", no_tis)
    monkeypatch.setattr(keymap._Layout, "table", no_tis)
    for code, down in ((F18, True), (T, True)):
        k._callback(None, Q.kCGEventKeyDown if down else Q.kCGEventKeyUp, _from_keyboard(code, down), None)
    assert commands == [(False, False, VK["t"], False)]


def test_a_layout_change_reads_the_table_again(monkeypatch):
    monkeypatch.setattr(keymap, "_table", {})
    monkeypatch.setattr(keymap._Layout, "table", lambda self: {12: "a"})  # now French
    keymap.refresh()
    assert keymap.of_key(12) == VK["a"]
    monkeypatch.setattr(keymap._Layout, "table", lambda self: 1 / 0)
    keymap.refresh()  # a failure keeps the old table
    assert keymap.of_key(12) == VK["a"]


def test_secure_input_is_said_once(keys, monkeypatch):
    secure = {"on": True}
    monkeypatch.setattr(mk, "secure_input", lambda: secure["on"])
    said = []
    keys.on_secure = lambda: said.append(1)
    keys._check_secure()
    keys._check_secure()
    assert said == [1]
    secure["on"] = False
    keys._check_secure()
    secure["on"] = True
    keys._check_secure()
    assert said == [1, 1]


def test_secure_input_answers():
    assert mk.secure_input() in (True, False)


def _hold_grillo_and_v(keys):
    """Grillo+V held, and their releases that will never arrive. Returns what on_release says."""
    released = []
    keys.on_release = released.append
    keys._key(True, F18, 0, "")
    keys._key(True, 9, 0, "v")
    assert keys._grillo and released == []
    return released


def test_keys_held_when_the_tap_was_disabled_are_forgotten(keys, monkeypatch):
    """The release went by while the tap was off: without this every key typed later is a command, and is lost."""
    monkeypatch.setattr(mk.Q, "CGEventTapEnable", lambda tap, on: None)
    released = _hold_grillo_and_v(keys)
    keys._enable_again()
    assert released == [VK["v"]] and not keys._down  # the assistant stops listening
    keys.r.commands.clear()
    assert keys._key(True, T, 0, "t") is False
    assert keys.r.commands == [] and keys.r.keys == [(VK["t"], "t")]


def test_a_key_pressed_just_after_a_password_stays_held(keys, monkeypatch):
    monkeypatch.setattr(mk, "secure_input", lambda: False)
    keys._secure = True  # the end of secure input is noticed only at the next check
    released = _hold_grillo_and_v(keys)
    keys._check_secure()
    assert released == [] and keys._grillo


def test_keys_held_when_secure_input_comes_on_are_forgotten(keys, monkeypatch):
    monkeypatch.setattr(mk, "secure_input", lambda: True)
    released = _hold_grillo_and_v(keys)
    keys._check_secure()
    assert released == [VK["v"]] and not keys._grillo
    keys._key(True, F18, 0, "")
    keys._check_secure()  # no change: a key held now stays held
    assert keys._grillo


def test_arrows_of_the_web_with_and_without_option(keys):
    quick = []
    keys.on_quick = lambda ctrl, shift, vk, word=False: quick.append((vk, shift, word))
    keys.quick_ones = frozenset({("bare", VK["destra"]), ("word", VK["destra"])})
    assert keys._key(True, RIGHT, 0, RIGHT_ARROW) is True
    assert keys._key(True, RIGHT, OPTION, RIGHT_ARROW) is True
    assert quick == [(VK["destra"], False, False), (VK["destra"], False, True)]


def test_right_held_in_browse_mode_gives_one_quick_per_repeat(keys):
    from grillo import web

    quick = []
    keys.on_quick = lambda ctrl, shift, vk, word=False: quick.append(vk)
    keys.quick_ones = web._NAVIGATION_KEYS

    def down(repeat):
        e = _from_keyboard(RIGHT, True)
        Q.CGEventSetIntegerValueField(e, Q.kCGKeyboardEventAutorepeat, repeat)
        return keys._callback(None, Q.kCGEventKeyDown, e, None)

    assert down(0) is None and down(1) is None and down(1) is None
    assert quick == [VK["destra"]] * 3
