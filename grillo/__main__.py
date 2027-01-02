# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Starting Grillo:
    python -m grillo                 the whole of Grillo: the supervisor starts the reader, the interface
                                     and the assistant and keeps them connected (supervisor.py)
    python -m grillo --settings      the settings window (in the running Grillo, if there is one)
    python -m grillo --reader        only the screen reader (reader.py), for the test benches
    python -m grillo --console       only the assistant, in the console (development)
    python -m grillo --overlay [--with-board] [--port COM7]
                                     only the assistant with the overlay, as the board agent
                                     (agent.py) starts it in the earlier packages
--core, --assistant and --interface are the processes the supervisor starts.
The Italian spellings of 0.1.x-0.2.1 (--impostazioni, --lettore, --con-scheda, --porta, --nucleo, --assistente,
--interfaccia) still work, hidden from --help: shortcuts, scripts and an older supervisor use them.

Commands in the console (--console, also useful without a display):
  Enter            starts / ends speaking
  text + Enter     writes to Grillo instead of speaking to it
  y / n            confirms or cancels a risky action
  /stop            stops the work in progress (also by touching the display)
  /nuova           forgets the conversation
  /esci            closes Grillo
"""

import sys

if __name__ == "__main__" and "--secure-desktop" in sys.argv[1:]:
    from grillo.secure_desktop import run as _secure_run  # before any other module of Grillo (design, section 3)
    _secure_run()

import argparse
import ctypes
import locale
import logging
import os
import queue
import threading
import time
from pathlib import Path

import psutil

from . import instance, private_log, settings
from .config import CONFIG, INSTANCE_MUTEX, ROOT
from .i18n import _, ngettext
from .install_mode import data_dir
from .languages import profile
from .mac import app_install
from .private_log import said

log = logging.getLogger("grillo")

# The assistant libraries (model, display, microphone, voice: 3.4 s of import) load only
# in the processes that run it. The supervisor and the reader must start at once.
llm = provider = screen = tools = Device = Recorder = Transcriber = Speaker = None


def _assistant_modules() -> None:
    global llm, provider, screen, tools, Device, Recorder, Transcriber, Speaker
    from . import elevation

    elevation.prepare_comtypes()  # before screen's first GetModule
    from . import llm, provider, screen, tools  # noqa: F811
    from .device import Device  # noqa: F811
    from .stt import Recorder, Transcriber  # noqa: F811
    from .tts import Speaker  # noqa: F811

DISPLAY_CHARS = 100  # text the display can show in the confirmation (3 lines)
UNPLUGGED_QUIT = 8   # seconds without the board after which a Grillo started with --with-board closes
# The conversation: after Grillo's voice ends the microphone stays muted a little longer, for what is still coming out
# of the speakers (output latency, Bluetooth, the room); and a sentence with less speech than this is not transcribed.
VOICE_HOLD_OFF = 0.4  # seconds
# How long the core's voice can take to read a confirmation before its time to answer starts anyway: a slow voice,
# in characters per second, plus some seconds. The core says when it has really finished ("conferma_letta").
SLOW_READING, READING_SPARE = 8, 5.0
MIN_SPEECH = 0.12     # seconds: a click; a crisp «sì» is about 0.15-0.25 s
_instance = None


class Grillo:
    def __init__(self, overlay=None, port: str | None = None, with_board: bool = False, output=None,
                 pronunciation=None):
        # the glass overlay on the PC (overlay.Overlay), or with the whole of Grillo assistant.Remote
        self.overlay = overlay
        self.with_board = with_board  # started by the agent: closes when the board is unplugged
        self.pronunciation = pronunciation    # the pronunciation dictionary, if there is one
        # With the whole of Grillo: a sentence that is a reader command goes to the core (see assistant.py).
        self.route = None
        self._last = ""             # the last answer, for Grillo+H
        provider.verify()
        api = llm.client()
        port = port or CONFIG.serial_port
        self.device = Device(port, self.handle, on_link=self._link) if port != "off" else None
        if overlay:  # Grillo's mouse clicks must not end up on the overlay
            screen.before_mouse.append(overlay.step_aside)
        self.recorder = Recorder(on_level=self._level)
        print(_("Getting transcription and voice ready..."))
        self.transcribe = Transcriber()  # transcript and voice always on the PC
        self.speaker = Speaker(on_level=self._level, output=output)
        # The voice starts getting ready while the model is still writing the answer.
        self.brain = llm.Brain(api, confirm=self._confirm, on_tool=self._on_tool, on_text=self._anticipate)
        tools.on_timer = self._reminder

        self._lock = threading.Lock()
        self._phase = "idle"  # idle | listening | thinking | speaking
        self._confirm_q: queue.Queue[bool | None] = queue.Queue()  # None: the question has been read aloud
        self._confirm_n = 0  # the number of the question: an answer to an earlier one does not count
        self._awaiting_confirm = False
        self._confirm_what = self._confirm_aloud = ""  # the question, and how it is said if it must be heard whole
        self._confirm_heard = False
        self._console_only = False  # confirmation too long for the display: only the one in the console counts
        self._reminders: list[str] = []  # reminders that arrived while Grillo was busy
        # The hands-free conversation (Grillo+V with assistant.conversation on): a new one each time it opens.
        self.conversation = None
        self.open_mic_factory = None  # the open microphone (open_mic.OpenMic), or a fake in the tests
        # With the whole of Grillo: asks the core (True/False) to say when its voice plays ("voce_nucleo");
        # it answers whether the core is there to do it (assistant.py).
        self.core_voice = None
        self._core_listens = False   # "ascolta_voce" was sent for the open conversation
        # The microphone of the conversation is muted while a voice of Grillo plays: the core's (any voice that
        # comes out of it, "voce_nucleo") or the assistant's own answer (_speak_only, also without the core).
        self._voice_lock = threading.Lock()
        self._confirm_lock = threading.Lock()  # a confirmation that ends and a conversation that is published
        self._core_voice_on = False
        self._own_speaking = False
        self._voice_serial = 0      # changes at every change of the voices: a late unmute that no longer counts
        self._toggles = 0           # presses of Grillo+V for the conversation not yet done
        self._to_toggle: queue.Queue | None = None  # done in order, off the caller's (channel) thread
        self._conversation_gen = 0   # changes at each opening: a late transcription of an earlier one is dropped
        self._to_transcribe: queue.Queue | None = None  # the conversation's sentences, transcribed in order
        self._state("idle")
        if overlay:
            overlay.notice(overlay.hint)
        if with_board and self.device:
            self._spawn(self._watch_board)

    # --- events (display and console) -------------------------------------------

    def _anticipate(self, partial: str | None) -> None:
        """The text the model is writing goes to the voice already run through the pronunciation dictionary,
        as it will be in say(): otherwise the sentences prepared in advance are not the ones that get spoken."""
        self.speaker.prefetch(self.pronunciation(partial) if self.pronunciation and partial else partial)

    installing = False   # with the whole of Grillo, on a Mac: an install script is about to close it (assistant.py)

    def handle(self, ev: dict) -> None:
        t = ev.get("t")
        if self.installing and (t in ("typed", "nuova") or (t == "talk" and ev.get("s") == "down")):
            self._notice(_("Grillo is installing an update: try again when it has opened again."))
            return
        if t in ("confirm", "conferma_letta") and ev.get("n", self._confirm_n) != self._confirm_n:
            log.info("An answer to an earlier confirmation: ignored")
        elif t == "conferma_letta":
            if self._awaiting_confirm:
                self._confirm_heard = self._confirm_heard or not ev.get("ancora")
                self._confirm_q.put("again" if ev.get("ancora") else None)
        elif t == "confirm":
            if self._awaiting_confirm:
                # console and overlay show the whole text and the core says all of it; the display
                # only the beginning
                if ev.get("v") and self._console_only and ev.get("src") not in ("console", "overlay", "nucleo"):
                    self._notice(_("The text is long: read it and confirm it here") if self.overlay else
                                 _("The text is long: read it and confirm it in the console (y/n)"))
                    return
                if ev.get("v") and self._confirm_aloud and not self._confirm_heard and self._core_reads():
                    log.info("A yes before the question was read to the end: it does not count")
                    self.overlay.confirm_read(self._confirm_what, CONFIG.confirm_wait)  # its buttons come back
                    return
                self._confirm_q.put(bool(ev.get("v")))
        elif t == "talk" and ev.get("s") == "down":
            if not self._press_for_conversation():
                self._start_listening()
        elif t == "talk" and ev.get("s") == "up":
            self._stop_listening()
        elif t == "cancel":
            self.speaker.stop()
            if self._phase == "thinking":  # also stops the work on the PC, not only the voice
                self.brain.cancel()
                if self._awaiting_confirm:
                    self._confirm_q.put(False)
        elif t == "typed":
            with self._lock:
                busy = self._phase != "idle"
                if not busy:
                    self._phase = "thinking"
            if busy:
                self._notice(_("Wait until I have finished."))
                return
            self._spawn(self._answer, ev["msg"])
        elif t == "nuova":  # from the overlay, like /nuova in the console
            if self._phase != "idle":
                self._notice(_("Wait until I have finished, then start a new conversation."))
            else:
                self.brain.reset()
                self._notice(_("Conversation cleared: let us start again."))
        elif t == "esci":
            self._quit()

    # --- the hands-free conversation ---------------------------------------------------

    def _press_for_conversation(self) -> bool:
        """Grillo+V: True if the press is for the conversation, which then opens or closes on a thread of its own
        (opening the microphone can take a second: the channel's other messages, Esc and Y/N, do not wait). False:
        the usual hold-to-talk. The setting is read at each press, so a change applies without restarting; turned
        off while a conversation is open, the press closes it."""
        conv = self.conversation
        with self._lock:
            if not (settings.read("assistant.conversation") or self._toggles
                    or (conv is not None and not conv.is_closed)):
                return False
            self._toggles += 1
            if self._to_toggle is None:
                self._to_toggle = queue.Queue()
                threading.Thread(target=self._toggler, args=(self._to_toggle,), name="conversazione-tasto",
                                 daemon=True).start()
            self._to_toggle.put(self._toggle_conversation)
        return True

    def _toggler(self, jobs: queue.Queue) -> None:
        while True:
            job = jobs.get()
            try:
                job()
            except Exception:
                log.exception("Grillo+V for the conversation failed")
            finally:
                with self._lock:
                    self._toggles -= 1

    def _toggle_conversation(self) -> None:
        conv = self.conversation
        if not settings.read("assistant.conversation"):
            if conv is not None and not conv.is_closed:
                conv.toggle()
            return
        if conv is None or conv.is_closed:
            from .conversation import Conversation

            port = ConversationPort(self)
            conv = Conversation(port, silence_seconds=float(settings.read("assistant.conversation_silence")),
                                headphones=bool(settings.read("assistant.headphones")))
            port.conv = conv
            # Published and told about a confirmation in one step: a confirmation that ends meanwhile (_confirm)
            # waits for it, then tells this conversation that it ended. Opened during one, it does not listen.
            with self._confirm_lock, self._voice_lock:
                self._core_voice_on = False  # the core says it again when it is asked (open_mic)
                self.conversation = conv
                conv.voice(self._own_speaking)
                if self._awaiting_confirm:
                    conv.confirming(True)
        conv.toggle()

    def conversation_setting_changed(self) -> None:
        """The settings changed: a conversation open when the setting is turned off is closed."""
        conv = self.conversation
        if conv is not None and not conv.is_closed and not settings.read("assistant.conversation"):
            conv.toggle()

    def core_voice_changed(self, on: bool) -> None:
        """"voce_nucleo": the core's voice started or stopped playing."""
        self._voice_changed(core=on)

    def core_changed(self, present: bool) -> None:
        """The core started again, or went away: what the old one said about its voice no longer counts, and a new
        one is asked again while a conversation is open."""
        self._voice_changed(core=False)
        conv = self.conversation
        if conv is not None and conv.is_open:
            self._core_listens = bool(present and self.core_voice and self.core_voice(True))

    def _voice_changed(self, core: bool | None = None, own: bool | None = None) -> None:
        """The conversation hears that a voice plays while the core's or the assistant's own does. It hears the end
        VOICE_HOLD_OFF later, unless a voice starts again meanwhile; the end of the assistant's own answer restarts
        its silence (the reader's voice does not)."""
        with self._voice_lock:
            answer_ended = own is False and self._own_speaking
            if core is not None:
                self._core_voice_on = core
            if own is not None:
                self._own_speaking = own
            self._voice_serial += 1
            serial, on, conv = self._voice_serial, self._core_voice_on or self._own_speaking, self.conversation
            if conv is None:
                return
            if answer_ended:
                conv.answer_said()
            if on:
                conv.voice(True)
                return
        timer = threading.Timer(VOICE_HOLD_OFF, self._voice_ended, args=(serial, conv))
        timer.daemon = True
        timer.start()

    def _voice_ended(self, serial: int, conv) -> None:
        with self._voice_lock:
            if serial == self._voice_serial and self.conversation is conv:
                conv.voice(False)

    def close_conversation(self) -> bool:
        """The assistant is closing (or restarting): an open conversation is closed and says so, so that the person
        does not go on talking to nobody. True if there was one."""
        conv = self.conversation
        if conv is None or conv.is_closed:
            return False
        conv.toggle()
        return True

    def _transcribe_in_order(self, job) -> None:
        """Whisper on a thread of its own, one sentence after the other: never on the microphone's thread."""
        with self._lock:
            if self._to_transcribe is None:
                self._to_transcribe = queue.Queue()
                threading.Thread(target=self._transcriber, args=(self._to_transcribe,), name="trascrivi",
                                 daemon=True).start()
            self._to_transcribe.put(job)

    @staticmethod
    def _transcriber(jobs: queue.Queue) -> None:
        while True:
            job = jobs.get()
            try:
                job()
            except Exception:
                log.exception("A transcription of the conversation failed")

    def _start_listening(self) -> None:
        with self._lock:
            if self._phase == "speaking":
                self.speaker.stop()  # speaking over it interrupts it
            elif self._phase == "thinking" and not self._awaiting_confirm:
                self.brain.cancel()  # touching it while it works stops it at the next step
                self._state("thinking", _("Stopping..."), "cross")
                return
            elif self._phase != "idle":
                return
            self._phase = "listening"
        try:
            self.recorder.start()
        except Exception:  # no microphone, or Windows does not let apps use it
            log.exception("Microphone not available")
            return self._fail(_("I cannot use the microphone. In Settings > Privacy > Microphone, check that "
                                "desktop apps can use it."))
        self._state("listening", _("Listening..."), "mic")

    def _stop_listening(self) -> None:
        with self._lock:
            if self._phase != "listening":
                return
            self._phase = "thinking"
        audio = self.recorder.stop()
        self._spawn(self._from_audio, audio)

    @property
    def listening(self) -> bool:
        return self._phase == "listening"

    # --- background work ------------------------------------------------

    def _spawn(self, fn, *args) -> None:
        threading.Thread(target=fn, args=args, daemon=True).start()

    def _from_audio(self, audio) -> None:
        self._state("thinking", _("Transcribing..."), "dots")
        try:
            text = self.transcribe(audio)
        except Exception:
            log.exception("Transcription failed")
            return self._fail(_("I cannot transcribe what you said. Try again."))
        if not text:
            return self._finish(_("I heard nothing"), "question")
        if self.route and self.route(text):
            self._text("user", text)
            return self._finish()  # a reader command: the core runs it, the model is not needed
        self._answer(text)

    def _answer(self, text: str) -> None:
        answer = self._ask_brain(text)
        if answer is not None:
            self._speak_only(answer)

    def _ask_brain(self, text: str) -> str | None:
        """The request to the brain, in the history and on the display. None: it failed, and that was said."""
        print("\n" + _("You:     {text}").format(text=text))
        log.info("Question: %s", said(text))
        self._text("user", text)
        self._state("thinking", _("Thinking..."), "dots")
        try:
            answer = self.brain.ask(text)
        except Exception:
            log.exception("The model does not answer")
            self.speaker.prefetch(None)  # the voice prepared halfway through the answer is no longer needed
            self._fail(_("My brain is not answering, try again in a moment"))
            return None
        print(f"Grillo: {answer}\n")
        log.info("Answer: %s", said(answer))
        self._last = answer
        self._text("grillo", answer)
        return answer

    def repeat(self) -> None:
        """Grillo+H: says the last answer again (interrupted by a key, or not understood)."""
        with self._lock:
            busy = self._phase != "idle"
            if not busy and self._last:
                self._phase = "speaking"
        if busy:
            return self._notice(_("Wait until I have finished."))
        if not self._last:
            return self._notice(_("I have not answered anything yet."))
        self._spawn(self._speak_only, self._last)

    def _speak_only(self, text: str) -> None:
        with self._lock:
            if self._phase == "listening":
                self.speaker.prefetch(None)  # the user started speaking again: the answer is not spoken
                return
            self._phase = "speaking"
        self._state("speaking", "", "speaker")
        self._voice_changed(own=True)
        try:
            self.speaker.say(self.pronunciation(text) if self.pronunciation else text)
        except Exception:
            log.exception("Voice not available")
        finally:
            self._voice_changed(own=False)
        self._finish()

    def _finish(self, msg: str = "", icon: str = "") -> None:
        with self._lock:
            if self._phase == "listening":  # the user has already started speaking again
                return
            self._phase = "idle"
            reminder = self._reminders.pop(0) if self._reminders else None
        self._state("idle", msg, icon)
        if reminder:
            self._spawn(self._speak_only, reminder)

    def _reminder(self, msg: str) -> None:
        """A timer has expired: says it at once if Grillo is free, otherwise as soon as it is done."""
        msg = _("Reminder: {message}").format(message=msg)
        if self.overlay:
            self.overlay.notice(msg)
        with self._lock:
            if self._phase != "idle":
                self._reminders.append(msg)
                return
        self._spawn(self._speak_only, msg)

    def _fail(self, msg: str) -> None:
        print(f"Grillo: {msg}")
        self._state("error", msg, "alert")
        with self._lock:
            self._phase = "idle"

    # --- brain callbacks -------------------------------------------------

    def _core_reads(self) -> bool:
        """The core is there, and reads the questions aloud."""
        reads = getattr(self.overlay, "core_reads", None)
        return bool(reads and reads())

    def _confirm(self, what: str, aloud: str = "") -> bool:
        """aloud: the question as it is said, when it is not the same as what is written (tools.describe_aloud). Its yes
        counts only once it has been read to the end, wherever it comes from."""
        self._confirm_n += 1
        self._confirm_what, self._confirm_aloud, self._confirm_heard = what, aloud, False
        while not self._confirm_q.empty():
            self._confirm_q.get_nowait()
        # The display shows about 100 characters: beyond that, the risky part might not be visible,
        # so the display shows the beginning and the confirmation must be given in the console or in the overlay,
        # which show everything.
        self._console_only = len(what) > DISPLAY_CHARS
        where = _("… confirm on the PC") if self.overlay else _("… confirm in the console")
        shown = what[:DISPLAY_CHARS - 25] + where if self._console_only else what
        self._awaiting_confirm = True
        self._state("confirm", shown)
        if self.overlay:
            self.overlay.confirm(what, CONFIG.confirm_wait, self._confirm_n, **({"aloud": aloud} if aloud else {}))
        print("\n" + _(">>> Do you confirm? {what}  [y/n]").format(what=what))
        with self._confirm_lock:  # the answer is Y or N on the keyboard: the microphone does not listen meanwhile
            conv = self.conversation
        if conv is not None:
            conv.confirming(True)
        try:
            ok = self._wait_answer(what)
        except queue.Empty:
            ok, expired = False, True
        else:
            expired = False
        finally:
            with self._confirm_lock:
                self._awaiting_confirm = False
                current = self.conversation
            for c in {conv, current} - {None}:  # also one opened meanwhile (_toggle_conversation)
                c.confirming(False)
        self._console_only = False
        done = getattr(self.overlay, "confirm_done", None)  # with the whole of Grillo: the core stops waiting for Y or N
        if done:
            done(ok, expired)
        self._state("thinking", *((_("OK, going ahead..."), "check") if ok else (_("Cancelled"), "cross")))
        return ok

    def _wait_answer(self, what: str) -> bool:
        """The answer to the confirmation; queue.Empty when the time is up. With the core, which reads the question
        aloud, the time to answer starts when it has finished: a long question would eat it all."""
        deadline = time.monotonic() + CONFIG.confirm_wait
        if hasattr(self.overlay, "confirm_done"):
            deadline += READING_SPARE + len(self._confirm_aloud or what) / SLOW_READING
        while True:
            ok = self._confirm_q.get(timeout=max(0.0, deadline - time.monotonic()))
            if ok == "again":  # the core reads it from the start again
                deadline = time.monotonic() + CONFIG.confirm_wait + READING_SPARE + len(self._confirm_aloud or what) / SLOW_READING
                continue
            if ok is not None:
                return ok
            deadline = time.monotonic() + CONFIG.confirm_wait
            restart = getattr(self.overlay, "confirm_read", None)
            if restart:  # the seconds shown start again too
                restart(what, CONFIG.confirm_wait)

    def _on_tool(self, name: str) -> None:
        self._state("thinking", name.replace("_", " ").capitalize() + "...", "gear")

    # --- output to display and console -------------------------------------

    def _state(self, s: str, msg: str = "", icon: str = "") -> None:
        # On the display the message becomes an icon: green ok, yellow working, red problem.
        if self.device:
            self.device.state(s, msg, icon)
        if self.overlay:
            self.overlay.state(s, msg, icon)

    def _text(self, role: str, msg: str) -> None:
        if self.device:
            self.device.text(role, msg)
        if self.overlay:
            self.overlay.text(role, msg)

    def _level(self, v: float) -> None:
        if self.device:
            self.device.level(v)
        if self.overlay:
            self.overlay.level(v)

    def _notice(self, msg: str) -> None:
        print(msg)
        if self.overlay:
            self.overlay.notice(msg)

    # --- board and exit ---------------------------------------------------------------

    def _link(self, on: bool) -> None:
        """The board has connected or disconnected (from the display thread)."""
        if not self.overlay:
            return
        confirming = getattr(self, "_awaiting_confirm", False)  # the confirmation request stays visible
        if on:
            if self.with_board and not confirming:  # via the "board unplugged" path
                self.overlay.state(getattr(self, "_phase", None) or "avvio")
            self.overlay.notice(_("Board connected: hold down the Grillo screen and speak"))
        elif self.with_board:
            if not confirming:
                self.overlay.state("off")
            self.overlay.notice(ngettext(
                "Board disconnected: if you do not plug it back in, I close Grillo in {n} second",
                "Board disconnected: if you do not plug it back in, I close Grillo in {n} seconds",
                UNPLUGGED_QUIT).format(n=UNPLUGGED_QUIT))
        else:
            self.overlay.notice(_("Board disconnected: you can talk to Grillo with the microphone here"))

    def _watch_board(self) -> None:
        """Started by the agent: when the board stays unplugged for a few seconds, Grillo closes."""
        gone_since = None
        while True:
            time.sleep(1)
            if self.device.connected or self.device.port_present():
                gone_since = None
                continue
            gone_since = gone_since or time.monotonic()
            if time.monotonic() - gone_since >= UNPLUGGED_QUIT:
                log.info("Board unplugged for %d seconds: closing Grillo", UNPLUGGED_QUIT)
                self._quit()
                return

    def _quit(self, code: int = 0) -> None:
        self.brain.cancel()
        self.speaker.stop()
        if self.overlay:
            self.overlay.quit(code)


class ConversationPort:
    """What the conversation (conversation.Port) does inside Grillo: one for each conversation. open_mic and close_mic
    run on the thread of Grillo+V (Grillo._toggler), the microphone's (a failure) or the tick's (silence); the rest
    returns at once: the slow work goes to threads of its own."""

    def __init__(self, g: Grillo):
        self.g = g
        self.conv = None   # the Conversation, set right after it is made
        self.mic = None
        self.gen = 0
        self._tick_stop: threading.Event | None = None

    def open_mic(self) -> None:
        g, conv = self.g, self.conv
        factory = g.open_mic_factory
        if factory is None:
            from .open_mic import OpenMic as factory
        mic = factory(conv.speech_started, conv.utterance, conv.mic_failed, on_level=g._level,
                      on_silent=conv.mic_silent)
        with g._lock:
            g._conversation_gen += 1
            self.gen = g._conversation_gen
        mic.start()  # raises if there is no microphone: the conversation says so and stays closed
        self.mic = mic
        g._core_listens = bool(g.core_voice and g.core_voice(True))
        busy = getattr(g.overlay, "conversation_open", None)
        if busy is not None:  # the supervisor does not restart the assistant under an open conversation
            busy(True)
        stop = self._tick_stop = threading.Event()

        def tick() -> None:
            while not stop.wait(1.0):
                conv.tick()

        threading.Thread(target=tick, name="conversazione", daemon=True).start()

    def close_mic(self) -> None:
        g = self.g
        if self._tick_stop is not None:
            self._tick_stop.set()
        mic, self.mic = self.mic, None
        if mic is not None:
            mic.stop()
        if g.conversation is not self.conv:  # a newer conversation opened meanwhile: the core and busy are its own
            return
        if g._core_listens and g.core_voice:
            g.core_voice(False)
        g._core_listens = False
        busy = getattr(g.overlay, "conversation_open", None)
        if busy is not None:
            busy(False)

    def mute(self, on: bool) -> None:
        if self.mic is not None:
            self.mic.muted = on

    def transcribe(self, audio) -> None:
        gen, g = self.gen, self.g
        speech = getattr(audio, "speech_seconds", None)  # endpointer.Utterance
        if speech is not None and speech < MIN_SPEECH:  # a click, a breath
            return
        if speech is not None:
            import numpy as np

            audio = np.asarray(audio)  # Whisper gets a plain array

        def job() -> None:
            try:
                text = g.transcribe(audio)
            except Exception:
                log.exception("Transcription failed")
                if gen == g._conversation_gen:
                    self.announce(_("I cannot transcribe what you said. Try again."))
                return
            if gen != g._conversation_gen:  # the conversation closed and opened again: not a new request
                return
            self.conv.heard(text)

        g._transcribe_in_order(job)

    def route(self, text: str) -> bool:
        g = self.g
        if g.route and g.route(text):
            g._text("user", text)
            return True
        return False

    def ask(self, text: str) -> None:
        g = self.g
        with g._lock:
            busy = g._phase != "idle"
            if not busy:
                g._phase = "thinking"
        if busy:  # a written request, or a reminder being said
            self.conv.failed(_("Wait until I have finished."))
            return
        g._spawn(self._answer, text)

    def _answer(self, text: str) -> None:
        """Ends with answered() or failed(), exactly once: until then the conversation is busy. After a cancel the
        brain answers its "I will stop"; a late answer, after the conversation closed, is still said."""
        g = self.g
        try:
            answer = g._ask_brain(text)
        except Exception:
            log.exception("The conversation's request failed")
            g._fail(_("Something went wrong."))
            answer = None
        if answer is None:
            self.conv.failed("")  # already said by _fail
        else:
            self.conv.answered(answer)

    def cancel(self) -> None:
        self.g.handle({"t": "cancel"})  # like Grillo+Esc: the brain stops and still answers

    def say(self, text: str) -> None:
        self.g._spawn(self.g._speak_only, text)

    def stop_voice(self) -> None:
        self.g.speaker.stop()

    def announce(self, msg: str) -> None:
        g = self.g
        if not msg:
            return
        if g._phase == "idle":
            print(msg)
            g._state("idle", msg)
        else:
            g._notice(msg)

    def sound(self, name: str) -> None:
        play = getattr(self.g.overlay, "sound", None)
        if play is not None:
            play(name)


def confirm_answer(text: str) -> bool | None:
    """Yes or no to a confirmation typed in the console: the language's yes and no words, or their
    initial (s, n in Italian; y, n in English). None if it is neither."""
    p, t = profile(), text.strip().lower()
    if t in p.yes_words:
        return True
    if t in p.no_words:
        return False
    if len(t) == 1:
        yes, no = any(w.startswith(t) for w in p.yes_words), any(w.startswith(t) for w in p.no_words)
        if yes != no:
            return yes
    return None


def console(g: Grillo) -> None:
    print(__doc__.split("\n", 2)[2])
    for line in sys.stdin:
        line = line.strip()
        answer = confirm_answer(line) if g._awaiting_confirm else None
        if answer is not None:
            g.handle({"t": "confirm", "v": answer, "src": "console"})
        elif line == "/esci":
            return
        elif line == "/stop":
            g.brain.cancel()
            print(_("I will stop at the next step."))
        elif line == "/nuova":
            if g._phase != "idle":  # resetting halfway would leave the current task without history
                print(_("Wait until I have finished, then {command}.").format(command="/nuova"))
                continue
            g.brain.reset()
            print(_("Conversation cleared."))
        elif line:
            g.handle({"t": "typed", "msg": line})
        elif g.listening:
            g.handle({"t": "talk", "s": "up"})
        else:
            g.handle({"t": "talk", "s": "down"})
            if g.listening:  # held to talk; a conversation says by itself that it is open
                print(_("Listening... (Enter to finish)"))


def console_with_run_loop(g: Grillo) -> None:
    """On macOS the console reads the keyboard in a thread and leaves the main thread to the system's run loop.
    Without it macOS ignores the tools' requests to bring an app to the front (measured on macOS 26: TextEdit
    stayed behind Terminal), and NSWorkspace does not learn which app is in front."""
    from Foundation import NSDate, NSRunLoop

    reader = threading.Thread(target=console, args=(g,), name="console", daemon=True)
    reader.start()
    while reader.is_alive():
        NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.2))


