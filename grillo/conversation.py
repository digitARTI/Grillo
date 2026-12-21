# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The hands-free conversation: Grillo+V opens it, the person talks, Grillo answers, without holding a key.

This is only the state machine, independent of the microphone and of the model: whoever uses it gives it a Port
(what it can do) and calls its inputs (what happened). The inputs come from different threads (the microphone,
the transcription, the brain, the core), so the state is behind a lock; the Port is always called outside it,
so that a Port that calls back into the Conversation, from any thread, cannot hang it. It has no thread of its
own: tick() is called every second by whoever uses it.

The rules (reports/2026-12-19-assistente-conversazione-design.md):
- a whole phrase of the language's conversation_end closes it; conversation_stop stops the brain's work
  (or, when the brain is idle, only the voice). The same phrase inside a longer sentence is a request;
- a reader command (Port.route) goes to the core, everything else to the brain, one request at a time;
- closing does not stop the brain: its answer is said even after;
- without headphones the microphone is muted while Grillo speaks (half duplex); with headphones, speaking over
  Grillo stops its voice, not the brain;
- during a confirmation (Y/N on the keyboard) the microphone is muted and a sentence that arrives is dropped;
- silence_seconds without a sentence, while nothing is going on, closes it. The clock starts again when the person
  speaks or answers a confirmation, and when Grillo's own answer ends (answer_said); not for the reader's voice,
  which speaks all the time while the person works (it only pauses the count while it plays).
