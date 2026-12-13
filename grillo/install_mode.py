# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Install mode: per user (the default) or for all users.

The all-users install carries a marker file in its folder; without it, everything stays in the
install folder, as always. Standard library only: the system task (apply_pending.py, as SYSTEM) imports it, and
importing grillo.settings would open a settings file.
"""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # the same as settings.ROOT

MARKER = "all-users.json"


def all_users(root: Path | None = None) -> bool:
    return ((root or ROOT) / MARKER).exists()


def data_dir(root: Path | None = None) -> Path:
    """Where the user's data lives: the install folder, or %LOCALAPPDATA%\\Grillo (created if missing)."""
    root = root or ROOT
    if not all_users(root):
        return root
    path = Path(os.environ["LOCALAPPDATA"]) / "Grillo"
    path.mkdir(parents=True, exist_ok=True)
    return path


def state_dir(root: Path | None = None) -> Path:
    """Where the update state lives: <root>/aggiornamenti, or %PROGRAMDATA%\\Grillo\\stato."""
    root = root or ROOT
    if not all_users(root):
        return root / "aggiornamenti"
    return Path(os.environ["PROGRAMDATA"]) / "Grillo" / "stato"


def inbox_dir() -> Path:
    """Where downloaded updates arrive (all-users install): %PROGRAMDATA%\\Grillo\\arrivo."""
    return Path(os.environ["PROGRAMDATA"]) / "Grillo" / "arrivo"
