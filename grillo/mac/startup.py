# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader's start and exit on macOS: the permissions, VoiceOver, the Caps Lock remap and the guardian.

begin() is called before the reader starts and Session.end() when it leaves, whatever happens in between. The
guardian (guardian.py) starts first: from then on, if the reader dies or hangs, the keyboard and VoiceOver are
put back. A thread beats the heartbeat every second; end() stops it before saying bye, so no late beat follows.
"""

import logging
import threading
from pathlib import Path
from typing import Callable

from . import guardian, permissions, safety
from ..i18n import _
from ..settings import read

log = logging.getLogger("grillo.mac")

BEAT_EVERY = 1.0  # seconds; the guardian waits 5 before judging the reader hung
_WITH_CAPS_LOCK = ("capslock", "both")  # the Grillo keys that need Caps Lock remapped to F18


class Session:
    """What begin() changed, to put back in end()."""

    def __init__(self, heartbeat: Path, remapped: bool, voiceover_was_on: bool):
        self.heartbeat = heartbeat
        self.remapped = remapped
        self.voiceover_was_on = voiceover_was_on
        self._stop = threading.Event()
        self._ended = False
        self._thread = threading.Thread(target=self._beat, name="battito", daemon=True)
        self._thread.start()

    def _beat(self) -> None:
        while not self._stop.wait(BEAT_EVERY):
            try:
                guardian.beat(self.heartbeat)
            except Exception:
                log.exception("Heartbeat not written")

    def end(self) -> None:
        """The reader leaves on purpose: the beat stops, the guardian is told bye, Caps Lock is put back and
        VoiceOver comes back if it was on when Grillo started. Never raises; a second call does nothing."""
        if self._ended:
            return
        self._ended = True
        self._stop.set()
        self._thread.join(BEAT_EVERY * 2)
        steps = [lambda: guardian.bye(self.heartbeat)]
        if self.remapped:
            steps.append(lambda: safety.remap_caps_lock(False))
        if self.voiceover_was_on:
            steps.append(lambda: safety.voiceover(True))
        for step in steps:
            try:
                step()
            except Exception:
                log.exception("Reader exit: a step failed")


def _permissions(say: Callable[[str], None]) -> None:
    """Says which permissions the reader is missing, and opens the page of the first one."""
    if not permissions.accessibility():
        say(_("Grillo cannot read the windows yet: in System Settings, Privacy and security, Accessibility, "
              "turn on the program you started Grillo from, then start Grillo again."))
        permissions.open_pane("accessibility")
    elif not permissions.input_monitoring():
        say(_("Grillo cannot hear the keys yet: in System Settings, Privacy and security, Input monitoring, "
              "turn on the program you started Grillo from, then start Grillo again."))
        permissions.open_pane("input")


def begin(say: Callable[[str], None], heartbeat: Path | None = None) -> Session:
    """Gets the Mac ready for the reader. say: for what the user must hear (the reader's voice is not ready yet,
    so the caller says it later). heartbeat: the guardian's file, by default in the data folder."""
    if heartbeat is None:
        from ..install_mode import data_dir

        heartbeat = data_dir() / "reader.heartbeat"
    for step in (lambda: _permissions(say), lambda: guardian.start(heartbeat)):
        try:
            step()
        except Exception:
            log.exception("Reader start: a step failed")
    voiceover_was_on = False
    try:
        voiceover_was_on = safety.voiceover_running()
        if voiceover_was_on:
            safety.voiceover(False)
            say(_("VoiceOver was on: Grillo has turned it off. Grillo plus F5 hands the Mac back to VoiceOver."))
    except Exception:
        log.exception("VoiceOver not turned off")
        say(_("VoiceOver could not be turned off: two voices will overlap."))
    remapped = False
    if read("keyboard.grillo_key") in _WITH_CAPS_LOCK:
        try:
            safety.remap_caps_lock(True)
            remapped = True
        except Exception:
            log.exception("Caps Lock not remapped")
    return Session(heartbeat, remapped, voiceover_was_on)