def run_overlay(args: argparse.Namespace, started: float) -> int:
    """Grillo with the glass overlay: the overlay appears at once, Grillo gets ready behind it."""
    from . import overlay  # Qt only when needed

    app = overlay.app()
    grillo: list[Grillo] = []

    def on_event(ev: dict) -> None:
        if grillo:
            grillo[0].handle(ev)
        elif ev.get("t") == "esci":
            ov.quit()

    ov = overlay.Overlay(on_event=on_event)
    ov.show()

    def boot() -> None:
        try:
            grillo.append(Grillo(overlay=ov, port=args.port, with_board=args.with_board))
            log.info("Grillo ready in %.0f s", time.time() - started)
        except BaseException as e:  # SystemExit too, for example if the model key is missing
            log.exception("Grillo does not start")
            ov.alone(_("Grillo cannot start: {error}").format(error=e) if isinstance(e, SystemExit) else
                     _("Grillo cannot start. The details are in the Grillo logs folder."))

    threading.Thread(target=boot, name="avvio", daemon=True).start()
    return app.exec()


def mac_permissions(reader: bool = False) -> list[str]:
    """On macOS: says which permission of Privacy and security is missing (the first one) and opens its page, and
    returns the missing ones (the supervisor follows them until they are given, mac/permission_wait.py). Grillo
    starts anyway: without them it talks, but it does not read the windows or press keys. Installed as an app nobody
    reads what is printed: the sentence is spoken too, and it names Grillo, not the program that started it.
    reader: the screen reader starts too. It says by itself, with its own voice, that Accessibility or Input monitoring
    is missing, and opens the page (mac/startup.py): here they are left to it, or they would be said twice."""
    from .mac import permissions

    missing = permissions.missing(ask=True, keys=reader)   # asked all the same: macOS then lists Grillo
    if missing and not (reader and missing[0] in ("accessibility", "input")):
        which = missing[0]
        if app_install.is_app():
            from .supervisor import say_without_core   # prints it too

            say_without_core(permissions.app_message(which))
        elif which == "accessibility":
            print(_("Grillo cannot read the windows or press keys yet: in System Settings, Privacy and security, "
                    "Accessibility, turn on the program you started Grillo from (Terminal), then start Grillo again."))
        else:
            print(_("Grillo cannot see the screen yet: in System Settings, Privacy and security, Screen recording, "
                    "turn on the program you started Grillo from (Terminal), then start Grillo again."))
        permissions.open_pane(which)
    for which in missing:
        log.warning("macOS permission missing: %s", which)
    return missing


