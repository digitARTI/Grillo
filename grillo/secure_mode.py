# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Whether this process is the copy of Grillo on the secure desktop (secure_desktop.py), and its fixed values.

Standard library only, imports nothing: elevation.protected_process() reads ACTIVE.
"""

ACTIVE: bool = False
EVERY = 0.2        # seconds between two looks at the input desktop
MAX_LIFE = 900.0   # seconds: the copy never lives longer than this

_VALUES: dict[str, object] = {}


def activate(values: dict[str, object]) -> None:
    """From now on this process is the secure copy, with these values (a copy is kept)."""
    global ACTIVE, _VALUES
    _VALUES = dict(values)
    ACTIVE = True


def values() -> dict[str, object]:
    """A copy of the values given to activate()."""
    return dict(_VALUES)
