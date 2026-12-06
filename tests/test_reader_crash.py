# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""A crash of the reader's main still gives an exit code (the caller then ends through _end(at_once=True))."""

import logging

import pytest

pytest.importorskip("psutil")  # grillo.__main__ imports it; the CI does not have it

from grillo.__main__ import _run_reader  # noqa: E402


def test_a_crash_is_logged_and_gives_a_non_zero_code(caplog):
    def boom(with_channel):
        raise RuntimeError("boom")

    with caplog.at_level(logging.ERROR):
        assert _run_reader(boom, False) == 1
    assert any("crashed" in r.message for r in caplog.records)


def test_a_normal_return_and_an_exit_keep_their_codes():
    def ok(with_channel):
        assert with_channel is True

    def leave(with_channel):
        raise SystemExit(3)

    assert _run_reader(ok, True) == 0
    assert _run_reader(leave, False) == 3
