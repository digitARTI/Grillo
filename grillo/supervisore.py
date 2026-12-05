# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il supervisore di Grillo: python -m grillo.

Un Grillo per sessione di Windows. Avvia il nucleo (il lettore di schermo, che deve parlare
subito), l'interfaccia (icona, impostazioni, overlay) e l'assistente (il più pesante); li tiene
collegati con il canale (canale.py) e li riavvia se cadono, al massimo RIAVVII volte in FINESTRA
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

from . import aggiorna, aggiornatore, canale
from .config import INSTANCE_MUTEX, ROOT
from .i18n import _
from .impostazioni import leggi

log = logging.getLogger("grillo.supervisore")

RIAVVII = 3          # riavvii permessi per processo...
FINESTRA = 300.0     # ...in questi secondi
USCITA = 3.0         # secondi che un processo ha per chiudersi da solo prima di essere fermato
ATTESA_NUCLEO = 20.0  # secondi al massimo che l'assistente aspetta il lettore pronto, all'avvio
BLOCCATO = 30.0      # secondi senza «vivo» dal thread del lettore oltre i quali il nucleo si ferma e si riavvia
SALTO = 5.0          # un giro di controllo più lontano di così dal precedente: il PC era sospeso
EVENTO_IMPOSTAZIONI = "Local\\GrilloApriImpostazioni"  # il collegamento «Impostazioni di Grillo» lo accende


def ripristina_touchpad() -> None:
    """Il nucleo è caduto in modalità touchpad e non ripartirà: i gesti di Windows tornano da qui. Non
    solleva mai: il supervisore deve restare in piedi."""
    try:
        from . import touchpad  # solo qui: user32 e hid.dll, niente di pesante, ma servono solo ora

        touchpad.ripristina_se_serve()
    except Exception:
        log.exception("Gesti del touchpad non rimessi")


class Figlio:
    def __init__(self, chi: str):
        self.chi = chi
        self.processo: subprocess.Popen | None = None
        self.avvii: list[float] = []   # quando è stato (ri)avviato, per contare i riavvii
        self.collegato = False
        self.rinuncia = False          # caduto troppe volte: non si riavvia più da solo
        self.ultimo_codice: int | None = None
        self.battito = 0.0             # l'ultimo «vivo» (time.monotonic); 0: non ancora, o non lo manda