"""

import logging
import threading
import time
from collections.abc import Callable
from typing import Protocol

from . import unexpected
from .i18n import _
from .languages import profile
from .route import phrase

log = logging.getLogger("grillo.conversation")

_REPLIES = ("ok", "okay")  # fillers at the start of a phrase, but a reply when said alone


class Port(Protocol):
    """What the conversation can do. No method may block: the results come back through the inputs.

    open_mic() raises if there is no microphone; a microphone it opens starts unmuted (the conversation does not
    send mute(False) when it closes). After cancel() the Port must still end the job with answered() or failed():
    until then the brain is busy, and the conversation neither takes a new request nor closes on silence.
    """

    def open_mic(self) -> None: ...
    def close_mic(self) -> None: ...
    def mute(self, on: bool) -> None: ...
    def transcribe(self, audio) -> None: ...  # -> Conversation.heard(text)
    def route(self, text: str) -> bool: ...  # True: a reader command, done by the core
    def ask(self, text: str) -> None: ...  # -> Conversation.answered(text) or failed(msg)
    def cancel(self) -> None: ...  # the job still ends with answered() or failed()
    def say(self, text: str) -> None: ...  # the assistant's voice
    def stop_voice(self) -> None: ...
    def announce(self, msg: str) -> None: ...  # the reader's voice and the glass window
    def sound(self, name: str) -> None: ...


class Conversation:
    def __init__(self, port: Port, *, silence_seconds: float, headphones: bool,
                 clock: Callable[[], float] = time.monotonic):
        self._port = port
        self._silence = silence_seconds
        self._headphones = headphones
        self._clock = clock
        self._lock = threading.Lock()
        self._open = False
        # None, or open_mic() is running (outside the lock): "", or what happened meanwhile, "close" or "failed".
        self._opening: str | None = None
        self._busy = False
        self._voice = False
        self._confirming = False
        self._muted = False
        self._last = clock()

    @property
    def is_open(self) -> bool:
        return self._open

    @property
    def is_closed(self) -> bool:
        """Neither open nor opening."""
        return not self._open and self._opening is None

    @property
    def brain_busy(self) -> bool:
        return self._busy

    # --- inputs ---------------------------------------------------------------------------------

    def toggle(self) -> None:
        with self._lock:
            if self._opening is not None:  # a press while the microphone opens: it closes once open
                if self._opening == "":
                    self._opening = "close"
                return
            if self._open:
                calls = self._close(_("Conversation closed."))
            else:
                self._opening = ""
                calls = [self._open_mic]
        self._run(calls)

    def speech_started(self) -> None:
        with self._lock:
            if not self._open or self._confirming:
                return
            self._last = self._clock()
            calls = [self._port.stop_voice] if self._voice else []
        self._run(calls)

    def utterance(self, audio) -> None:
        with self._lock:
            if not self._open or self._confirming:
                return
        self._port.transcribe(audio)

    def heard(self, text: str) -> None:
        if not text or not text.strip():
            return
        p = profile()
        said = phrase(text)  # outside the lock: the first time it may decide the language
        if not said or said in {phrase(f) for f in (*p.fillers, *p.trailing_fillers) if f not in _REPLIES}:
            return  # «Grazie.», «Ehm.»: what Whisper often writes for a noise. «Ok» alone can be a reply.
        end = said in {phrase(f) for f in p.conversation_end}
        stop = said in {phrase(f) for f in p.conversation_stop}
        with self._lock:
            if not self._open or self._confirming:
                return
            self._last = self._clock()
            if end:
                calls = self._close(_("Conversation closed."))
            elif stop:
                calls = [self._port.cancel] if self._busy else [self._port.stop_voice]
            else:
                calls = None
        if calls is not None:
            self._run(calls)
            return
        if self._port.route(text):
            return
        with self._lock:
            if not self._open or self._confirming:  # changed while route() ran: the phrase no longer counts
                return
            if self._busy:
                calls = [lambda: self._port.announce(_("Wait until I have finished."))]
            else:
                self._busy = True
                calls = [lambda: self._ask(text)]
        self._run(calls)

    def answered(self, text: str) -> None:
        with self._lock:
            self._busy = False
            self._last = self._clock()
        self._port.say(text)

    def failed(self, msg: str) -> None:
        with self._lock:
            self._busy = False
            self._last = self._clock()
        self._port.announce(msg)

    def voice(self, on: bool) -> None:
        """A voice of Grillo plays (any: the reader's too). It mutes without headphones and pauses the silence."""
        with self._lock:
            self._voice = on
            calls = self._sync_mute()
        self._run(calls)

    def answer_said(self) -> None:
        """The assistant's own voice has finished: the person has the whole silence to answer it."""
        with self._lock:
            self._last = self._clock()

    def confirming(self, on: bool) -> None:
        with self._lock:
            self._confirming = on
            if not on:
                self._last = self._clock()
            calls = self._sync_mute()
        self._run(calls)

    def tick(self) -> None:
        with self._lock:
            if (not self._open or self._busy or self._voice or self._confirming
                    or self._clock() - self._last < self._silence):
                return
            calls = self._close(_("Conversation closed after a silence."))
        self._run(calls)

    def mic_failed(self, msg: str) -> None:
        log.warning("the microphone stopped: %s", msg)
        with self._lock:
            if self._opening is not None:  # while opening: the opening fails
                self._opening = "failed"
                return
            if not self._open:
                return
            calls = self._close(_("The microphone stopped: conversation closed."))
        self._run(calls)

    def mic_silent(self) -> None:
        """The microphone is open, but gives only zeros: it stays open, since a switch on the headset can cure it."""
        with self._lock:
            if not self._open:
                return
        self._port.announce(_("I hear nothing at all from the microphone: check that it is on and that Grillo may "
                              "use it."))

    # --- inside ---------------------------------------------------------------------------------

    def _open_mic(self) -> None:
        try:
            self._port.open_mic()
        except Exception as e:  # no microphone, or one that refuses: said, and the conversation stays closed
            log.warning("the microphone did not open: %s", type(e).__name__)
            with self._lock:
                self._opening = None
            self._port.announce(_("I can't open the microphone."))
            return
        with self._lock:
            happened, self._opening = self._opening, None
            if happened:  # closed or failed while it opened: it never opens with a dead or unwanted microphone
                msg = _("I can't open the microphone.") if happened == "failed" else _("Conversation closed.")
                calls = [self._port.close_mic, lambda: self._port.announce(msg)]
            else:  # in the same lock section: nothing can come between the end of opening and being open
                self._open = True
                self._muted = False
                self._last = self._clock()
                calls = [lambda: self._port.sound("ascolto"),
                         lambda: self._port.announce(_("Conversation open: I'm listening.")),
                         *self._sync_mute()]
        self._run(calls)

    def _ask(self, text: str) -> None:
        try:
            self._port.ask(text)
        except Exception as e:  # the brain did not take it: not busy, and said like a failed answer
            log.error("Asking the brain failed: %s", type(e).__name__)  # not the text: it may hold the request
            unexpected.note()
            self.failed(_("Something went wrong."))

    def _close(self, msg: str) -> list[Callable[[], None]]:
        """Under the lock: closes and gives the calls to make outside it."""
        if not self._open:
            return []
        self._open = False
        self._muted = False
        return [self._port.close_mic, lambda: self._port.sound("fatto"), lambda: self._port.announce(msg)]

    def _sync_mute(self) -> list[Callable[[], None]]:
        """Under the lock: the microphone is muted during a confirmation, and while Grillo speaks without
        headphones. Only an open microphone, and only when that changes."""
        want = self._confirming or (self._voice and not self._headphones)
        if not self._open or want == self._muted:
            return []
        self._muted = want
        return [lambda: self._port.mute(want)]

    @staticmethod
    def _run(calls: list[Callable[[], None]]) -> None:
        for call in calls:
            call()
