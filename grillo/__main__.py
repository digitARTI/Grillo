# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Avvio di Grillo:
    python -m grillo                 Grillo intero: il supervisore avvia lettore, interfaccia e
                                     assistente e li tiene collegati (supervisor.py)
    python -m grillo --settings      la finestra delle impostazioni (in Grillo aperto, se c'è;
                                     anche --impostazioni, dei collegamenti della 0.1.x)
    python -m grillo --lettore       solo il lettore di schermo (reader.py), per i banchi
    python -m grillo --console       solo l'assistente, nella console (sviluppo)
    python -m grillo --overlay [--con-scheda] [--porta COM7]
                                     solo l'assistente con l'overlay, come lo avvia l'agente della
                                     scheda (agent.py) nei pacchetti di prima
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

from . import settings
from .config import CONFIG, INSTANCE_MUTEX, ROOT
from .i18n import _, ngettext
from .languages import profile

log = logging.getLogger("grillo")

# Le librerie dell'assistente (modello, schermo, microfono, voce: 3,4 s di import) si caricano solo
# nei processi che lo fanno girare. Supervisore e lettore devono partire subito.
llm = provider = screen = tools = Device = Recorder = Transcriber = Speaker = None


def _assistant_modules() -> None:
    global llm, provider, screen, tools, Device, Recorder, Transcriber, Speaker
    from . import llm, provider, screen, tools  # noqa: F811
    from .device import Device  # noqa: F811
    from .stt import Recorder, Transcriber  # noqa: F811
    from .tts import Speaker  # noqa: F811

DISPLAY_CHARS = 100  # testo che il display riesce a mostrare nella conferma (3 righe)
UNPLUGGED_QUIT = 8   # secondi senza scheda dopo i quali Grillo avviato con --con-scheda si chiude
_instance = None


