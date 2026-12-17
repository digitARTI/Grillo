# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""When the reading of a web page is done again, at a key."""

import time
from types import SimpleNamespace

import pytest

from grillo import web


@pytest.mark.parametrize(("age", "reading_ms", "again"), [
    (4.0, 400, False), (6.0, 400, True),      # a normal page: after web.reread_after
    (6.0, 4000, False), (21.0, 4000, True),   # one that takes 4 seconds to read: not before 20
])
def test_a_heavy_page_is_reread_less_often(monkeypatch, age, reading_ms, again):
    monkeypatch.setattr(web, "OLD_VALUE", 5.0)
    asked = []
    index = SimpleNamespace(hwnd=7, when=time.perf_counter() - age, ms=100, ms_total=reading_ms)
    web.Page._if_stale(SimpleNamespace(_request=asked.append), index)
    assert asked == ([7] if again else [])
