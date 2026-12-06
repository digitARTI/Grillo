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

from ..i18n import _, ngettext

log = logging.getLogger("grillo.console")

SOGLIA = 50            # righe nuove in un colpo oltre le quali si dicono solo le ultime
ULTIME = 20            # quante, in quel caso
CALMA = 0.15           # secondi senza righe nuove dopo i quali si legge
ATTESA_MASSIMA = 1.0   # secondi dalla prima riga dopo i quali si legge comunque
RICHIAMATO = 0.5       # secondi dopo freccia su o giù in cui una riga sola di Windows Terminal è il comando richiamato


def oltre() -> str:
    """L'output ha scavalcato lo schermo della console classica: quante righe, non si sa."""
    return _("more lines above")


def _ultima_piena(righe: list[str]) -> int:
    i = len(righe) - 1
    while i > 0 and not righe[i].strip():
        i -= 1
    return i


def _inizio_riga_logica(righe: list[str], i: int, larghezza: int) -> int:
    """La prima riga dello schermo della riga logica che finisce in i: quelle sopra piene fino alla larghezza
    sono la stessa riga andata a capo."""
    while larghezza and i > 0 and len(righe[i - 1]) >= larghezza:
        i -= 1
    return i


def _fine_riga_logica(righe: list[str], i: int, larghezza: int) -> int:
    while larghezza and i < len(righe) - 1 and len(righe[i]) >= larghezza:
        i += 1
    return i


def _prompt(riga: str) -> str:
    """Il prompt di una riga di comando (fino all'ultimo «>», come in cmd e PowerShell), o il suo inizio."""
    j = riga.rfind(">")
    return riga[:j + 1] if j >= 0 else riga[:3]


def righe_nuove(prima: list[str], dopo: list[str], cursore: int | None = None, segna_oltre: bool = False,
                cursore_prima: int | None = None) -> list[str]:
    """Le righe di `dopo` (lo schermo adesso) che sono output dei comandi rispetto a `prima` (lo schermo
    letto l'ultima volta). cursore e cursore_prima sono gli indici della riga del cursore, cioè del prompt
    (senza, l'ultima riga non vuota); quello che sta sotto è schermo vuoto.

    C'è output solo se il cursore è passato a una riga logica nuova sotto il prompt di prima: finché resta
    lì (si scrive, si cancella, si richiama un comando con le frecce, la riga va a capo) non c'è niente da
    dire, l'eco l'ha già fatto il tasto. Il prompt di prima si ritrova cercando di quanto è scorso lo
    schermo (la console scorre solo verso l'alto). Se non si ritrova, l'output ha scavalcato lo schermo: è
    nuovo tutto, e con segna_oltre in testa c'è oltre() (la console classica mostra solo lo schermo)."""
    # La console riempie le righe di spazi fino alla sua larghezza: si sa solo da una riga riempita.
    larghezza = max((len(r) for r in [*prima, *dopo] if r != r.rstrip()), default=0)
    a = [r.rstrip() for r in prima]
    b = [r.rstrip() for r in dopo]
    if any(len(r) > larghezza for r in [*a, *b]):
        larghezza = 0  # una riga di testo più lunga: quella non era la larghezza della console
    if not b or not any(b):
        return []
    pa = cursore_prima if cursore_prima is not None and cursore_prima < len(a) else _ultima_piena(a) if a else -1
    c = cursore if cursore is not None and cursore < len(b) else _ultima_piena(b)
    a, b = a[:pa + 1], b[:c + 1]
    if not a:
        return b
    ia = _inizio_riga_logica(a, pa, larghezza)
    ib = _inizio_riga_logica(b, c, larghezza)
    prompt = _prompt(a[ia])
    for k in range(ia + 1):  # k: di quante righe è scorso lo schermo
        j = ia - k           # dove si trova adesso la riga del prompt di prima
        if j < len(b) and b[:j] == a[k:ia] and b[j].startswith(prompt):
            if ib == j:
                return []    # il cursore è ancora sul prompt di prima
            return b[_fine_riga_logica(b, j, larghezza) + 1:]
    return [oltre(), *b] if segna_oltre else b


def da_dire(righe: list[str]) -> list[str]:
    """Le righe da dire, senza quelle vuote; oltre SOGLIA solo le ultime ULTIME, dopo quante ne restano."""
    piene = [r for r in righe if r.strip()]
    if len(piene) <= SOGLIA:
        return piene
    n = len(piene) - ULTIME
    return [ngettext("{n} more line above", "{n} more lines above", n).format(n=n), *piene[-ULTIME:]]


