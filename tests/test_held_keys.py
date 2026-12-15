# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The keys held when Windows changes desktop (Win+L, Ctrl+Alt+Del, a UAC prompt): their release goes to the other
desktop, so the hook must forget them. Without a real hook: these tests run everywhere."""

import collections
from types import SimpleNamespace

import pytest

from grillo import key_guard
from grillo import keys as keys_module

GRILLO, V, A, CTRL = 0x2D, 0x56, 0x41, 0x11


@pytest.fixture
def keys(settings_tmp, monkeypatch):
    monkeypatch.setattr(keys_module.Keys, "_run", lambda self: None)
    monkeypatch.setattr(keys_module.Keys, "_character", lambda self, vk, scan: "")
    heard = SimpleNamespace(keys=[], commands=[], released=[])
    k = keys_module.Keys(lambda vk, ch: heard.keys.append(vk), lambda *a: heard.commands.append(a))
    k.on_release = heard.released.append
    k.grillo = (GRILLO,)
    return k, heard


def _press(k, vk, down=True):
    return k._key(down, SimpleNamespace(vk=vk, flags=0, scan=0))


@pytest.fixture
def guard(keys, monkeypatch):
    g = key_guard.Guard.__new__(key_guard.Guard)
    g.keys, g.raw_count, g._counts = keys[0], 0, collections.deque(maxlen=3)
    front = SimpleNamespace(secure=False)
    monkeypatch.setattr(key_guard.input_desktop, "secure_in_front", lambda: front.secure)
    return g, front


def test_after_the_lock_screen_the_keys_are_typed_again(keys, guard):
    (k, heard), (g, front) = keys, guard
    g.watch_desktop()
    _press(k, CTRL)
    _press(k, GRILLO)
    assert _press(k, V) and heard.commands == [(True, False, V, False)]
    front.secure = True                    # the releases go to Winlogon
    g.watch_desktop()
    assert heard.released == [V]           # the assistant stops listening
    front.secure = False
    g.watch_desktop()
    assert not _press(k, A) and heard.keys[-1] == A and len(heard.commands) == 1
    assert k._down == {A}                  # Ctrl is no longer held either


def test_a_release_that_arrives_after_all_is_not_said_twice(keys):
    k, heard = keys
    _press(k, GRILLO)
    _press(k, V)
    k.forget_held()
    assert not _press(k, V, down=False) and heard.released == [V]
    assert _press(k, GRILLO, down=False) and k._last_stroke == (0, 0.0)    # nor is it a press of Grillo alone


def test_the_check_of_every_second_sees_the_change_too(keys, guard):
    k, (g, front) = keys[0], guard
    g.check()
    _press(k, GRILLO)
    front.secure = True
    g.check()
    assert k._grillo == 0 and len(g._counts) == 0


def test_the_copy_on_the_secure_desktop_keeps_its_keys(keys, guard):
    """The reader of the UAC prompt lives there: that desktop in front is its normal state, not a change."""
    k, (g, front) = keys[0], guard
    front.secure = True
    g.watch_desktop()
    _press(k, GRILLO)
    g.watch_desktop()
    assert k._grillo == GRILLO


def test_the_fast_timer_only_looks_at_the_desktop(guard, monkeypatch):
    g, front = guard
    seen = []
    monkeypatch.setattr(g, "check", lambda: seen.append("check"))
    monkeypatch.setattr(g, "watch_desktop", lambda: seen.append("desktop"))
    g._window(0, key_guard._WM_TIMER, key_guard._DESKTOP_TIMER, 0)
    g._window(0, key_guard._WM_TIMER, key_guard._CHECK_TIMER, 0)
    assert seen == ["desktop", "check"]
