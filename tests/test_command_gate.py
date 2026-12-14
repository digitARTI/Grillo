# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""command_gate: which commands from the channel may not act when an administrator's app is in front.

The classification test needs commands (which loads user32): only on Windows. The rest runs everywhere.
"""

import sys

import pytest

from grillo import command_gate, elevation


def test_every_command_is_classified():
    if sys.platform != "win32":
        pytest.skip("serve Windows")
    from grillo import commands

    ids = {c[0] for c in commands.COMMANDS.values()}
    assert command_gate.ACTING | command_gate.READING == ids
    assert not command_gate.ACTING & command_gate.READING


def test_every_command_is_classified_for_the_secure_desktop():
    assert command_gate.SECURE_DESKTOP | command_gate.SECURE_REFUSED == command_gate.ACTING | command_gate.READING
    assert not command_gate.SECURE_DESKTOP & command_gate.SECURE_REFUSED


def test_secure_desktop_never_acts():
    assert not command_gate.SECURE_DESKTOP & command_gate.ACTING
    assert "review" not in command_gate.SECURE_DESKTOP
    assert command_gate.secure_allowed("read_focus")
    assert not command_gate.secure_allowed("review")
    assert not command_gate.secure_allowed("object_activate")


def test_allowed_matrix():
    for name in command_gate.ACTING:
        assert command_gate.allowed(name, False, lambda: True)
        assert not command_gate.allowed(name, True, lambda: True)
        assert not command_gate.allowed(name, True, lambda: None)
        assert command_gate.allowed(name, True, lambda: False)
    for name in command_gate.READING:
        for front in (True, None, False):
            assert command_gate.allowed(name, True, lambda: front)


def test_foreground_is_not_asked_when_not_needed():
    def boom():
        raise AssertionError("asked for nothing")

    assert command_gate.allowed("object_activate", False, boom)
    assert command_gate.allowed("read_focus", True, boom)


def test_input_allowed_outside_channel(monkeypatch):
    monkeypatch.setattr(elevation, "has_ui_access", lambda: True)
    monkeypatch.setattr(elevation, "foreground_elevated", lambda: True)
    assert command_gate.input_allowed()


@pytest.mark.parametrize("access, front, expected",
                         [(True, True, False), (True, None, False), (True, False, True), (False, True, True)])
def test_input_allowed_in_channel(monkeypatch, access, front, expected):
    monkeypatch.setattr(elevation, "has_ui_access", lambda: access)
    monkeypatch.setattr(elevation, "foreground_elevated", lambda: front)
    token = command_gate.from_channel.set(True)
    try:
        assert command_gate.input_allowed() is expected
    finally:
        command_gate.from_channel.reset(token)
    assert command_gate.input_allowed()