class Supervisore:
    def __init__(self, processi: list[str] | None = None):
        self.processi = processi if processi is not None else self._da_avviare()
        self.figli = {chi: Figlio(chi) for chi in self.processi}
        self.esci = threading.Event()
        self.nucleo_pronto = threading.Event()
        self._lock = threading.Lock()
        self.centrale = canale.Centrale(self._messaggio)
        self.occupato = False  # l'assistente sta ascoltando, pensando, parlando o aspetta una conferma
        self._giro_a = time.monotonic()  # l'ultimo giro di controllo (per accorgersi della sospensione)
        self._avviso = os.environ.pop("GRILLO_AVVISO", "")  # lo dice avvio.py (aggiornato, ritorno indietro...)
        self.aggiornatore = aggiornatore.Aggiornatore(
            self._dici, lambda: self.occupato, self.rilancia, self.esci, self._sano, aggiorna._radice())

    def _sano(self) -> bool:
        # Contano il lettore e l'interfaccia: un assistente che cade per cause sue (microfono, servizio spento)
        # non è un aggiornamento rotto.
        return not any(f.rinuncia for chi, f in self.figli.items() if chi != "assistente") and (
            "nucleo" not in self.processi or self.nucleo_pronto.is_set())

    @staticmethod
    def ambiente_rilancio(ambiente=None) -> dict:
        """L'ambiente del Grillo che riparte. La lingua messa da avvio.py (non dall'utente) non passa: il nuovo
        avvio la rilegge dalle impostazioni, che nel frattempo possono essere cambiate."""
        env = dict(os.environ if ambiente is None else ambiente)
        if env.pop("GRILLO_LANGUAGE_FROM_LAUNCHER", ""):
            env.pop("GRILLO_LANGUAGE", None)
        return env

    def rilancia(self) -> None:
        """Un Grillo nuovo parte quando questo si è chiuso (avvio.py lo aspetta): dopo un aggiornamento."""
        opzioni = (["-E"] if sys.flags.ignore_environment else []) + (["-s"] if sys.flags.no_user_site else [])
        subprocess.Popen([sys.executable, *opzioni, "-m", "avvio", "--dopo", str(os.getpid())],
                         cwd=str(aggiorna._radice()), close_fds=True, env=self.ambiente_rilancio(),
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        self.esci.set()

    @staticmethod
    def _da_avviare() -> list[str]:
        out = []
        if leggi("generale.avvia_lettore"):
            out.append("nucleo")
        out.append("interfaccia")  # l'icona serve sempre: da lì si esce e si cambiano le impostazioni
        if leggi("generale.avvia_assistente"):
            out.append("assistente")
        return out

    # --- processi ------------------------------------------------------------------------------

    def _comando(self, chi: str) -> list[str]:
        opzioni = []
        if sys.flags.ignore_environment:
            opzioni.append("-E")
        if sys.flags.no_user_site:
            opzioni.append("-s")
        return [sys.executable, *opzioni, "-m", "grillo", f"--{chi}"]

    def avvia(self, chi: str, riavvio: bool = False) -> None:
        f = self.figli[chi]
        ambiente = {**os.environ, **self.centrale.ambiente()}
        if riavvio:
            ambiente["GRILLO_RIAVVIO"] = "1"
        f.processo = subprocess.Popen(self._comando(chi), cwd=ROOT, env=ambiente)
        f.avvii.append(time.monotonic())
        f.collegato = False
        f.battito = 0.0
        log.info("Avviato %s (processo %d)%s", chi, f.processo.pid, " di nuovo" if riavvio else "")
        self._manda_pid()

    def pid(self) -> dict[str, int]:
        out = {"supervisore": os.getpid()}
        for chi, f in self.figli.items():
            if f.processo and f.processo.poll() is None:
                out[chi] = f.processo.pid
        return out

    def _manda_pid(self) -> None:
        self.centrale.a_tutti({"t": "pid", "pid": self.pid()})

    def stato(self) -> list[dict]:
        out = []
        for chi, f in self.figli.items():
            vivo = bool(f.processo and f.processo.poll() is None)
            out.append({"chi": chi, "pid": f.processo.pid if vivo else None, "vivo": vivo,
                        "collegato": f.collegato, "avvii": len(f.avvii), "rinuncia": f.rinuncia,
                        "ultimo_codice": f.ultimo_codice})
        return out

    @staticmethod
    def _chi_dice(chi: str) -> str:
        """Who is named in a spoken message: the reader (nucleo), the assistant or the interface."""
        return {"nucleo": _("The reader"), "assistente": _("The assistant"),
                "interfaccia": _("The interface")}[chi]

    def _dici(self, testo: str) -> None:
        """Lo dice il nucleo, se c'è; lo mostra l'interfaccia."""
        self.centrale.invia("nucleo", {"t": "parla", "testo": testo, "canale": "avvisi"})
        self.centrale.invia("interfaccia", {"t": "avviso", "msg": testo})

    def _guarda(self) -> None:
        """Un giro di controllo: chi è caduto si riavvia (entro 3 secondi dal crollo); il lettore fermo
        (niente «vivo» da BLOCCATO secondi) si ferma, e al giro dopo si riavvia come se fosse caduto."""
        adesso = time.monotonic()
        if adesso - self._giro_a > SALTO:  # il PC si è appena svegliato: i battiti di prima non dicono niente
            for f in self.figli.values():
                if f.battito:
                    f.battito = adesso
        self._giro_a = adesso
        for chi, f in self.figli.items():
            if self.esci.is_set() or f.processo is None or f.rinuncia:
                continue
            codice = f.processo.poll()
            if codice is None:
                if f.battito and adesso - f.battito > BLOCCATO:
                    log.error("%s non risponde da %.0f s: lo fermo per riavviarlo", chi, adesso - f.battito)
                    f.battito = 0.0
                    f.processo.kill()
                continue
            f.ultimo_codice = codice
            adesso = time.monotonic()
            recenti = [a for a in f.avvii if adesso - a < FINESTRA]
            log.warning("%s si è chiuso (codice %s): avvii negli ultimi %.0f s: %d", chi, codice, FINESTRA, len(recenti))
            if len(recenti) > RIAVVII:
                f.rinuncia = True
                f.processo = None
                if chi == "nucleo":
                    ripristina_touchpad()  # il lettore non torna a rimettere i gesti del touchpad
                if chi != "assistente" and aggiorna.in_prova(aggiorna._radice()):  # appena aggiornato e già rotto
                    threading.Thread(target=self.aggiornatore.fallisci, daemon=True).start()
                    continue
                self._dici(_("{who} keeps closing: I am not restarting it any more. "
                             "Look at the diagnostics in the Grillo menu.").format(who=self._chi_dice(chi)))
                self._manda_pid()
                continue
            self.avvia(chi, riavvio=True)
            if chi != "nucleo":  # il nucleo, ripartendo, dice da sé che si è riavviato
                self._dici(_("{who} restarted.").format(who=self._chi_dice(chi)))

    def riavvia(self, chi: str) -> None:
        """Dopo un cambio di impostazioni che vale al riavvio, o dalla diagnostica."""
        if self.esci.is_set():
            return
        with self._lock:  # il giro di controllo non deve vederlo cadere e riavviarlo anche lui
            f = self.figli.get(chi)
            if f is None:
                if chi in canale.PROCESSI:  # spento nelle impostazioni e ora acceso
                    self.figli[chi] = Figlio(chi)
                    self.avvia(chi)
                return
            f.rinuncia = False
            f.avvii.clear()
            if f.processo and f.processo.poll() is None:
                self.centrale.invia(chi, {"t": "esci"})
                try:
                    f.processo.wait(USCITA)
                except subprocess.TimeoutExpired:
                    f.processo.kill()
            self.avvia(chi, riavvio=True)

    def ferma(self, chi: str) -> None:
        """Spento nelle impostazioni: si chiude e non si riavvia."""
        with self._lock:
            f = self.figli.get(chi)
            if f is None or f.processo is None:
                return
            f.rinuncia = True
            self.centrale.invia(chi, {"t": "esci"})
            try:
                f.processo.wait(USCITA)
            except subprocess.TimeoutExpired:
                f.processo.kill()
            f.processo = None
            log.info("Fermato %s (spento nelle impostazioni)", chi)
            self._manda_pid()

    # --- canale --------------------------------------------------------------------------------

    def _messaggio(self, da: str, msg: dict, dati: bytes) -> None:
        t = msg.get("t")
        if t == "collegato":
            if da in self.figli:
                self.figli[da].collegato = True
            self.centrale.invia(da, {"t": "pid", "pid": self.pid()})
        elif t == "scollegato":
            if da in self.figli:
                self.figli[da].collegato = False
        elif t == "vivo":
            if da in self.figli:
                self.figli[da].battito = time.monotonic()
        elif t == "pronto" and da == "nucleo":
            self.nucleo_pronto.set()
        elif t == "esci":
            log.info("Uscita chiesta da %s", da)
            self.esci.set()
        elif t == "riavvia":
            chi = msg.get("chi") or ""
            threading.Thread(target=self.riavvia, args=(chi,), daemon=True).start()
        elif t == "occupato":
            self.occupato = bool(msg.get("v"))
        elif t == "aggiorna":
            threading.Thread(target=self.aggiornatore.richiesta, name="aggiorna", daemon=True).start()
        elif t == "torna_indietro":
            threading.Thread(target=self.aggiornatore.indietro, name="indietro", daemon=True).start()
        elif t == "ferma":
            threading.Thread(target=self.ferma, args=(msg.get("chi") or "",), daemon=True).start()
        elif t == "stato?":
            self.centrale.invia(da, {"t": "risposta", "id": msg.get("id"), "processi": self.stato(),
                                     "pid": self.pid()})

    def _impostazioni_dal_menu_start(self) -> None:
        """Il collegamento «Impostazioni di Grillo» accende un evento: l'interfaccia apre la finestra."""
        k = ctypes.windll.kernel32
        k.CreateEventW.restype = ctypes.c_void_p
        evento = k.CreateEventW(None, False, False, EVENTO_IMPOSTAZIONI)
        while not self.esci.is_set():
            if k.WaitForSingleObject(ctypes.c_void_p(evento), 1000) == 0:
                self.centrale.invia("interfaccia", {"t": "apri", "cosa": "impostazioni"})

    # --- vita ----------------------------------------------------------------------------------

    def gira(self) -> int:
        # Prima il lettore, che deve parlare subito; interfaccia e assistente quando il lettore è pronto
        # (o dopo ATTESA_NUCLEO secondi): Qt e i modelli toglierebbero il processore al lettore che si
        # prepara (misurato: Piper si carica in 2,5 s da solo, in 9 con gli altri che partono insieme).
        for chi in self.processi:
            if chi != "nucleo" and "nucleo" in self.processi and not self.nucleo_pronto.is_set():
                t0 = time.monotonic()
                pronto = self.nucleo_pronto.wait(ATTESA_NUCLEO)
                log.info("Lettore %s dopo %.1f s: avvio il resto", "pronto" if pronto else "non ancora pronto",
                         time.monotonic() - t0)
            if self.esci.is_set():
                break
            with self._lock:
                self.avvia(chi)
        threading.Thread(target=self._impostazioni_dal_menu_start, name="evento-impostazioni", daemon=True).start()
        threading.Thread(target=self.aggiornatore.ciclo, name="aggiornamenti", daemon=True).start()
        if self._avviso:
            self._dici(self._avviso)
        try:
            while not self.esci.wait(0.5):
                with self._lock:
                    self._guarda()
        except KeyboardInterrupt:
            pass
        self.chiudi()
        return 0

    def chiudi(self) -> None:
        log.info("Chiudo Grillo")
        self.esci.set()
        self.centrale.a_tutti({"t": "esci"})
        fine = time.monotonic() + USCITA
        for f in self.figli.values():
            if f.processo is None:
                continue
            try:
                f.processo.wait(max(0.1, fine - time.monotonic()))
            except subprocess.TimeoutExpired:
                log.warning("%s non si chiude: lo fermo", f.chi)
                f.processo.kill()
        ripristina_touchpad()  # un lettore fermato a forza non ha rimesso i gesti del touchpad


def gia_aperto() -> bool:
    handle = ctypes.windll.kernel32.OpenMutexW(0x00100000, False, INSTANCE_MUTEX)  # SYNCHRONIZE
    if handle:
        ctypes.windll.kernel32.CloseHandle(handle)
    return bool(handle)


def apri_impostazioni_in_grillo() -> bool:
    """Se Grillo è aperto, gli chiede di aprire le impostazioni. False se Grillo non c'è."""
    if not gia_aperto():
        return False
    k = ctypes.windll.kernel32
    k.OpenEventW.restype = ctypes.c_void_p
    evento = k.OpenEventW(0x0002, False, EVENTO_IMPOSTAZIONI)  # EVENT_MODIFY_STATE
    if not evento:
        return False
    k.SetEvent(ctypes.c_void_p(evento))
    k.CloseHandle(ctypes.c_void_p(evento))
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
    return Supervisore().gira()
