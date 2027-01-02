# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The assistant inside the whole of Grillo: python -m grillo --assistant (started by the supervisor).

It is the Grillo of __main__ (brain, microphone, transcription, Kokoro voice), but without Qt and
without an audio output of its own:
- what the overlay used to show goes to the interface (Remote); whoever cannot see hears short
  sounds and the important messages instead, said by the core;
- the voice goes to the core, which has the only audio output (AudioInCore): Kokoro synthesizes
  here and sends the sound in pieces, the reader's voice receives the text;
- the core asks for confirmations by voice, the interface on the overlay and the board on the display;
- the reader commands said aloud ("leggi il titolo" / "read the title") go to the core (route.py).
"""

import itertools
import logging
import os
import threading
import time

import numpy as np

from . import platform, understand, settings, route, provider, screen, tools
from .channel import Link
from .dictionary import Pronunciation
from .i18n import _
from .private_log import said

log = logging.getLogger("grillo.assistant")

EXIT_DRAIN = 1.0  # seconds, at most, for the last messages to leave when the assistant closes



def suggestion() -> str:
    return _("Hold down Grillo plus V and speak, or click the microphone on the overlay")


def without_whisper() -> str:
    """What the assistant answers while Whisper is missing. Read when asked: the download may have been
    asked for after the assistant started."""
    from . import model_fetch

    if "whisper" in model_fetch.requested():
        return _("The assistant is getting ready: its models are being downloaded. It will start by itself when they "
                 "are ready.")
    return _("The assistant's models are missing. To download them, choose {item} in the Grillo menu.").format(
        item=_("Download the missing models"))


def core_seen(g, before, pid: dict):
    """"pid": returns the core's pid now, and tells Grillo when the core started again or went away."""
    now = pid.get("nucleo")
    if g is not None and now != before:
        g.core_changed(now is not None)
    return now


def core_voice_message(g, msg: dict) -> None:
    """"voce_nucleo": the core's voice started or stopped playing (asked with "ascolta_voce")."""
    if g is not None:
        g.core_voice_changed(bool(msg.get("on")))


