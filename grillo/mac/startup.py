# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The reader's start and exit on macOS: the permissions, VoiceOver, the Caps Lock remap and the guardian.

begin() is called before the reader starts and Session.end() when it leaves, whatever happens in between. The
guardian (guardian.py) starts first: from then on, if the reader dies or hangs, the keyboard and VoiceOver are
put back. Without it, or without a permission, nothing risky is done: VoiceOver stays on and Caps Lock as it is. A
thread beats the heartbeat every second from the guardian's start (turning VoiceOver off can take seconds), but only
while the reader's thread turns (Session.alive): a hung reader lets the heartbeat grow old and the guardian puts
everything back. end() puts everything back itself and only then says bye: until that moment, and if a step fails,
the guardian is still there. A guardian that has left while the reader lives is started again.
"""

import logging
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from . import app_install, guardian, permissions, safety
from ..i18n import _
from ..settings import read

log = logging.getLogger("grillo.mac")

BEAT_EVERY = 1.0  # seconds; the guardian waits 5 before judging the reader hung
# Seconds without a turn of the reader's thread after which it no longer beats. The thread turns at least once a
# second when idle; an app that does not answer holds it up to the AX timeout, far below this.
ALIVE_WITHIN = 10.0
GUARD_RETRY = 10.0  # seconds between two attempts to start again a guardian that has left
OLD_FILE = 3600.0  # seconds: a heartbeat file this old belongs to a run that is over
_WITH_CAPS_LOCK = ("capslock", "both")  # the Grillo keys that need Caps Lock remapped to F18


def alive(reader) -> Callable[[], bool]:
    """Session.alive for a reader: true while its thread has turned in the last ALIVE_WITHIN seconds."""
    return lambda: time.monotonic() - reader.last_alive < ALIVE_WITHIN


def handed_over(reader) -> Callable[[], bool]:
    """Session.handed_over for a reader: true while the Mac is in VoiceOver's hands (Grillo+F5), or on the way."""
    def check() -> bool:
        switch = reader._voiceover_switch
        return reader.with_voiceover or (switch is not None and switch.is_alive())

    return check


class Session:
    """What begin() changed, to put back in end(). alive: asked before each beat (None: always alive); handed_over:
    whether VoiceOver must stay on. Set them once the reader is there, see alive() and handed_over(). guard: the
    guardian's process (None: there is none). restarting: the supervisor closes this core to start another at once
    (core.py), see end()."""

    restarting = False

    def __init__(self, heartbeat: Path, remapped: bool, voiceover_was_on: bool,
                 guard: subprocess.Popen | None = None):
        self.heartbeat = heartbeat
        self.alive: Callable[[], bool] | None = None
        self.handed_over: Callable[[], bool] | None = None
        self.remapped = remapped
        self.voiceover_was_on = voiceover_was_on
        self.guard = guard
        self._retry_at = 0.0
        self._changing = threading.Lock()  # held by who changes Caps Lock and VoiceOver: end() or _guard_again()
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
                if self._unguarded() and not self._ended and time.monotonic() >= self._retry_at:
                    self._retry_at = time.monotonic() + GUARD_RETRY
                    # On its own thread: it can take seconds, and the new guardian must hear the beat meanwhile.
                    threading.Thread(target=self._guard_again, name="guardiano", daemon=True).start()
            except Exception:
                log.exception("Heartbeat not written")

    def _unguarded(self) -> bool:
        """The guardian was there and has left."""
        return self.guard is not None and self.guard.poll() is not None

    def _guard_again(self) -> None:
        """The guardian has left and the reader lives: it was killed, or the reader had hung and it put everything
        back. A new one, then what begin() had changed; nothing without it."""
        with self._changing:
            if self._ended or not self._unguarded():
                return
            stepped_in = self.guard.returncode == 0  # it leaves by itself only after putting everything back
            log.warning("The guardian has left (code %s): starting it again", self.guard.returncode)
            try:
                self.guard = guardian.start(self.heartbeat)
            except Exception:
                log.exception("Guardian not started again")
                return
            steps = []
            if self.remapped:
                steps.append(lambda: safety.remap_caps_lock(True))
            if stepped_in and not (self.handed_over is not None and self.handed_over()):
                steps.append(lambda: safety.voiceover(False))
            for step in steps:
                if self._ended:
                    return
                try:
                    step()
                except Exception:
                    log.exception("After the guardian's restart: a step failed")

    def end(self) -> None:
        """The reader leaves on purpose: Caps Lock is put back, VoiceOver comes back if it was on when Grillo started,
        then the beat stops and the guardian is told bye. If a step fails, or Ctrl+C cuts it, there is no bye: when
        the process has gone the guardian puts everything back. Never raises; a second call does nothing.
        When restarting VoiceOver is not turned on: the new core would find it on and turn it off, seconds later, and
        meanwhile two voices speak. It gets from the supervisor whether VoiceOver was on at the start, and puts it back
        at its own end. Caps Lock is put back all the same: the new core remaps it if its Grillo key still needs it."""
        if self._ended:
            return
        self._ended = True
        self.alive = None  # the reader's thread has ended, but the beat goes on: the steps can outlast the guardian
        steps = []
        if self.remapped:
            steps.append(lambda: safety.remap_caps_lock(False))
        if self.voiceover_was_on and not self.restarting:
            steps.append(lambda: safety.voiceover(True))
        done = True
        with self._changing:
            for step in steps:
                try:
                    step()
                except BaseException:  # also Ctrl+C: the other steps still count
                    log.exception("Reader exit: a step failed")
                    done = False
        self._stop.set()
        self._thread.join(BEAT_EVERY * 2)
        try:
            if done:
                guardian.bye(self.heartbeat)
            if self.guard is None or self._unguarded():
                self.heartbeat.unlink(missing_ok=True)  # usually the guardian does it, once it has read bye
        except Exception:
            log.exception("Reader exit: the guardian was not told")


