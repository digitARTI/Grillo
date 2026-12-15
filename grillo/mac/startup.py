# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader's start and exit on macOS: the permissions, VoiceOver, the Caps Lock remap and the guardian.

begin() is called before the reader starts and Session.end() when it leaves, whatever happens in between. The
guardian (guardian.py) starts first: from then on, if the reader dies or hangs, the keyboard and VoiceOver are
put back. Without it, or without a permission, nothing risky is done: VoiceOver stays on and Caps Lock as it is. A
thread beats the heartbeat every second from the guardian's start (turning VoiceOver off can take seconds), but only
while the reader's thread turns (Session.alive): a hung reader lets the heartbeat grow old and the guardian puts
everything back. end() stops the beat before saying bye, so no late beat follows.
"""

import logging
import threading
import time
from pathlib import Path
from typing import Callable

from . import guardian, permissions, safety
from ..i18n import _
from ..settings import read

log = logging.getLogger("grillo.mac")

BEAT_EVERY = 1.0  # seconds; the guardian waits 5 before judging the reader hung
# Seconds without a turn of the reader's thread after which it no longer beats. The thread turns at least once a
# second when idle; an app that does not answer holds it up to the AX timeout, far below this.
ALIVE_WITHIN = 10.0
_WITH_CAPS_LOCK = ("capslock", "both")  # the Grillo keys that need Caps Lock remapped to F18


def alive(reader) -> Callable[[], bool]:
    """Session.alive for a reader: true while its thread has turned in the last ALIVE_WITHIN seconds."""
    return lambda: time.monotonic() - reader.last_alive < ALIVE_WITHIN


class Session:
    """What begin() changed, to put back in end(). alive: asked before each beat (None: always alive); set it once
    the reader is there, see alive()."""

    def __init__(self, heartbeat: Path, remapped: bool, voiceover_was_on: bool):
        self.heartbeat = heartbeat
        self.alive: Callable[[], bool] | None = None
        self.remapped = remapped
        self.voiceover_was_on = voiceover_was_on
        self._stop = threading.Event()
        self._ended = False
        self._thread = threading.Thread(target=self._beat, name="battito", daemon=True)
        self._thread.start()

    def _beat(self) -> None:
        while not self._stop.wait(BEAT_EVERY):
            try:
                if self.alive is not None and not self.alive():
                    continue  # the reader is stuck: the heartbeat grows old and the guardian steps in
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


def _permissions(say: Callable[[str], None]) -> bool:
    """Says which permission the reader is missing, and opens its page. True if it has them all."""
    if not permissions.accessibility():
        say(_("Grillo cannot read the windows yet: in System Settings, Privacy and security, Accessibility, "
              "turn on the program you started Grillo from, then start Grillo again."))
        permissions.open_pane("accessibility")
        return False
    if not permissions.input_monitoring():
        say(_("Grillo cannot hear the keys yet: in System Settings, Privacy and security, Input monitoring, "
              "turn on the program you started Grillo from, then start Grillo again."))
        permissions.open_pane("input")
        return False
    return True


def _no_grillo_key(say: Callable[[str], None]) -> None:
    """Caps Lock was not remapped: if it is the Grillo key, the user must know the commands do not work, and how
    to close Grillo without them."""
    if read("keyboard.grillo_key") in _WITH_CAPS_LOCK:
        say(_("Caps Lock could not become the Grillo key, so the Grillo commands will not work. To close Grillo, "
              "press Control C where you started it."))


def begin(say: Callable[[str], None], heartbeat: Path | None = None) -> Session:
    """Gets the Mac ready for the reader. say: for what the user must hear (the reader's voice is not ready yet,
    so the caller says it later). heartbeat: the guardian's file, by default in the data folder. Without a
    permission nothing is changed: the reader cannot read or cannot hear the keys, and VoiceOver stays the voice."""
    if heartbeat is None:
        from ..install_mode import data_dir

        heartbeat = data_dir() / "reader.heartbeat"
    try:
        allowed = _permissions(say)
    except Exception:
        log.exception("Permissions not checked")
        allowed = True  # not known: as before the check, the reader tries
    if not allowed:
        if _voiceover_running():
            say(_("VoiceOver stays on."))
        return Session(heartbeat, False, False)
    try:
        guardian.start(heartbeat)
    except Exception:
        # Without the guardian a crash would leave the Mac silent with Caps Lock taken: nothing is changed.
        log.exception("Guardian not started")
        if _voiceover_running():
            say(_("The safety net of Grillo did not start: VoiceOver stays on, and two voices will overlap."))
        else:
            say(_("The safety net of Grillo did not start."))
        _no_grillo_key(say)
        return Session(heartbeat, False, False)
    # The beat starts at once: the guardian is watching, and the steps below can take seconds.
    session = Session(heartbeat, False, False)
    try:
        if safety.voiceover_running():
            session.voiceover_was_on = True  # set first: if turning it off fails half way, end() turns it on
            safety.voiceover(False)
            say(_("VoiceOver was on: Grillo has turned it off. Grillo plus F5 hands the Mac back to VoiceOver."))
    except Exception:
        log.exception("VoiceOver not turned off")
        say(_("VoiceOver could not be turned off: two voices will overlap."))
    if read("keyboard.grillo_key") in _WITH_CAPS_LOCK:
        try:
            safety.remap_caps_lock(True)
            session.remapped = True
        except Exception:
            log.exception("Caps Lock not remapped")
            _no_grillo_key(say)
    return session


def _voiceover_running() -> bool:
    try:
        return safety.voiceover_running()
    except Exception:
        log.exception("VoiceOver not looked for")
        return False
