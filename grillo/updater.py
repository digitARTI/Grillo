# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Chi decide quando controllare, che cosa dire e quando riavviare (progetto: docs/aggiornamenti.md).

Il lavoro vero lo fa aggiorna.py. Qui ci sono le regole che toccano l'utente: nessuna richiesta di rete se
gli aggiornamenti sono spenti; l'annuncio una volta sola; mai un riavvio mentre l'assistente lavora o c'è
una conferma in attesa; sempre una frase detta prima di riavviare, perché chi non vede resterebbe senza voce.
Le voci Piper del catalogo che mancano sul PC (download_voices.py) seguono le stesse regole: si annunciano una
volta, si scaricano solo con Grillo più U, mai con gli aggiornamenti spenti.
Non importa niente di Windows né del supervisore: tutto arriva dal costruttore, così si prova su qualsiasi PC.
"""

import logging
import threading
from pathlib import Path
from typing import Callable

from . import aggiorna, download_voices
from .i18n import _, ngettext
from .settings import read

log = logging.getLogger("grillo.updater")

FIRST_CHECK = 60.0        # secondi dall'avvio: prima si lascia partire tutto
EVERY = 24 * 3600.0
SUCCESS_AFTER = 120.0        # secondi di funzionamento senza rinunce prima di dire «l'aggiornamento è riuscito»
RESTART_WAIT = 4.0          # il tempo di sentire «mi riavvio» prima che la voce si chiuda


class Updater:
    def __init__(self, say: Callable[[str], None], busy: Callable[[], bool], relaunch: Callable[[], None],
                 stopped: threading.Event, healthy: Callable[[], bool], root: Path,
                 source: aggiorna.Source = aggiorna.SOURCE, keys: tuple[str, ...] | None = None,
                 version: str | None = None, base: int | None = None, mode: Callable[[], str] | None = None,
                 voices_folder: Path | None = None, open_item=None):
        self.say, self.busy, self.relaunch, self.stopped, self.healthy, self.root = say, busy, relaunch, stopped, healthy, root
        self.source, self.keys, self.version, self.base = source, keys, version, base
        self.mode = mode or (lambda: read("aggiornamenti.modo"))
        self.voices_folder, self.open_item = voices_folder, open_item
        self._annunciate: set[str] = set()
        self._work_lock = threading.Lock()

    def _version(self) -> str:
        return self.version or aggiorna._current_version()[0]

    def _check(self):
        return aggiorna.check(self.source, self.keys, self.base, self.version)

    def _missing_voices(self) -> list[dict]:
        try:
            return download_voices.missing_ones(self.voices_folder)
        except Exception:
            log.exception("Controllo delle voci")
            return []

    def fail(self) -> None:
        """La versione appena installata non funziona: al riavvio torna quella di prima."""
        try:
            if not aggiorna.mark_failed(self.root):
                return
            self.say(_("The update does not work: I am going back to the previous version. I am restarting."))
            self._restart_after_phrase()
        except Exception:
            log.exception("Ritorno alla versione precedente non riuscito")

    def back(self) -> None:
        """Dal menu di Grillo: la versione precedente, se c'è."""
        if self.busy():
            self.say(_("The assistant is working: try again in a moment."))
            return
        if not aggiorna.ask_rollback(self.root):
            self.say(_("There is no previous version to go back to."))
            return
        self.say(_("I am going back to the previous version. I am restarting, I will be back in a few seconds."))
        self._restart_after_phrase()

    def _restart_after_phrase(self) -> None:
        if self.stopped.wait(RESTART_WAIT):  # Grillo si sta già chiudendo: niente riavvio a sorpresa
            return
        try:
            self.relaunch()
        except Exception:
            log.exception("Riavvio non riuscito")
            self.say(_("I could not restart Grillo. Close it and open it again yourself."))

    # --- ogni giorno --------------------------------------------------------------------------------------

    def loop(self) -> None:
        """Il thread del controllo: alla fine della prova dell'aggiornamento e poi ogni giorno."""
        if self.stopped.wait(SUCCESS_AFTER):
            return
        if aggiorna.on_trial(self.root):  # si è appena aggiornato: ha girato bene per due minuti?
            if self.healthy():
                aggiorna.mark_succeeded(self.root)
            else:
                self.fail()
                return
        if self.stopped.wait(max(0.0, FIRST_CHECK - SUCCESS_AFTER)):
            return
        while True:
            try:
                self.check_and_announce()
            except Exception:
                log.exception("Controllo degli aggiornamenti")
            if self.stopped.wait(EVERY):
                return

    def check_and_announce(self) -> None:
        mode = self.mode()
        if mode == "spento":
            return
        r = self._check()
        key = r if isinstance(r, str) else r.version if r else None
        if not key:
            # Niente codice nuovo: le voci del catalogo che mancano (dopo un aggiornamento il codice le conosce).
            voices = self._missing_voices()
            key = "voci: " + ", ".join(v["nome"] for v in voices)
            if voices and key not in self._annunciate:
                self._annunciate.add(key)
                which = download_voices.names(voices)
                phrase = ngettext("The voice {names} is available.", "The voices {names} are available.",
                                 len(voices)).format(names=which)
                if mode == "chiedi":
                    phrase += " " + ngettext("Press Grillo plus U to download it.", "Press Grillo plus U to download them.",
                                            len(voices))
                self.say(phrase)
            return
        if key in self._annunciate:
            return
        self._annunciate.add(key)
        if isinstance(r, str):
            self.say(r)
        else:
            phrase = _("Grillo {version} is available.").format(version=r.version)
            if mode == "chiedi":
                phrase += " " + _("Press Grillo plus U to update.")
            self.say(phrase)

    # --- a richiesta (tasto Grillo più U) -------------------------------------------------------------------

    def request(self) -> None:
        if not self._work_lock.acquire(blocking=False):
            self.say(_("I am already working on the update."))
            return
        try:
            self._open_request()
        except aggiorna.ErroreAggiornamento as e:
            log.warning("Aggiornamento: %s", e)
            self.say(str(e))
        except Exception:
            log.exception("Aggiornamento non riuscito")
            self.say(_("I could not download the update. Try again later."))
        finally:
            self._work_lock.release()

    def _open_request(self) -> None:
        if self.mode() == "spento":
            self.say(_("Updates are off in the Grillo settings."))
            return
        if (aggiorna._cart(self.root) / "pronto.json").exists():  # già scaricato: si tratta solo di riavviare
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
            self.say(r)
            return
        self.say(_("Downloading Grillo {version}.").format(version=r.version))
        z = aggiorna.download(r, aggiorna._cart(self.root) / "scarico", self.source)
        aggiorna.prepare(z, r, self.root)
        self.say(_("Update ready. {notes}").format(notes=r.note).strip())
        self._restart()

    def _download_voices(self) -> bool:
        """Le voci del catalogo che mancano. False se non ne manca nessuna."""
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
            log.warning("Voci: %s", e)
            self.say(str(e))
            return True
        self.say(ngettext("Voice ready: {names}. You choose it in the settings, under Reader voice or Assistant voice.",
                           "Voices ready: {names}. You choose them in the settings, under Reader voice or Assistant voice.",
                           len(voices)).format(names=which))
        return True

    def _restart(self) -> None:
        if self.busy():
            self.say(_("The update is ready. When the assistant has finished, press Grillo plus U again, or it will apply at the next start."))
            return
        self.say(_("I am restarting to update, I will be back in a few seconds."))
        if self.stopped.wait(RESTART_WAIT):  # Grillo si sta già chiudendo: niente riavvio a sorpresa
            return
        if self.busy():  # nei secondi della frase l'utente ha ricominciato a lavorare
            self.say(_("The assistant is working again: I will apply the update at the next start, or press Grillo plus U again."))
            return
        try:
            self.relaunch()
        except Exception:
            log.exception("Riavvio non riuscito")
            self.say(_("I could not restart Grillo. Close it and open it again yourself."))