class Grillo:
    def __init__(self, overlay=None, port: str | None = None, with_board: bool = False, output=None,
                 pronunciation=None):
        # l'overlay di vetro sul PC (overlay.Overlay), oppure con Grillo intero assistente.Remoto
        self.overlay = overlay
        self.with_board = with_board  # avviato dall'agente: si chiude quando la scheda viene staccata
        self.pronunciation = pronunciation    # il dizionario di pronuncia, se c'è
        # Con Grillo intero: una frase che è un comando del lettore va al nucleo (vedi assistente.py).
        self.route = None
        self._last = ""             # l'ultima risposta, per Grillo+H
        provider.verify()
        api = llm.client()
        port = port or CONFIG.serial_port
        self.device = Device(port, self.handle, on_link=self._link) if port != "off" else None
        if overlay:  # i clic col mouse di Grillo non devono finire sull'overlay
            screen.before_mouse.append(overlay.step_aside)
        self.recorder = Recorder(on_level=self._level)
        print(_("Getting transcription and voice ready..."))
        self.transcribe = Transcriber()  # trascrizione e voce sempre sul PC
        self.speaker = Speaker(on_level=self._level, output=output)
        # La voce comincia a prepararsi mentre il modello scrive ancora la risposta.
        self.brain = llm.Brain(api, confirm=self._confirm, on_tool=self._on_tool, on_text=self._anticipate)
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

    def _anticipate(self, partial: str | None) -> None:
        """Il testo che il modello sta scrivendo va alla voce già passato dal dizionario di pronuncia,
        come lo sarà in say(): se no le frasi preparate in anticipo non sono quelle che poi si dicono."""
        self.speaker.prefetch(self.pronunciation(partial) if self.pronunciation and partial else partial)

    def handle(self, ev: dict) -> None:
        t = ev.get("t")
        if t == "confirm":
            if self._awaiting_confirm:
                # console e overlay mostrano il testo intero e il nucleo lo dice tutto; il display
                # solo l'inizio
                if ev.get("v") and self._console_only and ev.get("src") not in ("console", "overlay", "nucleo"):
                    self._notice(_("The text is long: read it and confirm it here") if self.overlay else
                                 _("The text is long: read it and confirm it in the console (y/n)"))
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
                self._notice(_("Wait until I have finished."))
                return
            self._spawn(self._answer, ev["msg"])
        elif t == "nuova":  # dall'overlay, come /nuova nella console
            if self._phase != "idle":
                self._notice(_("Wait until I have finished, then start a new conversation."))
            else:
                self.brain.reset()
                self._notice(_("Conversation cleared: let us start again."))
        elif t == "esci":
            self._quit()

    def _start_listening(self) -> None:
        with self._lock:
            if self._phase == "speaking":
                self.speaker.stop()  # parlargli sopra lo interrompe
            elif self._phase == "thinking" and not self._awaiting_confirm:
                self.brain.cancel()  # toccarlo mentre lavora lo ferma al prossimo passaggio
                self._state("thinking", _("Stopping..."), "cross")
                return
            elif self._phase != "idle":
                return
            self._phase = "listening"
        try:
            self.recorder.start()
        except Exception:  # nessun microfono, o Windows non lo lascia usare alle app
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

    # --- lavoro in background ------------------------------------------------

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
            return self._finish()  # un comando del lettore: lo esegue il nucleo, il modello non serve
        self._answer(text)

    def _answer(self, text: str) -> None:
        print("\n" + _("You:     {text}").format(text=text))
        log.info("Question: %s", text)
        self._text("user", text)
        self._state("thinking", _("Thinking..."), "dots")
        try:
            answer = self.brain.ask(text)
        except Exception as e:
            log.exception("The model does not answer")
            self.speaker.prefetch(None)  # la voce preparata a metà risposta non serve più
            return self._fail(_("My brain is not answering, try again in a moment"))
        print(f"Grillo: {answer}\n")
        log.info("Answer: %s", answer)
        self._last = answer
        self._text("grillo", answer)
        self._speak_only(answer)

    def repeat(self) -> None:
        """Grillo+H: ridice l'ultima risposta (interrotta da un tasto, o non capita)."""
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
                self.speaker.prefetch(None)  # l'utente ha ripreso a parlare: la risposta non si dice
                return
            self._phase = "speaking"
        self._state("speaking", "", "speaker")
        try:
            self.speaker.say(self.pronunciation(text) if self.pronunciation else text)
        except Exception:
            log.exception("Voice not available")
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

    # --- callback del cervello -------------------------------------------------

    def _confirm(self, what: str) -> bool:
        while not self._confirm_q.empty():
            self._confirm_q.get_nowait()
        # Il display mostra circa 100 caratteri: oltre, la parte rischiosa potrebbe non vedersi,
        # quindi il display mostra l'inizio e la conferma va data nella console o nell'overlay,
        # che hanno tutto.
        self._console_only = len(what) > DISPLAY_CHARS
        where = _("… confirm on the PC") if self.overlay else _("… confirm in the console")
        shown = what[:DISPLAY_CHARS - 25] + where if self._console_only else what
        self._awaiting_confirm = True
        self._state("confirm", shown)
        if self.overlay:
            self.overlay.confirm(what, CONFIG.confirm_wait)
        print("\n" + _(">>> Do you confirm? {what}  [y/n]").format(what=what))
        try:
            ok = self._confirm_q.get(timeout=CONFIG.confirm_wait)
        except queue.Empty:
            ok, expired = False, True
        else:
            expired = False
        self._awaiting_confirm = False
        self._console_only = False
        done = getattr(self.overlay, "confirm_done", None)  # con Grillo intero: il nucleo smette di aspettare S o N
        if done:
            done(ok, expired)
        self._state("thinking", *((_("OK, going ahead..."), "check") if ok else (_("Cancelled"), "cross")))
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
        """Avviato dall'agente: quando la scheda resta staccata per qualche secondo, Grillo si chiude."""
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


def confirm_answer(text: str) -> bool | None:
    """Sì o no a una conferma scritta nella console: le parole del sì e del no della lingua, o la loro
    iniziale (s, n in italiano; y, n in inglese). None se non è né l'una né l'altra."""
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
            if g._phase != "idle":  # azzerare a metà lascerebbe il compito in corso senza storia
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
            print(_("Listening... (Enter to finish)"))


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
            grillo.append(Grillo(overlay=ov, port=args.port, with_board=args.con_scheda))
            log.info("Grillo ready in %.0f s", time.time() - started)
        except BaseException as e:  # anche SystemExit, per esempio se manca la chiave del modello
            log.exception("Grillo does not start")
            ov.alone(_("Grillo cannot start: {error}").format(error=e) if isinstance(e, SystemExit) else
                     _("Grillo cannot start. The details are in the Grillo logs folder."))

    threading.Thread(target=boot, name="avvio", daemon=True).start()
    return app.exec()


def _end(code: int) -> None:
    """Esce senza aspettare i thread di microfono, voce, modelli e canale."""
    logging.shutdown()
    os._exit(code or 0)


