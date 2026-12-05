# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il nucleo di Grillo: il lettore di schermo dentro Grillo intero (python -m grillo --nucleo).

È il lettore di lettore.py, più il canale verso gli altri processi:
- è l'unica voce di Grillo: le risposte dell'assistente arrivano qui come audio (Kokoro) o come
  testo, e suonano dopo la lettura (parlato.Voce);
- chiede a voce le conferme delle azioni rischiose e aspetta S o N;
- manda all'assistente Grillo+V (parla), Grillo+G (domanda scritta), Grillo+H (ripeti), Grillo+Esc;
- risponde all'assistente con quello che sa già dello schermo (contesto_lettore);
- applica subito le impostazioni che lo permettono (velocità, volume, eco, tasto Grillo, dizionario).

Niente Qt qui: una finestra nel processo che legge lo schermo blocca UI Automation.
"""

import logging

import numpy as np

from . import impostazioni, web
from .canale import Collegamento
from .impostazioni import leggi

log = logging.getLogger("grillo.nucleo")


class Nucleo:
    def __init__(self, lettore):
        self.l = lettore
        self.col = Collegamento("nucleo", self._messaggio, su_chiuso=self._orfano)
        lettore.canale = self.col
        lettore.voce.su_detto = lambda n, esito: self.col.invia({"t": "detto", "a": "assistente", "id": n,
                                                                 "esito": esito})

    def pronto(self) -> None:
        """Voce e tastiera pronte: il supervisore può avviare l'assistente (che carica i suoi modelli e
        prima toglierebbe il processore al lettore che si prepara)."""
        self.col.invia({"t": "pronto", "a": "supervisore"})

    def _messaggio(self, msg: dict, dati: bytes) -> None:
        t, voce = msg.get("t"), self.l.voce
        if t == "parla":
            if msg.get("col_focus"):  # lo dice il lettore insieme al focus che sta per arrivare
                self.l._q.put(("canale", {"t": "parla_col_focus", "testo": msg.get("testo", "")}))
            elif msg.get("canale") == "assistente":
                voce.di_assistente(msg.get("testo", ""), msg["id"])
            else:  # avvisi: in coda, senza tagliare quello che si sta ascoltando
                voce.di(msg.get("testo", ""), interrompi=False, grezzo=bool(msg.get("grezzo")))
        elif t == "braille_assistente":   # il testo della risposta, per la barra braille
            self.l._q.put(("risposta_assistente", msg.get("testo", "")))
        elif t == "parla_audio":
            voce.suona_assistente(msg["id"], np.frombuffer(dati, np.int16), int(msg["hz"]))
        elif t == "taci_assistente":
            voce.taci_assistente()
        elif t == "suono":
            if leggi("generale.suoni"):
                voce.suono(msg.get("nome", ""))
        elif t in ("conferma", "conferma_chiusa", "contesto?", "comando"):
            self.l._q.put(("canale", msg))  # toccano tasti e schermo: nel thread del lettore
        elif t == "pid":
            pid = msg.get("pid") or {}
            self.l.assistente_vivo = "assistente" in pid
            self.l.interfaccia_viva = "interfaccia" in pid
        elif t == "impostazioni_cambiate":
            self._impostazioni(set(msg.get("chiavi") or []))
        elif t == "esci":
            self.l.chiudi(da_fuori=True)

    def _impostazioni(self, chiavi: set[str]) -> None:
        impostazioni.IMPOSTAZIONI.ricarica()
        voce, l = self.l.voce, self.l
        for chiave in ("lettore.velocita", "lettore.volume", "tastiera.eco_caratteri", "tastiera.eco_parole"):
            if chiave in chiavi:
                l.applica_impostazione(chiave, leggi(chiave))
        if "tastiera.tasto_grillo" in chiavi:
            l.tasti.cambia_tasto(leggi("tastiera.tasto_grillo"))
        if "web.rileggi_dopo" in chiavi:
            web.VECCHIO = leggi("web.rileggi_dopo")
        if chiavi & {"dizionario", "lettore.parole_inglesi"} and voce.pronuncia is not None:
            voce.pronuncia.carica()
        if "tasti" in chiavi:
            from . import comandi

            l.comandi = comandi.attivi()
        if any(k.startswith("braille.") for k in chiavi):
            l._q.put(("braille_impostazioni", {k for k in chiavi if k.startswith("braille.")}))
        if "etichette" in chiavi:
            from .etichette import ETICHETTE

            ETICHETTE.carica()
        log.info("Impostazioni applicate: %s", ", ".join(sorted(chiavi)) or "-")

    def _orfano(self) -> None:
        """Il supervisore non c'è più: senza di lui nessuno riavvia niente, e un Grillo nuovo avvierebbe
        un secondo lettore. Meglio chiudersi."""
        log.warning("Il supervisore è caduto: chiudo il lettore")
        self.l.chiudi(da_fuori=True)