class AudioInCore:
    """The output of the assistant's voice when the core is there (tts.Speaker(output=...))."""

    def __init__(self, col: Link):
        self.col = col
        self.core = False  # the supervisor says whether the core is alive ("pid" message)
        self._numbers = itertools.count(1)
        self._waits: dict[int, threading.Event] = {}
        self._outcomes: dict[int, str] = {}

    def activate(self) -> bool:
        return self.core

    def display(self, text: str) -> None:
        """The text the assistant is about to say, for the reader's braille bar (with any voice)."""
        self.col.send({"t": "braille_assistente", "a": "nucleo", "testo": str(text)[:5000]})

    def play(self, audio: np.ndarray, rate: int, stop: threading.Event, on_level=None) -> None:
        n = next(self._numbers)
        done = self._waits[n] = threading.Event()
        self.col.send({"t": "parla_audio", "a": "nucleo", "id": n, "hz": int(rate)},
                       np.ascontiguousarray(audio, dtype=np.int16).tobytes())
        duration = len(audio) / rate
        # The overlay sphere moves with the voice: the level every 50 ms, as when the sound played here.
        win = max(1, rate // 20)
        frames = audio[: len(audio) // win * win].astype(np.float32).reshape(-1, win)
        env = np.sqrt((frames ** 2).mean(axis=1)) if len(frames) else np.zeros(1)
        env = np.clip(env / (env.max() or 1) * 95, 0, 100)
        self._wait_for(n, done, stop, duration, env, on_level)

    def text(self, text: str, stop: threading.Event) -> None:
        """Said by the core with its voice ("the reader's voice")."""
        n = next(self._numbers)
        done = self._waits[n] = threading.Event()
        self.col.send({"t": "parla", "a": "nucleo", "canale": "assistente", "id": n, "testo": text})
        self._wait_for(n, done, stop, 1.0 + len(text) * 0.08, None, None)

    def _wait_for(self, n, done, stop, duration, env, on_level) -> None:
        begin = time.monotonic()
        # The core may make it wait (it is reading): the deadline is wide, it says when it ends.
        deadline = begin + duration * 3 + 20
        try:
            while not done.wait(0.03):
                if stop.is_set():
                    self.silence()
                    return
                if time.monotonic() > deadline:
                    log.warning("The core did not say when it finished chunk %d", n)
                    return
                if on_level is not None and env is not None:
                    i = min(int((time.monotonic() - begin) * 20), len(env) - 1)
                    on_level(float(env[i]))
            if self._outcomes.get(n) == "interrotto":
                stop.set()  # a user key silenced it: the rest of the answer is not said
        finally:
            self._waits.pop(n, None)
            self._outcomes.pop(n, None)
            if on_level is not None:
                on_level(0)

    def spoken(self, msg: dict) -> None:
        n = msg.get("id")
        done = self._waits.get(n)
        if done:
            self._outcomes[n] = msg.get("esito", "")
            done.set()

    def silence(self) -> None:
        self.col.send({"t": "taci_assistente", "a": "nucleo"})
        for done in list(self._waits.values()):
            done.set()


class Remote:
    """In place of the overlay for __main__.Grillo: same interface, but the messages go
    to the interface and, for whoever cannot see, sounds and sentences to the core."""

    @property
    def hint(self) -> str:
        return suggestion()

    def __init__(self, col: Link, end: threading.Event):
        self.col, self.end = col, end
        self._phase = "idle"
        self._level_at = 0.0
        self._working = False        # listening, thinking, speaking or confirming
        self._conversation = False   # a conversation is open (Grillo+V with assistant.conversation)

    def _a(self, who: str, msg: dict) -> None:
        self.col.send({**msg, "a": who})

    def _say(self, text: str) -> None:
        if text:
            self._a("nucleo", {"t": "parla", "canale": "avvisi", "testo": text})

    def _sound(self, name: str) -> None:
        self._a("nucleo", {"t": "suono", "nome": name})

    def state(self, s: str, msg: str = "", icon: str = "") -> None:
        self._a("interfaccia", {"t": "stato", "s": s, "msg": msg, "icona": icon})
        self._working = s in ("listening", "thinking", "speaking", "confirm")
        self._send_busy()
        if s == "listening":
            self._sound("ascolto")
        elif s == "thinking" and self._phase not in ("thinking", "confirm"):
            self._sound("penso")
        elif s == "error":
            self._sound("errore")
            self._say(msg)
        elif s == "idle" and msg:
            self._say(msg)
        self._phase = s

    def text(self, role: str, msg: str) -> None:
        self._a("interfaccia", {"t": "testo", "ruolo": role, "msg": msg})

    def level(self, v: float) -> None:
        now = time.monotonic()
        if v and now - self._level_at < 0.045:
            return  # one update every 50 ms is enough
        self._level_at = now
        self._a("interfaccia", {"t": "livello", "v": round(float(v), 1)})

    def notice(self, msg: str) -> None:
        self._a("interfaccia", {"t": "avviso", "msg": msg})
        if msg != self.hint:
            self._say(msg)

    def conversation_open(self, on: bool) -> None:
        """An open conversation counts as busy: restarting the assistant would drop it without a word."""
        self._conversation = on
        self._send_busy()

    def _send_busy(self) -> None:
        busy = getattr(self, "_working", False) or getattr(self, "_conversation", False)
        if busy != getattr(self, "_busy", False):  # the supervisor does not restart while the assistant is working
            self._busy = busy
            self._a("supervisore", {"t": "occupato", "v": busy})

    def sound(self, name: str) -> None:
        """A sound of the conversation (Grillo+V with assistant.conversation), played by the core."""
        self._sound(name)

    def core_reads(self) -> bool:
        """Whether there is a core to read the questions aloud (main sets it)."""
        return False

    def confirm(self, what: str, seconds: int = 30, n: int = 0, aloud: str = "") -> None:
        """n: the number of the question. The core gives it back with the answer, and when it has read it aloud.
        aloud: what the core says instead, and then the yes counts only once it has said it all."""
        self._a("interfaccia", {"t": "conferma", "testo": what, "secondi": seconds})
        self._a("nucleo", {"t": "conferma", "testo": what, "secondi": seconds, "n": n, **({"detto": aloud} if aloud else {})})

    def confirm_read(self, what: str, seconds: int) -> None:
        """The core has read the question: the overlay counts the seconds from now."""
        self._a("interfaccia", {"t": "conferma", "testo": what, "secondi": seconds})

    def confirm_done(self, ok: bool, expired: bool = False) -> None:
        self._a("interfaccia", {"t": "conferma_chiusa", "ok": ok, "scaduta": expired})
        self._a("nucleo", {"t": "conferma_chiusa", "ok": ok, "scaduta": expired})

    def quit(self, code: int = 0) -> None:
        self._a("supervisore", {"t": "esci"})

    def alone(self, message: str) -> None:
        self._a("interfaccia", {"t": "solo", "msg": message})
        self._say(message)

    def step_aside(self, x: int, y: int) -> None:
        # Waits for the overlay to go away, but no more than a second: the click must go through.
        self.col.ask({"t": "scansati", "a": "interfaccia", "x": x, "y": y}, wait=1.0)


def main(Grillo) -> None:
    """Grillo: the class of __main__ (passed in from there: importing __main__ a second time would redo it).
    On macOS the work is done in a thread and the main thread turns the system's run loop: without it macOS ignores
    the requests to bring an app to the front and NSWorkspace does not learn which app is in front (see
    __main__.console_with_run_loop)."""
    if not platform.MAC:
        _run(Grillo)
        return
    from Foundation import NSDate, NSRunLoop

    def work() -> None:
        try:
            _run(Grillo)
        except BaseException:
            log.exception("The assistant stopped with an error")

    worker = threading.Thread(target=work, name="assistente", daemon=True)
    worker.start()
    while worker.is_alive():
        NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.2))


