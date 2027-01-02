# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo's core: the screen reader inside the whole of Grillo (python -m grillo --core).

It is the reader of reader.py, plus the channel to the other processes:
- it is Grillo's only voice: the assistant's answers arrive here as audio (Kokoro) or as
  text, and play after the reading (speech.Voice);
- it asks for the confirmations of risky actions by voice and waits for Y or N;
- it sends the assistant Grillo+V (speak), Grillo+G (written question), Grillo+H (repeat), Grillo+Esc;
- it answers the assistant with what it already knows about the screen (reader_context);
- it applies at once the settings that allow it (speed, volume, echo, Grillo key, dictionary).

No Qt here: a window in the process that reads the screen blocks UI Automation.
"""

import ctypes
import logging
import os
import sys
import threading
import time
from typing import Callable

import numpy as np

from .channel import ENVIRONMENT, JUMP, STUCK_AFTER, Link
from . import elevation, private_env
from .settings import read

log = logging.getLogger("grillo.core")

EXIT_WITHIN = 1.0  # seconds the reader's thread has to take "exit" (the supervisor gives 3 in all)
VOICE_EVERY = 0.05  # how often the voice watcher asks whether the voice plays (seconds)


def channel_key_present(environ=None) -> bool:
    """Whether the supervisor's channel key arrived (GRILLO_CHANNEL, "address|key"): from the environment, or through
    the uiAccess launcher from the start file (core_launch.apply_start_file). Without it the core would wait for
    nothing: it says so in the log and stops, and the supervisor falls back."""
    if "|" in (private_env.everything() if environ is None else environ).get(ENVIRONMENT, ""):
        return True
    log.error("No channel key (%s) from the supervisor: the core stops", ENVIRONMENT)
    return False


def _terminate_self() -> None:
    """Ends this process like Reader.close(from_outside=True) does at the end (TerminateProcess, which skips the
    DLLs' own closing). The diary is closed first."""
    logging.shutdown()
    if sys.platform == "win32":
        ctypes.windll.kernel32.TerminateProcess(ctypes.c_void_p(-1), 1)  # -1: this process
    os._exit(1)


class Core:
    session = None  # macOS: the reader's Session (mac/startup.py), whose guardian the supervisor waits for
    _voice_watcher: threading.Thread | None = None
    _voice_watch_stop: threading.Event | None = None
    _voice_watch_lock = threading.Lock()

    def __init__(self, reader, session=None):
        self.l = reader
        self.session = session
        self.col = Link("nucleo", self._message, on_closed=self._orphan)
        reader.channel = self.col
        reader.voice.on_spoken = lambda n, outcome: self.col.send({"t": "detto", "a": "assistente", "id": n,
                                                                 "esito": outcome})
        if elevation.has_ui_access():  # with uiAccess the supervisor cannot stop a stuck core: it does it itself
            self.watchdog()

    def watchdog(self, stuck_after: float = STUCK_AFTER, clock: Callable[[], float] = time.monotonic,
                 terminate: Callable[[], None] = _terminate_self, every: float = 1.0) -> threading.Thread:
        """Stops the process if the reader's thread has not turned for stuck_after seconds (last_alive)."""
        def run() -> None:
            round_at, floor = clock(), float("-inf")
            while not self.l.closed.wait(every):
                now = clock()
                if now - round_at > JUMP:  # the PC has just woken up: the reader's earlier turns say nothing
                    floor = now
                round_at = now
                if now - max(self.l.last_alive, floor) > stuck_after:
                    log.error("The reader thread has been stuck for more than %s s: the core stops itself",
                              stuck_after)
                    terminate()
                    return

        t = threading.Thread(target=run, name="guardia-nucleo", daemon=True)
        t.start()
        return t

    def ready_flag(self) -> None:
        """Voice and keyboard ready: the supervisor can start the assistant (which loads its models and
        would first take the processor away from the reader that is getting ready). On the Mac it also carries the
        PID of the guardian (0: none): after a fall the supervisor waits for it to have put VoiceOver back."""
        msg = {"t": "pronto", "a": "supervisore", "ui_access": elevation.has_ui_access()}
        if self.session is not None:
            guard = self.session.guard
            msg["guardiano"] = guard.pid if guard is not None else 0
        self.col.send(msg)

    def greeted(self) -> None:
        """The greeting has been said to its end, or a key has silenced it: the supervisor may open a window."""
        self.col.send({"t": "salutato", "a": "supervisore"})

    def watch_voice(self, on: bool, every: float = VOICE_EVERY) -> None:
        """"ascolta_voce": while on, a thread of its own tells the assistant every change of the voice playing
        ("voce_nucleo"), for the conversation that mutes the microphone while Grillo speaks. It asks the voice
        (speak(), a short lock), never the reader's thread."""
        with self._voice_watch_lock:
            old, self._voice_watch_stop, self._voice_watcher = self._voice_watch_stop, None, None
            if old is not None:
                old.set()
            if not on:
                return
            stop = self._voice_watch_stop = threading.Event()
            closed = getattr(self.l, "closed", None)

            def run() -> None:
                last, failing = None, False
                while not stop.is_set() and not (closed is not None and closed.is_set()):
                    voice = self.l.voice
                    try:  # the reader's speech, and the assistant's answer (Kokoro/Piper audio, or its text)
                        now = bool(voice.speak() or voice.assistant_speaks())
                        failing = False
                    except Exception:
                        if not failing:  # once, not every 50 ms
                            log.warning("The voice did not say whether it plays", exc_info=True)
                        failing, now = True, last
                    if now is not None and now != last:
                        last = now
                        self.col.send({"t": "voce_nucleo", "a": "assistente", "on": now})
                    stop.wait(every)

            self._voice_watcher = threading.Thread(target=run, name="core-voice", daemon=True)
            self._voice_watcher.start()

    def _message(self, msg: dict, data: bytes) -> None:
        t, voice = msg.get("t"), self.l.voice
        if t == "parla":
            if msg.get("col_focus"):  # said by the reader together with the focus that is about to arrive
                self.l._q.put(("canale", {"t": "parla_col_focus", "testo": msg.get("testo", "")}))
            elif msg.get("canale") == "assistente":
                voice.say_assistant(msg.get("testo", ""), msg["id"])
            else:  # notices: queued, without cutting off what is being listened to
                voice.say(msg.get("testo", ""), interrupt=False, raw=bool(msg.get("grezzo")))
        elif t == "braille_assistente":   # the text of the answer, for the braille bar
            self.l._q.put(("risposta_assistente", msg.get("testo", "")))
        elif t == "parla_audio":
            voice.play_assistant(msg["id"], np.frombuffer(data, np.int16), int(msg["hz"]))
        elif t == "taci_assistente":
            voice.silence_assistant()
        elif t == "ascolta_voce":
            self.watch_voice(bool(msg.get("on")))
        elif t == "suono":
            if read("general.sounds"):
                voice.sound(msg.get("nome", ""))
        elif t in ("conferma", "conferma_chiusa", "contesto?", "comando", "segnala"):
            self.l._q.put(("canale", msg))  # they touch keys and screen: on the reader's thread
        elif t == "pid":
            pid = msg.get("pid") or {}
            self.l.assistant_alive = "assistente" in pid
            self.l.ui_alive = "interfaccia" in pid
            self.l.grillo_pids = {int(n) for n in pid.values() if isinstance(n, int)}
        elif t == "impostazioni_cambiate":
            # They touch the reader's state (echo, keys, dictionary): on its thread, like everything else.
            self.l._q.put(("impostazioni_cambiate", set(msg.get("chiavi") or [])))
        elif t == "esci":
            if msg.get("riavvio"):  # macOS: closed to start again, see Reader.restarting and Session.restarting
                self.l.restarting = True
                if self.session is not None:
                    self.session.restarting = True
            self._exit()

    def _exit(self) -> None:
        """Closes the reader from its thread. If that thread is stuck on an application that does not answer,
        after EXIT_WITHIN seconds it is closed from here: closing counts more than order."""
        self.watch_voice(False)
        self.l._q.put(("esci",))
        if not self.l.closing.wait(EXIT_WITHIN):
            log.warning("The reader thread is not responding: closing from here")
            self.l.close(from_outside=True)

    def _orphan(self) -> None:
        """The supervisor is gone: without it nobody restarts anything, and a new Grillo would start
        a second reader. Better to close."""
        log.warning("The supervisor went down: closing the reader")
        self._exit()
