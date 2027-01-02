# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Who decides when to check, what to say and when to restart (design: docs/updates.md).

The real work is done by aggiorna.py. Here are the rules that touch the user: no network request if
updates are off; the announcement only once; never a restart while the assistant is working or a
confirmation is waiting; always a sentence said before restarting, because someone who cannot see would be left without a voice.
The Piper voices of the catalog that are missing on the PC (download_voices.py) follow the same rules: they are announced
once, downloaded only with Grillo plus U, never with updates off. On Windows only those the settings use (wanted_voices,
from model_fetch.py) count: the others are not announced nor downloaded.
It imports nothing from Windows or the supervisor: everything comes from the constructor, so it can be tested on any PC.

In the all-users install (Program Files) the code cannot be written by the user: the update is downloaded and checked
in the user's folder, then the system task \\Grillo\\Aggiorna (system_task.py) checks it again and swaps the folders,
while this Grillo waits; then it restarts, and avvio.py only says the outcome (GRILLO_OUTCOME names it).
"""

import logging
import os
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

from . import aggiorna, download_voices, install_mode, system_task
from .i18n import _, ngettext
from .mac import app_install
from .settings import read

log = logging.getLogger("grillo.updater")

FIRST_CHECK = 60.0        # seconds from startup: first everything is let to start
EVERY = 24 * 3600.0
SUCCESS_AFTER = 120.0        # seconds of running without giving up before saying "the update succeeded"
CONSENT = 120.0             # seconds in which a second Grillo plus U means "yes, download the installer"
RESTART_WAIT = 4.0          # the time to hear "I am restarting" before the voice closes


class Updater:
    def __init__(self, say: Callable[[str], None], busy: Callable[[], bool], relaunch: Callable[[], None],
                 stopped: threading.Event, healthy: Callable[[], bool], root: Path,
                 source: aggiorna.Source = aggiorna.SOURCE, keys: tuple[str, ...] | None = None,
                 version: str | None = None, base: int | None = None, mode: Callable[[], str] | None = None,
                 voices_folder: Path | None = None, open_item=None,
                 open_installer: Callable[[Path], object] | None = None, installer_folder: Path | None = None,
                 may_install: Callable[[], bool] = lambda: True,
                 wanted_voices: Callable[[], set[str]] | None = None,
                 give_up: Callable[[], None] | None = None,
                 hold_assistant: Callable[[bool], None] = lambda on: None):
        self.say, self.busy, self.relaunch, self.stopped, self.healthy, self.root = say, busy, relaunch, stopped, healthy, root
        self.source, self.keys, self.version, self.base = source, keys, version, base
        self.mode = mode or (lambda: read("updates.mode"))
        self.voices_folder, self.open_item = voices_folder, open_item
        self.open_installer, self.may_install = open_installer, may_install
        self.wanted_voices = wanted_voices   # the names of the voices that count; None: all the catalog's
        # A Mac installed as an app: closes Grillo without asking the app's launcher to start it again. None elsewhere.
        self.give_up = give_up
        # True: the assistant starts nothing new (a Mac's install script is about to close Grillo). False: as before.
        self.hold_assistant = hold_assistant
        # Whether the version on trial was marked as not working before this Grillo started: then the start that
        # should have put the old one back did not manage to. Read now, not in fail(): the mark fail() finds may be
        # the one written a moment ago by this same Grillo (another fail(), or a rollback asked from the menu).
        self.failed_before_start = aggiorna.marked_failed(root)
        self.not_back_said = False      # that it could not go back: once, except to who asks from the menu
        self._not_back_lock = threading.Lock()
        self._fail_lock = threading.Lock()
        self._failing = False   # a fail() of this Grillo already acts: the others (one per process that gave up) do nothing
        # Not in the install folder: the installer replaces or removes it while it runs.
        self.installer_folder = installer_folder or Path(tempfile.gettempdir()) / "Grillo-installatore"
        # A Mac's package goes beside the other updates, in the app's root: not where macOS clears old files, and the
        # uninstall takes it away.
        self.mac_folder = installer_folder or aggiorna._cart(root) / "mac-package"
        self._mac_marker = aggiorna._cart(root) / "mac-install.json"  # an install started, and not yet known to be done
        self._offered: tuple[str, float] = ("", 0.0)   # the installer offered, and until when a second press accepts it
        self._opened = None                            # the process of the installer, once open
        self._percent: int | None = None               # of the installer being downloaded
        self._annunciate: set[str] = set()
        self._work_lock = threading.Lock()

    def _all_users(self) -> bool:
        return install_mode.all_users(self.root)

    def _task_folder(self) -> Path:
        """All-users install: where the update waits for the system task (the user's folder)."""
        return install_mode.data_dir(self.root) / aggiorna.FOLDER / "scarico"

    def _relaunch_after(self, outcome: dict) -> None:
        """The task has changed grillo\\: the new start says what (avvio.py reads the outcome with this id)."""
        os.environ["GRILLO_OUTCOME"] = str(outcome.get("id", ""))
        try:
            self.relaunch()
        except Exception:
            log.exception("Restart failed")
            self.say(_("I could not restart Grillo. Close it and open it again yourself."))

    def _version(self) -> str:
        return self.version or aggiorna._current_version()[0]

    def _check(self):
        return aggiorna.check(self.source, self.keys, self.base, self.version)

    def _missing_voices(self) -> list[dict]:
        try:
            voices = download_voices.missing_ones(self.voices_folder)
            if self.wanted_voices is not None:
                names = self.wanted_voices()
                voices = [v for v in voices if v["nome"] in names]
            return voices
        except Exception:
            log.exception("Voice check")
            return []

    def fail(self) -> None:
        """The version just installed does not work: on restart the previous one comes back."""
        try:
            with self._fail_lock:  # the reader and the interface may give up together, each on its thread
                if self._failing or not aggiorna.mark_failed(self.root):
                    return
                self._failing = True
            if self.give_up is not None and self.failed_before_start:
                # Marked before this start, and that start did not put the old version back (a folder that cannot be
                # renamed): another restart would find the same, with nothing to stop the round. Grillo closes for good.
                log.error("The update does not work and the previous version did not come back: closing, no restart")
                # Space first: with a full disk the next start goes back by itself, and installing again needs more of it.
                self.say(_("The update does not work and I could not put the previous version back. If the disk is full, "
                           "free some space and open Grillo again; otherwise install it again. I am closing Grillo."))
                if not self.stopped.wait(RESTART_WAIT):
                    self.give_up()
                return
            if self.failed_before_start:  # this start should have gone back and did not: another would be the same
                log.error("The update does not work and the previous version did not come back: no restart")
                self._say_not_back_once()
                return
            self.say(_("The update does not work: I am going back to the previous version. I am restarting."))
            self._restart_after_phrase()
        except Exception:
            log.exception("Going back to the previous version failed")
            self._say_not_back_once()

    def _say_not_back_once(self) -> None:
        with self._not_back_lock:  # the reader and the interface may give up together, each on its thread
            if self.not_back_said:
                return
            self.not_back_said = True
        self._say_not_back()

    def _say_not_back(self) -> None:
        self.say(_("I could not go back to the previous version. If the disk is full, free some space and restart Grillo."))

    def back(self) -> None:
        """From Grillo's menu: the previous version, if there is one."""
        if self.busy():
            self.say(_("The assistant is working: try again in a moment."))
            return
        if self._all_users():
            self._back_as_admin()
            return
        try:
            found = aggiorna.ask_rollback(self.root)
        except OSError:
            log.exception("Going back to the previous version failed")
            self._say_not_back()
            return
        if not found:
            self.say(_("There is no previous version to go back to."))
            return
        self.say(_("I am going back to the previous version. I am restarting, I will be back in a few seconds."))
        self._restart_after_phrase()

    def _back_as_admin(self) -> None:
        """All-users install: only an administrator goes back (installa_passi --go-back, through the UAC prompt);
        the system task never does."""
        if not (self.root / "grillo.vecchia").is_dir():
            self.say(_("There is no previous version to go back to."))
            return
        # The UAC prompt is on the secure desktop: no reader without a service reads it, so it is announced first.
        self.say(_("An administrator's confirmation is needed: the Windows window opens."))
        result = system_task.rollback_elevated(self.root)
        if result == "ok":
            self.say(_("I am going back to the previous version. I am restarting, I will be back in a few seconds."))
            self._restart_after_phrase()
        elif result == "niente":
            self.say(_("There is no previous version to go back to."))
        elif result == "annullato":
            self.say(_("To go back to the previous version an administrator is needed."))
        elif result == "occupato":
            self.say(system_task.text({"esito": "occupato"}))
        else:
            self.say(_("I could not go back to the previous version."))

    def _restart_after_phrase(self) -> None:
        if self.stopped.wait(RESTART_WAIT):  # Grillo is already closing: no surprise restart
            return
        try:
            self.relaunch()
        except Exception:
            log.exception("Restart failed")
            self.say(_("I could not restart Grillo. Close it and open it again yourself."))

    # --- every day --------------------------------------------------------------------------------------

    def loop(self) -> None:
        """The check thread: at the end of the update trial and then every day."""
        self._forget_old_installers()
        self._check_mac_install()
        if self.stopped.wait(SUCCESS_AFTER):
            return
        self._check_mac_install()  # the script that opened this Grillo may still have been ending
        if aggiorna.on_trial(self.root):  # it has just updated: has it run well for two minutes?
            if self.healthy():
                aggiorna.mark_succeeded(self.root)
            else:
                self.fail()  # if it restarts, Grillo is closing; if it cannot go back, a newer version may be the way out
        if self.stopped.wait(max(0.0, FIRST_CHECK - SUCCESS_AFTER)):
            return
        while True:
            try:
                self.check_and_announce()
            except Exception:
                log.exception("Update check")
            if self.stopped.wait(EVERY):
                return

    def check_and_announce(self) -> None:
        mode = self.mode()
        if mode == "off":
            return
        if self._opened is not None and self._opened.poll() is None and self._mac_marker.exists():
            return  # a Mac's install is under way: the version to offer is the one it is installing
        r = self._check()
        key = r if isinstance(r, str) else r.version if r else None
        if not key:
            # No new code: the catalog voices that are missing (after an update the code knows them).
            voices = self._missing_voices()
            key = "voci: " + ", ".join(v["nome"] for v in voices)
            if voices and key not in self._annunciate:
                self._annunciate.add(key)
                which = download_voices.names(voices)
                phrase = ngettext("The voice {names} is available.", "The voices {names} are available.",
                                 len(voices)).format(names=which)
                if mode == "ask":
                    phrase += " " + ngettext("Press Grillo plus U to download it.", "Press Grillo plus U to download them.",
                                            len(voices))
                self.say(phrase)
            return
        if key in self._annunciate:
            return
        self._annunciate.add(key)
        if isinstance(r, str):
            if mode == "ask" and self._installer_of(r):
                self.say(_("Grillo {version} is available. It needs the full installer: press Grillo plus U if you "
                           "want to download it.").format(version=self._installer_of(r).version))
            else:
                self.say(r)
        else:
            phrase = _("Grillo {version} is available.").format(version=r.version)
            if mode == "ask":
                phrase += " " + _("Press Grillo plus U to update.")
            self.say(phrase)

    # --- on request (Grillo plus U key) -------------------------------------------------------------------

    def request(self) -> None:
        if not self._work_lock.acquire(blocking=False):
            percent = self._percent
            self.say(_("I am already working on the update.") if percent is None else
                     _("I am downloading the installer: {percent} percent.").format(percent=percent))
            return
        try:
            self._open_request()
        except aggiorna.ErroreAggiornamento as e:
            log.warning("Update: %s", e)
            self.say(str(e))
        except Exception:
            log.exception("Update failed")
            self.say(_("I could not download the update. Try again later."))
        finally:
            self._work_lock.release()

    def _open_request(self) -> None:
        if self.mode() == "off":
            self.say(_("Updates are off in the Grillo settings."))
            return
        ready = self._task_folder() / "pronto.json" if self._all_users() else aggiorna._cart(self.root) / "pronto.json"
        if ready.exists():  # already downloaded: only the restart remains
            self._restart()
            return
        r = self._check()
        if r is None:
            if aggiorna.last_outcome == "errore":
                self.say(_("I cannot check for updates now. Try again later."))
            elif not self._download_voices():
                self.say(_("Grillo is already up to date, version {version}.").format(version=self._version()))
            return
        if isinstance(r, str):
            installer = self._installer_of(r)
            if installer:
                self._full_installer(installer)
            else:
                self.say(r)
            return
        self.say(_("Downloading Grillo {version}.").format(version=r.version))
        if self._all_users():
            folder = self._task_folder()
            shutil.rmtree(folder, ignore_errors=True)
            aggiorna.download(r, folder, self.source)
            aggiorna.check_zip(folder / f"grillo-{r.version}.zip")
            (folder / f"grillo-{r.version}.json").write_bytes(r.manifest)
            (folder / f"grillo-{r.version}.json.sig").write_bytes(r.signature)
            aggiorna._write(folder / "pronto.json", {"versione": r.version})
        else:
            z = aggiorna.download(r, aggiorna._cart(self.root) / "scarico", self.source)
            aggiorna.prepare(z, r, self.root)
        self.say(_("Update ready. {notes}").format(notes=r.note).strip())
        self._restart()

    # --- the full installer, when the code alone is not enough ---------------------------------------------

    def _installer_of(self, r: str) -> "aggiorna.Installer | aggiorna.MacPackage | None":
        whole = getattr(r, "installer", None) or getattr(r, "mac_package", None)
        return whole if self.open_installer and self.may_install() else None

    def _full_installer(self, i: "aggiorna.Installer | aggiorna.MacPackage") -> None:
        """Nothing is downloaded without a yes: the first Grillo plus U says the size, a second one downloads, and when
        the installer is ready another one opens it. i is the Windows installer or the Mac's package."""
        mac = isinstance(i, aggiorna.MacPackage)
        if mac:
            folder, where, ready, download = (self.mac_folder, aggiorna.mac_package_path, aggiorna.mac_package_ready,
                                              aggiorna.download_mac_package)
        else:
            folder, where, ready, download = (self.installer_folder, aggiorna.installer_path, aggiorna.installer_ready,
                                              aggiorna.download_installer)
        if self._opened is not None and self._opened.poll() is None:
            self.say(_("The installer is already open."))
            return
        if where(i, folder).exists():  # the check reads hundreds of MB or more: not in silence
            self.say(_("I am checking the installer."))
        if ready(i, folder):
            if self.busy():
                self.say(_("The assistant is working: try again in a moment."))
                return
            if mac:
                self._install_mac(i)
                return
            self.say(_("I am opening the installer of Grillo {version}. It speaks by itself.").format(
                version=i.version))
            if self.stopped.wait(RESTART_WAIT):
                return
            if self.busy():  # during the seconds of the sentence the user started working again
                self.say(_("The assistant is working: try again in a moment."))
                return
            try:
                self._opened = self.open_installer(aggiorna.installer_path(i, self.installer_folder))
            except Exception:
                log.exception("The installer did not open")
                self.say(_("I could not open the installer."))
            return
        version, until = self._offered
        if version != i.version or time.monotonic() > until:
            self.say(_("Grillo {version} needs the full installer, about {mb} megabytes. To download it, press Grillo "
                       "plus U again within two minutes.").format(version=i.version, mb=round(i.size / 1e6)))
            self._offered = (i.version, time.monotonic() + CONSENT)
            return
        self._offered = ("", 0.0)
        self.say(_("I am downloading the installer. You can keep working: I will tell you when it is ready."))
        said = 0

        def progress(part: float) -> None:
            nonlocal said
            self._percent = int(part * 100)
            if self._percent // 25 > said and self._percent < 100:
                said = self._percent // 25
                self.say(_("Installer: {percent} percent.").format(percent=said * 25))

        self._percent = 0
        try:
            path = download(i, folder, self.source, progress, self.stopped.is_set)
        finally:
            self._percent = None
        if path:
            self.say(_("The installer of Grillo {version} is ready. Press Grillo plus U to open it.").format(
                version=i.version))

    # --- the Mac's install: the package runs its own script, which closes Grillo and opens it again ------------------

    def _install_mac(self, p: aggiorna.MacPackage) -> None:
        self.say(_("I am preparing the installation."))  # extracting hundreds of MB takes a while
        extracted = aggiorna.extract_mac_package(p, self.mac_folder)
        started = False
        try:
            # From here the assistant starts nothing: the script closes Grillo only after it has copied and checked
            # the package, and a task begun meanwhile would be cut off.
            self.hold_assistant(True)
            if self.busy():
                self.say(_("The assistant is working: try again in a moment."))
                return
            self.say(_("I am installing Grillo {version}: Grillo closes and opens again by itself.").format(
                version=p.version))
            if self.stopped.wait(RESTART_WAIT):  # the sentence is heard before the script closes Grillo
                return
            if self.busy():
                self.say(_("The assistant is working: try again in a moment."))
                return
            try:
                aggiorna._write(self._mac_marker, {"versione": p.version})
                self._opened = self.open_installer(extracted)
                started = True
            except Exception:
                log.exception("The install script did not start")
                self._mac_marker.unlink(missing_ok=True)
                self.say(_("I could not open the installer."))
                return
            threading.Thread(target=self._watch_install, args=(self._opened, p.version), name="installazione",
                             daemon=True).start()
        finally:
            if not started:  # hundreds of MB: extracted again next time
                self.hold_assistant(False)
                shutil.rmtree(extracted, ignore_errors=True)

    def _watch_install(self, process, version: str) -> None:
        """The script ends while this Grillo still runs: it failed before closing it, or Grillo did not close."""
        try:
            code = process.wait()
            if self.stopped.is_set():  # the script is closing this Grillo: the next start says how it went
                return
            log.info("The install script ended with code %s", code)
            with self._work_lock:  # not while a Grillo plus U is at work on these files
                if self._opened is not process:  # another install has started meanwhile: they are its files
                    return
                self.hold_assistant(False)
                shutil.rmtree(self.mac_folder / "extracted", ignore_errors=True)
                if code:
                    self._say_install_failed(version)
        except Exception:
            log.exception("The install script cannot be followed")

    def _say_install_failed(self, version: str) -> None:
        self._mac_marker.unlink(missing_ok=True)  # said once
        self.say(_("I could not install Grillo {version}. Press Grillo plus U to try again, or run the install "
                   "command again.").format(version=version))

    def _check_mac_install(self) -> None:
        # A Grillo plus U at work may be extracting or starting an install: its files are not to be removed, nor is
        # it to be called failed. It says by itself how it goes.
        if not self._work_lock.acquire(blocking=False):
            return
        try:
            self._after_mac_install()
        except Exception:
            log.exception("The outcome of the install cannot be checked")
        finally:
            self._work_lock.release()

    def _after_mac_install(self) -> None:
        """At the start: how an install went that closed the Grillo before this one, and the files it leaves."""
        if not app_install.is_app(self.root) or app_install.installing(self.root):
            return  # while the script runs its files are in use; a later start looks again
        if self._opened is not None and self._opened.poll() is None:
            return
        shutil.rmtree(self.mac_folder / "extracted", ignore_errors=True)
        now = aggiorna.numbers(self._version())
        for f in self.mac_folder.glob("Grillo-mac-*"):
            number = f.name.removesuffix(".parte").removesuffix(".tar.gz").rsplit("-", 1)[-1]
            try:
                if aggiorna.numbers(number) <= now:
                    f.unlink()
            except (aggiorna.ErroreAggiornamento, OSError) as e:
                log.info("Old package not removed: %s", e)
        info = aggiorna._read(self._mac_marker, None)
        if not isinstance(info, dict):
            return
        version = str(info.get("versione", ""))
        if aggiorna.numbers(version) <= now:
            self._mac_marker.unlink(missing_ok=True)
        else:
            self._say_install_failed(version)

    def _forget_old_installers(self) -> None:
        """The installers of this version or of an earlier one are no longer needed."""
        try:
            now = aggiorna.numbers(self._version())
            for f in self.installer_folder.glob("Grillo-Setup-*"):
                number = f.name.removeprefix("Grillo-Setup-").removesuffix(".parte").removesuffix(".exe")
                if aggiorna.numbers(number) <= now:
                    f.unlink()
        except Exception as e:  # one still running, an odd name: next time
            log.info("Old installers not removed: %s", e)

    def _download_voices(self) -> bool:
        """The catalog voices that are missing. False if none is missing."""
        voices = self._missing_voices()
        if not voices:
            return False
        which = download_voices.names(voices)
        self.say(ngettext("Grillo is up to date. I am downloading the voice {names}, about {mb} megabytes.",
                           "Grillo is up to date. I am downloading the voices {names}, about {mb} megabytes.",
                           len(voices)).format(names=which, mb=download_voices.megabyte(voices)))
        try:
            download_voices.download_all(voices, self.voices_folder, stopped=self.stopped.is_set,
                                       **({"open_": self.open_item} if self.open_item else {}))
        except download_voices.VoiceError as e:
            log.warning("Voices: %s", e)
            self.say(str(e))
            return True
        self.say(ngettext("Voice ready: {names}. You choose it in the settings, under Reader voice or Assistant voice.",
                           "Voices ready: {names}. You choose them in the settings, under Reader voice or Assistant voice.",
                           len(voices)).format(names=which))
        return True

    def _restart(self) -> None:
        if self.busy():
            if self._all_users():  # nothing applies at the next start: only the task, when asked
                self.say(_("The update is ready. When the assistant has finished, press Grillo plus U again."))
            else:
                self.say(_("The update is ready. When the assistant has finished, press Grillo plus U again, or it will apply at the next start."))
            return
        self.say(_("I am restarting to update, I will be back in a few seconds."))
        if self.stopped.wait(RESTART_WAIT):  # Grillo is already closing: no surprise restart
            return
        if self.busy():  # during the seconds of the sentence the user started working again
            if self._all_users():
                self.say(_("The assistant is working again: press Grillo plus U again to apply the update."))
            else:
                self.say(_("The assistant is working again: I will apply the update at the next start, or press Grillo plus U again."))
            return
        if self._all_users():
            self._apply_with_task()
            return
        try:
            self.relaunch()
        except Exception:
            log.exception("Restart failed")
            self.say(_("I could not restart Grillo. Close it and open it again yourself."))

    def _apply_with_task(self) -> None:
        """All-users install: the system task checks the files again and swaps the folders, then Grillo restarts."""
        folder = self._task_folder()
        version = str(aggiorna._read(folder / "pronto.json", {}).get("versione", ""))
        files = [folder / f"grillo-{version}{ext}" for ext in (".zip", ".json", ".json.sig")]
        if not version or not all(f.is_file() for f in files):  # a download left half-way: start again next time
            shutil.rmtree(folder, ignore_errors=True)
            self.say(_("I could not download the update. Try again later."))
            return
        outcome = system_task.request({"azione": "applica", "versione": version}, files, root=self.root)
        if outcome.get("esito") in ("applicato", "rifiutato"):  # done, or never to be tried again
            shutil.rmtree(folder, ignore_errors=True)
        if outcome.get("esito") == "applicato":
            self._relaunch_after(outcome)
        else:
            self.say(system_task.text(outcome))
