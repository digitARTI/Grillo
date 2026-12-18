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
