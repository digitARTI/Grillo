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

THRESHOLD = 50            # righe nuove in un colpo oltre le quali si dicono solo le ultime
LAST_ONES = 20            # quante, in quel caso
CALM = 0.15           # secondi senza righe nuove dopo i quali si legge
MAX_WAIT = 1.0   # secondi dalla prima riga dopo i quali si legge comunque
RECALLED = 0.5       # secondi dopo freccia su o giù in cui una riga sola di Windows Terminal è il comando richiamato


def overflow() -> str:
    """L'output ha scavalcato lo schermo della console classica: quante righe, non si sa."""
    return _("more lines above")


def _last_full(lines: list[str]) -> int:
    i = len(lines) - 1
    while i > 0 and not lines[i].strip():
        i -= 1
    return i


def _logical_line_start(lines: list[str], i: int, width: int) -> int:
    """La prima riga dello schermo della riga logica che finisce in i: quelle sopra piene fino alla larghezza
    sono la stessa riga andata a capo."""
    while width and i > 0 and len(lines[i - 1]) >= width:
        i -= 1
    return i


def _logical_line_end(lines: list[str], i: int, width: int) -> int:
    while width and i < len(lines) - 1 and len(lines[i]) >= width:
        i += 1
    return i


def _prompt(line: str) -> str:
    """Il prompt di una riga di comando (fino all'ultimo «>», come in cmd e PowerShell), o il suo inizio."""
    j = line.rfind(">")
    return line[:j + 1] if j >= 0 else line[:3]


def new_lines(before: list[str], after: list[str], cursor: int | None = None, mark_overflow: bool = False,
                cursor_before: int | None = None) -> list[str]:
    """Le righe di `dopo` (lo schermo adesso) che sono output dei comandi rispetto a `prima` (lo schermo
    letto l'ultima volta). cursore e cursore_prima sono gli indici della riga del cursore, cioè del prompt
    (senza, l'ultima riga non vuota); quello che sta sotto è schermo vuoto.

    C'è output solo se il cursore è passato a una riga logica nuova sotto il prompt di prima: finché resta
    lì (si scrive, si cancella, si richiama un comando con le frecce, la riga va a capo) non c'è niente da
    dire, l'eco l'ha già fatto il tasto. Il prompt di prima si ritrova cercando di quanto è scorso lo
    schermo (la console scorre solo verso l'alto). Se non si ritrova, l'output ha scavalcato lo schermo: è
    nuovo tutto, e con segna_oltre in testa c'è oltre() (la console classica mostra solo lo schermo)."""
    # La console riempie le righe di spazi fino alla sua larghezza: si sa solo da una riga riempita.
    width = max((len(r) for r in [*before, *after] if r != r.rstrip()), default=0)
    a = [r.rstrip() for r in before]
    b = [r.rstrip() for r in after]
    if any(len(r) > width for r in [*a, *b]):
        width = 0  # una riga di testo più lunga: quella non era la larghezza della console
    if not b or not any(b):
        return []
    pa = cursor_before if cursor_before is not None and cursor_before < len(a) else _last_full(a) if a else -1
    c = cursor if cursor is not None and cursor < len(b) else _last_full(b)
    a, b = a[:pa + 1], b[:c + 1]
    if not a:
        return b
    ia = _logical_line_start(a, pa, width)
    ib = _logical_line_start(b, c, width)
    prompt = _prompt(a[ia])
    for k in range(ia + 1):  # k: di quante righe è scorso lo schermo
        j = ia - k           # dove si trova adesso la riga del prompt di prima
        if j < len(b) and b[:j] == a[k:ia] and b[j].startswith(prompt):
            if ib == j:
                return []    # il cursore è ancora sul prompt di prima
            return b[_logical_line_end(b, j, width) + 1:]
    return [overflow(), *b] if mark_overflow else b


def to_say(lines: list[str]) -> list[str]:
    """Le righe da dire, senza quelle vuote; oltre SOGLIA solo le ultime ULTIME, dopo quante ne restano."""
    full = [r for r in lines if r.strip()]
    if len(full) <= THRESHOLD:
        return full
    n = len(full) - LAST_ONES
    return [ngettext("{n} more line above", "{n} more lines above", n).format(n=n), *full[-LAST_ONES:]]


