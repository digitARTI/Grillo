# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Reader.for_tests: the real Reader with all its state, but without threads, hooks, voice or devices.
It is the one in conftest.fake_reader: a new Reader field shows up by itself in the tests too."""

import sys
import threading
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


class Speaker:
    def __init__(self):
        self.spoken = []

    def say(self, text, *a, **k):
        self.spoken.append(text)


def test_for_tests_starts_nothing(settings_tmp):
    from grillo import reader

    before = threading.active_count()
    l = reader.Reader.for_tests(Speaker())
    assert threading.active_count() == before
    assert l.keys is None and l.java is None and l.bars is None and l.channel is None


def test_for_tests_has_the_reader_state(settings_tmp):
    from grillo import reader

    l = reader.Reader.for_tests(Speaker())
    assert l._q.empty() and not l.closed.is_set() and l.module is l.app_modules.default
    assert l.rotor is not None and l._typing is not None and l._bar_map is not None
    assert (l._open_request, l._window_generation, l._last_element, l._line) == (0, 0, None, None)


def test_for_tests_does_not_look_at_the_foreground(settings_tmp):
    from grillo import reader

    l = reader.Reader.for_tests(Speaker())
    console = {"classe": "", "tipo": 50030}
    assert l.app_modules.for_device(console, 1).name == "predefinito"


def test_with_the_reader_for_tests_the_commands_work(settings_tmp, language):
    from grillo import reader
    from grillo.i18n import _

    l = reader.Reader.for_tests(Speaker())
    l.web = SimpleNamespace(index=None, typing=False, inside=False)
    l.read_time()
    assert l.voice.spoken and l.voice.spoken[0].startswith(_("It is {hour}:{minute:02d}, {weekday} {month} {day}")
                                                       .split("{")[0])
    if language == "it":
        assert l.voice.spoken[0].startswith("Sono le")


def test_p_is_read_position(settings_tmp):
    from grillo import commands
    from grillo.keys import VK

    assert commands._commands()[(False, False, VK["p"])][0] == "read_position"
    assert "read_position" in [c for _title, ids in commands._categories() for c in ids]
    assert "read_position" in commands._explanations()


def test_without_a_position_it_says_so(settings_tmp, language):
    from grillo import reader
    from grillo.i18n import _

    l = reader.Reader.for_tests(Speaker())
    l.read_position()
    assert l.voice.spoken == [_("No position in this program")]


def test_a_second_press_asks_for_the_detail(settings_tmp, monkeypatch):
    from grillo import reader

    l = reader.Reader.for_tests(Speaker())
    l.module = SimpleNamespace(report=lambda level: f"level {level}")
    now = [100.0]
    monkeypatch.setattr(reader.time, "monotonic", lambda: now[0])
    l.read_position()
    now[0] += reader.DOUBLE_PRESS / 2
    l.read_position()
    now[0] += reader.DOUBLE_PRESS * 2   # too late: starts over from level 1
    l.read_position()
    assert l.voice.spoken == ["level 1", "level 2", "level 1"]


def test_the_module_can_give_the_status_bar(settings_tmp, monkeypatch):
    from grillo import reader

    l = reader.Reader.for_tests(Speaker())
    monkeypatch.setattr(reader, "_foreground", lambda: 7)
    monkeypatch.setattr(reader.events, "status_bar", lambda hwnd: "from UI Automation")
    l.module = SimpleNamespace(status_bar=lambda window: f"module, window {window}")
    l.read_status_bar()
    l.module = SimpleNamespace(status_bar=lambda window: None)   # none of its own: the reader looks for it
    l.read_status_bar()
    assert l.voice.spoken == ["module, window 7", "from UI Automation"]


def test_follow_element_toggles_on_the_default_module(settings_tmp, monkeypatch):
    from grillo import reader

    l = reader.Reader.for_tests(Speaker())
    monkeypatch.setattr(reader, "_foreground", lambda: 7)
    d = {"id_auto": "161", "nome": "Posizione", "tipo": 50004}
    monkeypatch.setattr(l, "_element_here", lambda: d)
    asked = []
    default = l.app_modules.default
    monkeypatch.setattr(default, "toggle_follow", lambda el, window: asked.append((el, window)) or "Seguo Posizione")
    monkeypatch.setattr(default, "fields", lambda window: [])
    l.module = default
    l.follow_element()
    assert l.voice.spoken == ["Seguo Posizione"] and asked == [(d, 7)]


def test_follow_element_in_a_program_with_its_own_module(settings_tmp, monkeypatch, language):
    from grillo import reader
    from grillo.i18n import _

    l = reader.Reader.for_tests(Speaker())
    monkeypatch.setattr(l, "_element_here", lambda: {"id_auto": "1"})
    l.module = SimpleNamespace(name="audacity")
    l.follow_element()
    monkeypatch.setattr(l, "_element_here", lambda: None)
    l.follow_element()
    assert l.voice.spoken == [_("Grillo already has its own support for this program"), _("No element")]
