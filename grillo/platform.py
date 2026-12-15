# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader's engines for the system it runs on: the elements and the text (events) and the keyboard (Keys).

On Windows grillo/events.py (UI Automation) and grillo/keys.py (the keyboard hook); on macOS grillo/mac/events.py
(AXUIElement) and grillo/mac/keys.py (the event tap). Both pairs have the same functions and answers, so reader.py
works the same on both. What macOS does not have yet (the Java bridge, the NVDA and JAWS receivers, the web pages'
browse mode, the braille bars, the touchpad) the reader keeps off with Off.
"""

import sys

MAC = sys.platform == "darwin"

if MAC:
    from .mac import events
    from .mac.keys import Keys
else:
    from . import events  # noqa: F401  (on every other system: Windows, and the tests elsewhere)
    from .keys import Keys  # noqa: F401


def _nothing(*args, **kwargs) -> None:
    return None


class Off:
    """An engine the system does not have: every method does nothing and answers None, and the page is never
    there (index None, not typing, not inside), so the rest of the reader runs unchanged."""

    index = None
    typing = False
    inside = False

    def __getattr__(self, name: str):
        if name.startswith("__"):
            raise AttributeError(name)  # copy, pickle and the like see an ordinary object
        return _nothing