def _run(Grillo) -> None:
    end = threading.Event()
    # error: why the assistant did not start, said at Grillo plus V; a function when it is read at that moment
    state: dict = {"grillo": None, "error": ""}
    pronunciation = Pronunciation()

    def work_out(msg: dict) -> None:
        kind = msg.get("tipo")
        if kind == "descrivi":
            text = understand.describe_from(msg.get("titolo", ""), msg.get("immagine", ""))
        elif kind == "immagine":
            text = understand.describe_image_from(msg.get("titolo", ""), msg.get("immagine", ""))
        elif kind == "nome":
            text = understand.name_from(msg.get("ruolo", ""), msg.get("immagine", ""))
        else:
            text = understand.summarize_from(msg.get("titolo", ""), msg.get("testo", ""))
        col.reply(msg, **{"testo": text})

    def message(msg: dict, data: bytes) -> None:
        t, g = msg.get("t"), state["grillo"]
        if t == "detto":
            audio.spoken(msg)
        elif t == "pid":
            pid = msg.get("pid") or {}
            audio.core = "nucleo" in pid
            state["core"] = core_seen(g, state.get("core"), pid)
            screen.OWN.clear()
            screen.OWN.update(int(p) for p in pid.values())
        elif t == "esci":
            end.set()
            if g is None:  # still loading the models in the main thread: nothing to save
                os._exit(0)
        elif t == "impostazioni_cambiate":
            settings.SETTINGS.reload()
            if {"dizionario", "reader.english_words"} & set(msg.get("chiavi") or []):
                pronunciation.load()
            if g is not None and "assistant.conversation" in (msg.get("chiavi") or []):
                g.conversation_setting_changed()
        elif t == "installazione":
            state["installing"] = bool(msg.get("v"))
            if g is not None:
                g.installing = state["installing"]
        elif t == "voce_nucleo":
            core_voice_message(g, msg)
        elif t == "capire":
            threading.Thread(target=work_out, args=(msg,), name="capire", daemon=True).start()
        elif t in ("talk", "cancel", "confirm", "conferma_letta", "typed", "nuova", "ripeti"):
            if g is None:
                error = state["error"]() if callable(state["error"]) else state["error"]
                ui.notice(error or _("The assistant is still getting ready, try again shortly."))
                return
            if t == "ripeti":
                g.repeat()
            else:
                g.handle({k: v for k, v in msg.items() if k not in ("a", "da")})

    def listen_to_core_voice(on: bool) -> bool:
        """Asks the core to say when its voice plays (True) or to stop (False). False: no core to ask."""
        if on and not audio.core:
            return False
        col.send({"t": "ascolta_voce", "a": "nucleo", "on": on})
        return True

    def route_to_core(text: str) -> bool:
        name = route.command(text)
        if not name or not audio.core:
            return False
        log.info("Reader command spoken aloud: %s -> %s", said(text), name)
        col.send({"t": "comando", "a": "nucleo", "nome": name})
        return True

    # audio and ui before the channel: as soon as they connect the supervisor sends "pid", and message() uses them
    # (created later, that first "pid" was lost and the assistant thought the core was not there)
    audio = AudioInCore(None)
    ui = Remote(None, end)
    col = Link("assistente", message, on_closed=end.set)
    audio.col = ui.col = col
    ui.core_reads = lambda: audio.core
    if settings.read("smart.reader_context"):  # off by default: see the setting
        tools.context = lambda: col.ask({"t": "contesto?", "a": "nucleo"}, wait=3.0)
    from . import stt

    try:
        if stt.whisper_missing():   # Windows: the supervisor restarts the assistant when the download has brought it
            raise stt.WhisperMissing("Whisper is missing")
        g = Grillo(overlay=ui, output=audio, pronunciation=pronunciation)
        g.route = route_to_core
        g.core_voice = listen_to_core_voice
        state["grillo"] = g
        g.installing = state.get("installing", False)
        log.info("Assistant ready")
        route.prepare()  # the classifier of spoken commands, in the background (about 2 s)
        if settings.read("decider.engine") == "local":
            from . import local_decider

            local_decider.prepare()  # the decider on the PC (about 1.3 s): the first click does not wait for it
    except stt.WhisperMissing as e:
        # Not said now: the supervisor already says what is being downloaded, or what is missing (model_fetch.py).
        log.warning("The assistant does not start: %s", e)
        state["error"] = without_whisper
    except provider.MissingKey as e:  # the package has no keys: everyone puts in their own
        log.warning("The assistant does not start: %s", e)
        state["error"] = _("The assistant does not start because your {service} key is missing. You can enter it "
                            "from Grillo's menu, Grillo plus N, Settings, Assistant engines.").format(service=e.service)
    except BaseException as e:  # SystemExit too: for example a badly written service
        log.exception("The assistant does not start")
        state["error"] = (_("The assistant cannot start: {details}. Check Grillo's settings.").format(details=e)
                           if isinstance(e, SystemExit)
                           else _("The assistant cannot start. The details are in the file assistant.log, in "
                                  "Grillo's logs folder."))
    if state["error"] and not callable(state["error"]):
        ui.alone(state["error"])
    # If it did not start it stays on anyway, doing nothing: restarting it would not help, the
    # supervisor takes care of it when the settings change.
    end.wait()
    if state["grillo"]:
        try:  # «Conversation closed.», said by the core: the person does not go on talking to nobody
            if state["grillo"].close_conversation():
                col.drain(EXIT_DRAIN)  # the announcement and "occupato" false go out before the process ends
        except Exception:
            log.exception("The conversation did not close cleanly")
        state["grillo"].brain.cancel()
        state["grillo"].speaker.stop()
