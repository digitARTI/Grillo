# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il supervisore di Grillo: python -m grillo.

Un Grillo per sessione di Windows. Avvia il nucleo (il lettore di schermo, che deve parlare
subito), l'interfaccia (icona, impostazioni, overlay) e l'assistente (il più pesante); li tiene
collegati con il canale (channel.py) e li riavvia se cadono, al massimo RIAVVII volte in FINESTRA
secondi. Non carica niente di pesante: deve restare in piedi anche quando gli altri cadono.

Perché un processo a sé e non il nucleo: chi riavvierebbe il nucleo se cadesse?
"""

import ctypes
import logging
import os
import subprocess
import sys
import threading
import time

from . import aggiorna, updater, channel
from .config import INSTANCE_MUTEX, ROOT
from .i18n import _
from .settings import read

log = logging.getLogger("grillo.supervisor")

RESTARTS = 3          # riavvii permessi per processo...
WINDOW = 300.0     # ...in questi secondi
EXIT_TIME = 3.0         # secondi che un processo ha per chiudersi da solo prima di essere fermato
CORE_WAIT = 20.0  # secondi al massimo che l'assistente aspetta il lettore pronto, all'avvio
STUCK_AFTER = 30.0      # secondi senza «vivo» dal thread del lettore oltre i quali il nucleo si ferma e si riavvia
JUMP = 5.0          # un giro di controllo più lontano di così dal precedente: il PC era sospeso
SETTINGS_EVENT = "Local\\GrilloApriImpostazioni"  # il collegamento «Impostazioni di Grillo» lo accende


def reset_touchpad() -> None:
    """Il nucleo è caduto in modalità touchpad e non ripartirà: i gesti di Windows tornano da qui. Non
    solleva mai: il supervisore deve restare in piedi."""
    try:
        from . import touchpad  # solo qui: user32 e hid.dll, niente di pesante, ma servono solo ora

        touchpad.reset_if_needed()
    except Exception:
        log.exception("Gesti del touchpad non rimessi")


class Child:
    def __init__(self, who: str):
        self.who = who
        self.process: subprocess.Popen | None = None
        self.starts: list[float] = []   # quando è stato (ri)avviato, per contare i riavvii
        self.connected = False
        self.give_up = False          # caduto troppe volte: non si riavvia più da solo
        self.last_code: int | None = None
        self.heartbeat = 0.0             # l'ultimo «vivo» (time.monotonic); 0: non ancora, o non lo manda


class Supervisor:
    def __init__(self, processes: list[str] | None = None):
        self.processes = processes if processes is not None else self._to_start()
        self.children = {who: Child(who) for who in self.processes}
        self.exit = threading.Event()
        self.core_ready = threading.Event()
        self._lock = threading.Lock()
        self.hub = channel.Hub(self._message)
        self.busy = False  # l'assistente sta ascoltando, pensando, parlando o aspetta una conferma
        self._round_at = time.monotonic()  # l'ultimo giro di controllo (per accorgersi della sospensione)
        # Lo dice avvio.py (aggiornato, ritorno indietro...): GRILLO_NOTICE, o GRILLO_AVVISO dall'avvio.py della
        # 0.1.x, che un aggiornamento non sostituisce (docs/compat-contracts.md, 6.1).
        notice, old_notice = os.environ.pop("GRILLO_NOTICE", ""), os.environ.pop("GRILLO_AVVISO", "")
        self._notice = notice or old_notice
        self.updater = updater.Updater(
            self._say, lambda: self.busy, self.relaunch, self.exit, self._healthy, aggiorna._root())

    def _healthy(self) -> bool:
        # Contano il lettore e l'interfaccia: un assistente che cade per cause sue (microfono, servizio spento)
        # non è un aggiornamento rotto.
        return not any(f.give_up for who, f in self.children.items() if who != "assistente") and (
            "nucleo" not in self.processes or self.core_ready.is_set())

    @staticmethod
    def restart_environment(environment=None) -> dict:
        """L'ambiente del Grillo che riparte. La lingua messa da avvio.py (non dall'utente) non passa: il nuovo
        avvio la rilegge dalle impostazioni, che nel frattempo possono essere cambiate."""
        env = dict(os.environ if environment is None else environment)
        if env.pop("GRILLO_LANGUAGE_FROM_LAUNCHER", ""):
            env.pop("GRILLO_LANGUAGE", None)
        return env

    def relaunch(self) -> None:
        """Un Grillo nuovo parte quando questo si è chiuso (avvio.py lo aspetta): dopo un aggiornamento."""
        options = (["-E"] if sys.flags.ignore_environment else []) + (["-s"] if sys.flags.no_user_site else [])
        subprocess.Popen([sys.executable, *options, "-m", "avvio", "--dopo", str(os.getpid())],
                         cwd=str(aggiorna._root()), close_fds=True, env=self.restart_environment(),
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        self.exit.set()

    @staticmethod
    def _to_start() -> list[str]:
        out = []
        if read("general.start_reader"):
            out.append("nucleo")
        out.append("interfaccia")  # l'icona serve sempre: da lì si esce e si cambiano le impostazioni
        if read("general.start_assistant"):
            out.append("assistente")
        return out

    # --- processi ------------------------------------------------------------------------------

    def _command(self, who: str) -> list[str]:
        options = []
        if sys.flags.ignore_environment:
            options.append("-E")
        if sys.flags.no_user_site:
            options.append("-s")
        return [sys.executable, *options, "-m", "grillo", f"--{who}"]

    def start(self, who: str, restarting: bool = False) -> None:
        f = self.children[who]
        environment = {**os.environ, **self.hub.environment()}
        if restarting:
            environment["GRILLO_RESTARTED"] = "1"
        f.process = subprocess.Popen(self._command(who), cwd=ROOT, env=environment)
        f.starts.append(time.monotonic())
        f.connected = False
        f.heartbeat = 0.0
        log.info("Avviato %s (processo %d)%s", who, f.process.pid, " di nuovo" if restarting else "")
        self._send_pid()

    def pid(self) -> dict[str, int]:
        out = {"supervisore": os.getpid()}
        for who, f in self.children.items():
            if f.process and f.process.poll() is None:
                out[who] = f.process.pid
        return out

    def _send_pid(self) -> None:
        self.hub.to_all({"t": "pid", "pid": self.pid()})

    def state(self) -> list[dict]:
        out = []
        for who, f in self.children.items():
            alive = bool(f.process and f.process.poll() is None)
            out.append({"chi": who, "pid": f.process.pid if alive else None, "vivo": alive,
                        "collegato": f.connected, "avvii": len(f.starts), "rinuncia": f.give_up,
                        "ultimo_codice": f.last_code})
        return out

    @staticmethod
    def _who_says(who: str) -> str:
        """Who is named in a spoken message: the reader (nucleo), the assistant or the interface."""
        return {"nucleo": _("The reader"), "assistente": _("The assistant"),
                "interfaccia": _("The interface")}[who]

    def _say(self, text: str) -> None:
        """Lo dice il nucleo, se c'è; lo mostra l'interfaccia."""
        self.hub.send("nucleo", {"t": "parla", "testo": text, "canale": "avvisi"})
        self.hub.send("interfaccia", {"t": "avviso", "msg": text})

    def _look(self) -> None:
        """Un giro di controllo: chi è caduto si riavvia (entro 3 secondi dal crollo); il lettore fermo
        (niente «vivo» da BLOCCATO secondi) si ferma, e al giro dopo si riavvia come se fosse caduto."""
        now = time.monotonic()
        if now - self._round_at > JUMP:  # il PC si è appena svegliato: i battiti di prima non dicono niente
            for f in self.children.values():
                if f.heartbeat:
                    f.heartbeat = now
        self._round_at = now
        for who, f in self.children.items():
            if self.exit.is_set() or f.process is None or f.give_up:
                continue
            code = f.process.poll()
            if code is None:
                if f.heartbeat and now - f.heartbeat > STUCK_AFTER:
                    log.error("%s non risponde da %.0f s: lo fermo per riavviarlo", who, now - f.heartbeat)
                    f.heartbeat = 0.0
                    f.process.kill()
                continue
            f.last_code = code
            now = time.monotonic()
            recent = [a for a in f.starts if now - a < WINDOW]
            log.warning("%s si è chiuso (codice %s): avvii negli ultimi %.0f s: %d", who, code, WINDOW, len(recent))
            if len(recent) > RESTARTS:
                f.give_up = True
                f.process = None
                if who == "nucleo":
                    reset_touchpad()  # il lettore non torna a rimettere i gesti del touchpad
                if who != "assistente" and aggiorna.on_trial(aggiorna._root()):  # appena aggiornato e già rotto
                    threading.Thread(target=self.updater.fail, daemon=True).start()
                    continue
                self._say(_("{who} keeps closing: I am not restarting it any more. "
                             "Look at the diagnostics in the Grillo menu.").format(who=self._who_says(who)))
                self._send_pid()
                continue
            self.start(who, restarting=True)
            if who != "nucleo":  # il nucleo, ripartendo, dice da sé che si è riavviato
                self._say(_("{who} restarted.").format(who=self._who_says(who)))

    def restart(self, who: str) -> None:
        """Dopo un cambio di impostazioni che vale al riavvio, o dalla diagnostica."""
        if self.exit.is_set():
            return
        with self._lock:  # il giro di controllo non deve vederlo cadere e riavviarlo anche lui
            f = self.children.get(who)
            if f is None:
                if who in channel.PROCESSES:  # spento nelle impostazioni e ora acceso
                    self.children[who] = Child(who)
                    self.start(who)
                return
            f.give_up = False
            f.starts.clear()
            if f.process and f.process.poll() is None:
                self.hub.send(who, {"t": "esci"})
                try:
                    f.process.wait(EXIT_TIME)
                except subprocess.TimeoutExpired:
                    f.process.kill()
            self.start(who, restarting=True)

    def stop(self, who: str) -> None:
        """Spento nelle impostazioni: si chiude e non si riavvia."""
        with self._lock:
            f = self.children.get(who)
            if f is None or f.process is None:
                return
            f.give_up = True
            self.hub.send(who, {"t": "esci"})
            try:
                f.process.wait(EXIT_TIME)
            except subprocess.TimeoutExpired:
                f.process.kill()
            f.process = None
            log.info("Fermato %s (spento nelle impostazioni)", who)
            self._send_pid()

    # --- canale --------------------------------------------------------------------------------

    def _message(self, since: str, msg: dict, data: bytes) -> None:
        t = msg.get("t")
        if t == "collegato":
            if since in self.children:
                self.children[since].connected = True
            self.hub.send(since, {"t": "pid", "pid": self.pid()})
        elif t == "scollegato":
            if since in self.children:
                self.children[since].connected = False
        elif t == "vivo":
            if since in self.children:
                self.children[since].heartbeat = time.monotonic()
        elif t == "pronto" and since == "nucleo":
            self.core_ready.set()
        elif t == "esci":
            log.info("Uscita chiesta da %s", since)
            self.exit.set()
        elif t == "riavvia":
            who = msg.get("chi") or ""
            threading.Thread(target=self.restart, args=(who,), daemon=True).start()
        elif t == "occupato":
            self.busy = bool(msg.get("v"))
        elif t == "aggiorna":
            threading.Thread(target=self.updater.request, name="aggiorna", daemon=True).start()
        elif t == "torna_indietro":
            threading.Thread(target=self.updater.back, name="indietro", daemon=True).start()
        elif t == "ferma":
            threading.Thread(target=self.stop, args=(msg.get("chi") or "",), daemon=True).start()
        elif t == "stato?":
            self.hub.send(since, {"t": "risposta", "id": msg.get("id"), "processi": self.state(),
                                     "pid": self.pid()})

    def _settings_from_start_menu(self) -> None:
        """Il collegamento «Impostazioni di Grillo» accende un evento: l'interfaccia apre la finestra."""
        k = ctypes.windll.kernel32
        k.CreateEventW.restype = ctypes.c_void_p
        event = k.CreateEventW(None, False, False, SETTINGS_EVENT)
        while not self.exit.is_set():
            if k.WaitForSingleObject(ctypes.c_void_p(event), 1000) == 0:
                self.hub.send("interfaccia", {"t": "apri", "cosa": "impostazioni"})

    # --- vita ----------------------------------------------------------------------------------

    def run(self) -> int:
        # Prima il lettore, che deve parlare subito; interfaccia e assistente quando il lettore è pronto
        # (o dopo ATTESA_NUCLEO secondi): Qt e i modelli toglierebbero il processore al lettore che si
        # prepara (misurato: Piper si carica in 2,5 s da solo, in 9 con gli altri che partono insieme).
        for who in self.processes:
            if who != "nucleo" and "nucleo" in self.processes and not self.core_ready.is_set():
                t0 = time.monotonic()
                ready_flag = self.core_ready.wait(CORE_WAIT)
                log.info("Lettore %s dopo %.1f s: avvio il resto", "pronto" if ready_flag else "non ancora pronto",
                         time.monotonic() - t0)
            if self.exit.is_set():
                break
            with self._lock:
                self.start(who)
        threading.Thread(target=self._settings_from_start_menu, name="evento-impostazioni", daemon=True).start()
        threading.Thread(target=self.updater.loop, name="aggiornamenti", daemon=True).start()
        if self._notice:
            self._say(self._notice)
        try:
            while not self.exit.wait(0.5):
                with self._lock:
                    self._look()
        except KeyboardInterrupt:
            pass
        self.close()
        return 0

    def close(self) -> None:
        log.info("Chiudo Grillo")
        self.exit.set()
        self.hub.to_all({"t": "esci"})
        end = time.monotonic() + EXIT_TIME
        for f in self.children.values():
            if f.process is None:
                continue
            try:
                f.process.wait(max(0.1, end - time.monotonic()))
            except subprocess.TimeoutExpired:
                log.warning("%s non si chiude: lo fermo", f.who)
                f.process.kill()
        reset_touchpad()  # un lettore fermato a forza non ha rimesso i gesti del touchpad


def already_open() -> bool:
    handle = ctypes.windll.kernel32.OpenMutexW(0x00100000, False, INSTANCE_MUTEX)  # SYNCHRONIZE
    if handle:
        ctypes.windll.kernel32.CloseHandle(handle)
    return bool(handle)


def open_settings_in_grillo() -> bool:
    """Se Grillo è aperto, gli chiede di aprire le impostazioni. False se Grillo non c'è."""
    if not already_open():
        return False
    k = ctypes.windll.kernel32
    k.OpenEventW.restype = ctypes.c_void_p
    event = k.OpenEventW(0x0002, False, SETTINGS_EVENT)  # EVENT_MODIFY_STATE
    if not event:
        return False
    k.SetEvent(ctypes.c_void_p(event))
    k.CloseHandle(ctypes.c_void_p(event))
    return True


_mutex = None


def main() -> int:
    global _mutex
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    _mutex = kernel32.CreateMutexW(None, False, INSTANCE_MUTEX)
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        log.info("Grillo is already open: not starting another one")
        print(_("Grillo is already open."))
        return 0
    log.info("Avvio Grillo da %s", ROOT)
    return Supervisor().run()