# The role of the process (as the supervisor names it) -> its argparse dest
_DESTS = {
    "assistente": "assistant",
    "impostazioni": "settings",
    "interfaccia": "ui",
    "lettore": "reader",
    "nucleo": "core",
}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m grillo", description="Grillo: screen reader and assistant.")
    # --impostazioni: the Start-menu shortcut of every 0.1.x installer, kept forever (docs/compat-contracts.md, 5.4).
    parser.add_argument("--settings", "--impostazioni", action="store_true", help="open the Grillo settings",
                        dest='settings')
    parser.add_argument("--lettore", action="store_true",
                        help="only the screen reader: no assistant, no keys, no network", dest='reader')
    parser.add_argument("--console", action="store_true", help="only the assistant, in the console")
    parser.add_argument("--overlay", action="store_true", help="only the assistant, with the glass overlay")
    parser.add_argument("--con-scheda", action="store_true", help="close Grillo when the board is unplugged")
    parser.add_argument("--porta", help="serial port of the board, e.g. COM7 (otherwise the board port in the settings)", dest='port')
    for who in ("nucleo", "assistente", "interfaccia"):
        parser.add_argument(f"--{who}", action="store_true", help=argparse.SUPPRESS, dest=_DESTS[who])
    args = parser.parse_args()
    started = psutil.Process().create_time()  # dall'avvio del processo, import compresi
    role = next((r for r in ("nucleo", "assistente", "interfaccia", "lettore", "impostazioni") if getattr(args, _DESTS[r])),
                 "grillo" if args.console or args.overlay else "supervisore")
    (ROOT / "logs").mkdir(exist_ok=True)
    # Un diario per processo (logs/<ruolo>.log, ultimi 4 MB): due processi sullo stesso file si
    # rubano la rotazione. Quello dell'assistente da solo resta grillo.log, come prima.
    log_name = {"nucleo": "lettore", "lettore": "lettore", "impostazioni": "interfaccia"}.get(role, role)
    if sys.stderr is None:  # avviato con pythonw, senza console: gli errori non gestiti vanno in un file
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
        sys.stderr = open(ROOT / "logs" / f"errori-{log_name}.log", "a", encoding="utf-8", buffering=1)
        logging.getLogger().setLevel(logging.INFO)  # il diario solo nel suo file, non anche negli errori
    else:
        logging.basicConfig(level=logging.INFO, format=f"%(asctime)s [{role}] %(name)s: %(message)s",
                            datefmt="%H:%M:%S")
    try:
        file_log = RotatingFileHandler(ROOT / "logs" / f"{log_name}.log", maxBytes=1_000_000, backupCount=3,
                                       encoding="utf-8")
    except PermissionError:  # lo tiene aperto un altro processo con lo stesso ruolo
        file_log = RotatingFileHandler(ROOT / "logs" / f"{log_name}-{os.getpid()}.log", maxBytes=1_000_000,
                                       encoding="utf-8")
    file_log.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger().addHandler(file_log)
    if log_name == "lettore":
        # La barra braille ha anche un diario suo (logs/braille.log), da mandare se la barra non va: dispositivi
        # trovati, celle, tasti. Le stesse righe restano anche in quello del lettore.
        try:
            file_braille = RotatingFileHandler(ROOT / "logs" / "braille.log", maxBytes=300_000, backupCount=1,
                                               encoding="utf-8")
            file_braille.setFormatter(file_log.formatter)
            logging.getLogger("grillo.barra").addHandler(file_braille)
        except PermissionError:
            pass
    settings.tell()  # da dove vengono le impostazioni e cosa non andava, ora che c'è il diario
    threading.excepthook = lambda a: log.error("Errore non gestito nel thread %s", getattr(a.thread, "name", "?"),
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
        # Un processo a sé, apposta: il lettore interroga le finestre con UI Automation e non deve
        # condividere il processo con una finestra propria (l'overlay), altrimenti si bloccano.
        from . import reader
        log.info("Starting the screen reader%s", " (Grillo core)" if args.core else "")
        reader.main(with_channel=args.core)
        _end(0)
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
    # Un Grillo solo per volta: due si contenderebbero la scheda e il microfono. L'agente
    # guarda questo stesso nome per sapere se Grillo è già aperto.
    global _instance
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    _instance = kernel32.CreateMutexW(None, False, INSTANCE_MUTEX)
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        log.info("Grillo is already open: not starting another one")
        print(_("Grillo is already open."))
        return
    log.info("Starting Grillo from %s (%s%s)", ROOT, "overlay" if args.overlay else "console",
             f", with the board on {args.port}" if args.con_scheda else "")
    if args.overlay:
        code = run_overlay(args, started)
        log.info("Grillo closed")
        logging.shutdown()
        os._exit(code)  # senza aspettare i thread del microfono, della voce e dei modelli
    # Il titolo fa riconoscere la console come «di Grillo»: lì non si lavora, ci si parla.
    ctypes.windll.kernel32.SetConsoleTitleW(screen.OWN_TITLE)
    g = Grillo(port=args.port)
    log.info("Grillo ready in %.0f s", time.time() - started)
    try:
        console(g)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
