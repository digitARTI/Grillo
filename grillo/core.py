# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo's core: the screen reader inside the whole of Grillo (python -m grillo --nucleo).

It is the reader of reader.py, plus the channel to the other processes:
- it is Grillo's only voice: the assistant's answers arrive here as audio (Kokoro) or as
  text, and play after the reading (speech.Voice);
- it asks for the confirmations of risky actions by voice and waits for Y or N;
- it sends the assistant Grillo+V (speak), Grillo+G (written question), Grillo+H (repeat), Grillo+Esc;
- it answers the assistant with what it already knows about the screen (reader_context);
- it applies at once the settings that allow it (speed, volume, echo, Grillo key, dictionary).

No Qt here: a window in the process that reads the screen blocks UI Automation.
"""

import logging

import numpy as np

from .channel import Link
from .settings import read

log = logging.getLogger("grillo.core")

EXIT_WITHIN = 1.0  # seconds the reader's thread has to take "exit" (the supervisor gives 3 in all)


class Core:
    def __init__(self, reader):
        self.l = reader
        self.col = Link("nucleo", self._message, on_closed=self._orphan)
        reader.channel = self.col
        reader.voice.on_spoken = lambda n, outcome: self.col.send({"t": "detto", "a": "assistente", "id": n,
                                                                 "esito": outcome})

    def ready_flag(self) -> None:
        """Voice and keyboard ready: the supervisor can start the assistant (which loads its models and
        would first take the processor away from the reader that is getting ready)."""
        self.col.send({"t": "pronto", "a": "supervisore"})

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
        elif t == "suono":
            if read("general.sounds"):
                voice.sound(msg.get("nome", ""))
        elif t in ("conferma", "conferma_chiusa", "contesto?", "comando"):
            self.l._q.put(("canale", msg))  # they touch keys and screen: on the reader's thread
        elif t == "pid":
            pid = msg.get("pid") or {}
            self.l.assistant_alive = "assistente" in pid
            self.l.ui_alive = "interfaccia" in pid
        elif t == "impostazioni_cambiate":
            # They touch the reader's state (echo, keys, dictionary): on its thread, like everything else.
            self.l._q.put(("impostazioni_cambiate", set(msg.get("chiavi") or [])))
        elif t == "esci":
            self._exit()

    def _exit(self) -> None:
        """Closes the reader from its thread. If that thread is stuck on an application that does not answer,
        after EXIT_WITHIN seconds it is closed from here: closing counts more than order."""
        self.l._q.put(("esci",))
        if not self.l.closing.wait(EXIT_WITHIN):
            log.warning("The reader thread is not responding: closing from here")
            self.l.close(from_outside=True)

    def _orphan(self) -> None:
        """The supervisor is gone: without it nobody restarts anything, and a new Grillo would start
        a second reader. Better to close."""
        log.warning("The supervisor went down: closing the reader")
        self._exit()
