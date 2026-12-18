# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader's safety net on macOS: the Caps Lock remap (Caps Lock -> F18) and the VoiceOver switch.

The reader takes Caps Lock as its modifier and turns VoiceOver off while it runs. Whatever happens, both must be
put back: restore() is called when the reader is gone.
"""

import json
import logging
import re
import subprocess
import time

log = logging.getLogger("grillo.mac")

CAPS_LOCK = 0x700000039  # HID usage: keyboard page, Caps Lock
F18 = 0x70000006D  # HID usage: keyboard page, F18
_SRC = "HIDKeyboardModifierMappingSrc"
_DST = "HIDKeyboardModifierMappingDst"
GRILLO_PAIR = {_SRC: CAPS_LOCK, _DST: F18}
_PAIR = re.compile(r"HIDKeyboardModifierMapping(Src|Dst)\s*=\s*(\d+)")
_KEY = "HIDKeyboardModifierMapping"
_EMPTY = re.compile(r"\(null\)|\(\s*\)|")  # what hidutil says when there are no mappings


QUIT_WITHIN = 3  # seconds to end VoiceOver: the guardian is already watching while the reader starts
# Measured 18/12/2026: a VoiceOver just started ignores SIGTERM for 2-3 s (once 15 s), so it is sent again.
OFF_WITHIN = 20.0   # seconds at most to see VoiceOver gone
AGAIN_EVERY = 0.5   # seconds between two signals


def _run(args: list[str], timeout: float = 15) -> str:
    """Runs a command and returns its output; raises if it fails or outlives timeout. The only door to the system
    (replaced in tests)."""
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=True).stdout


def _mappings() -> list[dict]:
    """The key mappings now in force, as read from `hidutil property --get UserKeyMapping` ((null) = none).
    Raises ValueError if the answer speaks of mappings that cannot all be read: writing back what was understood
    would wipe the user's own mappings."""
    out = _run(["hidutil", "property", "--get", "UserKeyMapping"])
    if _EMPTY.fullmatch(out.strip()):
        return []
    found = []
    current: dict = {}
    for kind, number in _PAIR.findall(out):
        current[_KEY + kind] = int(number)
        if len(current) == 2:
            found.append(current)
            current = {}
    if _KEY in out and (not found or current or out.count(_KEY) != 2 * len(found)):
        raise ValueError(f"hidutil: key mappings not understood: {out!r}")
    return found


def caps_lock_remapped() -> bool:
    """True if Grillo's pair (Caps Lock -> F18) is in force."""
    return GRILLO_PAIR in _mappings()


def remap_caps_lock(on: bool) -> None:
    """Adds or removes only Grillo's pair, leaving any other mapping of the user as it is. Writes nothing if the
    mappings are already as wanted, or if they cannot be read (then _mappings() raises)."""
    current = _mappings()
    others = [m for m in current if m != GRILLO_PAIR]
    wanted = others + [dict(GRILLO_PAIR)] if on else others
    if wanted == current:
        return
    _run(["hidutil", "property", "--set", json.dumps({"UserKeyMapping": wanted})])


def voiceover_running() -> bool:
    """True if the VoiceOver process is running."""
    try:
        return bool(_run(["pgrep", "-x", "VoiceOver"]).strip())
    except (OSError, subprocess.SubprocessError):
        return False  # pgrep exits 1 when there is none


def voiceover(on: bool) -> None:
    """Turns VoiceOver on or off. Off ends its process, each command within QUIT_WITHIN seconds: an AppleScript
    "quit" would ask the user for the Automation permission and wait for the answer. A VoiceOver just started (by the
    guardian, after a fall of the reader) ignores the signal for a while: it is sent again until VoiceOver has gone,
    at most OFF_WITHIN seconds. VoiceOver already off is not an error; raises subprocess.SubprocessError if it could
    not be ended."""
    if on:
        _run(["open", "-b", "com.apple.VoiceOver"])
        return
    end = time.monotonic() + OFF_WITHIN
    while True:
        try:
            _run(["pkill", "-x", "VoiceOver"], timeout=QUIT_WITHIN)
        except subprocess.CalledProcessError as e:
            if e.returncode != 1:  # 1: no such process, VoiceOver is already off
                raise
            return
        time.sleep(AGAIN_EVERY)
        if not voiceover_running():
            return
        if time.monotonic() > end:
            raise subprocess.SubprocessError(f"VoiceOver still running after {OFF_WITHIN:.0f} s")


def restore() -> None:
    """Puts the system back: removes Grillo's Caps Lock pair and turns VoiceOver on. Never raises."""
    for step in (lambda: remap_caps_lock(False), lambda: voiceover(True)):
        try:
            step()
        except Exception:
            log.exception("restore: a step failed")
