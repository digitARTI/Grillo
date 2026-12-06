# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo's supervisor: python -m grillo.

One Grillo per Windows session. It starts the core (the screen reader, which must speak
right away), the interface (icon, settings, overlay) and the assistant (the heaviest); it keeps them
connected with the channel (channel.py) and restarts them if they fall, at most RESTARTS times in WINDOW
seconds. It loads nothing heavy: it must stay up even when the others fall.

Why a process of its own and not the core: who would restart the core if it fell?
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

RESTARTS = 3          # restarts allowed per process...
WINDOW = 300.0     # ...in these seconds
EXIT_TIME = 3.0         # seconds a process has to close by itself before being stopped
CORE_WAIT = 20.0  # maximum seconds the assistant waits for the reader to be ready, at startup
STUCK_AFTER = 30.0      # seconds without an "alive" from the reader thread after which the core is stopped and restarted
JUMP = 5.0          # a check round farther than this from the previous one: the PC was suspended
SETTINGS_EVENT = "Local\\GrilloApriImpostazioni"  # the "Grillo Settings" shortcut sets it
# The flag that starts each child (python -m grillo): parent and child come from the same grillo\ folder. The child
# also accepts the Italian ones (--nucleo, --assistente, --interfaccia) that a supervisor up to 0.2.1 writes.
CHILD_FLAGS = {"nucleo": "--core", "assistente": "--assistant", "interfaccia": "--interface"}


def reset_touchpad() -> None:
    """The core fell in touchpad mode and will not restart: the Windows gestures come back from here. It
    never raises: the supervisor must stay up."""
    try:
        from . import touchpad  # only here: user32 and hid.dll, nothing heavy, but needed only now

        touchpad.reset_if_needed()
    except Exception:
        log.exception("Touchpad gestures not restored")


class Child:
    def __init__(self, who: str):
        self.who = who
        self.process: subprocess.Popen | None = None
        self.starts: list[float] = []   # when it was (re)started, to count the restarts
        self.connected = False
        self.give_up = False          # fell too many times: it no longer restarts by itself
        self.last_code: int | None = None
        self.heartbeat = 0.0             # the last "alive" (time.monotonic); 0: not yet, or it does not send it