class Collector:
    """Unisce le righe di una raffica e le dà tutte insieme quando l'output si calma."""

    def __init__(self):
        self._lock = threading.Lock()
        self._lines: list[str] = []
        self._rest = ""  # un pezzo di riga senza a capo: aspetta il pezzo seguente
        self._first_at = self._last_at = 0.0

    def add(self, lines: list[str], now: float) -> None:
        with self._lock:
            if not self._lines:
                self._first_at = now
            self._lines.extend(lines)
            self._last_at = now

    def add_text(self, text: str, now: float) -> None:
        """Un pezzo di output così com'è arriva (Windows Terminal può spezzare una riga tra un avviso e
        l'altro): le righe intere vanno in coda, l'ultimo pezzo senza a capo aspetta il seguente."""
        with self._lock:
            if not self._lines and not self._rest:
                self._first_at = now
            lines = (self._rest + text.replace("\r\n", "\n")).split("\n")
            self._rest = lines.pop()
            self._lines.extend(lines)
            self._last_at = now

    def ready_lines(self, now: float) -> list[str] | None:
        """Le righe da dire se è il momento (vedi da_dire), altrimenti None."""
        with self._lock:
            if not self._lines and not self._rest:
                return None
            if now - self._last_at < CALM and now - self._first_at < MAX_WAIT:
                return None
            lines, self._lines = self._lines, []
            if now - self._last_at >= CALM and self._rest:  # calmo: il pezzo a metà non avrà seguito
                lines.append(self._rest)
                self._rest = ""
        return to_say(lines) or None

    def clear(self) -> None:
        with self._lock:
            self._lines, self._rest = [], ""


# --- il modulo -------------------------------------------------------------------------------------

from . import Module  # noqa: E402  (dopo la parte pura, che non ha bisogno del registro)

TERMINAL = "TermControl"  # la classe dell'area del testo di Windows Terminal
OUTPUT_ACTIVITY = "TerminalTextOutput"  # l'attività delle notifiche di Windows Terminal con l'output dei comandi
TURN = 0.05  # secondi tra un giro e l'altro del thread della console
_TEXT, _TEXT_CHANGED = 10014, 20015  # TextPattern e l'evento TextChanged di UI Automation


