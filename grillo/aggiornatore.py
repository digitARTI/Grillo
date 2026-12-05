# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Chi decide quando controllare, che cosa dire e quando riavviare (progetto: docs/aggiornamenti.md).

Il lavoro vero lo fa aggiorna.py. Qui ci sono le regole che toccano l'utente: nessuna richiesta di rete se
gli aggiornamenti sono spenti; l'annuncio una volta sola; mai un riavvio mentre l'assistente lavora o c'è
una conferma in attesa; sempre una frase detta prima di riavviare, perché chi non vede resterebbe senza voce.
Le voci Piper del catalogo che mancano sul PC (scarica_voci.py) seguono le stesse regole: si annunciano una
volta, si scaricano solo con Grillo più U, mai con gli aggiornamenti spenti.
Non importa niente di Windows né del supervisore: tutto arriva dal costruttore, così si prova su qualsiasi PC.
"""

import logging
import threading
from pathlib import Path
from typing import Callable

from . import aggiorna, scarica_voci
from .i18n import _, ngettext
from .impostazioni import leggi

log = logging.getLogger("grillo.aggiornatore")

PRIMO_CONTROLLO = 60.0        # secondi dall'avvio: prima si lascia partire tutto
OGNI = 24 * 3600.0
PROVA_RIUSCITA = 120.0        # secondi di funzionamento senza rinunce prima di dire «l'aggiornamento è riuscito»
ATTESA_RIAVVIO = 4.0          # il tempo di sentire «mi riavvio» prima che la voce si chiuda


class Aggiornatore:
    def __init__(self, dici: Callable[[str], None], occupato: Callable[[], bool], rilancia: Callable[[], None],
                 fermo: threading.Event, sano: Callable[[], bool], radice: Path,
                 fonte: aggiorna.Fonte = aggiorna.FONTE, chiavi: tuple[str, ...] | None = None,
                 versione: str | None = None, base: int | None = None, modo: Callable[[], str] | None = None,
                 cartella_voci: Path | None = None, apri_voce=None):
        self.dici, self.occupato, self.rilancia, self.fermo, self.sano, self.radice = dici, occupato, rilancia, fermo, sano, radice
        self.fonte, self.chiavi, self.versione, self.base = fonte, chiavi, versione, base
        self.modo = modo or (lambda: leggi("aggiornamenti.modo"))
        self.cartella_voci, self.apri_voce = cartella_voci, apri_voce
        self._annunciate: set[str] = set()
        self._lavora = threading.Lock()

    def _versione(self) -> str:
        return self.versione or aggiorna._versione_attuale()[0]

    def _controlla(self):
        return aggiorna.controlla(self.fonte, self.chiavi, self.base, self.versione)

    def _voci_mancanti(self) -> list[dict]:
        try:
            return scarica_voci.mancanti(self.cartella_voci)
        except Exception:
            log.exception("Controllo delle voci")
            return []

    def fallisci(self) -> None:
        """La versione appena installata non funziona: al riavvio torna quella di prima."""
        try:
            if not aggiorna.segna_fallita(self.radice):
                return
            self.dici(_("The update does not work: I am going back to the previous version. I am restarting."))
            self._riavvio_dopo_la_frase()
        except Exception:
            log.exception("Ritorno alla versione precedente non riuscito")

    def indietro(self) -> None:
        """Dal menu di Grillo: la versione precedente, se c'è."""
        if self.occupato():
            self.dici(_("The assistant is working: try again in a moment."))
            return
        if not aggiorna.chiedi_ritorno(self.radice):
            self.dici(_("There is no previous version to go back to."))
            return
        self.dici(_("I am going back to the previous version. I am restarting, I will be back in a few seconds."))
        self._riavvio_dopo_la_frase()

    def _riavvio_dopo_la_frase(self) -> None:
        if self.fermo.wait(ATTESA_RIAVVIO):  # Grillo si sta già chiudendo: niente riavvio a sorpresa
            return
        try:
            self.rilancia()
        except Exception:
            log.exception("Riavvio non riuscito")
            self.dici(_("I could not restart Grillo. Close it and open it again yourself."))

    # --- ogni giorno --------------------------------------------------------------------------------------

    def ciclo(self) -> None:
        """Il thread del controllo: alla fine della prova dell'aggiornamento e poi ogni giorno."""
        if self.fermo.wait(PROVA_RIUSCITA):
            return
        if aggiorna.in_prova(self.radice):  # si è appena aggiornato: ha girato bene per due minuti?
            if self.sano():
                aggiorna.segna_riuscito(self.radice)
            else:
                self.fallisci()
                return
        if self.fermo.wait(max(0.0, PRIMO_CONTROLLO - PROVA_RIUSCITA)):
            return
        while True:
            try:
                self.controlla_e_annuncia()
            except Exception:
                log.exception("Controllo degli aggiornamenti")
            if self.fermo.wait(OGNI):
                return

    def controlla_e_annuncia(self) -> None:
        modo = self.modo()
        if modo == "spento":
            return
        r = self._controlla()
        chiave = r if isinstance(r, str) else r.versione if r else None
        if not chiave:
            # Niente codice nuovo: le voci del catalogo che mancano (dopo un aggiornamento il codice le conosce).
            voci = self._voci_mancanti()
            chiave = "voci: " + ", ".join(v["nome"] for v in voci)
            if voci and chiave not in self._annunciate:
                self._annunciate.add(chiave)
                quali = scarica_voci.nomi(voci)
                frase = ngettext("The voice {names} is available.", "The voices {names} are available.",
                                 len(voci)).format(names=quali)
                if modo == "chiedi":
                    frase += " " + ngettext("Press Grillo plus U to download it.", "Press Grillo plus U to download them.",
                                            len(voci))
                self.dici(frase)
            return
        if chiave in self._annunciate:
            return
        self._annunciate.add(chiave)
        if isinstance(r, str):
            self.dici(r)
        else:
            frase = _("Grillo {version} is available.").format(version=r.versione)
            if modo == "chiedi":
                frase += " " + _("Press Grillo plus U to update.")
            self.dici(frase)

    # --- a richiesta (tasto Grillo più U) -------------------------------------------------------------------

    def richiesta(self) -> None:
        if not self._lavora.acquire(blocking=False):
            self.dici(_("I am already working on the update."))
            return
        try:
            self._richiesta()
        except aggiorna.ErroreAggiornamento as e:
            log.warning("Aggiornamento: %s", e)
            self.dici(str(e))
        except Exception:
            log.exception("Aggiornamento non riuscito")
            self.dici(_("I could not download the update. Try again later."))
        finally:
            self._lavora.release()

    def _richiesta(self) -> None:
        if self.modo() == "spento":
            self.dici(_("Updates are off in the Grillo settings."))
            return
        if (aggiorna._cart(self.radice) / "pronto.json").exists():  # già scaricato: si tratta solo di riavviare
            self._riavvia()
            return
        r = self._controlla()
        if r is None:
            if aggiorna.ultimo_esito == "errore":
                self.dici(_("I cannot check for updates now. Try again later."))
            elif not self._scarica_voci():
                self.dici(_("Grillo is already up to date, version {version}.").format(version=self._versione()))
            return
        if isinstance(r, str):
            self.dici(r)
            return
        self.dici(_("Downloading Grillo {version}.").format(version=r.versione))
        z = aggiorna.scarica(r, aggiorna._cart(self.radice) / "scarico", self.fonte)
        aggiorna.prepara(z, r, self.radice)
        self.dici(_("Update ready. {notes}").format(notes=r.note).strip())
        self._riavvia()

    def _scarica_voci(self) -> bool:
        """Le voci del catalogo che mancano. False se non ne manca nessuna."""
        voci = self._voci_mancanti()
        if not voci:
            return False
        quali = scarica_voci.nomi(voci)
        self.dici(ngettext("Grillo is up to date. I am downloading the voice {names}, about {mb} megabytes.",
                           "Grillo is up to date. I am downloading the voices {names}, about {mb} megabytes.",
                           len(voci)).format(names=quali, mb=scarica_voci.megabyte(voci)))
        try:
            scarica_voci.scarica_tutte(voci, self.cartella_voci, fermo=self.fermo.is_set,
                                       **({"apri": self.apri_voce} if self.apri_voce else {}))
        except scarica_voci.ErroreVoce as e:
            log.warning("Voci: %s", e)
            self.dici(str(e))
            return True
        self.dici(ngettext("Voice ready: {names}. You choose it in the settings, under Reader voice or Assistant voice.",
                           "Voices ready: {names}. You choose them in the settings, under Reader voice or Assistant voice.",
                           len(voci)).format(names=quali))
        return True

    def _riavvia(self) -> None:
        if self.occupato():
            self.dici(_("The update is ready. When the assistant has finished, press Grillo plus U again, or it will apply at the next start."))
            return
        self.dici(_("I am restarting to update, I will be back in a few seconds."))
        if self.fermo.wait(ATTESA_RIAVVIO):  # Grillo si sta già chiudendo: niente riavvio a sorpresa
            return
        if self.occupato():  # nei secondi della frase l'utente ha ricominciato a lavorare
            self.dici(_("The assistant is working again: I will apply the update at the next start, or press Grillo plus U again."))
            return
        try:
            self.rilancia()
        except Exception:
            log.exception("Riavvio non riuscito")
            self.dici(_("I could not restart Grillo. Close it and open it again yourself."))
