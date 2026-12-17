# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Keys as the reader moves with them: shared by reader.py and reader_braille.py."""

from .platform import events


AFTER_KEY = 0.12  # seconds: safety net if no event arrives after a key

# Keys that move the cursor in the text -> what to read next (with Ctrl, without Ctrl).
_MOVES = {0x25: (events.WORD, events.CHARACTER), 0x27: (events.WORD, events.CHARACTER),
           0x26: (events.LINE, events.LINE), 0x28: (events.LINE, events.LINE),
           0x21: (events.LINE, events.LINE), 0x22: (events.LINE, events.LINE),
           0x24: (events.LINE, events.CHARACTER), 0x23: (events.LINE, events.CHARACTER),
           0x2E: (events.CHARACTER, events.CHARACTER)}

_EXTENDED, _KEY_UP = 1, 2  # KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP
