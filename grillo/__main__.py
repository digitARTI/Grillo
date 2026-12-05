# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Avvio di Grillo:
    python -m grillo                 Grillo intero: il supervisore avvia lettore, interfaccia e
                                     assistente e li tiene collegati (supervisore.py)
    python -m grillo --impostazioni  la finestra delle impostazioni (in Grillo aperto, se c'è)
    python -m grillo --lettore       solo il lettore di schermo (lettore.py), per i banchi
    python -m grillo --console       solo l'assistente, nella console (sviluppo)
    python -m grillo --overlay [--con-scheda] [--porta COM7]
                                     solo l'assistente con l'overlay, come lo avvia l'agente della
                                     scheda (agente.py) nei pacchetti di prima
--nucleo, --assistente e --interfaccia sono i processi che avvia il supervisore.

Comandi nella console (--console, utili anche senza display):
  Invio            inizia / finisce di parlare
  testo + Invio    scrive a Grillo invece di parlargli
  s / n            conferma o annulla un'azione rischiosa
  /stop            ferma il lavoro in corso (anche toccando il display)
  /nuova           dimentica la conversazione
  /esci            chiude Grillo
"""

import argparse
import ctypes
import locale
import logging
import os
import queue
import sys
import threading
import time
from logging.handlers import RotatingFileHandler

import psutil

from . import impostazioni
from .config import CONFIG, INSTANCE_MUTEX, ROOT

log = logging.getLogger("grillo")

# Le librerie dell'assistente (modello, schermo, microfono, voce: 3,4 s di import) si caricano solo
# nei processi che lo fanno girare. Supervisore e lettore devono partire subito.
llm = provider = screen = tools = Device = Recorder = Transcriber = Speaker = None


def _moduli_assistente() -> None:
    global llm, provider, screen, tools, Device, Recorder, Transcriber, Speaker
    from . import llm, provider, screen, tools  # noqa: F811
    from .device import Device  # noqa: F811
    from .stt import Recorder, Transcriber  # noqa: F811
    from .tts import Speaker  # noqa: F811

DISPLAY_CHARS = 100  # testo che il display riesce a mostrare nella conferma (3 righe)
UNPLUGGED_QUIT = 8   # secondi senza scheda dopo i quali Grillo avviato con --con-scheda si chiude
_instance = None


class Grillo:
    def __init__(self, overlay=None, port: str | None = None, with_board: bool = False, uscita=None,
                 pronuncia=None):
        # l'overlay di vetro sul PC (overlay.Overlay), oppure con Grillo intero assistente.Remoto
        self.overlay = overlay
        self.with_board = with_board  # avviato dall'agente: si chiude quando la scheda viene staccata
        self.pronuncia = pronuncia    # il dizionario di pronuncia, se c'è
        # Con Grillo intero: una frase che è un comando del lettore va al nucleo (vedi assistente.py).
        self.instrada = None
        self._ultima = ""             # l'ultima risposta, per Grillo+H
        provider.verifica()
        api = llm.client()
        port = port or CONFIG.serial_port
        self.device = Device(port, self.handle, on_link=self._link) if port != "off" else None
        if overlay:  # i clic col mouse di Grillo non devono finire sull'overlay
            screen.before_mouse.append(overlay.step_aside)
        self.recorder = Recorder(on_level=self._level)
        print("Preparo trascrizione e voce...")
        self.transcribe = Transcriber()  # trascrizione e voce sempre sul PC
        self.speaker = Speaker(on_level=self._level, uscita=uscita)
        # La voce comincia a prepararsi mentre il modello scrive ancora la risposta.
        self.brain = llm.Brain(api, confirm=self._confirm, on_tool=self._on_tool, on_text=self._anticipa)
        tools.on_timer = self._reminder

        self._lock = threading.Lock()
        self._phase = "idle"  # idle | listening | thinking | speaking
        self._confirm_q: queue.Queue[bool] = queue.Queue()
        self._awaiting_confirm = False
        self._console_only = False  # conferma troppo lunga per il display: vale solo quella in console
        self._reminders: list[str] = []  # promemoria arrivati mentre Grillo era occupato
        self._state("idle")
        if overlay:
            overlay.notice(overlay.hint)
        if with_board and self.device:
            self._spawn(self._watch_board)

    # --- eventi (display e console) -------------------------------------------

    def _anticipa(self, parziale: str | None) -> None:
        """Il testo che il modello sta scrivendo va alla voce già passato dal dizionario di pronuncia,
        come lo sarà in say(): se no le frasi preparate in anticipo non sono quelle che poi si dicono."""
        self.speaker.prefetch(self.pronuncia(parziale) if self.pronuncia and parziale else parziale)

    def handle(self, ev: dict) -> None:
        t = ev.get("t")
        if t == "confirm":
            if self._awaiting_confirm:
                # console e overlay mostrano il testo intero e il nucleo lo dice tutto; il display
                # solo l'inizio
                if ev.get("v") and self._console_only and ev.get("src") not in ("console", "overlay", "nucleo"):
                    self._notice("Il testo è lungo: leggilo e confermalo " + ("qui" if self.overlay else
                                                                              "nella console (s/n)"))
                    return
                self._confirm_q.put(bool(ev.get("v")))
        elif t == "talk" and ev.get("s") == "down":
            self._start_listening()
        elif t == "talk" and ev.get("s") == "up":
            self._stop_listening()
        elif t == "cancel":
            self.speaker.stop()
            if self._phase == "thinking":  # ferma anche il lavoro sul PC, non solo la voce
                self.brain.cancel()
                if self._awaiting_confirm:
                    self._confirm_q.put(False)
        elif t == "typed":
            with self._lock:
                busy = self._phase != "idle"
                if not busy:
                    self._phase = "thinking"
            if busy:
                self._notice("Aspetta che abbia finito.")
                return
            self._spawn(self._answer, ev["msg"])
        elif t == "nuova":  # dall'overlay, come /nuova nella console
            if self._phase != "idle":
                self._notice("Aspetta che abbia finito, poi ricomincia una nuova conversazione.")
            else:
                self.brain.reset()
                self._notice("Conversazione azzerata: ricominciamo da capo.")
        elif t == "esci":
            self._quit()

    def _start_listening(self) -> None:
        with self._lock:
            if self._phase == "speaking":
                self.speaker.stop()  # parlargli sopra lo interrompe
            elif self._phase == "thinking" and not self._awaiting_confirm:
                self.brain.cancel()  # toccarlo mentre lavora lo ferma al prossimo passaggio
                self._state("thinking", "Mi fermo...", "cross")
                return
            elif self._phase != "idle":
                return
            self._phase = "listening"
        try:
            self.recorder.start()
        except Exception:  # nessun microfono, o Windows non lo lascia usare alle app
            log.exception("Microfono non disponibile")
            return self._fail("Non riesco a usare il microfono. Controlla in Impostazioni > Privacy > "
                              "Microfono che le app desktop possano usarlo.")
        self._state("listening", "Ti ascolto...", "mic")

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

    # --- lavoro in background ------------------------------------------------

    def _spawn(self, fn, *args) -> None:
        threading.Thread(target=fn, args=args, daemon=True).start()

    def _from_audio(self, audio) -> None:
        self._state("thinking", "Trascrivo...", "dots")
        try:
            text = self.transcribe(audio)
        except Exception:
            log.exception("Trascrizione fallita")
            return self._fail("Non riesco a trascrivere quello che hai detto. Riprova.")
        if not text:
            return self._finish("Non ho sentito niente", "question")
        if self.instrada and self.instrada(text):
            self._text("user", text)
            return self._finish()  # un comando del lettore: lo esegue il nucleo, il modello non serve
        self._answer(text)

    def _answer(self, text: str) -> None:
        print(f"\nTu:     {text}")
        log.info("Domanda: %s", text)
        self._text("user", text)
        self._state("thinking", "Ci penso...", "dots")
        try:
            answer = self.brain.ask(text)
        except Exception as e:
            log.exception("Il modello non risponde")
            self.speaker.prefetch(None)  # la voce preparata a metà risposta non serve più
            return self._fail("Il mio cervello non risponde, riprova tra poco")
        print(f"Grillo: {answer}\n")
        log.info("Risposta: %s", answer)
        self._ultima = answer
        self._text("grillo", answer)
        self._speak_only(answer)

    def ripeti(self) -> None:
        """Grillo+H: ridice l'ultima risposta (interrotta da un tasto, o non capita)."""
        with self._lock:
            busy = self._phase != "idle"
            if not busy and self._ultima:
                self._phase = "speaking"
        if busy:
            return self._notice("Aspetta che abbia finito.")
        if not self._ultima:
            return self._notice("Non ho ancora risposto a niente.")
        self._spawn(self._speak_only, self._ultima)

    def _speak_only(self, text: str) -> None:
        with self._lock:
            if self._phase == "listening":
                self.speaker.prefetch(None)  # l'utente ha ripreso a parlare: la risposta non si dice
                return
            self._phase = "speaking"
        self._state("speaking", "", "speaker")
        try:
            self.speaker.say(self.pronuncia(text) if self.pronuncia else text)
        except Exception:
            log.exception("Voce non disponibile")
        self._finish()

    def _finish(self, msg: str = "", icon: str = "") -> None:
        with self._lock:
            if self._phase == "listening":  # l'utente ha già ripreso a parlare
                return
            self._phase = "idle"
            reminder = self._reminders.pop(0) if self._reminders else None
        self._state("idle", msg, icon)
        if reminder:
            self._spawn(self._speak_only, reminder)

    def _reminder(self, msg: str) -> None:
        """Un timer è scaduto: lo dice subito se Grillo è libero, se no appena finisce."""
        if self.overlay:
            self.overlay.notice(f"Promemoria: {msg}")
        with self._lock:
            if self._phase != "idle":
                self._reminders.append(f"Promemoria: {msg}")
                return
        self._spawn(self._speak_only, f"Promemoria: {msg}")

    def _fail(self, msg: str) -> None:
        print(f"Grillo: {msg}")
        self._state("error", msg, "alert")
        with self._lock:
            self._phase = "idle"

    # --- callback del cervello -------------------------------------------------

    def _confirm(self, what: str) -> bool:
        while not self._confirm_q.empty():
            self._confirm_q.get_nowait()
        # Il display mostra circa 100 caratteri: oltre, la parte rischiosa potrebbe non vedersi,
        # quindi il display mostra l'inizio e la conferma va data nella console o nell'overlay,
        # che hanno tutto.
        self._console_only = len(what) > DISPLAY_CHARS
        where = "sul PC" if self.overlay else "in console"
        shown = what[:DISPLAY_CHARS - 25] + f"… conferma {where}" if self._console_only else what
        self._awaiting_confirm = True
        self._state("confirm", shown)
        if self.overlay:
            self.overlay.confirm(what, CONFIG.attesa_conferma)
        print(f"\n>>> Confermi? {what}  [s/n]")
        try:
            ok = self._confirm_q.get(timeout=CONFIG.attesa_conferma)
        except queue.Empty:
            ok, scaduta = False, True
        else:
            scaduta = False
        self._awaiting_confirm = False
        self._console_only = False
        done = getattr(self.overlay, "confirm_done", None)  # con Grillo intero: il nucleo smette di aspettare S o N
        if done:
            done(ok, scaduta)
        self._state("thinking", *(("Ok, procedo...", "check") if ok else ("Annullato", "cross")))
        return ok

    def _on_tool(self, name: str) -> None:
        self._state("thinking", name.replace("_", " ").capitalize() + "...", "gear")

    # --- uscita verso display e console -------------------------------------

    def _state(self, s: str, msg: str = "", icon: str = "") -> None:
        # Sul display il messaggio diventa un'icona: verde ok, gialla al lavoro, rossa problema.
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

    # --- scheda e uscita ---------------------------------------------------------------

    def _link(self, on: bool) -> None:
        """La scheda si è collegata o scollegata (dal thread del display)."""
        if not self.overlay:
            return
        confirming = getattr(self, "_awaiting_confirm", False)  # la richiesta di conferma resta visibile
        if on:
            if self.with_board and not confirming:  # via «scheda scollegata»
                self.overlay.state(getattr(self, "_phase", None) or "avvio")
            self.overlay.notice("Scheda collegata: tieni premuto lo schermo di Grillo e parla")
        elif self.with_board:
            if not confirming:
                self.overlay.state("off")
            self.overlay.notice(f"Scheda scollegata: se non la riattacchi chiudo Grillo tra {UNPLUGGED_QUIT} secondi")
        else:
            self.overlay.notice("Scheda scollegata: puoi parlare a Grillo con il microfono qui accanto")

    def _watch_board(self) -> None:
        """Avviato dall'agente: quando la scheda resta staccata per qualche secondo, Grillo si chiude."""
        gone_since = None
        while True:
            time.sleep(1)
            if self.device.connected or self.device.port_present():
                gone_since = None
                continue
            gone_since = gone_since or time.monotonic()
            if time.monotonic() - gone_since >= UNPLUGGED_QUIT:
                log.info("Scheda staccata da %d secondi: chiudo Grillo", UNPLUGGED_QUIT)
                self._quit()
                return

    def _quit(self, code: int = 0) -> None:
        self.brain.cancel()
        self.speaker.stop()
        if self.overlay:
            self.overlay.quit(code)


def console(g: Grillo) -> None:
    print(__doc__.split("\n", 2)[2])
    for line in sys.stdin:
        line = line.strip()
        if g._awaiting_confirm and line.lower() in ("s", "si", "sì", "n", "no"):
            g.handle({"t": "confirm", "v": line.lower().startswith("s"), "src": "console"})
        elif line == "/esci":
            return
        elif line == "/stop":
            g.brain.cancel()
            print("Mi fermo al prossimo passaggio.")
        elif line == "/nuova":
            if g._phase != "idle":  # azzerare a metà lascerebbe il compito in corso senza storia
                print("Aspetta che abbia finito, poi /nuova.")
                continue
            g.brain.reset()
            print("Conversazione azzerata.")
        elif line:
            g.handle({"t": "typed", "msg": line})
        elif g.listening:
            g.handle({"t": "talk", "s": "up"})
        else:
            g.handle({"t": "talk", "s": "down"})
            print("Ti ascolto... (Invio per finire)")


def run_overlay(args: argparse.Namespace, started: float) -> int:
    """Grillo con l'overlay di vetro: l'overlay compare subito, Grillo si prepara dietro."""
    from . import overlay  # Qt solo quando serve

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
            grillo.append(Grillo(overlay=ov, port=args.porta, with_board=args.con_scheda))
            log.info("Grillo pronto in %.0f s", time.time() - started)
        except BaseException as e:  # anche SystemExit, per esempio se manca la chiave del modello
            log.exception("Grillo non parte")
            ov.alone(f"Grillo non riesce a partire: {e}" if isinstance(e, SystemExit) else
                     "Grillo non riesce a partire. Il dettaglio è nella cartella logs di Grillo.")

    threading.Thread(target=boot, name="avvio", daemon=True).start()
    return app.exec()


def _fine(codice: int) -> None:
    """Esce senza aspettare i thread di microfono, voce, modelli e canale."""
    logging.shutdown()
    os._exit(codice or 0)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m grillo", description="Grillo: lettore di schermo e assistente.")
    parser.add_argument("--impostazioni", action="store_true", help="apre le impostazioni di Grillo")
    parser.add_argument("--lettore", action="store_true",
                        help="solo il lettore di schermo: senza assistente, senza chiavi e senza rete")
    parser.add_argument("--console", action="store_true", help="solo l'assistente, nella console")
    parser.add_argument("--overlay", action="store_true", help="solo l'assistente, con l'overlay di vetro")
    parser.add_argument("--con-scheda", action="store_true", help="chiudi Grillo quando la scheda viene staccata")
    parser.add_argument("--porta", help="porta seriale della scheda, es. COM7 (se no scheda.porta delle impostazioni)")
    for chi in ("nucleo", "assistente", "interfaccia"):
        parser.add_argument(f"--{chi}", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    started = psutil.Process().create_time()  # dall'avvio del processo, import compresi
    ruolo = next((r for r in ("nucleo", "assistente", "interfaccia", "lettore", "impostazioni") if getattr(args, r)),
                 "grillo" if args.console or args.overlay else "supervisore")
    (ROOT / "logs").mkdir(exist_ok=True)
    # Un diario per processo (logs/<ruolo>.log, ultimi 4 MB): due processi sullo stesso file si
    # rubano la rotazione. Quello dell'assistente da solo resta grillo.log, come prima.
    diario = {"nucleo": "lettore", "lettore": "lettore", "impostazioni": "interfaccia"}.get(ruolo, ruolo)
    if sys.stderr is None:  # avviato con pythonw, senza console: gli errori non gestiti vanno in un file
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
        sys.stderr = open(ROOT / "logs" / f"errori-{diario}.log", "a", encoding="utf-8", buffering=1)
        logging.getLogger().setLevel(logging.INFO)  # il diario solo nel suo file, non anche negli errori
    else:
        logging.basicConfig(level=logging.INFO, format=f"%(asctime)s [{ruolo}] %(name)s: %(message)s",
                            datefmt="%H:%M:%S")
    try:
        file_log = RotatingFileHandler(ROOT / "logs" / f"{diario}.log", maxBytes=1_000_000, backupCount=3,
                                       encoding="utf-8")
    except PermissionError:  # lo tiene aperto un altro processo con lo stesso ruolo
        file_log = RotatingFileHandler(ROOT / "logs" / f"{diario}-{os.getpid()}.log", maxBytes=1_000_000,
                                       encoding="utf-8")
    file_log.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger().addHandler(file_log)
    if diario == "lettore":
        # La barra braille ha anche un diario suo (logs/braille.log), da mandare se la barra non va: dispositivi
        # trovati, celle, tasti. Le stesse righe restano anche in quello del lettore.
        try:
            file_braille = RotatingFileHandler(ROOT / "logs" / "braille.log", maxBytes=300_000, backupCount=1,
                                               encoding="utf-8")
            file_braille.setFormatter(file_log.formatter)
            logging.getLogger("grillo.barra").addHandler(file_braille)
        except PermissionError:
            pass
    impostazioni.racconta()  # da dove vengono le impostazioni e cosa non andava, ora che c'è il diario
    threading.excepthook = lambda a: log.error("Errore non gestito nel thread %s", getattr(a.thread, "name", "?"),
                                               exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    for noisy in ("httpx", "openai", "faster_whisper"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    for loc in ("it_IT.UTF-8", "Italian_Italy.1252", "it-IT"):
        try:
            locale.setlocale(locale.LC_TIME, loc)
            break
        except locale.Error:
            pass
    if args.lettore or args.nucleo:
        # Un processo a sé, apposta: il lettore interroga le finestre con UI Automation e non deve
        # condividere il processo con una finestra propria (l'overlay), altrimenti si bloccano.
        from . import lettore
        log.info("Avvio il lettore di schermo%s", " (nucleo di Grillo)" if args.nucleo else "")
        lettore.main(con_canale=args.nucleo)
        _fine(0)
    if args.assistente:
        _moduli_assistente()
        from . import assistente
        log.info("Avvio l'assistente (dentro Grillo)")
        assistente.main(Grillo)
        _fine(0)
    if args.interfaccia or args.impostazioni:
        from . import interfaccia
        if args.impostazioni:
            from .supervisore import apri_impostazioni_in_grillo
            if apri_impostazioni_in_grillo():
                log.info("Grillo è aperto: gli ho chiesto di aprire le impostazioni")
                return
        _fine(interfaccia.main(solo_impostazioni=args.impostazioni))
    if not (args.console or args.overlay):
        from . import supervisore
        _fine(supervisore.main())
    _moduli_assistente()
    # Un Grillo solo per volta: due si contenderebbero la scheda e il microfono. L'agente
    # guarda questo stesso nome per sapere se Grillo è già aperto.
    global _instance
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    _instance = kernel32.CreateMutexW(None, False, INSTANCE_MUTEX)
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        log.info("Grillo è già aperto: non ne avvio un altro")
        print("Grillo è già aperto.")
        return
    log.info("Avvio Grillo da %s (%s%s)", ROOT, "overlay" if args.overlay else "console",
             f", con la scheda su {args.porta}" if args.con_scheda else "")
    if args.overlay:
        code = run_overlay(args, started)
        log.info("Grillo chiuso")
        logging.shutdown()
        os._exit(code)  # senza aspettare i thread del microfono, della voce e dei modelli
    # Il titolo fa riconoscere la console come «di Grillo»: lì non si lavora, ci si parla.
    ctypes.windll.kernel32.SetConsoleTitleW(screen.OWN_TITLE)
    g = Grillo(port=args.porta)
    log.info("Grillo pronto in %.0f s", time.time() - started)
    try:
        console(g)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
