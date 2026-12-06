# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Agente di Grillo: parte all'accesso a Windows e aspetta che si attacchi la scheda.

    pythonw -m grillo.agent        (lo registra l'installazione, in Esecuzione automatica)

Ogni 2 secondi guarda le porte seriali: quando compare una scheda USB-seriale, controlla che
sia quella di Grillo (il firmware saluta con {"fw":"grillo"} finché il PC tace) e avvia
Grillo con l'overlay; Grillo si chiude da solo quando la scheda viene staccata. Non usa Qt né
i modelli: resta in memoria con pochi MB.

- Se Grillo viene chiuso dall'utente, l'agente non lo riapre finché la scheda non viene
  staccata e riattaccata. Se si chiude per un errore, lo riapre al massimo due volte.
- Una scheda USB-seriale che non saluta (un Arduino, un adattatore) viene ignorata finché
  resta attaccata.
- Se la scheda è attaccata ma Windows non ha il driver del chip USB (niente porta COM),
  mostra un avviso con l'overlay, una volta per ogni volta che la si attacca.

Il diario è in logs/agente.log.
"""

import ctypes
import logging
import subprocess
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

import serial

from . import device
from .config import INSTANCE_MUTEX, ROOT
from .i18n import _

log = logging.getLogger("grillo.agent")

POLL = 2.0
PROBE_SECONDS = 12  # il firmware saluta ogni 2 s, ma solo dopo 8 s senza notizie dal PC
MAX_CRASHES = 2
_mutex = None


def driver_help() -> str:
    return _("Grillo's board is plugged in, but Windows does not have the driver for its USB chip (CH340) yet. "
             "It usually installs itself within a minute if the PC is connected to the internet; if not, ask IT "
             "to install it, then unplug the board and plug it in again.")


def _pythonw() -> str:
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


def grillo_running() -> bool:
    """Grillo è già aperto (dall'agente, dal menu Start o dalla console)."""
    handle = ctypes.windll.kernel32.OpenMutexW(0x00100000, False, INSTANCE_MUTEX)  # SYNCHRONIZE
    if handle:
        ctypes.windll.kernel32.CloseHandle(handle)
    return bool(handle)


def probe(port: str) -> bool | None:
    """True se sulla porta c'è la scheda di Grillo, False se è un'altra cosa, None se la porta è occupata."""
    ser = serial.Serial()
    ser.port, ser.baudrate, ser.timeout = port, 115200, 0.3
    ser.dtr = ser.rts = False  # così aprire la porta non riavvia la scheda
    try:
        ser.open()
    except serial.SerialException as e:
        log.info("Port %s is busy (%s)", port, e)
        return None
    try:
        end, buf = time.monotonic() + PROBE_SECONDS, b""
        while time.monotonic() < end:
            buf = (buf + ser.read(256))[-1024:]
            if device.HELLO in buf:
                return True
        return False
    except serial.SerialException:
        return None
    finally:
        ser.close()


def launch(args: list[str]) -> subprocess.Popen:
    log.info("Starting %s", " ".join(args))
    # -E -s: il Python del pacchetto ignora PYTHONPATH & co. e le librerie installate dall'utente
    return subprocess.Popen([_pythonw(), "-E", "-s", "-m", *args], cwd=ROOT)


def main() -> None:
    (ROOT / "logs").mkdir(exist_ok=True)
    handler = RotatingFileHandler(ROOT / "logs" / "agente.log", maxBytes=200_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    global _mutex  # resta aperto finché l'agente gira
    _mutex = kernel32.CreateMutexW(None, False, "Local\\GrilloAgente")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        log.info("The agent is already running")
        return
    log.info("Agent started (%s), waiting for the Grillo board", ROOT)
    agent = Agent()
    while True:
        try:
            agent.tick()
        except Exception:
            log.exception("Agent error")
        time.sleep(POLL)


class Agent:
    """Le decisioni dell'agente, un giro ogni POLL secondi. Le funzioni che toccano porte,
    processi e USB si possono sostituire (per le prove senza scheda)."""

    def __init__(self, ports=device.candidate_ports, problems=device.usb_problems, probe=probe,
                 launch=launch, running=grillo_running):
        self.ports, self.problems, self.probe, self.launch, self.running = ports, problems, probe, launch, running
        self.child: subprocess.Popen | None = None
        self.child_port = ""
        self.quiet: set[str] = set()    # porte dove Grillo è stato chiuso: non lo riapro finché non si staccano
        self.foreign: set[str] = set()  # porte con una scheda che non è Grillo
        self.crashes: dict[str, int] = {}
        self.warned = False             # avviso del driver mancante già mostrato

    def tick(self) -> None:
        ports = self.ports()
        for s in (self.quiet, self.foreign):
            s.intersection_update(ports)  # staccata: la prossima volta si riprova
        for p in [p for p in self.crashes if p not in ports]:
            del self.crashes[p]
        if self.child and self.child.poll() is not None:
            code, port = self.child.returncode, self.child_port
            log.info("Grillo exited (code %s)", code)
            self.child = None
            if code == 0:  # chiuso dall'utente, o scheda staccata
                self.quiet.add(port)
            else:
                self.crashes[port] = self.crashes.get(port, 0) + 1
                if self.crashes[port] > MAX_CRASHES:
                    log.warning("Grillo exited with an error too many times: waiting for the board to be unplugged")
                    self.quiet.add(port)
        if not ports:
            problems = [p for p in self.problems() if p]
            if problems and not self.warned:
                log.warning("Board plugged in without a COM port (problem %s): is the driver missing?", problems)
                self.launch(["grillo.overlay", "--avviso", driver_help()])
            self.warned = bool(problems)
            return
        if self.child:
            return
        if self.running():
            # Grillo aperto dal menu Start o dalla console: la scheda è sua, e quando l'utente lo
            # chiude non lo riapro finché la scheda non viene staccata e riattaccata.
            self.quiet.update(ports)
            return
        for port in ports:
            if port in self.quiet or port in self.foreign:
                continue
            found = self.probe(port)
            if found:
                self.child = self.launch(["grillo", "--overlay", "--con-scheda", "--porta", port])
                self.child_port = port
                return
            if found is False:
                log.info("On %s there is a board that is not Grillo: ignoring it while it stays plugged in", port)
                self.foreign.add(port)


if __name__ == "__main__":
    main()
