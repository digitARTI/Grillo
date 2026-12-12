# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo's agent: starts when Windows logs in and waits for the board to be plugged in.

    pythonw -m grillo.agent        (registered by the installation, in Automatic Run)

Every 2 seconds it looks at the serial ports: when a USB-serial board appears, it checks that
it is Grillo's (the firmware greets with {"fw":"grillo"} while the PC is silent) and starts
Grillo with the overlay; Grillo closes by itself when the board is unplugged. It uses neither Qt
nor the models: it stays in memory with a few MB.

- If the user closes Grillo, the agent does not reopen it until the board is unplugged and
  plugged in again. If it closes because of an error, the agent reopens it at most twice.
- A USB-serial board that does not greet (an Arduino, an adapter) is ignored for as long as it
  stays plugged in.
- If the board is plugged in but Windows does not have the driver for the USB chip (no COM port),
  it shows a warning with the overlay, once each time the board is plugged in.

The log is in logs/agent.log.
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
from .install_mode import data_dir

log = logging.getLogger("grillo.agent")

POLL = 2.0
PROBE_SECONDS = 12  # the firmware greets every 2 s, but only after 8 s without news from the PC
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
    """Grillo is already open (started by the agent, the Start menu or the console)."""
    handle = ctypes.windll.kernel32.OpenMutexW(0x00100000, False, INSTANCE_MUTEX)  # SYNCHRONIZE
    if handle:
        ctypes.windll.kernel32.CloseHandle(handle)
    return bool(handle)


def probe(port: str) -> bool | None:
    """True if Grillo's board is on the port, False if it is something else, None if the port is busy."""
    ser = serial.Serial()
    ser.port, ser.baudrate, ser.timeout = port, 115200, 0.3
    ser.dtr = ser.rts = False  # so that opening the port does not restart the board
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
    # -E -s: the package's Python ignores PYTHONPATH & co. and the libraries installed by the user
    return subprocess.Popen([_pythonw(), "-E", "-s", "-m", *args], cwd=ROOT)


def main() -> None:
    logs = data_dir() / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(logs / "agent.log", maxBytes=200_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    global _mutex  # stays open as long as the agent runs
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
    """The agent's decisions, one pass every POLL seconds. The functions that touch ports,
    processes and USB can be replaced (for the tests without a board)."""

    def __init__(self, ports=device.candidate_ports, problems=device.usb_problems, probe=probe,
                 launch=launch, running=grillo_running):
        self.ports, self.problems, self.probe, self.launch, self.running = ports, problems, probe, launch, running
        self.child: subprocess.Popen | None = None
        self.child_port = ""
        self.quiet: set[str] = set()    # ports where Grillo was closed: I do not reopen it until they are unplugged
        self.foreign: set[str] = set()  # ports with a board that is not Grillo
        self.crashes: dict[str, int] = {}
        self.warned = False             # missing-driver warning already shown

    def tick(self) -> None:
        ports = self.ports()
        for s in (self.quiet, self.foreign):
            s.intersection_update(ports)  # unplugged: next time it is tried again
        for p in [p for p in self.crashes if p not in ports]:
            del self.crashes[p]
        if self.child and self.child.poll() is not None:
            code, port = self.child.returncode, self.child_port
            log.info("Grillo exited (code %s)", code)
            self.child = None
            if code == 0:  # closed by the user, or board unplugged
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
                self.launch(["grillo.overlay", "--notice", driver_help()])
            self.warned = bool(problems)
            return
        if self.child:
            return
        if self.running():
            # Grillo opened from the Start menu or the console: the board is its own, and when the user
            # closes it I do not reopen it until the board is unplugged and plugged in again.
            self.quiet.update(ports)
            return
        for port in ports:
            if port in self.quiet or port in self.foreign:
                continue
            found = self.probe(port)
            if found:
                self.child = self.launch(["grillo", "--overlay", "--with-board", "--port", port])
                self.child_port = port
                return
            if found is False:
                log.info("On %s there is a board that is not Grillo: ignoring it while it stays plugged in", port)
                self.foreign.add(port)


if __name__ == "__main__":
    main()
