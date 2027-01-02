# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo's supervisor: python -m grillo.

One Grillo per Windows session. It starts the core (the screen reader, which must speak
right away), the interface (icon, settings, overlay) and the assistant (the heaviest); it keeps them
connected with the channel (channel.py) and restarts them if they fall, at most RESTARTS times in WINDOW
seconds. It loads nothing heavy: it must stay up even when the others fall.

Why a process of its own and not the core: who would restart the core if it fell?
"""

import _thread
import ctypes
import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import (aggiorna, core_launch, ease_of_access, first_run, i18n, install_mode, instance, model_fetch,
               private_env, reporting, secure_settings, settings, unexpected, updater, channel, versions)
from .channel import JUMP, STUCK_AFTER
from .config import INSTANCE_MUTEX, ROOT
from .i18n import _
from .mac import app_install
from .settings import read

log = logging.getLogger("grillo.supervisor")

RESTARTS = 3          # restarts allowed per process...
WINDOW = 300.0     # ...in these seconds
EXIT_TIME = 3.0         # seconds a process has to close by itself before being stopped
# The launcher's own exit codes (nativo/lettore/grillo_lettore.c): it could not even start Python, and never will.
LAUNCHER_FAILED = (120, 121, 122, 123)
KILL_WAIT = 1.0         # seconds a stopped process has to be really gone
CORE_WAIT = 20.0  # maximum seconds the assistant waits for the reader to be ready, at startup
COPY_DELAY = 5.0        # seconds without other changes before the settings copy for the secure desktop is asked
SETTINGS_EVENT = "Local\\GrilloApriImpostazioni"  # the "Grillo Settings" shortcut sets it
# The flag that starts each child (python -m grillo): parent and child come from the same grillo\ folder. The child
# also accepts the Italian ones (--nucleo, --assistente, --interfaccia) that a supervisor up to 0.2.1 writes.
CHILD_FLAGS = {"nucleo": "--core", "assistente": "--assistant", "interfaccia": "--interface"}
# The settings that change which models and voices are needed (model_fetch.wanted): a change of one of them made by the
# person in the window (which confirms the megabytes first) asks for what it brings and is missing (_models_wanted).
MODEL_KEYS = model_fetch.KEYS
# Where a value of one of them must come from to be a request: the person's own file, or the default it went back to;
# not a policy of the machine nor the environment.
OWN_ORIGINS = ("utente", "predefinita")
BUSY_POLL = 1.0  # seconds between two looks at the assistant, waiting for it to finish before restarting it
# The Mac: the most seconds a fallen core's restart waits for its guardian to have put VoiceOver back (then it starts
# anyway: better two voices for a moment than none), and between two looks.
GUARDIAN_WAIT = 5.0
GUARDIAN_POLL = 0.1
# The Mac app: the most seconds the first-run guide waits for the reader to have finished its greeting.
GREETING_WAIT = 60.0  # with the start of a new reader before it
READER_PERMISSIONS = {"accessibility", "input"}  # without them the reader does not work; Screen recording is extra


def reset_touchpad() -> None:
    """The core fell in touchpad mode and will not restart: the Windows gestures come back from here. It
    never raises: the supervisor must stay up."""
    if sys.platform != "win32":
        return
    try:
        from . import touchpad  # only here: user32 and hid.dll, nothing heavy, but needed only now

        touchpad.reset_if_needed()
    except Exception:
        log.exception("Touchpad gestures not restored")


class Child:
    guardian_pid = 0   # class-level: the Mac code reads them, and a Child may be built without __init__
    handed_over = False
    stopped = False    # turned off by the person (stop()), not fallen: only the person turns it on again
    turned_off = False   # give_up because the person turned it off (stop()), and it had not fallen before

    def __init__(self, who: str):
        self.who = who
        self.process: subprocess.Popen | None = None
        self.starts: list[float] = []   # when it was (re)started, to count the restarts
        self.connected = False
        self.give_up = False          # fell too many times: it no longer restarts by itself
        self.last_code: int | None = None
        self.heartbeat = 0.0             # the last "alive" (time.monotonic); 0: not yet, or it does not send it
        self.with_launcher = False      # the core started with grillo_lettore.exe (uiAccess): its own guard stops it
        self.ready = False              # it said "pronto" (the core) since it was started
        self.ui_access = False          # ...and said it has uiAccess: only then the supervisor leaves it to its guard
        self.restarting = False         # how it was last started (start(restarting=...)): the fallbacks keep it
        self.restart_pending = False    # asked to restart, but the old process is still alive: next round
        self.pending_since = 0.0        # when that wait began (time.monotonic)
        self.guardian_pid = 0           # the Mac, the core: its guardian, from "pronto" (0: none, or not said yet)
        self.handed_over = False        # the Mac, the core: the Mac is in VoiceOver's hands (Grillo+F5, "consegnato")


def say_without_core(text: str) -> None:
    """The Mac, no reader to speak: the system's `say`, with the Apple voice of Grillo's language if there is one
    (otherwise the system's own voice), and the Terminal shows it. It never waits for the voice."""
    print(text, flush=True)  # the supervisor ends with os._exit: unflushed, a redirected output loses it
    spoken = versions.normalize(text)  # no dictionary here: a voice can take the 0.2 of 0.2.19 for a date
    command = ["say", spoken]
    try:
        from . import languages
        from .mac import apple_voice

        import AVFoundation

        voice = apple_voice._pick(list(AVFoundation.AVSpeechSynthesisVoice.speechVoices()), languages.profile().code)
        if voice is not None:
            command = ["say", "-v", str(voice.name()), spoken]
    except Exception:
        unexpected.note()
        log.warning("No Apple voice found for the message without a reader: using the system's voice")
    try:
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError as e:
        log.warning("The message without a reader was not spoken: %s", e)


class Supervisor:
    _signal_before = None   # SIGUSR1's handler before ours (the Mac); class-level: tests build one without __init__
    _sigterm_before = None  # SIGTERM's, the same
    _terminated = False     # SIGTERM came: whatever else was pending, Grillo closes and does not ask to be restarted
    voiceover_at_start: bool | None = None  # the Mac: VoiceOver was on when Grillo started (None: not known)
    reporter: reporting.Reporter | None = None
    _voiceover_looked = False  # the Mac: voiceover_at_start was looked for (once, even if it failed)

    def __init__(self, processes: list[str] | None = None, download_asked: bool = False,
                 permissions_missing: list[str] | None = None):
        self.processes = processes if processes is not None else self._to_start()
        # The Mac: the permissions missing at the start (the first one has been said), followed until they are given
        self.permissions_missing = list(permissions_missing or [])
        # The installer asked for the assistant's models (first_run.prepare): the downloads start without asking.
        self.download_asked = download_asked
        self.children = {who: Child(who) for who in self.processes}
        self.exit = threading.Event()
        self._open_pending = threading.Event()   # the settings were asked for and the interface was not linked yet
        self.core_ready = threading.Event()
        self._guide_opened = False         # the first-run guide was asked of the interface (the Mac app)
        self.greeted = threading.Event()   # the core running now has finished its greeting ("salutato")
        self._lock = threading.Lock()
        self.hub = channel.Hub(self._message)
        self.secure_notified = False   # Windows was told (ease_of_access.notify) that this Grillo reads the secure desktop
        # What the last copy of the settings for the secure desktop said for reader.secure_desktop (None: none asked
        # by this supervisor). Turned off, the copy is asked once with it off, as the second net (exit code 144).
        self._copy_says: bool | None = None
        self._secure_lock = threading.Lock()
        self._copy_lock = threading.Lock()
        self._copy_due = 0.0                 # when the copy is asked (self._clock()); one thread waits for it
        self._copy_running = False
        self._clock, self._wait = time.monotonic, self.exit.wait
        self.busy = False  # the assistant is listening, thinking, speaking or waiting for a confirmation
        # The uiAccess launcher did not work (it did not start, or its core has no uiAccess): from now on the core
        # starts with Popen, and the fallback phrase is said once, to whoever has not heard it yet.
        self.ui_access_failed = False
        self._fallback_to: set[str] = set()
        self.token: str | None = None  # core_launch.token_kind(): only "limited" starts the core with the launcher
        self._fallback_lock = threading.Lock()  # "pronto" and "collegato" arrive on different threads
        self._round_at = time.monotonic()  # the last check round (to notice suspension)
        # avvio.py says it (updated, rolled back...): GRILLO_NOTICE, or GRILLO_AVVISO from the avvio.py of
        # 0.1.x, which an update does not replace (docs/compat-contracts.md, 6.1).
        notice, old_notice = os.environ.pop("GRILLO_NOTICE", ""), os.environ.pop("GRILLO_AVVISO", "")
        self._notice = notice or old_notice
        # «Report a problem»
        self.reporter = reporting.Reporter(self._say, self._start_report, time.monotonic)
        # The models and voices asked for, downloaded in the background (Windows only).
        self.fetcher = model_fetch.Fetcher(self._say, self.exit, read, self._models_ready)
        self.updater = updater.Updater(
            self._say, lambda: self.busy, self.relaunch, self.exit, self._healthy, aggiorna._root(),
            open_installer=(self._open_installer if sys.platform == "win32"
                            else self._open_mac_installer if app_install.is_app() else None),
            may_install=self._may_install,
            wanted_voices=self._wanted_voices,
            give_up=self._close_for_good if app_install.is_app() else None, hold_assistant=self._hold_assistant)

    installing = False   # a Mac's install script is at work: the assistant starts nothing new

    def _hold_assistant(self, on: bool) -> None:
        self.installing = on
        self.hub.send("assistente", {"t": "installazione", "v": on})

    def _healthy(self) -> bool:
        if self._gave_up():
            return False
        if "nucleo" not in self.processes or self.core_ready.is_set():
            return True
        # Never ready: a broken update, unless it was turned off while it was starting.
        f = self.children.get("nucleo")
        return f is not None and f.turned_off

    def _gave_up(self) -> bool:
        """A process that an update must not break kept falling. Not the assistant: it may fall for its own reasons
        (microphone, service off). Nor what the person turned off."""
        return any(f.give_up and not f.turned_off for who, f in self.children.items() if who != "assistente")

    def _notice_holds(self) -> bool:
        """Whether what avvio.py gave to say is still true: «Grillo is updated» is not, when the reader or the interface
        gave up or the previous version is about to come back. grillo.vecchia tells that notice from «I put the previous
        version back», after which there is none."""
        root = aggiorna._root()
        if not (root / "grillo.vecchia").is_dir():
            return True
        # A mark from before this start: what there is to say is that it could not go back.
        going_back = aggiorna.marked_failed(root) and not self.updater.failed_before_start
        return not (self._gave_up() or going_back)

    @staticmethod
    def restart_environment(environment=None) -> dict:
        """The environment of the Grillo that restarts. The language set by avvio.py (not by the user) does not pass: the new
        start rereads it from the settings, which may have changed in the meantime."""
        env = dict(os.environ if environment is None else environment)
        # The core's own variables, never the new Grillo's
        for name in (channel.ENVIRONMENT, "GRILLO_RESTARTED"):
            env.pop(name, None)
        if env.pop("GRILLO_LANGUAGE_FROM_LAUNCHER", ""):
            env.pop("GRILLO_LANGUAGE", None)
        return env

    exit_code = 0   # of the process, when run() ends: app_install.RESTART asks the Mac app's launcher to start again

    def relaunch(self) -> None:
        """A new Grillo starts when this one has closed (avvio.py waits for it): after an update.

        A Mac installed as an app starts no process: this one closes and exits with app_install.RESTART, and the
        app's launcher, which waits for it, starts `-m avvio` again. The new Grillo stays a child of the app, and
        the permissions macOS gave to the app stay with it."""
        if app_install.is_app():
            log.info("Closing to restart: the app's launcher starts Grillo again")
            self.exit_code = app_install.RESTART
            self.exit.set()
            return
        options = (["-E"] if sys.flags.ignore_environment else []) + (["-s"] if sys.flags.no_user_site else [])
        # --dopo, not --after: the installed avvio.py is never updated and may be a 0.1.x one that knows only --dopo
        # (docs/compat-contracts.md 5.2).
        subprocess.Popen([sys.executable, *options, "-m", "avvio", "--dopo", str(os.getpid())],
                         cwd=str(aggiorna._root()), close_fds=True, env=self.restart_environment(),
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        self.exit.set()

    def _close_for_good(self) -> None:
        """A Mac installed as an app, when a restart would not help (updater.fail): Grillo closes with a code that
        is not app_install.RESTART, so the app's launcher ends too."""
        self.exit_code = 1
        self.exit.set()

    def _may_install(self) -> bool:
        """Whether Grillo may offer the full installer. Not when it is elevated (the installer would touch no profile
        and not start Grillo again), nor to a standard account of an all-users install (it would make a second one)."""
        token = self._token()
        return token == "limited" or (token != "elevated" and not install_mode.all_users(aggiorna._root()))

    def _open_installer(self, path) -> subprocess.Popen:
        """Opens the full installer, which closes this Grillo by itself. It must come to the front (and so must the
        Windows prompt it opens): Windows allows it only to who had the last input, here an empty mouse movement."""
        from ctypes import wintypes

        class INPUT(ctypes.Structure):   # with its MOUSEINPUT, on 64 bits
            _fields_ = [("type", wintypes.DWORD), ("pad", wintypes.DWORD), ("dx", wintypes.LONG), ("dy", wintypes.LONG),
                        ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                        ("dwExtraInfo", ctypes.c_size_t)]

        user32 = ctypes.windll.user32
        empty = INPUT()
        user32.SendInput(1, ctypes.byref(empty), ctypes.sizeof(empty))
        p = subprocess.Popen([str(path)], cwd=str(path.parent), close_fds=True, env=self.restart_environment())
        user32.AllowSetForegroundWindow(0xFFFFFFFF)  # anyone: Inno shows its window from a child process
        return p

    def _open_mac_installer(self, folder: Path) -> subprocess.Popen:
        """A Mac installed as an app: runs the install script of the package extracted in folder. The script closes this
        Grillo and opens the new one, so it has a session of its own and outlives both Grillo and its launcher; what
        it says goes to logs/install.log."""
        root = aggiorna._root()
        logs = root / "logs"
        logs.mkdir(mode=0o700, exist_ok=True)
        with open(logs / "install.log", "ab") as out:  # the script keeps its own copy of the handle
            return subprocess.Popen(
                ["/bin/bash", str(folder / "install-grillo.sh"), "--from", str(folder), "--open"], cwd=str(root),
                stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True,
                env=self.restart_environment())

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
        core_launch.forget_start_file(f.process)   # the old launcher's, if its core never read it
        if who == "nucleo" and sys.platform == "darwin":
            self._wait_for_guardian(f, voiceover=False)  # a deliberate restart whose old core had to be killed
            if self.exit.is_set():
                return
        extra = {}
        if restarting:
            extra["GRILLO_RESTARTED"] = "1"
        if who == "nucleo" and sys.platform == "darwin":
            extra.update(self._voiceover_environment(f))
        f.process, f.with_launcher, f.ready, f.ui_access = None, False, False, False
        f.stopped = False
        if who == "nucleo":
            self.greeted.clear()
        f.guardian_pid = 0
        f.restarting, f.restart_pending = restarting, False
        launcher = core_launch.launcher_path(ROOT) if who == "nucleo" and not self.ui_access_failed else None
        if launcher and self._token() == "elevated":
            log.info("This Grillo is elevated: the core starts without the uiAccess launcher (it reads apps started "
                     "as administrator anyway)")
            launcher = None
        elif launcher and self._token() != "limited":
            log.info("This account has no administrator's token split by UAC (a standard account): the core starts "
                     "without the uiAccess launcher, as in a per-user install")
            launcher = None
        elif launcher:
            log.info("The core starts with the uiAccess launcher")
        if launcher:
            try:
                f.process = core_launch.shell_start(launcher, ROOT, {**self.hub.environment(), **extra})
                f.with_launcher = True
            except OSError as e:
                log.error("The uiAccess launcher did not start (%s): starting the core without it", e)
                self._ui_access_failed()
        if f.process is None:
            # On the Mac a child of its own session: the Ctrl+C of the Terminal reaches the supervisor, which closes them
            f.process = private_env.start(self._command(who), self.hub.environment(), {**os.environ, **extra}, cwd=ROOT,
                                          start_new_session=sys.platform != "win32")
        f.starts.append(time.monotonic())
        f.connected = False
        f.heartbeat = 0.0
        log.info("Started %s (process %d)%s", who, f.process.pid, " again" if restarting else "")
        self._send_pid()

    def _voiceover_environment(self, f: Child) -> dict[str, str]:
        """The Mac: what a core must know of VoiceOver, which the supervisor keeps across its falls. Whether it was on
        when Grillo started, looked at once before the first core (the guardian of a core that fell turns it on); and
        whether the core before had the Mac in VoiceOver's hands (Grillo+F5)."""
        if not self._voiceover_looked:
            # Once, even if it fails: looked at again after a fall, the guardian's VoiceOver would pass for the start's.
            self._voiceover_looked = True
            try:
                from .mac import safety

                self.voiceover_at_start = safety.voiceover_running()
            except Exception:
                unexpected.note()
                log.exception("Whether VoiceOver is on was not found out: each core finds it out by itself")
        extra = {}
        if self.voiceover_at_start is not None:
            extra["GRILLO_VOICEOVER_AT_START"] = "1" if self.voiceover_at_start else "0"
        if f.handed_over:
            extra["GRILLO_HANDED_OVER"] = "1"
        return extra

    def _look_at_voiceover_again(self) -> None:
        """The Mac, before the first reader that has its permissions: whoever turned VoiceOver on after Grillo, to give
        them, must hear that it is turned off, and find it on again at the end. Found off, it changes nothing: if it was
        on at the start, a reader restarted by hand meanwhile may have turned it off."""
        try:
            from .mac import safety

            if safety.voiceover_running():
                self._voiceover_looked = self.voiceover_at_start = True
        except Exception:
            unexpected.note()
            log.exception("Whether VoiceOver is on was not found out again")

    def _wait_for_guardian(self, f: Child, voiceover: bool) -> None:
        """The Mac, before a core starts after another: the guardian of the one before (killed, or fallen) puts Caps
        Lock back and turns VoiceOver on, and doing it after the new core's start it would take the Grillo key away
        and add a second voice. The new core starts when that guardian has ended, at most GUARDIAN_WAIT seconds.
        voiceover (after a fall): also when VoiceOver runs, so the new core finds it on and turns it off. A core
        that fell before "pronto" did not say its guardian's PID, but it may have started one (begin() starts it
        first): it is looked for by its command line. With none there is nothing to wait for: VoiceOver may never
        come."""
        from .mac import guardian, safety

        pid = f.guardian_pid
        if not pid and f.process is not None:
            try:
                pid = guardian.watching(f.process.pid)
            except Exception:
                unexpected.note()
                log.exception("The guardian of the core before was not looked for")
        if not pid:
            return
        end = time.monotonic() + GUARDIAN_WAIT
        while True:
            try:
                done = not guardian._alive(pid) and (not voiceover or safety.voiceover_running())
            except Exception:
                unexpected.note()
                log.exception("The guardian of the core before was not looked at")
                break
            if done:
                break
            if time.monotonic() >= end:
                log.warning("The guardian of the core before has not finished in %.0f s: starting the core anyway",
                            GUARDIAN_WAIT)
                break
            if self.exit.wait(GUARDIAN_POLL):
                break
        f.guardian_pid = 0  # waited for once: start() does not wait for it again

    def _voiceover_after_give_up(self) -> None:
        """The Mac, no reader any more: VoiceOver is turned on if it is not running, whatever it was at the start. The
        guardian of the last core does it, but a core that fell before starting its guardian left nobody. On its own
        thread: it can take seconds."""
        try:
            from .mac import safety

            if not safety.voiceover_running():
                log.warning("No reader and no VoiceOver: turning VoiceOver on")
                safety.voiceover(True)
        except Exception:
            unexpected.note()
            log.exception("VoiceOver was not turned on after giving up on the reader")

    def _token(self) -> str:
        """Asked once: this supervisor's token, core_launch.token_kind()."""
        if self.token is None:
            self.token = core_launch.token_kind()
        return self.token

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
            if who == "nucleo":
                out[-1]["ui_access"] = self._ui_access_state(f)
        return out

    def _ui_access_state(self, f: Child) -> str:
        """For the diagnostics: whether the core reads the apps started as administrator."""
        if self.ui_access_failed:
            return "fell_back"
        if self.token == "elevated":
            return "yes"  # an elevated core reads the apps started as administrator without uiAccess
        if self.token == "standard" and core_launch.launcher_path(ROOT):
            return "standard"  # all-users install, standard account: no launcher, like a per-user install
        if f.with_launcher:
            return "yes" if f.ready else "pending"  # "pronto" with ui_access False would have made it fall back
        if core_launch.launcher_path(ROOT):
            return "pending"  # not started yet
        return "per_user"  # per-user install: uiAccess is not expected

    @staticmethod
    def _who_says(who: str) -> str:
        """Who is named in a spoken message: the reader (core), the assistant or the interface."""
        return {"nucleo": _("The reader"), "assistente": _("The assistant"),
                "interfaccia": _("The interface")}[who]

    def _ui_access_failed(self) -> None:
        """Once per supervisor: the core runs without uiAccess from now on."""
        with self._fallback_lock:
            if self.ui_access_failed:
                return
            self.ui_access_failed = True
            self._fallback_to = {"nucleo", "interfaccia"}
        log.error("Without uiAccess for the rest of the session: %s", "I can't read apps started as administrator.")

    def _say_fallback(self) -> None:
        """The fallback phrase, to the core and the interface that have not had it yet (each when it is there)."""
        with self._fallback_lock:
            if not self._fallback_to:
                return
            text = _("I can't read apps started as administrator.")
            if "nucleo" in self._fallback_to and self.core_ready.is_set() and self.hub.send(
                    "nucleo", {"t": "parla", "testo": text, "canale": "avvisi"}):
                self._fallback_to.discard("nucleo")
            if "interfaccia" in self._fallback_to and self.hub.send("interfaccia", {"t": "avviso", "msg": text}):
                self._fallback_to.discard("interfaccia")

    def _core_without_ui_access(self) -> None:
        """The core started with the launcher has no uiAccess: it closes, and the normal one starts at once."""
        with self._lock:
            f = self.children.get("nucleo")
            if self.exit.is_set() or f is None or not f.with_launcher or f.process is None:
                return
            self._stop(f)
            if f.starts:
                f.starts.pop()  # the fallback is not a crash: it does not count among the restarts
            if self.exit.is_set():
                return
            self._start_when_gone(f, f.restarting)

    def _start_when_gone(self, f: Child, restarting: bool) -> None:
        """Starts it again only if the old process has really exited: a second core would find the GrilloLettore
        mutex and close. Otherwise the check round starts it when the old one is gone."""
        if f.process is not None and f.process.poll() is None:
            log.warning("%s is still running (process %d): it restarts when it has exited", f.who, f.process.pid)
            if not f.restart_pending and f.who == "nucleo":
                self._say(_("The reader is still closing: it restarts when it has closed."))
            if not f.restart_pending:
                f.pending_since = time.monotonic()
            f.restart_pending, f.restarting = True, restarting
            return
        self.start(f.who, restarting=restarting)

    def _stop(self, f: Child, wait: float = EXIT_TIME, restart: bool = False) -> None:
        """Asks the process to close ("esci" on the channel), waits up to wait seconds, then tries kill(): a core
        with uiAccess cannot be stopped from here, its guard (core.py, Core.watchdog) does it. restart: on the Mac the
        core is told it closes to start again, so it neither turns VoiceOver on (the new core would turn it off again,
        seconds later: two voices) nor says that Grillo closed."""
        if f.process is None:
            return
        msg = {"t": "esci"}
        if restart and f.who == "nucleo" and sys.platform == "darwin":
            msg["riavvio"] = True
        self.hub.send(f.who, msg)
        if wait > 0:
            try:
                f.process.wait(wait)
            except subprocess.TimeoutExpired:
                log.warning("%s does not close: stopping it", f.who)
            except OSError as e:  # WAIT_FAILED of a ShellProcess
                log.warning("%s: cannot wait for it: %s", f.who, e)
        if f.process.poll() is None:
            try:
                f.process.kill()
                if wait > 0:  # the check round does not wait: it sees the end on its next turn
                    f.process.wait(KILL_WAIT)  # TerminateProcess does not wait for the end
            except subprocess.TimeoutExpired:
                pass
            except OSError as e:
                log.warning("%s was not stopped: %s", f.who, e)

    def _say_without_core(self, text: str) -> None:
        say_without_core(text)

    def _say(self, text: str) -> None:
        """The core says it, if there is one; the interface shows it. On the Mac, with no reader ready (not yet, or
        given up) the system's voice says it, and the core does not: one linked but not ready yet would say it too."""
        to_core = True
        if sys.platform == "darwin":
            nucleo = self.children.get("nucleo")
            if not self.core_ready.is_set() or (nucleo is not None and nucleo.give_up):
                self._say_without_core(text)
                to_core = False
        if to_core:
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
                if f.restart_pending and now - f.pending_since > STUCK_AFTER:
                    # Still no second core (it would find the mutex): if the old one ever exits, it restarts as
                    # after a crash.
                    log.error("%s has not closed in %.0f s: no longer waiting to restart it", who,
                              now - f.pending_since)
                    f.restart_pending = False
                # A core with uiAccess cannot be stopped from here: its own guard does it (core.py, Core.watchdog).
                # Trusting its "ui_access: True" is on purpose: it also needs with_launcher (we started it through
                # grillo_lettore.exe), and a core that really has uiAccess has its own guard.
                if f.heartbeat and now - f.heartbeat > STUCK_AFTER and not (f.with_launcher and f.ui_access):
                    log.error("%s has not responded for %.0f s: stopping it to restart", who, now - f.heartbeat)
                    f.heartbeat = 0.0
                    self._stop(f, wait=0)
                continue
            f.last_code = code
            if who == "assistente":
                self.busy = False
            core_launch.forget_start_file(f.process)   # the launcher may have died before its core read it
            if f.restart_pending:  # asked to restart while the old one was still closing: now it is gone
                self.start(who, restarting=f.restarting)
                continue
            now = time.monotonic()
            recent = [a for a in f.starts if now - a < WINDOW]
            if f.with_launcher and not f.ready:
                # EXIT_NO_CHANNEL: no channel key through ShellExecuteEx, core.py stops at once with this code
                hopeless = code == core_launch.EXIT_NO_CHANNEL or code in LAUNCHER_FAILED
                if hopeless or len(recent) > RESTARTS:  # better a reader without uiAccess than none
                    log.error("The core started with the uiAccess launcher exits before it is ready (code %s, starts: "
                              "%d): starting it without", code, len(recent))
                    self._ui_access_failed()  # for the whole session: this branch is taken once
                    if hopeless:
                        del f.starts[-1:]  # the fallback is not a crash: it does not count among the restarts
                    else:
                        f.starts.clear()  # the normal core has its own restarts
                    self.start(who, restarting=f.restarting)
                    continue
            log.warning("%s exited (code %s): starts in the last %.0f s: %d", who, code, WINDOW, len(recent))
            if len(recent) > RESTARTS:
                f.give_up = True
                f.process = None
                if who == "nucleo":
                    reset_touchpad()  # the reader does not come back to restore the touchpad gestures
                    self._tell_windows_soon(who)   # no reader: nothing of this Grillo reads the prompt either
                    if sys.platform == "darwin":
                        threading.Thread(target=self._voiceover_after_give_up, name="voiceover", daemon=True).start()
                if who != "assistente" and aggiorna.on_trial(aggiorna._root()):  # just updated and already broken
                    threading.Thread(target=self.updater.fail, daemon=True).start()
                    continue
                self._say(_("{who} keeps closing: I am not restarting it any more. "
                             "Look at the diagnostics in the Grillo menu.").format(who=self._who_says(who)))
                self._send_pid()
                continue
            if who == "nucleo" and sys.platform == "darwin":
                # Under self._lock: a restart() or stop() asked meanwhile waits too, at most GUARDIAN_WAIT seconds.
                self._wait_for_guardian(f, voiceover=True)
                if self.exit.is_set():
                    continue
            # The Mac: a reader that fell before the end of its greeting, which says how to have VoiceOver back, was not
            # heard. The next one greets as it would have.
            unheard = who == "nucleo" and sys.platform == "darwin" and not self.greeted.is_set()
            self.start(who, restarting=f.restarting if unheard else True)
            if who != "nucleo":  # the core, when it restarts, says by itself that it restarted
                self._say(_("{who} restarted.").format(who=self._who_says(who)))

    def restart(self, who: str, first: bool = False, unless_stopped: bool = False) -> None:
        """After a settings change that takes effect on restart, or from diagnostics. first: for the person it is the
        first start, and it greets as such. unless_stopped: not if the person has turned it off."""
        if self.exit.is_set():
            return
        with self._lock:  # the check round must not see it fall and restart it as well
            f = self.children.get(who)
            if unless_stopped and (f is None or f.stopped):
                return
            if who == "nucleo" and first:
                self.core_ready.clear()  # until it is ready, what there is to say goes to the system's voice
                self._look_at_voiceover_again()
            self._restart(who, first)
        self._tell_windows_soon(who)

    def _restart(self, who: str, first: bool = False) -> None:
        f = self.children.get(who)
        if f is None:
            if who in channel.PROCESSES:  # turned off in the settings and now on
                self.children[who] = Child(who)
                self.start(who)
            return
        f.give_up = f.turned_off = False
        f.starts.clear()
        if f.process and f.process.poll() is None:
            if sys.platform == "darwin":
                self._stop(f, restart=True)
            else:  # as before: the Windows tests replace _stop with a function that takes only f and wait
                self._stop(f)
        self._start_when_gone(f, not first)

    def stop(self, who: str) -> None:
        """Turned off in the settings: it closes and does not restart."""
        with self._lock:
            f = self.children.get(who)
            if f is None:
                return
            f.stopped = True
            if f.process is None:
                return
            # One that had fallen, also if the check round has not seen it yet, counts as one that gave up (_healthy).
            fell = len(f.starts) > 1 or (f.process.poll() is not None and not f.restart_pending)
            f.give_up, f.turned_off, f.restart_pending = True, not fell, False
            self._stop(f)
            f.process = None
            log.info("Stopped %s (turned off in the settings)", who)
            self._send_pid()
        self._tell_windows_soon(who)

    # --- channel -------------------------------------------------------------------------------

    def _message(self, since: str, msg: dict, data: bytes) -> None:
        t = msg.get("t")
        if t == "collegato":
            if since in self.children:
                self.children[since].connected = True
            if since == "assistente":  # a new assistant starts idle (it sends "occupato" only on a change)
                self.busy = False
                if self.installing:  # an assistant restarted during an install
                    self.hub.send(since, {"t": "installazione", "v": True})
            self.hub.send(since, {"t": "pid", "pid": self.pid()})
            if since == "interfaccia":
                self._say_fallback()
                self._open_settings_now()
                if self._guide_opened and not self._guide_done():   # it fell with the guide open
                    self.hub.send("interfaccia", {"t": "apri", "cosa": "guida"})
        elif t == "scollegato":
            if since in self.children:
                self.children[since].connected = False
            if since == "assistente":  # an assistant that is gone is not working: its last "occupato" no longer counts
                self.busy = False
        elif t == "vivo":
            if since in self.children:
                self.children[since].heartbeat = time.monotonic()
        elif t == "pronto" and since == "nucleo":
            f = self.children.get("nucleo")
            if f is not None:
                f.ready = True
                f.ui_access = f.with_launcher and bool(msg.get("ui_access"))
                f.guardian_pid = int(msg.get("guardiano") or 0)
            if f is not None and f.with_launcher and not msg.get("ui_access"):
                log.error("The core started with the uiAccess launcher has no uiAccess: starting it without")
                self._ui_access_failed()
                threading.Thread(target=self._core_without_ui_access, name="nucleo-senza-uiaccess",
                                 daemon=True).start()
                return
            self.core_ready.set()
            self._say_fallback()
        elif t == "salutato" and since == "nucleo":
            self.greeted.set()
        elif t == "consegnato" and since == "nucleo":
            f = self.children.get("nucleo")
            if f is not None:
                f.handed_over = bool(msg.get("v"))
        elif t == "impostazioni_cambiate":
            self._settings_changed(set(msg.get("chiavi") or []))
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
        elif t == "scarica_modelli":
            threading.Thread(target=self._models_asked, name="scarica-modelli", daemon=True).start()
        elif t == "torna_indietro":
            threading.Thread(target=self.updater.back, name="indietro", daemon=True).start()
        elif t == "ferma":
            threading.Thread(target=self.stop, args=(msg.get("chi") or "",), daemon=True).start()
        elif t == "stato?":
            self.hub.send(since, {"t": "risposta", "id": msg.get("id"), "processi": self.state(),
                                     "pid": self.pid()})
        elif t == "segnala":
            self._report(since, msg)

    def _report(self, since: str, msg: dict) -> None:
        """«Report a problem». From the reader (the key, or its answer to the menu) with the window and the element; from
        the menu without: the reader is asked, which knows the last window used before the menu."""
        mode, hwnd, element, double = msg.get("modo"), msg.get("hwnd"), msg.get("elemento"), msg.get("doppio", False)
        if sys.platform not in ("win32", "darwin") or mode not in ("tasto", "foto", "registra"):
            return
        if since == "interfaccia" and mode != "tasto":
            number = self.reporter.asked("record" if mode == "registra" else "photo")
            self.hub.send("nucleo", {"t": "segnala", "modo": mode, "richiesta": number})
        elif since == "nucleo" and type(hwnd) is int and hwnd >= 0 and isinstance(element, dict) and type(double) is bool:
            if mode != "tasto" and not self.reporter.answered(msg.get("richiesta")):
                return
            if mode == "registra":
                self.reporter.record(hwnd, element)
            else:
                self.reporter.press(hwnd, element, double)

    def _start_report(self, request: dict) -> subprocess.Popen:
        """The process that collects: Grillo's own Python, without the key of the channel and without uiAccess."""
        command = [*self._command("nucleo")[:-2], "grillo.report_run"]
        environment = {k: v for k, v in os.environ.items() if k != channel.ENVIRONMENT}
        process = subprocess.Popen(command, cwd=ROOT, env=environment,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   start_new_session=sys.platform != "win32",  # Control+C in Terminal: it must save
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        process.stdin.write(json.dumps({**request, "processes": self.state()}).encode() + b"\n")
        process.stdin.flush()
        return process

    # --- secure desktop --------------------------------------------------------------------------

    def _reader_running(self) -> bool:
        """The screen reader of this Grillo runs: started (general.start_reader), not stopped from the settings and
        not given up after falling too many times. Without it, nothing of this Grillo reads the prompt either."""
        with self._lock:
            f = self.children.get("nucleo")
            return f is not None and f.process is not None and not f.give_up

    def _tell_windows(self) -> None:
        """Tells Windows this Grillo reads the secure desktop (or no longer does) as the settings say and as long as
        its reader runs, and asks the system task for the copy of the settings that the reduced reader will use.
        Off (by the setting or because the reader does not run) with this install's key registered, the copy is
        asked too, once, with reader.secure_desktop off: if Windows starts it anyway (a value 3 left by a crash, or
        a Win+U that did not arrive) it exits with 144. A failed copy goes in the log. Nothing outside Windows."""
        if sys.platform != "win32":
            return
        with self._secure_lock:
            if self.exit.is_set():
                return
            root = aggiorna._root()
            enabled = bool(read("reader.secure_desktop")) and self._reader_running()
            want = ease_of_access.wanted(root, enabled)
            if want != self.secure_notified:
                ease_of_access.notify(want)
                self.secure_notified = want
                ask = want
            else:
                ask = None
            if ask is None and not enabled and self._copy_says is not False and ease_of_access.registered_here(root):
                ask = False
        if ask is not None:
            self._ask_copy(secure=ask)

    def _tell_windows_soon(self, who: str) -> None:
        """The reader was stopped or started (the interface, general.start_reader): Windows hears it."""
        if who == "nucleo" and sys.platform == "win32" and not self.exit.is_set():
            threading.Thread(target=self._tell_windows, name="desktop-protetto", daemon=True).start()

    def _ask_copy(self, secure: bool = True) -> bool:
        """secure False: the copy says reader.secure_desktop off, whatever the user's file says (the reader does not
        run). True if the system task copied it."""
        # The values are saved by the reader or the interface, other processes: reread the file, the supervisor's
        # memory is from its start. The language is the one Grillo decided at start (a change applies at restart).
        settings.SETTINGS.reload()
        source = read if secure else (lambda key: False if key == "reader.secure_desktop" else read(key))
        outcome = secure_settings.request_copy(source, i18n.current_language())
        if outcome.get("esito") != secure_settings.OUTCOME:
            log.warning("The settings for the secure desktop were not copied: %s", outcome)
            return False
        self._copy_says = bool(secure and source("reader.secure_desktop"))
        return True

    def _settings_changed(self, keys: set[str]) -> None:
        if keys & MODEL_KEYS:
            threading.Thread(target=self._models_wanted, args=(keys,), name="modelli-richiesti", daemon=True).start()
        if "reader.secure_desktop" in keys:
            settings.SETTINGS.reload()
            threading.Thread(target=self._tell_windows, name="desktop-protetto", daemon=True).start()
        if self.secure_notified and keys & set(secure_settings.KEYS) and "reader.secure_desktop" not in keys:
            self._copy_soon()

    def _copy_soon(self) -> None:
        """Every change of a setting the copy uses puts the request off by COPY_DELAY seconds: one request for a burst
        of changes (the keys for the rate and the volume change one step at a time)."""
        with self._copy_lock:
            self._copy_due = self._clock() + COPY_DELAY
            if self._copy_running:
                return
            self._copy_running = True
        threading.Thread(target=self._copy_after_quiet, name="copia-protetta", daemon=True).start()

    def _copy_after_quiet(self) -> None:
        while True:
            with self._copy_lock:
                left = self._copy_due - self._clock()
                if left <= 0 or self.exit.is_set():
                    self._copy_running = False
                    break
            if self._wait(left):   # the supervisor is closing
                with self._copy_lock:
                    self._copy_running = False
                return
        if not self.exit.is_set() and self.secure_notified:
            self._ask_copy()

    # --- models ----------------------------------------------------------------------------------

    def _start_models(self) -> None:
        """After the reader: the download thread, with the installer's request if there is one (before the thread,
        which would otherwise say the models are missing). The request kept from before is first cut to what the
        settings use now: they may have changed while Grillo was closed (the assistant turned off, a reinstall
        without boxes, a policy), and nobody wants those megabytes any more."""
        if self.exit.is_set():
            return
        try:
            self.fetcher.limit(self.fetcher.wanted())
        except Exception:   # the downloads must not stop Grillo
            log.exception("The request of the models was not compared with the settings")
        if self.download_asked:
            self.fetcher.request(model_fetch.missing(self.fetcher.wanted()))
        threading.Thread(target=self.fetcher.loop, name="modelli", daemon=True).start()

    def _wanted_voices(self) -> set[str]:
        """The Piper voices the settings use: the only ones the daily check of the updates names."""
        return {i[len(model_fetch.PIPER):] for i in self.fetcher.wanted() if i.startswith(model_fetch.PIPER)}

    def _models_wanted(self, keys: set[str]) -> None:
        """One of MODEL_KEYS changed. Only what the changed keys bring is asked for, and only if the value is the
        person's own (from the window, or put back to the default): a policy of the machine is not a request, and what
        it leaves missing is said with the usual sentence. Turning the assistant on brings everything the settings use;
        its voice, its voice items; the reader's, the reader's Piper voice. Every change first forgets what the
        settings no longer use and stops it if it is being downloaded (the assistant turned off, Kokoro left for
        another voice); what they still use stays."""
        settings.SETTINGS.reload()   # written by the interface, another process
        from .languages import profile

        default = profile().piper_voice
        self.fetcher.limit(self.fetcher.wanted())
        own = {k for k in keys & MODEL_KEYS if settings.SETTINGS.origin(k) in OWN_ORIGINS}
        self.fetcher.request(model_fetch.missing(model_fetch.brought(own, read, default)))
        if own != keys & MODEL_KEYS:
            self.fetcher.tell_what_is_missing()

    def _models_asked(self) -> None:
        """From the Grillo menu, "Download the missing models" (confirmed there), or the first-run guide:
        everything the settings use."""
        settings.SETTINGS.reload()
        self.fetcher.request(model_fetch.missing(self.fetcher.wanted()))

    def _models_ready(self, item: str) -> None:
        """A model was downloaded: whoever uses it restarts to load it. The assistant when Whisper is there (it can
        listen), when its voice is (Kokoro, or its Piper voice: also while another model keeps failing) and when its
        last model is; the reader for its Piper voice."""
        from .languages import profile

        default = profile().piper_voice
        # The reader's own voice only: the one of another language is found at the next sentence.
        if item in model_fetch.reader_voice(read, default) and read("general.start_reader"):
            threading.Thread(target=self.restart, args=("nucleo",), name="nucleo-modelli", daemon=True).start()
        assistant = model_fetch.for_assistant(read, default)
        voice = next((i for i in assistant if i == "kokoro" or i.startswith(model_fetch.PIPER)), None)  # not the reserve
        if item in assistant and (item in ("whisper", voice) or not set(assistant) & set(self.fetcher.pending())):
            threading.Thread(target=self._restart_when_idle, args=("assistente",), name="assistente-modelli",
                             daemon=True).start()

    def _restart_when_idle(self, who: str, unless_stopped: bool = False) -> None:
        """Never in the middle of an answer or a confirmation: it waits until the assistant is done."""
        while self.busy:
            if self.exit.wait(BUSY_POLL):
                return
        self.restart(who, unless_stopped=unless_stopped)

    def _settings_from_start_menu(self) -> None:
        """The "Grillo Settings" shortcut sets an event: the interface opens the window."""
        k = ctypes.windll.kernel32
        k.CreateEventW.restype = ctypes.c_void_p
        event = k.CreateEventW(None, False, False, SETTINGS_EVENT)
        while not self.exit.is_set():
            if k.WaitForSingleObject(ctypes.c_void_p(event), 1000) == 0:
                self.hub.send("interfaccia", {"t": "apri", "cosa": "impostazioni"})

    def _open_settings_now(self) -> None:
        """The interface opens the window; if it is not linked yet, the request waits for it (_message)."""
        if sys.platform != "win32" and self._open_pending.is_set() and self.hub.send("interfaccia", {"t": "apri", "cosa": "impostazioni"}):
            self._open_pending.clear()

    def _settings_from_signal(self) -> None:
        """The Mac: `python -m grillo --settings` sends SIGUSR1 to the running Grillo, and the interface opens the window.
        Only the main thread can install a handler; the work goes to a thread, out of the signal's own context. A
        request that came before (main() holds it from the lock on) or before the interface is linked is kept."""
        def ask() -> None:
            self._open_pending.set()
            self._open_settings_now()

        def opened(number, frame):
            threading.Thread(target=ask, name="settings-signal", daemon=True).start()

        try:
            self._signal_before = signal.signal(signal.SIGUSR1, opened)
        except ValueError:   # not the main thread
            log.warning("Not in the main thread: the settings cannot be opened by signal")
            return
        if _early_request.is_set():
            _early_request.clear()
            opened(signal.SIGUSR1, None)

    # --- life ----------------------------------------------------------------------------------

    def _terminate_from_signal(self) -> None:
        """The Mac: SIGTERM (the app's launcher forwards it; install-grillo.sh closes Grillo with it) closes Grillo as
        the menu's exit does. Its default action would end this process and leave the children and VoiceOver as they
        are."""
        if sys.platform != "darwin":
            return

        def terminate(number, frame):
            self._terminated = True
            # Not set() here: the signal may interrupt this very thread while it holds the event's lock. A bare
            # thread takes no lock of the threading module either.
            _thread.start_new_thread(self.exit.set, ())

        try:
            self._sigterm_before = signal.signal(signal.SIGTERM, terminate)
        except ValueError:
            log.warning("Not in the main thread: SIGTERM does not close Grillo cleanly")

    def run(self) -> int:
        # The reader first, which must speak right away; interface and assistant when the reader is ready
        # (or after CORE_WAIT seconds): Qt and the models would take the processor from the reader that is
        # getting ready (measured: Piper loads in 2.5 s alone, in 9 with the others starting together).
        self._terminate_from_signal()
        try:
            for who in self.processes:
                if who != "nucleo" and "nucleo" in self.processes and not self.core_ready.is_set():
                    t0 = time.monotonic()
                    ready_flag = self._wait_for_core(t0 + CORE_WAIT)
                    log.info("Reader %s after %.1f s: starting the rest", "ready" if ready_flag else "not yet ready",
                             time.monotonic() - t0)
                if self.exit.is_set():
                    break
                with self._lock:
                    self.start(who)
            if sys.platform == "win32":
                threading.Thread(target=self._settings_from_start_menu, name="evento-impostazioni", daemon=True).start()
                threading.Thread(target=self.updater.loop, name="aggiornamenti", daemon=True).start()
            else:
                self._settings_from_signal()
                if app_install.is_app():
                    # The only one that marks an update as succeeded (aggiorna.mark_succeeded) and announces the new ones
                    threading.Thread(target=self.updater.loop, name="aggiornamenti", daemon=True).start()
            self._start_models()
            if self.permissions_missing:
                threading.Thread(target=self._follow_permissions, name="permessi", daemon=True).start()
            if (app_install.is_app() and "nucleo" in self.children
                    and not READER_PERMISSIONS & set(self.permissions_missing)):
                threading.Thread(target=self._open_guide, name="guida", daemon=True).start()
            threading.Thread(target=self._tell_windows, name="desktop-protetto", daemon=True).start()
            if self._notice and self._notice_holds():
                self._say(self._notice)
                if self.updater.failed_before_start and self.core_ready.is_set():
                    self.updater.not_back_said = True   # it was this notice, and the reader was there to say it
            if saved := reporting.saved_while_closing():
                self._say(saved)
            while not self.exit.wait(0.5):
                with self._lock:
                    self._look()
                self.reporter.look()
        except KeyboardInterrupt:   # also in the middle of the start: whoever has started closes with the rest
            pass
        self.close()
        return 0 if self._terminated else self.exit_code

    def _follow_permissions(self) -> None:
        """The Mac: asks for the missing permissions one after the other and, when they have been given, starts again
        who started without them: a process does not see a permission given after its start. Whoever the person has
        turned off meanwhile stays off. A reader that started without its own permissions neither heard the keys nor
        read the windows, and left VoiceOver on: the new one is the first for the person, so it says that it turns
        VoiceOver off and how to have it back, and the first-run guide waits for it."""
        from .mac import permission_wait, permissions

        first = self.permissions_missing
        with_reader = "nucleo" in self.children
        given = permission_wait.follow(first, lambda: permission_wait.probe(keys=with_reader), self._say,
                                       permissions.open_pane, self.exit.wait)
        if not given or self.exit.is_set():
            return
        log.info("macOS permissions given: %s", ", ".join(sorted(given)))
        first_reader = with_reader and bool(given & READER_PERMISSIONS)
        if first_reader:
            self.restart("nucleo", first=True, unless_stopped=True)
        elif with_reader:   # it already works, and its voice may be saying an answer
            self._restart_when_idle("nucleo", unless_stopped=True)
        # On its own thread: a long answer must not keep the guide closed
        threading.Thread(target=self._restart_when_idle, args=("assistente", True), name="assistente-permessi",
                         daemon=True).start()
        if first_reader:
            self._open_guide()

    def _open_guide(self) -> None:
        """The Mac app: opens the first-run guide, if it was never done, when the reader has finished its greeting. A
        window that opens cuts what is being said, and the greeting tells whoever used VoiceOver how to have it back.
        The interface does not open it by itself (ui, _supervisor_opens_guide)."""
        if self._guide_done():
            return
        end = time.monotonic() + GREETING_WAIT
        reader = self.children["nucleo"]
        while not self.exit.is_set() and not self.greeted.wait(0.2) and not reader.give_up:
            if time.monotonic() >= end:
                log.warning("The reader has not finished its greeting in %.0f s: opening the guide", GREETING_WAIT)
                break
        if self._guide_done():   # opened from the menu meanwhile
            return
        while not self.exit.is_set() and not self.hub.send("interfaccia", {"t": "apri", "cosa": "guida"}):
            self.exit.wait(0.5)   # the interface is not linked yet
        self._guide_opened = True

    @staticmethod
    def _guide_done() -> bool:
        settings.SETTINGS.reload()   # written by the interface, another process
        return bool(read("general.first_start_done"))

    def _wait_for_core(self, deadline: float) -> bool:
        """Waits for the reader until deadline, with the check rounds running: a launcher's core that exits at once
        with EXIT_NO_CHANNEL falls back now, not when the wait is over."""
        while not self.exit.is_set():
            left = deadline - time.monotonic()
            if left <= 0:
                break
            if self.core_ready.wait(min(0.5, left)):
                return True
            with self._lock:
                self._look()
        return self.core_ready.is_set()

    def close(self) -> None:
        log.info("Closing Grillo")
        self.exit.set()
        report = None
        if self.reporter is not None:   # together with the children: a recording in progress is saved
            report = threading.Thread(target=self.reporter.close, name="close-report", daemon=True)
            report.start()
        with self._secure_lock:
            if self.secure_notified:   # Windows stops the copy on the secure desktop
                ease_of_access.notify(False)
                self.secure_notified = False
        self.hub.to_all({"t": "esci"})
        end = time.monotonic() + EXIT_TIME
        for f in self.children.values():
            if f.process is None:
                continue
            self._stop(f, max(0.1, end - time.monotonic()))
        if report is not None:
            report.join(reporting.CLOSE_WAIT + 1)
        reset_touchpad()  # a reader stopped by force has not restored the touchpad gestures
        if self._signal_before is not None:
            try:
                signal.signal(signal.SIGUSR1, self._signal_before)
            except ValueError:
                pass
            self._signal_before = None
        if sys.platform != "win32":
            self.hub.close()   # the socket and its folder (a pipe needs nothing)
        if self._sigterm_before is not None:   # last: a second SIGTERM must not cut the closing short
            try:
                signal.signal(signal.SIGTERM, self._sigterm_before)
            except ValueError:
                pass
            self._sigterm_before = None


def already_open() -> bool:
    if sys.platform != "win32":
        return instance.holder() != 0
    handle = ctypes.windll.kernel32.OpenMutexW(0x00100000, False, INSTANCE_MUTEX)  # SYNCHRONIZE
    if handle:
        ctypes.windll.kernel32.CloseHandle(handle)
    return bool(handle)


def open_settings_in_grillo() -> bool:
    """If Grillo is open, asks it to open the settings. False if Grillo is not there."""
    if not already_open():
        return False
    if sys.platform != "win32":
        # Only a supervisor takes the signal: a console Grillo has no handler for it and SIGUSR1 would end it
        pid, role = instance.holder_role()
        if role != "supervisor":
            return False
        try:
            os.kill(pid, signal.SIGUSR1)
        except OSError:
            return False
        return True
    k = ctypes.windll.kernel32
    k.OpenEventW.restype = ctypes.c_void_p
    event = k.OpenEventW(0x0002, False, SETTINGS_EVENT)  # EVENT_MODIFY_STATE
    if not event:
        return False
    k.SetEvent(ctypes.c_void_p(event))
    k.CloseHandle(ctypes.c_void_p(event))
    return True


_mutex = None
_early_request = threading.Event()   # SIGUSR1 came while main() was still getting ready


def main() -> int:
    global _mutex
    if sys.platform == "win32":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        _mutex = kernel32.CreateMutexW(None, False, INSTANCE_MUTEX)
        already = ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS
    else:
        # Kept open as long as this process lives: the system releases it at the end. The handler comes at once:
        # SIGUSR1's default action ends the process, and the start (permissions, first run) takes time.
        _mutex = instance.lock(role="supervisor")
        already = _mutex is None
        if not already:
            signal.signal(signal.SIGUSR1, lambda number, frame: _early_request.set())
    if already:
        log.info("Grillo is already open: not starting another one")
        if app_install.is_app():
            # Nobody reads what the app prints: said once, without waiting for the voice. A second double click
            # while the app runs does not come here: macOS starts no second launcher.
            say_without_core(_("Grillo is already open."))
        else:
            print(_("Grillo is already open."))
        return 0
    if sys.platform == "darwin":
        from .__main__ import mac_permissions   # prints what is missing; Grillo starts anyway

        # Followed only for Grillo installed as an app: from the sources the permissions belong to the program that
        # started it, and the sentences name that one.
        missing = mac_permissions(reader=read("general.start_reader"))
    log.info("Starting Grillo from %s", ROOT)
    # Before the settings are read for the children: the defaults of before for whoever has Grillo, then the choices
    # of the installer. The .env of a first start was already imported (settings.SETTINGS, opened on import).
    download_asked = first_run.prepare(settings.SETTINGS)
    if sys.platform == "darwin":
        from .mac import login

        login.follow_setting(read)
    return Supervisor(download_asked=download_asked,
                      permissions_missing=missing if app_install.is_app() else None).run()
