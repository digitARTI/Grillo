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
- i comandi del lettore detti a voce («leggi il titolo») vanno al nucleo (instrada.py).
"""

import itertools
import logging
import os
import threading
import time

import numpy as np

from . import capire, impostazioni, instrada, provider, screen, tools
from .canale import Collegamento
from .dizionario import Pronuncia
from .i18n import _

log = logging.getLogger("grillo.assistente")



def suggerimento() -> str:
    return _("Hold down Grillo plus V and speak, or click the microphone on the overlay")


class AudioNelNucleo:
    """L'uscita della voce dell'assistente quando c'è il nucleo (tts.Speaker(uscita=...))."""

    def __init__(self, col: Collegamento):
        self.col = col
        self.nucleo = False  # il supervisore dice se il nucleo è vivo (messaggio «pid»)
        self._numeri = itertools.count(1)
        self._attese: dict[int, threading.Event] = {}
        self._esiti: dict[int, str] = {}

    def attiva(self) -> bool:
        return self.nucleo

    def mostra(self, testo: str) -> None:
        """Il testo che l'assistente sta per dire, per la barra braille del lettore (con qualunque voce)."""
        self.col.invia({"t": "braille_assistente", "a": "nucleo", "testo": str(testo)[:5000]})

    def suona(self, audio: np.ndarray, rate: int, stop: threading.Event, on_level=None) -> None:
        n = next(self._numeri)
        fatto = self._attese[n] = threading.Event()
        self.col.invia({"t": "parla_audio", "a": "nucleo", "id": n, "hz": int(rate)},
                       np.ascontiguousarray(audio, dtype=np.int16).tobytes())
        durata = len(audio) / rate
        # La sfera dell'overlay si muove con la voce: il livello ogni 50 ms, come quando suonava qui.
        win = max(1, rate // 20)
        frames = audio[: len(audio) // win * win].astype(np.float32).reshape(-1, win)
        env = np.sqrt((frames ** 2).mean(axis=1)) if len(frames) else np.zeros(1)
        env = np.clip(env / (env.max() or 1) * 95, 0, 100)
        self._aspetta(n, fatto, stop, durata, env, on_level)

    def testo(self, testo: str, stop: threading.Event) -> None:
        """Lo dice il nucleo con la sua voce («la voce del lettore»)."""
        n = next(self._numeri)
        fatto = self._attese[n] = threading.Event()
        self.col.invia({"t": "parla", "a": "nucleo", "canale": "assistente", "id": n, "testo": testo})
        self._aspetta(n, fatto, stop, 1.0 + len(testo) * 0.08, None, None)

    def _aspetta(self, n, fatto, stop, durata, env, on_level) -> None:
        inizio = time.monotonic()
        # Il nucleo può farla aspettare (sta leggendo): la scadenza è larga, la fine la dice lui.
        scadenza = inizio + durata * 3 + 20
        try:
            while not fatto.wait(0.03):
                if stop.is_set():
                    self.taci()
                    return
                if time.monotonic() > scadenza:
                    log.warning("Il nucleo non ha detto quando ha finito il pezzo %d", n)
                    return
                if on_level is not None and env is not None:
                    i = min(int((time.monotonic() - inizio) * 20), len(env) - 1)
                    on_level(float(env[i]))
            if self._esiti.get(n) == "interrotto":
                stop.set()  # un tasto dell'utente l'ha zittita: il resto della risposta non si dice
        finally:
            self._attese.pop(n, None)
            self._esiti.pop(n, None)
            if on_level is not None:
                on_level(0)

    def detto(self, msg: dict) -> None:
        n = msg.get("id")
        fatto = self._attese.get(n)
        if fatto:
            self._esiti[n] = msg.get("esito", "")
            fatto.set()

    def taci(self) -> None:
        self.col.invia({"t": "taci_assistente", "a": "nucleo"})
        for fatto in list(self._attese.values()):
            fatto.set()


class Remoto:
    """Al posto dell'overlay per __main__.Grillo: stessa interfaccia, ma i messaggi vanno
    all'interfaccia e, per chi non vede, suoni e frasi al nucleo."""

    @property
    def hint(self) -> str:
        return suggerimento()

    def __init__(self, col: Collegamento, fine: threading.Event):
        self.col, self.fine = col, fine
        self._fase = "idle"
        self._livello_a = 0.0

    def _a(self, chi: str, msg: dict) -> None:
        self.col.invia({**msg, "a": chi})

    def _dici(self, testo: str) -> None:
        if testo:
            self._a("nucleo", {"t": "parla", "canale": "avvisi", "testo": testo})

    def _suono(self, nome: str) -> None:
        self._a("nucleo", {"t": "suono", "nome": nome})

    def state(self, s: str, msg: str = "", icon: str = "") -> None:
        self._a("interfaccia", {"t": "stato", "s": s, "msg": msg, "icona": icon})
        occupato = s in ("listening", "thinking", "speaking", "confirm")
        if occupato != getattr(self, "_occupato", False):  # il supervisore non riavvia mentre l'assistente lavora
            self._occupato = occupato
            self._a("supervisore", {"t": "occupato", "v": occupato})
        if s == "listening":
            self._suono("ascolto")
        elif s == "thinking" and self._fase not in ("thinking", "confirm"):
            self._suono("penso")
        elif s == "error":
            self._suono("errore")
            self._dici(msg)
        elif s == "idle" and msg:
            self._dici(msg)
        self._fase = s

    def text(self, role: str, msg: str) -> None:
        self._a("interfaccia", {"t": "testo", "ruolo": role, "msg": msg})

    def level(self, v: float) -> None:
        adesso = time.monotonic()
        if v and adesso - self._livello_a < 0.045:
            return  # basta un aggiornamento ogni 50 ms
        self._livello_a = adesso
        self._a("interfaccia", {"t": "livello", "v": round(float(v), 1)})

    def notice(self, msg: str) -> None:
        self._a("interfaccia", {"t": "avviso", "msg": msg})
        if msg != self.hint:
            self._dici(msg)

    def confirm(self, what: str, seconds: int = 30) -> None:
        self._a("interfaccia", {"t": "conferma", "testo": what, "secondi": seconds})
        self._a("nucleo", {"t": "conferma", "testo": what, "secondi": seconds})

    def confirm_done(self, ok: bool, scaduta: bool = False) -> None:
        self._a("interfaccia", {"t": "conferma_chiusa", "ok": ok, "scaduta": scaduta})
        self._a("nucleo", {"t": "conferma_chiusa", "ok": ok, "scaduta": scaduta})

    def quit(self, code: int = 0) -> None:
        self._a("supervisore", {"t": "esci"})

    def alone(self, message: str) -> None:
        self._a("interfaccia", {"t": "solo", "msg": message})
        self._dici(message)

    def step_aside(self, x: int, y: int) -> None:
        # Aspetta che l'overlay si sia tolto, ma non più di un secondo: il clic deve partire.
        self.col.chiedi({"t": "scansati", "a": "interfaccia", "x": x, "y": y}, attesa=1.0)


def main(Grillo) -> None:
    """Grillo: la classe di __main__ (passata da lì: importare __main__ una seconda volta lo rifarebbe)."""
    fine = threading.Event()
    stato: dict = {"grillo": None, "error": ""}
    pronuncia = Pronuncia()

    def capisci(msg: dict) -> None:
        tipo = msg.get("tipo")
        if tipo == "descrivi":
            testo = capire.descrivi_da(msg.get("titolo", ""), msg.get("immagine", ""))
        elif tipo == "immagine":
            testo = capire.descrivi_immagine_da(msg.get("titolo", ""), msg.get("immagine", ""))
        elif tipo == "nome":
            testo = capire.nome_da(msg.get("ruolo", ""), msg.get("immagine", ""))
        else:
            testo = capire.riassumi_da(msg.get("titolo", ""), msg.get("testo", ""))
        col.rispondi(msg, **{"testo": testo})

    def messaggio(msg: dict, dati: bytes) -> None:
        t, g = msg.get("t"), stato["grillo"]
        if t == "detto":
            audio.detto(msg)
        elif t == "pid":
            pid = msg.get("pid") or {}
            audio.nucleo = "nucleo" in pid
            screen.PROPRI.clear()
            screen.PROPRI.update(int(p) for p in pid.values())
        elif t == "esci":
            fine.set()
            if g is None:  # sta ancora caricando i modelli nel thread principale: niente da salvare
                os._exit(0)
        elif t == "impostazioni_cambiate":
            impostazioni.IMPOSTAZIONI.ricarica()
            if {"dizionario", "lettore.parole_inglesi"} & set(msg.get("chiavi") or []):
                pronuncia.carica()
        elif t == "capire":
            threading.Thread(target=capisci, args=(msg,), name="capire", daemon=True).start()
        elif t in ("talk", "cancel", "confirm", "typed", "nuova", "ripeti"):
            if g is None:
                ui.notice(stato["error"] or _("The assistant is still getting ready, try again shortly."))
                return
            if t == "ripeti":
                g.ripeti()
            else:
                g.handle({k: v for k, v in msg.items() if k not in ("a", "da")})

    def instrada_a_nucleo(testo: str) -> bool:
        nome = instrada.comando(testo)
        if not nome or not audio.nucleo:
            return False
        log.info("Comando del lettore detto a voce: %s -> %s", testo, nome)
        col.invia({"t": "comando", "a": "nucleo", "nome": nome})
        return True

    # audio e ui prima del canale: appena collegati il supervisore manda «pid», e messaggio() li usa
    # (creati dopo, quel primo «pid» andava perso e l'assistente credeva che il nucleo non ci fosse)
    audio = AudioNelNucleo(None)
    ui = Remoto(None, fine)
    col = Collegamento("assistente", messaggio, su_chiuso=fine.set)
    audio.col = ui.col = col
    if impostazioni.leggi("intelligenti.contesto_lettore"):  # spento di base: vedi l'impostazione
        tools.contesto = lambda: col.chiedi({"t": "contesto?", "a": "nucleo"}, attesa=3.0)
    try:
        g = Grillo(overlay=ui, uscita=audio, pronuncia=pronuncia)
        g.instrada = instrada_a_nucleo
        stato["grillo"] = g
        log.info("Assistente pronto")
        instrada.prepara()  # il classificatore dei comandi detti, in sottofondo (circa 2 s)
        if impostazioni.leggi("decisore.motore") == "locale":
            from . import decisore_locale

            decisore_locale.prepara()  # il decisore sul PC (circa 1,3 s): il primo clic non lo aspetta
    except provider.MancaChiave as e:  # il pacchetto non ha chiavi: ognuno mette la sua
        log.warning("L'assistente non parte: %s", e)
        stato["error"] = _("The assistant does not start because your {service} key is missing. You can enter it "
                            "from Grillo's menu, Grillo plus N, Settings, Assistant engines.").format(service=e.servizio)
    except BaseException as e:  # anche SystemExit: per esempio un servizio scritto male
        log.exception("L'assistente non parte")
        stato["error"] = (_("The assistant cannot start: {details}. Check Grillo's settings.").format(details=e)
                           if isinstance(e, SystemExit)
                           else _("The assistant cannot start. The details are in the file assistente.log, in "
                                  "Grillo's logs folder."))
    if stato["error"]:
        ui.alone(stato["error"])
    # Se non è partito resta acceso lo stesso, senza fare niente: riavviarlo non servirebbe, ci pensa
    # il supervisore quando cambiano le impostazioni.
    fine.wait()
    if stato["grillo"]:
        stato["grillo"].brain.cancel()
        stato["grillo"].speaker.stop()
