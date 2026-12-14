# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo tells Windows it reads the secure desktop (grillo/ease_of_access.py). The registry and Win+U are replaced
here; the registered check and the supervisor are in test_ease_of_access_windows.py."""

from pathlib import Path

from grillo import ease_of_access

ROOT = Path("C:/Program Files/Grillo")


def _boom(*_a):
    raise AssertionError("must not be called")


def test_wanted_matrix():
    def call(enabled=True, **kw):
        args = dict(all_users=lambda r: True, registered=lambda r: True, other_reader=lambda: None)
        args.update(kw)
        return ease_of_access.wanted(ROOT, enabled, **args)

    assert call() is True
    assert call(enabled=False) is False
    assert call(registered=lambda r: False) is False
    assert call(all_users=lambda r: False, registered=_boom) is False   # not even the registry
    assert call(other_reader=lambda: "NVDA") is False
    assert call(other_reader=lambda: "JAWS") is False


def test_registered_here_reads_the_registry_only_for_all_users():
    """The ATs key is this install's: also with the setting off (the supervisor then tells the copy it is off)."""
    assert ease_of_access.registered_here(ROOT, registered=lambda r: True, all_users=lambda r: True) is True
    assert ease_of_access.registered_here(ROOT, registered=lambda r: False, all_users=lambda r: True) is False
    assert ease_of_access.registered_here(ROOT, registered=_boom, all_users=lambda r: False) is False


def test_other_reader_names():
    assert ease_of_access.other_reader(lambda: {"explorer.exe", "nvda.exe"}) == "NVDA"
    assert ease_of_access.other_reader(lambda: {"jfw.exe"}) == "JAWS"
    assert ease_of_access.other_reader(lambda: {"narrator.exe", "explorer.exe"}) is None


def test_notify_writes_then_presses():
    calls = []
    ease_of_access.notify(True, lambda v: calls.append(("write", v)), lambda: calls.append("press"))
    ease_of_access.notify(False, lambda v: calls.append(("write", v)), lambda: calls.append("press"))
    assert calls == [("write", 3), "press", ("write", 2), "press"]


def test_notify_error_is_only_logged(caplog):
    def refuse(_v):
        raise OSError("no")

    ease_of_access.notify(True, refuse, _boom)   # does not raise
    assert "Windows was not told" in caplog.text
