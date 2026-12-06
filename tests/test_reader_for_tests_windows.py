# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Lettore.per_prove: il lettore vero con tutto il suo stato, ma senza thread, ganci, voce né dispositivi.
È quello di conftest.lettore_finto: un campo nuovo del lettore arriva da sé anche nelle prove."""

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
