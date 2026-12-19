# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader inside the whole Grillo on the Mac: what changes from Windows."""

from types import SimpleNamespace

from conftest import _FakeVoice

from grillo import reader
from grillo.i18n import _


def test_update_on_mac_says_git_pull(monkeypatch):
    voice = _FakeVoice()
    r = reader.Reader.for_tests(voice)
    sent = []
    r.channel, r.ui_alive = SimpleNamespace(send=sent.append), True
    monkeypatch.setattr(reader.platform, "MAC", True)

    r.update()

    assert sent == []
    assert voice.spoken == [_("On the Mac Grillo is updated from its source code: git pull.")]


def test_on_mac_option_and_an_arrow_read_the_word(monkeypatch):
    """Option+arrow moves by word on the Mac (Ctrl+arrow changes Space): the word is read, not the character."""
    r = reader.Reader.for_tests(_FakeVoice())
    r._last_element = {"tipo": 50004}  # a field
    monkeypatch.setattr(reader.platform, "MAC", True)
    r._key(0x27, "", 1.0, alt=True)
    assert r._read == (reader.events.WORD, 1.0)
    r._key(0x25, "", 2.0, alt=True)
    assert r._read == (reader.events.WORD, 2.0)
    r._key(0x27, "", 3.0)
    assert r._read == (reader.events.CHARACTER, 3.0)


def test_on_windows_alt_and_an_arrow_are_not_by_word(monkeypatch):
    r = reader.Reader.for_tests(_FakeVoice())
    r._last_element = {"tipo": 50004}
    monkeypatch.setattr(reader.platform, "MAC", False)
    r._key(0x27, "", 1.0, ctrl=True)
    assert r._read == (reader.events.WORD, 1.0)
    r._key(0x27, "", 2.0, alt=True)
    assert r._read == (reader.events.CHARACTER, 2.0)