class ConsoleModule(Module):
    """La console classica (finestra ConsoleWindowClass: l'elemento è un documento senza classe, e Windows dà
    il processo del programma che ci gira, non conhost) e Windows Terminal (elemento TermControl, di tipo
    «testo»: per il lettore lì non si scriveva)."""

    name = "console"
    classes = (TERMINAL,)
    window_classes = ("ConsoleWindowClass",)

    def __init__(self, reader):
        super().__init__(reader)
        self.collector = Collector()
        self._thread: threading.Thread | None = None
        self._start_lock = threading.Lock()
        # La console classica: le richieste per il thread («finestra», hwnd) o («lascia»,), e il suo stato.
        # Iscriversi a TextChanged e togliersi sono chiamate verso conhost: solo nel thread della console.
        self._requests: queue.Queue = queue.Queue()
        self._hwnd = 0                 # la finestra a cui si è iscritti (0: nessuna)
        self._element = None          # il suo elemento col testo
        self._copy: list[str] | None = None  # lo schermo letto l'ultima volta (None: da leggere, senza dire)
        self._copy_cursor: int | None = None  # e la riga del suo cursore
        self.generation = 0           # cambia a ogni tasto: l'output di prima, anche se già in coda, non si dice
        self._change = (0.0, 0.0)      # (primo, ultimo) TextChanged non ancora letti
        self._lock = threading.Lock()
        self._key = (0, 0.0)         # l'ultimo tasto e quando (time.perf_counter)

    # --- il thread della console: parte la prima volta che serve ------------------------------------------

    def _start(self) -> None:
        with self._start_lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="console-lettura", daemon=True)
                self._thread.start()

    def _run(self) -> None:
        while True:
            time.sleep(TURN)
            try:
                self.turn(time.perf_counter())
            except Exception:
                log.exception("Error in the console loop")

    def turn(self, now: float) -> None:
        """Un giro: le richieste per la console classica, lo schermo se è cambiato e si è calmato, e le righe
        al lettore se l'output si è calmato."""
        while True:
            try:
                request = self._requests.get_nowait()
            except queue.Empty:
                break
            self._handle_request(request)
        if self._element is not None:
            self._look_at_screen(now)
        gen = self.generation  # prima di prendere le righe: un tasto in mezzo le rende vecchie
        lines = self.collector.ready_lines(now)
        if lines:
            self.l._q.put(("output_console", self, lines, gen, now))

    def _handle_request(self, request: tuple) -> None:
        if request[0] == "finestra" and request[1] == self._hwnd:
            return  # la stessa console: l'iscrizione resta
        if self._element is not None:
            try:
                self._remove()
            except Exception as e:  # la console è stata chiusa: l'elemento non c'è più
                log.debug("Console subscription not removed: %s", e)
            self._hwnd, self._element = 0, None
        if request[0] == "finestra":
            try:
                self._element = self._subscribe(request[1])
            except Exception as e:
                log.info("Console not followed: %s", e)
                self._element = None
            self._hwnd = request[1] if self._element is not None else 0
            self._copy = None
            with self._lock:
                self._change = (0.0, 0.0)

    def changed(self, now: float) -> None:
        """Dal gestore di TextChanged: segna solo l'istante (gli eventi arrivano a centinaia)."""
        with self._lock:
            first = self._change[0] or now
            self._change = (first, now)

    def _look_at_screen(self, now: float) -> None:
        with self._lock:
            first, last = self._change
        if self._copy is not None:
            if not last or (now - last < CALM and now - first < MAX_WAIT):
                return
        with self._lock:
            self._change = (0.0, 0.0)
        try:
            lines, cursor = self._read_screen(self._element)
        except Exception as e:
            log.debug("Console screen not read: %s", e)
            return
        if self._copy is not None:
            new = new_lines(self._copy, lines, cursor, mark_overflow=True, cursor_before=self._copy_cursor)
            if new:
                # Già calmo: il raccoglitore le dà al prossimo giro, con il tetto.
                self.collector.add(new, now - CALM)
        self._copy, self._copy_cursor = lines, cursor

    # --- UI Automation (sostituite nelle prove) --------------------------------------------------------------

    def _subscribe(self, hwnd: int):
        """Si iscrive a TextChanged dell'elemento col focus (l'area del testo della console)."""
        import comtypes

        from .. import events
        from comtypes.gen import UIAutomationClient as U

        u = events.uia()
        element = u.GetFocusedElement()
        module = self

        class Changed(comtypes.COMObject):
            _com_interfaces_ = [U.IUIAutomationEventHandler]

            def HandleAutomationEvent(self, sender, event):
                module.changed(time.perf_counter())
                return 0

        self._handler = Changed()  # deve restare vivo quanto l'iscrizione
        u.AddAutomationEventHandler(_TEXT_CHANGED, element, 5, None, self._handler)  # 5: lui e i discendenti
        log.info("Console followed (window %s)", hwnd)
        return element

    def _remove(self) -> None:
        from .. import events

        try:
            events.uia().RemoveAutomationEventHandler(_TEXT_CHANGED, self._element, self._handler)
        finally:
            self._handler = None

    def _read_screen(self, element) -> tuple[list[str], int | None]:
        """Le righe visibili della console (con gli spazi fino alla larghezza) e l'indice di quella del cursore."""
        from comtypes.gen import UIAutomationClient as U

        tp = element.GetCurrentPattern(_TEXT).QueryInterface(U.IUIAutomationTextPattern)
        visible = tp.GetVisibleRanges().GetElement(0)
        lines = visible.GetText(-1).split("\r\n")
        cursor = None
        selection = tp.GetSelection()
        if selection.Length:
            up_to_here = visible.Clone()
            up_to_here.MoveEndpointByRange(1, selection.GetElement(0), 0)  # la fine sull'inizio del cursore
            cursor = up_to_here.GetText(-1).count("\r\n")
        return lines, cursor

    # --- i punti di aggancio ----------------------------------------------------------------------------

    def notice(self, text: str, activity: str, t: float) -> bool:
        if activity != OUTPUT_ACTIVITY:
            return False
        vk, when = self._key
        if vk in (0x26, 0x28) and t - when < RECALLED and "\n" not in text.strip():
            return True  # il comando richiamato con le frecce: la riga la legge già il cursore
        self.collector.add_text(text, t)
        self._start()
        return True

    def _terminal(self, d: dict) -> bool:
        return d.get("classe") == TERMINAL

    def can_write(self, d: dict) -> bool:
        return self._terminal(d) or super().can_write(d)

    def reads_at_cursor(self, d: dict) -> bool:
        return self._terminal(d) or super().reads_at_cursor(d)

    def follows_bar_cursor(self, d: dict) -> bool:
        return (self._terminal(d) and not d.get("password")) or super().follows_bar_cursor(d)

    def on_focus(self, d: dict, window: int) -> bool:
        # La console classica si segue con TextChanged; Windows Terminal ha già le sue notifiche.
        self._requests.put(("lascia",) if self._terminal(d) else ("finestra", window))
        self._start()
        return False

    def released(self) -> None:
        self._requests.put(("lascia",))

    def key(self, vk: int, unit: int | None = None) -> None:
        self._key = (vk, time.perf_counter())
        self.generation += 1
        self.collector.clear()  # un tasto zittisce: l'output in attesa non si dice più
