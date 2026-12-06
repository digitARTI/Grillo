# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il nucleo di Grillo: il lettore di schermo dentro Grillo intero (python -m grillo --nucleo).

È il lettore di reader.py, più il canale verso gli altri processi:
- è l'unica voce di Grillo: le risposte dell'assistente arrivano qui come audio (Kokoro) o come
  testo, e suonano dopo la lettura (parlato.Voce);
- chiede a voce le conferme delle azioni rischiose e aspetta S o N;
- manda all'assistente Grillo+V (parla), Grillo+G (domanda scritta), Grillo+H (ripeti), Grillo+Esc;
- risponde all'assistente con quello che sa già dello schermo (reader_context);
- applica subito le impostazioni che lo permettono (velocità, volume, eco, tasto Grillo, dizionario).

Niente Qt qui: una finestra nel processo che legge lo schermo blocca UI Automation.
"""

import logging

import numpy as np

from .channel import Link
from .settings import read

log = logging.getLogger("grillo.core")

EXIT_WITHIN = 1.0  # secondi che il thread del lettore ha per prendere «esci» (il supervisore ne dà 3 in tutto)


class Core:
    def __init__(self, reader):
        self.l = reader
        self.col = Link("nucleo", self._message, on_closed=self._orphan)
        reader.channel = self.col
        reader.voice.on_spoken = lambda n, outcome: self.col.send({"t": "detto", "a": "assistente", "id": n,
                                                                 "esito": outcome})

    def ready_flag(self) -> None:
        """Voce e tastiera pronte: il supervisore può avviare l'assistente (che carica i suoi modelli e
        prima toglierebbe il processore al lettore che si prepara)."""
        self.col.send({"t": "pronto", "a": "supervisore"})

    def _message(self, msg: dict, data: bytes) -> None:
        t, voice = msg.get("t"), self.l.voice
        if t == "parla":
            if msg.get("col_focus"):  # lo dice il lettore insieme al focus che sta per arrivare
                self.l._q.put(("canale", {"t": "parla_col_focus", "testo": msg.get("testo", "")}))
            elif msg.get("canale") == "assistente":
                voice.say_assistant(msg.get("testo", ""), msg["id"])
            else:  # avvisi: in coda, senza tagliare quello che si sta ascoltando
                voice.say(msg.get("testo", ""), interrupt=False, raw=bool(msg.get("grezzo")))
        elif t == "braille_assistente":   # il testo della risposta, per la barra braille
            self.l._q.put(("risposta_assistente", msg.get("testo", "")))
        elif t == "parla_audio":
            voice.play_assistant(msg["id"], np.frombuffer(data, np.int16), int(msg["hz"]))
        elif t == "taci_assistente":
            voice.silence_assistant()
        elif t == "suono":
            if read("general.sounds"):
                voice.sound(msg.get("nome", ""))
        elif t in ("conferma", "conferma_chiusa", "contesto?", "comando"):
            self.l._q.put(("canale", msg))  # toccano tasti e schermo: nel thread del lettore
        elif t == "pid":
            pid = msg.get("pid") or {}
            self.l.assistant_alive = "assistente" in pid
            self.l.ui_alive = "interfaccia" in pid
        elif t == "impostazioni_cambiate":
            # Toccano lo stato del lettore (eco, tasti, dizionario): nel suo thread, come tutto il resto.
            self.l._q.put(("impostazioni_cambiate", set(msg.get("chiavi") or [])))
        elif t == "esci":
            self._exit()

    def _exit(self) -> None:
        """Chiude il lettore dal suo thread. Se quel thread è fermo su un'applicazione che non risponde,
        dopo ESCI_ENTRO secondi lo chiude da qui: chiudersi conta più dell'ordine."""
        self.l._q.put(("esci",))
        if not self.l.closing.wait(EXIT_WITHIN):
            log.warning("The reader thread is not responding: closing from here")
            self.l.close(from_outside=True)

    def _orphan(self) -> None:
        """Il supervisore non c'è più: senza di lui nessuno riavvia niente, e un Grillo nuovo avvierebbe
        un secondo lettore. Meglio chiudersi."""
        log.warning("The supervisor went down: closing the reader")
        self._exit()