class Raccoglitore:
    """Unisce le righe di una raffica e le dà tutte insieme quando l'output si calma."""

    def __init__(self):
        self._lock = threading.Lock()
        self._righe: list[str] = []
        self._resto = ""  # un pezzo di riga senza a capo: aspetta il pezzo seguente
        self._primo = self._last_at = 0.0

    def aggiungi(self, righe: list[str], adesso: float) -> None:
        with self._lock:
            if not self._righe:
                self._primo = adesso
            self._righe.extend(righe)
            self._last_at = adesso

    def aggiungi_testo(self, testo: str, adesso: float) -> None:
        """Un pezzo di output così com'è arriva (Windows Terminal può spezzare una riga tra un avviso e
        l'altro): le righe intere vanno in coda, l'ultimo pezzo senza a capo aspetta il seguente."""
        with self._lock:
            if not self._righe and not self._resto:
                self._primo = adesso
            righe = (self._resto + testo.replace("\r\n", "\n")).split("\n")
            self._resto = righe.pop()
            self._righe.extend(righe)
            self._last_at = adesso

    def ready_lines(self, adesso: float) -> list[str] | None:
        """Le righe da dire se è il momento (vedi da_dire), altrimenti None."""
        with self._lock:
            if not self._righe and not self._resto:
                return None
            if adesso - self._last_at < CALMA and adesso - self._primo < ATTESA_MASSIMA:
                return None
            righe, self._righe = self._righe, []
            if adesso - self._last_at >= CALMA and self._resto:  # calmo: il pezzo a metà non avrà seguito
                righe.append(self._resto)
                self._resto = ""
        return da_dire(righe) or None

    def svuota(self) -> None:
        with self._lock:
            self._righe, self._resto = [], ""


# --- il modulo -------------------------------------------------------------------------------------

from . import Modulo  # noqa: E402  (dopo la parte pura, che non ha bisogno del registro)

TERMINALE = "TermControl"  # la classe dell'area del testo di Windows Terminal
OUTPUT_ACTIVITY = "TerminalTextOutput"  # l'attività delle notifiche di Windows Terminal con l'output dei comandi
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
        self._cursore_copia: int | None = None  # e la riga del suo cursore
        self.generazione = 0           # cambia a ogni tasto: l'output di prima, anche se già in coda, non si dice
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
                log.exception("Error in the console loop")

    def giro(self, adesso: float) -> None:
        """Un giro: le richieste per la console classica, lo schermo se è cambiato e si è calmato, e le righe
        al lettore se l'output si è calmato."""
        while True:
            try:
                richiesta = self._richieste.get_nowait()
            except queue.Empty:
                break
            self._handle_request(richiesta)
        if self._elemento is not None:
            self._guarda_schermo(adesso)
        gen = self.generazione  # prima di prendere le righe: un tasto in mezzo le rende vecchie
        righe = self.raccoglitore.ready_lines(adesso)
        if righe:
            self.l._q.put(("output_console", self, righe, gen, adesso))

    def _handle_request(self, richiesta: tuple) -> None:
        if richiesta[0] == "finestra" and richiesta[1] == self._hwnd:
            return  # la stessa console: l'iscrizione resta
        if self._elemento is not None:
            try:
                self._togli()
            except Exception as e:  # la console è stata chiusa: l'elemento non c'è più
                log.debug("Console subscription not removed: %s", e)
            self._hwnd, self._elemento = 0, None
        if richiesta[0] == "finestra":
            try:
                self._elemento = self._iscrivi(richiesta[1])
            except Exception as e:
                log.info("Console not followed: %s", e)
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
            log.debug("Console screen not read: %s", e)
            return
        if self._copia is not None:
            nuove = righe_nuove(self._copia, righe, cursore, segna_oltre=True, cursore_prima=self._cursore_copia)
            if nuove:
                # Già calmo: il raccoglitore le dà al prossimo giro, con il tetto.
                self.raccoglitore.aggiungi(nuove, adesso - CALMA)
        self._copia, self._cursore_copia = righe, cursore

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
        log.info("Console followed (window %s)", hwnd)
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
        if attivita != OUTPUT_ACTIVITY:
            return False
        vk, quando = self._tasto
        if vk in (0x26, 0x28) and t - quando < RICHIAMATO and "\n" not in testo.strip():
            return True  # il comando richiamato con le frecce: la riga la legge già il cursore
        self.raccoglitore.aggiungi_testo(testo, t)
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
        self.generazione += 1
        self.raccoglitore.svuota()  # un tasto zittisce: l'output in attesa non si dice più
