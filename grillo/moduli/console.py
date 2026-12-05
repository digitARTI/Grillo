# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il modulo delle console: la console classica di Windows (conhost) e Windows Terminal.

L'output dei comandi si legge da solo, a righe, in coda a quello che si sta dicendo; con un tetto sugli
output lunghi (oltre SOGLIA righe si dice quante ne restano sopra e poi le ultime ULTIME). Le righe arrivano
a raffica: il raccoglitore le unisce e le dà dopo CALMA secondi di silenzio, o al più dopo ATTESA_MASSIMA
dalla prima (per l'output che non si ferma). Un tasto butta via quelle in attesa.

Qui sopra la parte che non dipende da Windows; il modulo vero è ModuloConsole, più sotto.
Progetto: docs/superpowers/specs/2026-12-05-console-design.md.
"""

import difflib
import logging
import threading
import time

log = logging.getLogger("grillo.console")

SOGLIA = 50            # righe nuove in un colpo oltre le quali si dicono solo le ultime
ULTIME = 20            # quante, in quel caso
CALMA = 0.15           # secondi senza righe nuove dopo i quali si legge
ATTESA_MASSIMA = 1.0   # secondi dalla prima riga dopo i quali si legge comunque


def _pari(a: str, b: str) -> bool:
    """Vero se una riga è l'altra con qualcosa in più o in meno in fondo: si sta scrivendo o cancellando."""
    return a.startswith(b) or b.startswith(a)


def righe_nuove(prima: list[str], dopo: list[str], cursore: int | None = None) -> list[str]:
    """Le righe di `dopo` (lo schermo adesso) che non c'erano in `prima` (la copia di prima, già pulita).

    cursore è l'indice in `dopo` della riga del cursore, cioè del prompt: quello che sta sotto è schermo
    vuoto. Scrivere o cancellare sul prompt, anche quando va a capo, non è output: l'eco l'ha già fatto il
    tasto."""
    # La console riempie le righe di spazi fino alla sua larghezza: si sa solo da una riga riempita.
    larghezza = max((len(r) for r in dopo if r != r.rstrip()), default=0)
    a = [r.rstrip() for r in prima]
    b = [r.rstrip() for r in dopo]
    if cursore is not None:
        b = b[:cursore + 1]
    while b and not b[-1] and (cursore is None or len(b) - 1 > cursore):
        b.pop()
    if not b:
        return []
    c = len(b) - 1
    if a and c == len(a) - 1 and b[:c] == a[:c] and _pari(a[-1], b[c]):
        return []  # si scrive o si cancella sul prompt
    if a and c == len(a) and b[:c] == a and larghezza and len(a[-1]) >= larghezza:
        return []  # il prompt pieno è andato a capo scrivendo
    out: list[str] = []
    for tag, _i1, _i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag in ("insert", "replace"):
            out.extend(b[j1:j2])
    return out


def da_dire(righe: list[str]) -> list[str]:
    """Le righe da dire, senza quelle vuote; oltre SOGLIA solo le ultime ULTIME, dopo quante ne restano."""
    piene = [r for r in righe if r.strip()]
    if len(piene) <= SOGLIA:
        return piene
    return [f"altre {len(piene) - ULTIME} righe sopra", *piene[-ULTIME:]]


class Raccoglitore:
    """Unisce le righe di una raffica e le dà tutte insieme quando l'output si calma."""

    def __init__(self):
        self._lock = threading.Lock()
        self._righe: list[str] = []
        self._primo = self._ultimo = 0.0

    def aggiungi(self, righe: list[str], adesso: float) -> None:
        with self._lock:
            if not self._righe:
                self._primo = adesso
            self._righe.extend(righe)
            self._ultimo = adesso

    def tempo(self, adesso: float) -> list[str] | None:
        """Le righe da dire se è il momento (vedi da_dire), altrimenti None."""
        with self._lock:
            if not self._righe:
                return None
            if adesso - self._ultimo < CALMA and adesso - self._primo < ATTESA_MASSIMA:
                return None
            righe, self._righe = self._righe, []
        return da_dire(righe)

    def svuota(self) -> None:
        with self._lock:
            self._righe = []


# --- il modulo -------------------------------------------------------------------------------------

from . import Modulo  # noqa: E402  (dopo la parte pura, che non ha bisogno del registro)

TERMINALE = "TermControl"  # la classe dell'area del testo di Windows Terminal
USCITA = "TerminalTextOutput"  # l'attività delle notifiche di Windows Terminal con l'output dei comandi
GIRO = 0.05  # secondi tra un giro e l'altro del thread della console


class ModuloConsole(Modulo):
    """La console classica (finestra ConsoleWindowClass: l'elemento è un documento senza classe, e Windows dà
    il processo del programma che ci gira, non conhost) e Windows Terminal (elemento TermControl, di tipo
    «testo»: per il lettore lì non si scriveva)."""

    nome = "console"
    classi = (TERMINALE,)
    classi_finestra = ("ConsoleWindowClass",)

    def __init__(self, lettore):
        super().__init__(lettore)
        self.raccoglitore = Raccoglitore()
        self._thread: threading.Thread | None = None
        self._avvio = threading.Lock()

    # --- il thread della console: parte la prima volta che serve ------------------------------------------

    def _avvia(self) -> None:
        with self._avvio:
            if self._thread is None:
                self._thread = threading.Thread(target=self._gira, name="console-lettura", daemon=True)
                self._thread.start()

    def _gira(self) -> None:
        while True:
            time.sleep(GIRO)
            try:
                self.giro(time.perf_counter())
            except Exception:
                log.exception("Errore nel giro della console")

    def giro(self, adesso: float) -> None:
        """Un giro: se l'output si è calmato, le righe vanno al lettore."""
        righe = self.raccoglitore.tempo(adesso)
        if righe:
            self.l._q.put(("output_console", righe, adesso))

    # --- i punti di aggancio ----------------------------------------------------------------------------

    def avviso(self, testo: str, attivita: str, t: float) -> bool:
        if attivita != USCITA:
            return False
        self.raccoglitore.aggiungi(testo.splitlines(), t)
        self._avvia()
        return True

    def _terminale(self, d: dict) -> bool:
        return d.get("classe") == TERMINALE

    def si_scrive(self, d: dict) -> bool:
        return self._terminale(d) or super().si_scrive(d)

    def legge_al_cursore(self, d: dict) -> bool:
        return self._terminale(d) or super().legge_al_cursore(d)

    def segue_cursore_barra(self, d: dict) -> bool:
        return (self._terminale(d) and not d.get("password")) or super().segue_cursore_barra(d)

    def tasto(self, vk: int) -> None:
        self.raccoglitore.svuota()  # un tasto zittisce: l'output in attesa non si dice più
