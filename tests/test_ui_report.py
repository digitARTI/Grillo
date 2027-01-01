# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""«Report a problem» and «Record a problem» in the Grillo menu."""

import re
from types import SimpleNamespace

import pytest
from conftest import import_or_skip

import_or_skip("PySide6")

from grillo import ui  # noqa: E402
from grillo.i18n import _  # noqa: E402


@pytest.mark.parametrize("what, mode", [("segnala", "foto"), ("registra", "registra")])
def test_the_items_ask_the_supervisor(what, mode):
    sent = []
    ui.Interface.open_(SimpleNamespace(send=lambda a, m: sent.append((a, m))), what)
    assert sent == [("supervisore", {"t": "segnala", "modo": mode})]


def test_the_items_are_before_the_diagnostics_on_windows_and_on_the_mac():
    keys = [k for k, __ in ui.MENU_ITEMS]
    if ui.sys.platform in ("win32", "darwin"):
        i = keys.index("diagnostica")
        assert keys[i - 2:i] == ["segnala", "registra"]
    else:
        assert not {"segnala", "registra"} & set(keys)


def test_the_underlined_letters_are_not_repeated(language):
    items = [_(text) for __, text in [*ui.MENU_ITEMS, *ui.REPORT_ITEMS]]
    letters = [m.group(1).lower() for m in (re.search("&(.)", t) for t in dict.fromkeys(items)) if m]
    assert len(letters) == len(set(letters)), letters
    if language == "it":
        assert "&Segnala un problema" in items and "Registra un problema" in items
