# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""key_guard.protected on macOS: the reader asks it at every new window, and macOS has no windows protected from Grillo
as Windows has (UIPI). Seen live: it reached for kernel32 and every focus in a new window failed."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")


def test_no_window_is_protected_on_the_mac():
    from grillo import key_guard

    assert key_guard.protected(7) is False
    assert key_guard.protected(0) is False