def _permissions(say: Callable[[str], None]) -> bool:
    """Says which permission the reader is missing, and opens its page. True if it has them all."""
    if not permissions.accessibility():
        if app_install.is_app():
            say(permissions.app_message("accessibility"))
        else:
            say(_("Grillo cannot read the windows yet: in System Settings, Privacy and security, Accessibility, "
                  "turn on the program you started Grillo from, then start Grillo again."))
        permissions.open_pane("accessibility")
        return False
    if not permissions.input_monitoring():
        if app_install.is_app():
            say(permissions.app_message("input"))
        else:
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


def begin(say: Callable[[str], None], heartbeat: Path | None = None, voiceover_at_start: bool | None = None,
          handed_over: bool = False) -> Session:
    """Gets the Mac ready for the reader. say: for what the user must hear (the reader's voice is not ready yet,
    so the caller says it later). heartbeat: the guardian's file, by default in the data folder. Without a
    permission nothing is changed: the reader cannot read or cannot hear the keys, and VoiceOver stays the voice.

    The core of the whole Grillo gets two things from the supervisor, which outlives it. voiceover_at_start: whether
    VoiceOver was on when Grillo started (None: the reader alone, it is what it finds now). After a fall the guardian
    has turned VoiceOver on: the new core turns it off again, but puts it back at the end only if it was on at the
    start, and says it was on only at the first start. handed_over: the core that fell had the Mac in VoiceOver's
    hands (Grillo+F5): VoiceOver is not turned off, the reader starts silent."""
    if heartbeat is None:
        from ..install_mode import data_dir

        # One per run: with a shared file the guardian of a run just ended would read the beat of the next one in
        # place of its bye, and undo what that had changed.
        heartbeat = data_dir() / f"reader.heartbeat.{os.getpid()}"
        _sweep(heartbeat.parent)
    try:
        allowed = _permissions(say)
    except Exception:
        log.exception("Permissions not checked")
        allowed = True  # not known: as before the check, the reader tries
    # Nothing changed (a permission or the guardian missing): VoiceOver is still put back at the end as at the start
    # of Grillo, which the supervisor gives to a restarted core (the one before may have left it off for a restart).
    was_on = bool(voiceover_at_start)
    if not allowed:
        if _voiceover_running():
            say(_("VoiceOver stays on."))
        return Session(heartbeat, False, was_on)
    try:
        guard = guardian.start(heartbeat)
    except Exception:
        # Without the guardian a crash would leave the Mac silent with Caps Lock taken: nothing is changed.
        log.exception("Guardian not started")
        if _voiceover_running():
            say(_("The safety net of Grillo did not start: VoiceOver stays on, and two voices will overlap."))
        else:
            say(_("The safety net of Grillo did not start."))
        _no_grillo_key(say)
        return Session(heartbeat, False, was_on)
    # The beat starts at once: the guardian is watching, and the steps below can take seconds.
    session = Session(heartbeat, False, False, guard)
    try:
        running = safety.voiceover_running()
        # Set first: if turning it off fails half way, end() turns it on.
        session.voiceover_was_on = running if voiceover_at_start is None else voiceover_at_start
        if running and not handed_over:
            safety.voiceover(False)
            if session.voiceover_was_on and not os.environ.get("GRILLO_RESTARTED"):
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


def _sweep(folder: Path) -> None:
    """Removes the heartbeat files of the old runs whose guardian was killed."""
    for f in folder.glob("reader.heartbeat*"):
        try:
            if time.time() - f.stat().st_mtime > OLD_FILE:
                f.unlink()
        except OSError:
            log.debug("Old heartbeat file not removed", exc_info=True)


def _voiceover_running() -> bool:
    try:
        return safety.voiceover_running()
    except Exception:
        log.exception("VoiceOver not looked for")
        return False