def _end(code: int, at_once: bool = False) -> None:
    """Exits without waiting for the microphone, voice, model and channel threads.

    at_once (the reader): without the DLLs' own closing either. os._exit goes through ExitProcess, which
    runs the code of every DLL for the process that ends: once a Windows OneCore voice has spoken,
    MSTTSEngine_OneCore.dll waits 5 s there (measured on Windows 11 with the Italian voices) and the
    supervisor, which gives 3, stopped the reader. TerminateProcess ends the process without it."""
    logging.shutdown()
    if at_once and sys.platform == "win32":
        ctypes.windll.kernel32.TerminateProcess(ctypes.c_void_p(-1), code or 0)  # -1: this process
    os._exit(code or 0)


def _run_reader(main, with_channel: bool) -> int:
    """Runs the reader's main and returns the exit code. A crash is logged and gives 1: the caller ends through
    _end(at_once=True) either way, so a crash does not leave through the normal shutdown (5 s with a OneCore voice)."""
    try:
        main(with_channel=with_channel)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    except BaseException:
        log.exception("The screen reader crashed")
        return 1
    return 0


# The role of the process (as the supervisor names it) -> its argparse dest
_DESTS = {
    "assistente": "assistant",
    "impostazioni": "settings",
    "interfaccia": "ui",
    "lettore": "reader",
    "nucleo": "core",
}