class Supervisor:
    def __init__(self, processes: list[str] | None = None):
        self.processes = processes if processes is not None else self._to_start()
        self.children = {who: Child(who) for who in self.processes}
        self.exit = threading.Event()
        self.core_ready = threading.Event()
        self._lock = threading.Lock()
        self.hub = channel.Hub(self._message)
        self.busy = False  # the assistant is listening, thinking, speaking or waiting for a confirmation
        self._round_at = time.monotonic()  # the last check round (to notice suspension)
        # avvio.py says it (updated, rolled back...): GRILLO_NOTICE, or GRILLO_AVVISO from the avvio.py of
        # 0.1.x, which an update does not replace (docs/compat-contracts.md, 6.1).
        notice, old_notice = os.environ.pop("GRILLO_NOTICE", ""), os.environ.pop("GRILLO_AVVISO", "")
        self._notice = notice or old_notice
        self.updater = updater.Updater(
            self._say, lambda: self.busy, self.relaunch, self.exit, self._healthy, aggiorna._root())

    def _healthy(self) -> bool:
        # The reader and the interface count: an assistant that falls for its own reasons (microphone, service off)
        # is not a broken update.
        return not any(f.give_up for who, f in self.children.items() if who != "assistente") and (
            "nucleo" not in self.processes or self.core_ready.is_set())

    @staticmethod
    def restart_environment(environment=None) -> dict:
        """The environment of the Grillo that restarts. The language set by avvio.py (not by the user) does not pass: the new
        start rereads it from the settings, which may have changed in the meantime."""
        env = dict(os.environ if environment is None else environment)
        if env.pop("GRILLO_LANGUAGE_FROM_LAUNCHER", ""):
            env.pop("GRILLO_LANGUAGE", None)
        return env

    def relaunch(self) -> None:
        """A new Grillo starts when this one has closed (avvio.py waits for it): after an update."""
        options = (["-E"] if sys.flags.ignore_environment else []) + (["-s"] if sys.flags.no_user_site else [])
        # --dopo, not --after: the installed avvio.py is never updated and may be a 0.1.x one that knows only --dopo
        # (docs/compat-contracts.md 5.2).
        subprocess.Popen([sys.executable, *options, "-m", "avvio", "--dopo", str(os.getpid())],
                         cwd=str(aggiorna._root()), close_fds=True, env=self.restart_environment(),
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        self.exit.set()

    @staticmethod
    def _to_start() -> list[str]:
        out = []
        if read("general.start_reader"):
            out.append("nucleo")
        out.append("interfaccia")  # the icon is always needed: from there you quit and change the settings
        if read("general.start_assistant"):
            out.append("assistente")
        return out

    # --- processes -----------------------------------------------------------------------------

    def _command(self, who: str) -> list[str]:
        options = []
        if sys.flags.ignore_environment:
            options.append("-E")
        if sys.flags.no_user_site:
            options.append("-s")
        return [sys.executable, *options, "-m", "grillo", CHILD_FLAGS[who]]

    def start(self, who: str, restarting: bool = False) -> None:
        f = self.children[who]
        environment = {**os.environ, **self.hub.environment()}
        if restarting:
            environment["GRILLO_RESTARTED"] = "1"
        f.process = subprocess.Popen(self._command(who), cwd=ROOT, env=environment)
        f.starts.append(time.monotonic())
        f.connected = False
        f.heartbeat = 0.0
        log.info("Started %s (process %d)%s", who, f.process.pid, " again" if restarting else "")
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
        """Who is named in a spoken message: the reader (core), the assistant or the interface."""
        return {"nucleo": _("The reader"), "assistente": _("The assistant"),
                "interfaccia": _("The interface")}[who]

    def _say(self, text: str) -> None:
        """The core says it, if there is one; the interface shows it."""
        self.hub.send("nucleo", {"t": "parla", "testo": text, "canale": "avvisi"})
        self.hub.send("interfaccia", {"t": "avviso", "msg": text})

    def _look(self) -> None:
        """A check round: whoever fell is restarted (within 3 seconds of the crash); the stopped reader
        (no "alive" for STUCK_AFTER seconds) is stopped, and on the next round restarted as if it had fallen."""
        now = time.monotonic()
        if now - self._round_at > JUMP:  # the PC has just woken up: the earlier beats say nothing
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
                    log.error("%s has not responded for %.0f s: stopping it to restart", who, now - f.heartbeat)
                    f.heartbeat = 0.0
                    f.process.kill()
                continue
            f.last_code = code
            now = time.monotonic()
            recent = [a for a in f.starts if now - a < WINDOW]
            log.warning("%s exited (code %s): starts in the last %.0f s: %d", who, code, WINDOW, len(recent))
            if len(recent) > RESTARTS:
                f.give_up = True
                f.process = None
                if who == "nucleo":
                    reset_touchpad()  # the reader does not come back to restore the touchpad gestures
                if who != "assistente" and aggiorna.on_trial(aggiorna._root()):  # just updated and already broken
                    threading.Thread(target=self.updater.fail, daemon=True).start()
                    continue
                self._say(_("{who} keeps closing: I am not restarting it any more. "
                             "Look at the diagnostics in the Grillo menu.").format(who=self._who_says(who)))
                self._send_pid()
                continue
            self.start(who, restarting=True)
            if who != "nucleo":  # the core, when it restarts, says by itself that it restarted
                self._say(_("{who} restarted.").format(who=self._who_says(who)))

    def restart(self, who: str) -> None:
        """After a settings change that takes effect on restart, or from diagnostics."""
        if self.exit.is_set():
            return
        with self._lock:  # the check round must not see it fall and restart it as well
            f = self.children.get(who)
            if f is None:
                if who in channel.PROCESSES:  # turned off in the settings and now on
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
        """Turned off in the settings: it closes and does not restart."""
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
            log.info("Stopped %s (turned off in the settings)", who)
            self._send_pid()

    # --- channel -------------------------------------------------------------------------------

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
            log.info("Exit asked by %s", since)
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
        """The "Grillo Settings" shortcut sets an event: the interface opens the window."""
        k = ctypes.windll.kernel32
        k.CreateEventW.restype = ctypes.c_void_p
        event = k.CreateEventW(None, False, False, SETTINGS_EVENT)
        while not self.exit.is_set():
            if k.WaitForSingleObject(ctypes.c_void_p(event), 1000) == 0:
                self.hub.send("interfaccia", {"t": "apri", "cosa": "impostazioni"})

    # --- life ----------------------------------------------------------------------------------

    def run(self) -> int:
        # The reader first, which must speak right away; interface and assistant when the reader is ready
        # (or after CORE_WAIT seconds): Qt and the models would take the processor from the reader that is
        # getting ready (measured: Piper loads in 2.5 s alone, in 9 with the others starting together).
        for who in self.processes:
            if who != "nucleo" and "nucleo" in self.processes and not self.core_ready.is_set():
                t0 = time.monotonic()
                ready_flag = self.core_ready.wait(CORE_WAIT)
                log.info("Reader %s after %.1f s: starting the rest", "ready" if ready_flag else "not yet ready",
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
        log.info("Closing Grillo")
        self.exit.set()
        self.hub.to_all({"t": "esci"})
        end = time.monotonic() + EXIT_TIME
        for f in self.children.values():
            if f.process is None:
                continue
            try:
                f.process.wait(max(0.1, end - time.monotonic()))
            except subprocess.TimeoutExpired:
                log.warning("%s does not close: stopping it", f.who)
                f.process.kill()
        reset_touchpad()  # a reader stopped by force has not restored the touchpad gestures


def already_open() -> bool:
    handle = ctypes.windll.kernel32.OpenMutexW(0x00100000, False, INSTANCE_MUTEX)  # SYNCHRONIZE
    if handle:
        ctypes.windll.kernel32.CloseHandle(handle)
    return bool(handle)


def open_settings_in_grillo() -> bool:
    """If Grillo is open, asks it to open the settings. False if Grillo is not there."""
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
    log.info("Starting Grillo from %s", ROOT)
    return Supervisor().run()
