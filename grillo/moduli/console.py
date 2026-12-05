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

import logging
import queue
import threading
import time

log = logging.getLogger("grillo.console")

SOGLIA = 50            # righe nuove in un colpo oltre le quali si dicono solo le ultime
ULTIME = 20            # quante, in quel caso
CALMA = 0.15           # secondi senza righe nuove dopo i quali si legge
ATTESA_MASSIMA = 1.0   # secondi dalla prima riga dopo i quali si legge comunque
OLTRE = "altre righe sopra"  # l'output ha scavalcato lo schermo della console classica: quante, non si sa
RICHIAMATO = 0.5       # secondi dopo freccia su o giù in cui una riga sola di Windows Terminal è il comando richiamato


def _pari(a: str, b: str) -> bool:
    """Vero se una riga è l'altra con qualcosa in più o in meno in fondo: si sta scrivendo o cancellando."""
    return a.startswith(b) or b.startswith(a)


def righe_nuove(prima: list[str], dopo: list[str], cursore: int | None = None,
                segna_oltre: bool = False) -> list[str]:
    """Le righe di `dopo` (lo schermo adesso) che non c'erano in `prima` (la copia di prima, già pulita).

    cursore è l'indice in `dopo` della riga del cursore, cioè del prompt: quello che sta sotto è schermo
    vuoto. Scrivere o cancellare sul prompt, anche quando va a capo, non è output: l'eco l'ha già fatto il
    tasto. Con segna_oltre, se l'output ha scavalcato lo schermo (le righe di prima non ci sono più), in
    testa c'è OLTRE: la console classica mostra solo lo schermo, e quello che è scorso via non si sa."""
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
    # La console scorre solo verso l'alto, e la riga del prompt di prima può solo essere cresciuta (il
    # comando scritto, che non è output): si cerca di quante righe è scorsa, la prima volta che torna. Se
    # non torna mai, è scorsa più di uno schermo (o è stato ridisegnato tutto): è nuovo tutto quello che c'è.
    for k in range(len(a)):
        sopra = len(a) - k  # le righe di prima ancora sullo schermo
        if sopra <= len(b) and a[k:-1] == b[:sopra - 1] and b[sopra - 1].startswith(a[-1]):
            return b[sopra:]
    return [OLTRE, *b] if segna_oltre and a else b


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
_TESTO, _TESTO_CAMBIATO = 10014, 20015  # TextPattern e l'evento TextChanged di UI Automation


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
        # La console classica: le richieste per il thread («finestra», hwnd) o («lascia»,), e il suo stato.
        # Iscriversi a TextChanged e togliersi sono chiamate verso conhost: solo nel thread della console.
        self._richieste: queue.Queue = queue.Queue()
        self._hwnd = 0                 # la finestra a cui si è iscritti (0: nessuna)
        self._elemento = None          # il suo elemento col testo
        self._copia: list[str] | None = None  # lo schermo letto l'ultima volta (None: da leggere, senza dire)
        self._cambio = (0.0, 0.0)      # (primo, ultimo) TextChanged non ancora letti
        self._lock = threading.Lock()
        self._tasto = (0, 0.0)         # l'ultimo tasto e quando (time.perf_counter)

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
        """Un giro: le richieste per la console classica, lo schermo se è cambiato e si è calmato, e le righe
        al lettore se l'output si è calmato."""
        while True:
            try:
                richiesta = self._richieste.get_nowait()
            except queue.Empty:
                break
            self._richiesta(richiesta)
        if self._elemento is not None:
            self._guarda_schermo(adesso)
        righe = self.raccoglitore.tempo(adesso)
        if righe:
            self.l._q.put(("output_console", righe, adesso))

    def _richiesta(self, richiesta: tuple) -> None:
        if richiesta[0] == "finestra" and richiesta[1] == self._hwnd:
            return  # la stessa console: l'iscrizione resta
        if self._elemento is not None:
            try:
                self._togli()
            except Exception as e:  # la console è stata chiusa: l'elemento non c'è più
                log.debug("Iscrizione alla console non tolta: %s", e)
            self._hwnd, self._elemento = 0, None
        if richiesta[0] == "finestra":
            try:
                self._elemento = self._iscrivi(richiesta[1])
            except Exception as e:
                log.info("Console non seguita: %s", e)
                self._elemento = None
            self._hwnd = richiesta[1] if self._elemento is not None else 0
            self._copia = None
            with self._lock:
                self._cambio = (0.0, 0.0)

    def cambiato(self, adesso: float) -> None:
        """Dal gestore di TextChanged: segna solo l'istante (gli eventi arrivano a centinaia)."""
        with self._lock:
            primo = self._cambio[0] or adesso
            self._cambio = (primo, adesso)

    def _guarda_schermo(self, adesso: float) -> None:
        with self._lock:
            primo, ultimo = self._cambio
        if self._copia is not None:
            if not ultimo or (adesso - ultimo < CALMA and adesso - primo < ATTESA_MASSIMA):
                return
        with self._lock:
            self._cambio = (0.0, 0.0)
        try:
            righe, cursore = self._leggi_schermo(self._elemento)
        except Exception as e:
            log.debug("Schermo della console non letto: %s", e)
            return
        if self._copia is not None:
            nuove = righe_nuove(self._copia, righe, cursore, segna_oltre=True)
            if nuove:
                # Già calmo: il raccoglitore le dà al prossimo giro, con il tetto.
                self.raccoglitore.aggiungi(nuove, adesso - CALMA)
        pulite = [r.rstrip() for r in (righe[:cursore + 1] if cursore is not None else righe)]
        while pulite and not pulite[-1] and (cursore is None):
            pulite.pop()
        self._copia = pulite

    # --- UI Automation (sostituite nelle prove) --------------------------------------------------------------

    def _iscrivi(self, hwnd: int):
        """Si iscrive a TextChanged dell'elemento col focus (l'area del testo della console)."""
        import comtypes

        from .. import eventi
        from comtypes.gen import UIAutomationClient as U

        u = eventi.uia()
        elemento = u.GetFocusedElement()
        modulo = self

        class Cambiato(comtypes.COMObject):
            _com_interfaces_ = [U.IUIAutomationEventHandler]

            def HandleAutomationEvent(self, sender, evento):
                modulo.cambiato(time.perf_counter())
                return 0

        self._gestore = Cambiato()  # deve restare vivo quanto l'iscrizione
        u.AddAutomationEventHandler(_TESTO_CAMBIATO, elemento, 5, None, self._gestore)  # 5: lui e i discendenti
        log.info("Console seguita (finestra %s)", hwnd)
        return elemento

    def _togli(self) -> None:
        from .. import eventi

        try:
            eventi.uia().RemoveAutomationEventHandler(_TESTO_CAMBIATO, self._elemento, self._gestore)
        finally:
            self._gestore = None

    def _leggi_schermo(self, elemento) -> tuple[list[str], int | None]:
        """Le righe visibili della console (con gli spazi fino alla larghezza) e l'indice di quella del cursore."""
        from comtypes.gen import UIAutomationClient as U

        tp = elemento.GetCurrentPattern(_TESTO).QueryInterface(U.IUIAutomationTextPattern)
        visibile = tp.GetVisibleRanges().GetElement(0)
        righe = visibile.GetText(-1).split("\r\n")
        cursore = None
        selezione = tp.GetSelection()
        if selezione.Length:
            fin_qui = visibile.Clone()
            fin_qui.MoveEndpointByRange(1, selezione.GetElement(0), 0)  # la fine sull'inizio del cursore
            cursore = fin_qui.GetText(-1).count("\r\n")
        return righe, cursore

    # --- i punti di aggancio ----------------------------------------------------------------------------

    def avviso(self, testo: str, attivita: str, t: float) -> bool:
        if attivita != USCITA:
            return False
        vk, quando = self._tasto
        if vk in (0x26, 0x28) and t - quando < RICHIAMATO and "\n" not in testo.strip():
            return True  # il comando richiamato con le frecce: la riga la legge già il cursore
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

    def su_focus(self, d: dict, finestra: int) -> bool:
        # La console classica si segue con TextChanged; Windows Terminal ha già le sue notifiche.
        self._richieste.put(("lascia",) if self._terminale(d) else ("finestra", finestra))
        self._avvia()
        return False

    def lasciato(self) -> None:
        self._richieste.put(("lascia",))

    def tasto(self, vk: int) -> None:
        self._tasto = (vk, time.perf_counter())
        self.raccoglitore.svuota()  # un tasto zittisce: l'output in attesa non si dice più
