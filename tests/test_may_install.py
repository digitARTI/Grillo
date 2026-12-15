# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Who is offered the full installer by Grillo plus U (Supervisor._may_install)."""

from types import SimpleNamespace

import pytest

from grillo import supervisor


@pytest.mark.parametrize("token, all_users, offered", [
    ("limited", False, True), ("limited", True, True),      # an administrator with UAC: the installer asks Windows
    ("standard", False, True), ("standard", True, False),   # it would make a second, per-user install
    ("elevated", False, False), ("elevated", True, False),  # it would not start Grillo again
])
def test_who_may_install(monkeypatch, token, all_users, offered):
    monkeypatch.setattr(supervisor.install_mode, "all_users", lambda root: all_users)
    assert supervisor.Supervisor._may_install(SimpleNamespace(_token=lambda: token)) is offered
