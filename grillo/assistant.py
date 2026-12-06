# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""L'assistente dentro Grillo intero: python -m grillo --assistente (lo avvia il supervisore).

È il Grillo di __main__ (cervello, microfono, trascrizione, voce Kokoro), ma senza Qt e senza
un'uscita audio sua:
- quello che prima l'overlay mostrava va all'interfaccia (Remoto); chi non vede sente invece
  suoni brevi e i messaggi importanti, detti dal nucleo;
- la voce va al nucleo, che ha l'unica uscita audio (AudioNelNucleo): Kokoro sintetizza qui e
  manda il suono a pezzi, la voce del lettore riceve il testo;
- le conferme le chiede il nucleo a voce, l'interfaccia sull'overlay e la scheda sul display;
- i comandi del lettore detti a voce («leggi il titolo») vanno al nucleo (route.py).
"""

import itertools
import logging
import os
import threading
import time

import numpy as np

from . import understand, settings, route, provider, screen, tools
from .channel import Link
from .dictionary import Pronunciation
from .i18n import _

log = logging.getLogger("grillo.assistant")



def suggestion() -> str:
    return _("Hold down Grillo plus V and speak, or click the microphone on the overlay")


class AudioInCore:
    """L'uscita della voce dell'assistente quando c'è il nucleo (tts.Speaker(uscita=...))."""

    def __init__(self, col: Link):
        self.col = col
        self.core = False  # il supervisore dice se il nucleo è vivo (messaggio «pid»)
        self._numbers = itertools.count(1)
        self._waits: dict[int, threading.Event] = {}
        self._outcomes: dict[int, str] = {}

    def activate(self) -> bool:
        return self.core

    def display(self, text: str) -> None:
        """Il testo che l'assistente sta per dire, per la barra braille del lettore (con qualunque voce)."""
        self.col.send({"t": "braille_assistente", "a": "nucleo", "testo": str(text)[:5000]})

    def play(self, audio: np.ndarray, rate: int, stop: threading.Event, on_level=None) -> None:
        n = next(self._numbers)
        done = self._waits[n] = threading.Event()
        self.col.send({"t": "parla_audio", "a": "nucleo", "id": n, "hz": int(rate)},
                       np.ascontiguousarray(audio, dtype=np.int16).tobytes())
        duration = len(audio) / rate
        # La sfera dell'overlay si muove con la voce: il livello ogni 50 ms, come quando suonava qui.
        win = max(1, rate // 20)
        frames = audio[: len(audio) // win * win].astype(np.float32).reshape(-1, win)
        env = np.sqrt((frames ** 2).mean(axis=1)) if len(frames) else np.zeros(1)
        env = np.clip(env / (env.max() or 1) * 95, 0, 100)
        self._wait_for(n, done, stop, duration, env, on_level)

    def text(self, text: str, stop: threading.Event) -> None:
        """Lo dice il nucleo con la sua voce («la voce del lettore»)."""
        n = next(self._numbers)
        done = self._waits[n] = threading.Event()
        self.col.send({"t": "parla", "a": "nucleo", "canale": "assistente", "id": n, "testo": text})
        self._wait_for(n, done, stop, 1.0 + len(text) * 0.08, None, None)

    def _wait_for(self, n, done, stop, duration, env, on_level) -> None:
        begin = time.monotonic()
        # Il nucleo può farla aspettare (sta leggendo): la scadenza è larga, la fine la dice lui.
        deadline = begin + duration * 3 + 20
        try:
            while not done.wait(0.03):
                if stop.is_set():
                    self.silence()
                    return
                if time.monotonic() > deadline:
                    log.warning("Il nucleo non ha detto quando ha finito il pezzo %d", n)
                    return
                if on_level is not None and env is not None:
                    i = min(int((time.monotonic() - begin) * 20), len(env) - 1)
                    on_level(float(env[i]))
            if self._outcomes.get(n) == "interrotto":
                stop.set()  # un tasto dell'utente l'ha zittita: il resto della risposta non si dice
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
    """Al posto dell'overlay per __main__.Grillo: stessa interfaccia, ma i messaggi vanno
    all'interfaccia e, per chi non vede, suoni e frasi al nucleo."""

    @property
    def hint(self) -> str:
        return suggestion()

    def __init__(self, col: Link, end: threading.Event):
        self.col, self.end = col, end
        self._phase = "idle"
        self._level_at = 0.0

    def _a(self, who: str, msg: dict) -> None:
        self.col.send({**msg, "a": who})

    def _say(self, text: str) -> None:
        if text:
            self._a("nucleo", {"t": "parla", "canale": "avvisi", "testo": text})

    def _sound(self, name: str) -> None:
        self._a("nucleo", {"t": "suono", "nome": name})

    def state(self, s: str, msg: str = "", icon: str = "") -> None:
        self._a("interfaccia", {"t": "stato", "s": s, "msg": msg, "icona": icon})
        busy = s in ("listening", "thinking", "speaking", "confirm")
        if busy != getattr(self, "_busy", False):  # il supervisore non riavvia mentre l'assistente lavora
            self._busy = busy
            self._a("supervisore", {"t": "occupato", "v": busy})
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
            return  # basta un aggiornamento ogni 50 ms
        self._level_at = now
        self._a("interfaccia", {"t": "livello", "v": round(float(v), 1)})

    def notice(self, msg: str) -> None:
        self._a("interfaccia", {"t": "avviso", "msg": msg})
        if msg != self.hint:
            self._say(msg)

    def confirm(self, what: str, seconds: int = 30) -> None:
        self._a("interfaccia", {"t": "conferma", "testo": what, "secondi": seconds})
        self._a("nucleo", {"t": "conferma", "testo": what, "secondi": seconds})

    def confirm_done(self, ok: bool, expired: bool = False) -> None:
        self._a("interfaccia", {"t": "conferma_chiusa", "ok": ok, "scaduta": expired})
        self._a("nucleo", {"t": "conferma_chiusa", "ok": ok, "scaduta": expired})

    def quit(self, code: int = 0) -> None:
        self._a("supervisore", {"t": "esci"})

    def alone(self, message: str) -> None:
        self._a("interfaccia", {"t": "solo", "msg": message})
        self._say(message)

    def step_aside(self, x: int, y: int) -> None:
        # Aspetta che l'overlay si sia tolto, ma non più di un secondo: il clic deve partire.
        self.col.ask({"t": "scansati", "a": "interfaccia", "x": x, "y": y}, wait=1.0)


def main(Grillo) -> None:
    """Grillo: la classe di __main__ (passata da lì: importare __main__ una seconda volta lo rifarebbe)."""
    end = threading.Event()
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
            screen.OWN.clear()
            screen.OWN.update(int(p) for p in pid.values())
        elif t == "esci":
            end.set()
            if g is None:  # sta ancora caricando i modelli nel thread principale: niente da salvare
                os._exit(0)
        elif t == "impostazioni_cambiate":
            settings.SETTINGS.reload()
            if {"dizionario", "lettore.parole_inglesi"} & set(msg.get("chiavi") or []):
                pronunciation.load()
        elif t == "capire":
            threading.Thread(target=work_out, args=(msg,), name="capire", daemon=True).start()
        elif t in ("talk", "cancel", "confirm", "typed", "nuova", "ripeti"):
            if g is None:
                ui.notice(state["error"] or _("The assistant is still getting ready, try again shortly."))
                return
            if t == "ripeti":
                g.repeat()
            else:
                g.handle({k: v for k, v in msg.items() if k not in ("a", "da")})

    def route_to_core(text: str) -> bool:
        name = route.command(text)
        if not name or not audio.core:
            return False
        log.info("Comando del lettore detto a voce: %s -> %s", text, name)
        col.send({"t": "comando", "a": "nucleo", "nome": name})
        return True

    # audio e ui prima del canale: appena collegati il supervisore manda «pid», e messaggio() li usa
    # (creati dopo, quel primo «pid» andava perso e l'assistente credeva che il nucleo non ci fosse)
    audio = AudioInCore(None)
    ui = Remote(None, end)
    col = Link("assistente", message, on_closed=end.set)
    audio.col = ui.col = col
    if settings.read("intelligenti.contesto_lettore"):  # spento di base: vedi l'impostazione
        tools.context = lambda: col.ask({"t": "contesto?", "a": "nucleo"}, wait=3.0)
    try:
        g = Grillo(overlay=ui, output=audio, pronunciation=pronunciation)
        g.route = route_to_core
        state["grillo"] = g
        log.info("Assistente pronto")
        route.prepare()  # il classificatore dei comandi detti, in sottofondo (circa 2 s)
        if settings.read("decisore.motore") == "locale":
            from . import local_decider

            local_decider.prepare()  # il decisore sul PC (circa 1,3 s): il primo clic non lo aspetta
    except provider.MissingKey as e:  # il pacchetto non ha chiavi: ognuno mette la sua
        log.warning("L'assistente non parte: %s", e)
        state["error"] = _("The assistant does not start because your {service} key is missing. You can enter it "
                            "from Grillo's menu, Grillo plus N, Settings, Assistant engines.").format(service=e.service)
    except BaseException as e:  # anche SystemExit: per esempio un servizio scritto male
        log.exception("L'assistente non parte")
        state["error"] = (_("The assistant cannot start: {details}. Check Grillo's settings.").format(details=e)
                           if isinstance(e, SystemExit)
                           else _("The assistant cannot start. The details are in the file assistente.log, in "
                                  "Grillo's logs folder."))
    if state["error"]:
        ui.alone(state["error"])
    # Se non è partito resta acceso lo stesso, senza fare niente: riavviarlo non servirebbe, ci pensa
    # il supervisore quando cambiano le impostazioni.
    end.wait()
    if state["grillo"]:
        state["grillo"].brain.cancel()
        state["grillo"].speaker.stop()
