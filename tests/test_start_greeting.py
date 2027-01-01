# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What the reader says when it starts (reader_start._greeting): on Windows, last, the reminder to try Grillo as
administrator; not when it already is, nor when only the core started again."""

from types import SimpleNamespace

import pytest

from grillo import core_launch, reader_start
from grillo.i18n import _

TIP = "If you have trouble reading an app, try restarting Grillo as administrator."


@pytest.fixture
def greeting(monkeypatch):
    monkeypatch.delenv("GRILLO_RESTARTED", raising=False)

    def said(token="limited", windows=True, with_channel=True, keys=True, others=()):
        monkeypatch.setattr(reader_start, "WINDOWS", windows)
        monkeypatch.setattr(reader_start.platform, "MAC", not windows)
        monkeypatch.setattr(core_launch, "token_kind", lambda: token)
        reader = SimpleNamespace(keys=SimpleNamespace(ok=keys, grillo_name="Caps Lock"))
        return reader_start._greeting(reader, with_channel, list(others))
    return said


@pytest.mark.parametrize("token", ["limited", "standard"])
@pytest.mark.parametrize("with_channel", [True, False])
def test_the_start_ends_with_the_reminder(greeting, token, with_channel):
    text = greeting(token, with_channel=with_channel, others=["NVDA"])
    assert text.endswith(" " + _(TIP)) and text.count(_(TIP)) == 1
    assert "NVDA" in text  # what was said before is still said, and first


def test_no_reminder_when_grillo_is_already_administrator(greeting):
    assert greeting("elevated") == _("Grillo is on. Press Grillo plus 1 for commands, plus N for the menu.")


def test_no_reminder_when_only_the_core_started_again(greeting, monkeypatch):
    monkeypatch.setenv("GRILLO_RESTARTED", "1")
    assert greeting() == _("The Grillo reader has restarted.")


def test_no_reminder_on_the_mac(greeting):
    assert _(TIP) not in greeting(windows=False)


def test_no_reminder_when_the_keyboard_does_not_work(greeting):
    """There Grillo says to close it and open it again: one thing to do, not two, and no key could stop the voice."""
    assert greeting(keys=False) == _("Warning: the Grillo keyboard is not working. Close Grillo and open it again.")
