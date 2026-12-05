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
            self.dici("L'aggiornamento non funziona: torno alla versione precedente. Mi riavvio.")
            self._riavvio_dopo_la_frase()
        except Exception:
            log.exception("Ritorno alla versione precedente non riuscito")

    def indietro(self) -> None:
        """Dal menu di Grillo: la versione precedente, se c'è."""
        if self.occupato():
            self.dici("L'assistente sta lavorando: riprova tra poco.")
            return
        if not aggiorna.chiedi_ritorno(self.radice):
            self.dici("Non c'è una versione precedente a cui tornare.")
            return
        self.dici("Torno alla versione precedente. Mi riavvio, torno tra pochi secondi.")
        self._riavvio_dopo_la_frase()

    def _riavvio_dopo_la_frase(self) -> None:
        if self.fermo.wait(ATTESA_RIAVVIO):  # Grillo si sta già chiudendo: niente riavvio a sorpresa
            return
        try:
            self.rilancia()
        except Exception:
            log.exception("Riavvio non riuscito")
            self.dici("Non sono riuscito a riavviare Grillo. Chiudilo e riaprilo tu.")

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
                self.dici((f"È disponibile la voce {quali}." if len(voci) == 1 else f"Sono disponibili le voci {quali}.")
                          + (f" Tasto Grillo più U per {'scaricarla' if len(voci) == 1 else 'scaricarle'}."
                             if modo == "chiedi" else ""))
            return
        if chiave in self._annunciate:
            return
        self._annunciate.add(chiave)
        if isinstance(r, str):
            self.dici(r)
        else:
            self.dici(f"È disponibile Grillo {r.versione}." + (" Tasto Grillo più U per aggiornare." if modo == "chiedi" else ""))

    # --- a richiesta (tasto Grillo più U) -------------------------------------------------------------------

    def richiesta(self) -> None:
        if not self._lavora.acquire(blocking=False):
            self.dici("Sto già lavorando all'aggiornamento.")
            return
        try:
            self._richiesta()
        except aggiorna.ErroreAggiornamento as e:
            log.warning("Aggiornamento: %s", e)
            self.dici(str(e))
        except Exception:
            log.exception("Aggiornamento non riuscito")
            self.dici("Non sono riuscito a scaricare l'aggiornamento. Riprova più tardi.")
        finally:
            self._lavora.release()

    def _richiesta(self) -> None:
        if self.modo() == "spento":
            self.dici("Gli aggiornamenti sono spenti nelle impostazioni di Grillo.")
            return
        if (aggiorna._cart(self.radice) / "pronto.json").exists():  # già scaricato: si tratta solo di riavviare
            self._riavvia()
            return
        r = self._controlla()
        if r is None:
            if aggiorna.ultimo_esito == "errore":
                self.dici("Non riesco a controllare gli aggiornamenti adesso. Riprova più tardi.")
            elif not self._scarica_voci():
                self.dici(f"Grillo è già aggiornato, versione {self._versione()}.")
            return
        if isinstance(r, str):
            self.dici(r)
            return
        self.dici(f"Scarico Grillo {r.versione}.")
        z = aggiorna.scarica(r, aggiorna._cart(self.radice) / "scarico", self.fonte)
        aggiorna.prepara(z, r, self.radice)
        self.dici(f"Aggiornamento pronto. {r.note}".strip())
        self._riavvia()

    def _scarica_voci(self) -> bool:
        """Le voci del catalogo che mancano. False se non ne manca nessuna."""
        voci = self._voci_mancanti()
        if not voci:
            return False
        quali = scarica_voci.nomi(voci)
        self.dici(f"Grillo è aggiornato. Scarico {'la voce' if len(voci) == 1 else 'le voci'} {quali}, "
                  f"circa {scarica_voci.megabyte(voci)} megabyte.")
        try:
            scarica_voci.scarica_tutte(voci, self.cartella_voci, fermo=self.fermo.is_set,
                                       **({"apri": self.apri_voce} if self.apri_voce else {}))
        except scarica_voci.ErroreVoce as e:
            log.warning("Voci: %s", e)
            self.dici(str(e))
            return True
        self.dici(f"{'Voce pronta' if len(voci) == 1 else 'Voci pronte'}: {quali}. "
                  f"{'Si sceglie' if len(voci) == 1 else 'Si scelgono'} nelle impostazioni, Voce del lettore o Voce "
                  "dell'assistente.")
        return True

    def _riavvia(self) -> None:
        if self.occupato():
            self.dici("L'aggiornamento è pronto. Quando l'assistente ha finito premi di nuovo tasto Grillo più U, "
                      "oppure si applica al prossimo avvio.")
            return
        self.dici("Mi riavvio per aggiornarmi, torno tra pochi secondi.")
        if self.fermo.wait(ATTESA_RIAVVIO):  # Grillo si sta già chiudendo: niente riavvio a sorpresa
            return
        if self.occupato():  # nei secondi della frase l'utente ha ricominciato a lavorare
            self.dici("L'assistente ha ripreso a lavorare: lo applico al prossimo avvio, o premi di nuovo tasto Grillo più U.")
            return
        try:
            self.rilancia()
        except Exception:
            log.exception("Riavvio non riuscito")
            self.dici("Non sono riuscito a riavviare Grillo. Chiudilo e riaprilo tu.")