# The Italian spellings of 0.1.x-0.2.1 -> the English option with the same dest. Accepted forever and hidden from
# --help (docs/compat-contracts.md 5.4, 5.8, 5.9): the 0.1.x Settings shortcut, users' scripts, an older avvio.py that
# passes its arguments on, and a child started by an older supervisor during an update all use them.
ITALIAN_FLAGS = {
    "--impostazioni": "--settings",
    "--lettore": "--reader",
    "--con-scheda": "--with-board",
    "--porta": "--port",
    "--nucleo": "--core",
    "--assistente": "--assistant",
    "--interfaccia": "--interface",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m grillo", description="Grillo: screen reader and assistant.")
    parser.add_argument("--settings", action="store_true", help="open the Grillo settings", dest="settings")
    parser.add_argument("--reader", action="store_true",
                        help="only the screen reader: no assistant, no keys, no network", dest="reader")
    parser.add_argument("--console", action="store_true", help="only the assistant, in the console")
    parser.add_argument("--overlay", action="store_true", help="only the assistant, with the glass overlay")
    parser.add_argument("--with-board", action="store_true", help="close Grillo when the board is unplugged",
                        dest="with_board")
    parser.add_argument("--port", help="serial port of the board, e.g. COM7 (otherwise the board port in the settings)",
                        dest="port")
    # The processes the supervisor starts (supervisor.CHILD_FLAGS), hidden
    parser.add_argument("--core", action="store_true", help=argparse.SUPPRESS, dest="core")
    # The uuid of the start file the supervisor wrote for the core (core_launch.py): only grillo_lettore.exe gives it
    parser.add_argument("--start-file", help=argparse.SUPPRESS, dest="start_file")
    parser.add_argument("--assistant", action="store_true", help=argparse.SUPPRESS, dest="assistant")
    parser.add_argument("--interface", action="store_true", help=argparse.SUPPRESS, dest="ui")
    # Handled at the top of this file, before the parser: never reached, but the parser must know it
    parser.add_argument("--secure-desktop", action="store_true", help=argparse.SUPPRESS, dest="secure_desktop")
    # default=SUPPRESS: an alias that is not given leaves the English option's default alone
    hidden = {"help": argparse.SUPPRESS, "default": argparse.SUPPRESS}
    for who in ("impostazioni", "lettore", "nucleo", "assistente", "interfaccia"):
        parser.add_argument(f"--{who}", action="store_true", dest=_DESTS[who], **hidden)
    parser.add_argument("--con-scheda", action="store_true", dest="with_board", **hidden)
    parser.add_argument("--porta", dest="port", **hidden)
    return parser


def logs_dir() -> Path:
    """Where the logs go: the install folder, or the user's data for an all-users install."""
    return data_dir() / "logs"


def prepare_core() -> None:
    """What the reader's process does before any import of comtypes (screen, events, menu) and of win32com.client
    (the SAPI voices): with uiAccess, neither may read what a normal program can write (grillo/elevation.py)."""
    from . import elevation

    # Multithreaded, the value events.py sets: comtypes and pythoncom initialize COM on the thread that loads them,
    # and with uiAccess both are loaded here, before the reader imports events.py.
    sys.coinit_flags = 0
    elevation.prepare_comtypes()
    elevation.pywin32_gen_protected()


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    # The core started by the uiAccess launcher: its variables (GRILLO_CHANNEL...) come from the start file, first
    # of all, as they would come from the environment. Why not, in the log below.
    start_problem = None
    if args.core and args.start_file is not None:
        from . import core_launch

        start_problem = core_launch.apply_start_file(args.start_file)
    started = psutil.Process().create_time()  # since the process started, imports included
    role = next((r for r in ("nucleo", "assistente", "interfaccia", "lettore", "impostazioni") if getattr(args, _DESTS[r])),
                 "grillo" if args.console or args.overlay else "supervisore")
    logs = logs_dir()
    logs.mkdir(parents=True, exist_ok=True)
    # One log per process (logs/<name>.log, last 4 MB): two processes on the same file would
    # steal each other's rotation. The assistant's own one alone stays grillo.log, as before.
    log_name = {"supervisore": "supervisor", "nucleo": "reader", "lettore": "reader", "assistente": "assistant",
                "interfaccia": "interface", "impostazioni": "interface"}.get(role, role)
    in_app = False   # the Mac app, started by its launcher
    if sys.stderr is None:  # started with pythonw, without a console: unhandled errors go to a file
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
        sys.stderr = open(logs / f"errors-{log_name}.log", "a", encoding="utf-8", buffering=1)
        private_log.errors = sys.stderr
        logging.getLogger().setLevel(logging.INFO)  # the log only in its own file, not in the errors too
    elif app_install.is_app() and not sys.stderr.isatty():
        # stderr is logs/avvio.log (mac/launcher.c), for the errors nobody caught. What is printed, the conversation too,
        # goes nowhere: the first launcher (APP_MAC 1), which an update of the code leaves there, kept it in that file.
        in_app = True
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
        private_log.bare_errors()
        logging.getLogger().setLevel(logging.INFO)
    else:
        logging.basicConfig(level=logging.INFO, format=f"%(asctime)s [{role}] %(name)s: %(message)s",
                            datefmt="%H:%M:%S")
    try:
        file_log = private_log.LogFile(logs / f"{log_name}.log", maxBytes=1_000_000, backupCount=3,
                                       encoding="utf-8")
    except PermissionError:  # another process with the same role keeps it open
        file_log = private_log.LogFile(logs / f"{log_name}-{os.getpid()}.log", maxBytes=1_000_000,
                                       encoding="utf-8")
    file_log.main = True
    file_log.setFormatter((private_log.Formatter if in_app else logging.Formatter)(
        "%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger().addHandler(file_log)
    if start_problem:
        log.error("Start file %s not used: %s", args.start_file, start_problem)
    if log_name == "reader":
        # The braille bar also has a log of its own (logs/braille.log), to send if the bar does not work: devices
        # found, cells, keys. The same lines also stay in the reader's log.
        try:
            file_braille = private_log.LogFile(logs / "braille.log", maxBytes=300_000, backupCount=1,
                                               encoding="utf-8")
            file_braille.setFormatter(file_log.formatter)
            logging.getLogger("grillo.barra").addHandler(file_braille)
        except PermissionError:
            pass
    settings.tell()  # where the settings come from and what was wrong, now that the log exists
    private_log.tell()  # right after: report.py knows a start of this version by it
    threading.excepthook = lambda a: log.error("Unhandled error in thread %s", getattr(a.thread, "name", "?"),
                                               exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    for noisy in ("httpx", "openai", "faster_whisper"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    for loc in profile().time_locales:  # names of days and months in the language of Grillo
        try:
            locale.setlocale(locale.LC_TIME, loc)
            break
        except locale.Error:
            pass
    if args.reader or args.core:
        # A process of its own, on purpose: the reader queries windows with UI Automation and must not
        # share its process with a window of its own (the overlay), otherwise they block.
        prepare_core()
        from . import reader_start
        log.info("Starting the screen reader%s", " (Grillo core)" if args.core else "")
        _end(_run_reader(reader_start.main, args.core), at_once=True)
    if args.assistant:
        _assistant_modules()
        from . import assistant
        log.info("Starting the assistant (inside Grillo)")
        assistant.main(Grillo)
        _end(0)
    if args.ui or args.settings:
        from . import ui
        if args.settings:
            from .supervisor import open_settings_in_grillo
            if open_settings_in_grillo():
                log.info("Grillo is open: asked it to open the settings")
                return
        _end(ui.main(settings_only=args.settings))
    if not (args.console or args.overlay):
        from . import supervisor
        _end(supervisor.main())
    _assistant_modules()
    # One Grillo at a time: two would fight over the board and the microphone. The agent
    # looks at this same name to know whether Grillo is already open.
    global _instance
    if sys.platform == "win32":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        _instance = kernel32.CreateMutexW(None, False, INSTANCE_MUTEX)
        already = ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS
    else:
        _instance = instance.lock()
        already = _instance is None
    if already:
        log.info("Grillo is already open: not starting another one")
        print(_("Grillo is already open."))
        return
    log.info("Starting Grillo from %s (%s%s)", ROOT, "overlay" if args.overlay else "console",
             f", with the board on {args.port}" if args.with_board else "")
    if args.overlay:
        code = run_overlay(args, started)
        log.info("Grillo closed")
        logging.shutdown()
        os._exit(code)  # without waiting for the microphone, voice and model threads
    # The title makes the console recognizable as "Grillo's": there you talk, you do not work.
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetConsoleTitleW(screen.OWN_TITLE)
    else:  # the terminal's title, with the escape sequence that Terminal and iTerm understand
        sys.stdout.write(f"\033]0;{screen.OWN_TITLE}\007")
        sys.stdout.flush()
    if sys.platform == "darwin":
        mac_permissions()
    g = Grillo(port=args.port)
    log.info("Grillo ready in %.0f s", time.time() - started)
    try:
        console_with_run_loop(g) if sys.platform == "darwin" else console(g)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
