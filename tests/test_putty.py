# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""PuTTY gives no text: nothing tells a letter that is shown from a password, so what is typed is not said."""

import sys
from types import SimpleNamespace

import pytest

from grillo.app_modules import Registry
from grillo.app_modules.putty import PuttyModule

TERMINAL = {"classe": "PuTTY", "tipo": 50032, "hwnd": 7}


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_only_the_terminal_of_putty_has_the_module():
    registry = Registry.stock(SimpleNamespace(web=None, keys=None, java=None), window_name=lambda h: "putty")
    assert registry.for_device(dict(TERMINAL), 7).name == "putty"
    for class_name in ("PuTTYConfigBox", "Edit", ""):
        assert registry.for_device({"classe": class_name, "tipo": 50032}, 7).name != "putty"


def test_what_is_typed_is_never_said():
    """True: the reader forgets the key, for the echo of the characters, of the words, for braille."""
    module = PuttyModule(SimpleNamespace())
    for character in "aX0* ~":
        assert module.typed(ord(character.upper()), character, 1.0)
    assert module.typed(0x08, "", 1.0)
    for other in (0x26, 0x70, 0x10):       # an arrow, F1, Shift: as everywhere
        assert not module.typed(other, "", 1.0)
