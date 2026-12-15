# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader asks the platform for the window in front, its title and process, the mouse and the idle time:
on Windows the user32 calls of always, on macOS grillo/desktop.py."""

import sys

import pytest


@pytest.fixture
def reader():
    return pytest.importorskip("grillo.reader")


def test_the_reader_asks_the_platform_for_the_window_in_front(fake_reader, reader, monkeypatch):
    monkeypatch.setattr(reader, "_foreground", lambda: 42)
    monkeypatch.setattr(reader, "_title", lambda w: f"window {w}")
    fake_reader.read_title()
    assert "window 42" in fake_reader.voice.spoken


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS")
def test_on_the_mac_the_window_comes_from_desktop(reader, monkeypatch):
    monkeypatch.setattr(reader.desktop, "foreground", lambda: 7)
    assert reader._foreground() == 7


@pytest.mark.skipif(sys.platform == "win32", reason="Windows uses a named mutex")
def test_a_second_reader_does_not_get_the_reader_lock(reader, tmp_path):
    first = reader._reader_lock(tmp_path)
    assert first is not None
    try:
        assert reader._reader_lock(tmp_path) is None  # another reader is open
        assert (tmp_path / "reader.lock").exists() and not (tmp_path / "grillo.lock").exists()
    finally:
        first.close()
    again = reader._reader_lock(tmp_path)  # the first one has gone: the lock is free again
    assert again is not None
    again.close()
