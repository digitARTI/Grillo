# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Waiting for the permissions of Privacy and security on macOS, so that nobody has to close Grillo and open it again.

A process does not see a permission given after it started, and a reader that started without them neither hears the
keys nor reads the windows: the first-run guide would open on a reader that does not read it. The supervisor follows
the permissions from outside (follow): it asks for them one after the other, each when the one before has been given,
and when there is nothing more to wait for it starts the reader and the assistant again. Each look (probe) is a
process of its own, which sees the permissions as they are now.
"""

import logging
import subprocess
import sys
import time
from typing import Callable

from . import permissions
from ..i18n import _

log = logging.getLogger("grillo.mac")

EVERY = 2.0          # seconds between two looks
EAGER_FOR = 600.0    # after these seconds without the permissions, the looks become rare
LAZY_EVERY = 10.0
SCREEN_WAIT = 60.0   # Screen recording is not needed to read: after these seconds Grillo goes on without it
PROBE_WITHIN = 10.0

# No PyObjC here: it would take half a second of processor at every look.
_PROBE = (
    "import ctypes\n"
    "a = ctypes.CDLL('/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices')\n"
    "g = ctypes.CDLL('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')\n"
    "for f in (a.AXIsProcessTrusted, g.CGPreflightListenEventAccess, g.CGPreflightScreenCaptureAccess):\n"
    "    f.restype = ctypes.c_bool\n"
    "print(int(a.AXIsProcessTrusted()), int(g.CGPreflightListenEventAccess()), "
    "int(g.CGPreflightScreenCaptureAccess()))\n")
_NAMES = ("accessibility", "input", "screen")


def probe(keys: bool = True) -> list[str] | None:
    """The permissions not given now, in the order of permissions.missing. keys: the reader runs, and Input monitoring
    counts. None: the look failed, nothing is known."""
    try:
        out = subprocess.run([sys.executable, "-E", "-s", "-c", _PROBE], capture_output=True, text=True,
                             timeout=PROBE_WITHIN).stdout.split()
        given = [int(n) for n in out]
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        log.info("The permissions were not looked at: %s", e)
        return None
    if len(given) != len(_NAMES):
        return None
    return [name for name, yes in zip(_NAMES, given) if not yes and (keys or name != "input")]


def message(which: str, in_a_row: bool) -> str:
    """What to say when which becomes the next one to give. in_a_row: after another one given in this run."""
    text = permissions.app_message(which)
    if which == "screen" and in_a_row:
        text += " " + _("Without it, Grillo goes on all the same in one minute.")
    return text


def follow(first: list[str], look: Callable[[], list[str] | None], say: Callable[[str], None],
           open_pane: Callable[[str], None], wait: Callable[[float], bool],
           clock: Callable[[], float] = time.monotonic) -> set[str] | None:
    """Follows the permissions missing at the start (first, not empty: its first one has already been said) until
    there is nothing more to wait for, and returns the ones given meanwhile. Each next one is said, and its page
    opened, when the one before has been given. Screen recording is waited for SCREEN_WAIT seconds from when it became
    the only one missing. wait(seconds): true if Grillo is closing, and then None is returned."""
    asked = first[0]
    started = clock()
    screen_since = started if asked == "screen" else None
    while True:
        if wait(EVERY if clock() - started < EAGER_FOR else LAZY_EVERY):
            return None
        now = look()
        if now is None:
            continue
        if not now:
            return set(first)
        if now[0] != asked:
            asked = now[0]
            say(message(asked, in_a_row=True))
            open_pane(asked)
            if asked == "screen":
                screen_since = clock()
        if asked == "screen" and clock() - screen_since >= SCREEN_WAIT:
            return set(first) - set(now)
