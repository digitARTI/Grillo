# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Che cosa va sulla barra braille: regioni, finestra, cursore, messaggi, tasti di instradamento.

Logica pura, sul modello di NVDA (vedi reports/Barre braille negli screen reader.md): niente
Windows, niente driver, niente tempo letto da sé. Chi la usa passa l'istante dei messaggi
(`messaggio`) e chiama `tempo` perché scadano, come con gestures.py.

Tre cose possono andare sulla barra:
- un elemento (`elemento`), dalle parti che il lettore compone con lettore.parti, scritte come dice
  braille_presentation.py: di base il nome intero, il ruolo e gli stati abbreviati;
- una riga di testo con il cursore (`testo`): la finestra si sposta perché il cursore ci stia;
- un messaggio (`messaggio`): copre il resto per `durata_messaggi` secondi, poi torna quello di
  prima, o quello che è arrivato nel frattempo. Un tasto di instradamento lo chiude prima.

La traduzione in braille è un passo a parte (`traduci`): riceve il testo e restituisce le celle e le
due mappe tra caratteri e celle, perché un carattere può prendere più celle (il segno di maiuscola)
e un tasto di instradamento deve sapere a quale carattere corrisponde. Quello di base mette un
carattere in ogni cella così com'è: serve alle prove e al display finto. Quello vero (liblouis, con
le tabelle italiane a 6 e 8 punti) arriva con il primo driver.

Il display è qualunque oggetto con `celle` (quante ne ha) e `scrivi(celle, cursore)`: le celle sono
sempre una riga intera, il cursore è l'indice della cella dove sta o None. Con display None non si
mostra niente, ma si tiene lo stato: quando una barra si collega, sa già che cosa mostrare.
"""

import time
from typing import Callable, Protocol

from .braille_presentation import Presentation

MESSAGE_DURATION = 4.0   # secondi che un messaggio resta sulla barra
CELLS_WITHOUT_DISPLAY = 40

Translator = Callable[[str], tuple[list, list[int], list[int]]]

class Display(Protocol):
    cells: int

    def write(self, cells: list, cursor: int | None) -> None: ...


def one_char_one_cell(text: str) -> tuple[list, list[int], list[int]]:
    """Il traduttore di prova: ogni carattere è una cella, così com'è."""
    positions = list(range(len(text)))
    return list(text), positions, positions[:]


class _Region:
    """Un testo tradotto: le celle, le mappe tra caratteri e celle, la cella del cursore."""

    def __init__(self, text: str, translate: Translator, cursor: int | None = None,
                 selection: tuple[int, int] | None = None, formats: list[tuple[int, int]] | None = None):
        self.text, self.position, self.selection, self.formats = text, cursor, selection, formats
        self.cells, self.from_text, self.to_text = translate(text)
        self.marked: set[int] = set()   # le celle della selezione: punti 7 e 8 (vedi Braille.evidenzia)
        for begin, end in ([selection] if selection else []) + list(formats or []):
            begin, end = max(0, begin), min(len(text), end)
            self.marked |= {j for j, i in enumerate(self.to_text) if begin <= i < end}
        self.cursor: int | None = None   # la cella del cursore
        if cursor is not None:
            cursor = max(0, min(cursor, len(text)))
            # In fondo alla riga il cursore sta nella cella dopo l'ultima, che resta vuota.
            self.cursor = self.from_text[cursor] if cursor < len(text) else len(self.cells)
        self.with_cursor = cursor is not None

    def wrap(self, columns: int, empty_one) -> None:
        """Su una barra a più righe: le parole non si spezzano fra una riga e l'altra. Dove una parola non ci
        sta, la riga finisce con celle vuote e la parola comincia sulla riga dopo. Le mappe tra caratteri e
        celle, il cursore e le celle segnate seguono le celle nuove."""
        n = len(self.cells)
        if columns <= 0 or n <= columns:
            return
        spaces = {j for j, i in enumerate(self.to_text) if i < len(self.text) and self.text[i].isspace()}
        old_cells: list[int | None] = []   # per ogni cella nuova, quella di prima (None: riempitivo)
        skipped: list[int] = []          # spazi a inizio riga, che non si mostrano
        j = 0
        while j < n:
            if old_cells and j in spaces and len(old_cells) % columns == 0:
                skipped.append(j)        # la riga di sopra era piena: lo spazio fra le due righe non serve
                j += 1
                continue
            end = min(n, j + columns)
            if end < n and end not in spaces and (end - 1) not in spaces:
                k = max((x for x in range(j, end) if x in spaces), default=None)
                if k is not None:
                    end = k + 1          # la riga finisce con lo spazio: la parola va sotto
            old_cells += list(range(j, end))
            if end < n:
                old_cells += [None] * (columns - (end - j))
            j = end
        new_of = {v: k for k, v in enumerate(old_cells) if v is not None}
        for v in skipped:   # uno spazio saltato porta alla prima cella della riga dopo
            new_of[v] = min((k for k, w in enumerate(old_cells) if w is not None and w > v), default=len(old_cells))
        cells = [self.cells[v] if v is not None else empty_one for v in old_cells]
        to_text, next_one = [0] * len(old_cells), len(self.text)
        for k in range(len(old_cells) - 1, -1, -1):   # un riempitivo porta al carattere che viene dopo
            if old_cells[k] is not None:
                next_one = self.to_text[old_cells[k]]
            to_text[k] = next_one
        self.from_text = [new_of[c] for c in self.from_text]
        if self.cursor is not None:
            self.cursor = len(cells) if self.cursor >= n else new_of[self.cursor]
        self.marked = {new_of[c] for c in self.marked if c not in skipped}
        self.cells, self.to_text = cells, to_text

    def length(self) -> int:
        return len(self.cells) + (1 if self.cursor == len(self.cells) else 0)

    def character(self, cell: int) -> int | None:
        """Il carattere che corrisponde a una cella; dopo l'ultima, la fine del testo."""
        if 0 <= cell < len(self.to_text):
            return self.to_text[cell]
        if cell == len(self.cells):
            return len(self.text)
        return None


def dots_7_8(cell):
    """Come si segna una cella selezionata: i punti 7 e 8 in più (le celle di prova, che sono testo, restano)."""
    return cell | 0xC0 if isinstance(cell, int) else cell


class Braille:
    def __init__(self, display: Display | None, translate: Translator = one_char_one_cell,
                 message_duration: float = MESSAGE_DURATION, empty_one=" ", highlight=dots_7_8):
        self.display = display
        self.presentation = Presentation()       # come si scrive un elemento (braille_presentazione.py)
        self.highlight = highlight
        self.empty_one = empty_one                      # la cella senza punti: " " col traduttore di prova, 0 con liblouis
        self.translate = translate
        self.message_duration = message_duration
        self._below: _Region | None = None     # l'elemento o la riga di testo
        self._begin = 0                        # la prima cella della finestra su _sotto
        self._message: _Region | None = None
        self._message_start = 0
        self._message_end: float | None = None
        self._fixed = False                     # il messaggio resta finché non lo si chiude (una domanda)
        self.version = 0                       # sale a ogni elemento, riga o lettura nuova (vedi lettore._eco)

    @property
    def cells(self) -> int:
        return self.display.cells if self.display else CELLS_WITHOUT_DISPLAY

    def _region(self, text: str, cursor: int | None = None, selection=None, formats=None) -> _Region:
        r = _Region(text, self.translate, cursor, selection, formats)
        lines = getattr(self.display, "lines", 1) if self.display else 1
        if lines > 1:
            r.wrap(self.cells // lines, self.empty_one)
        return r

    # --- la barra e la traduzione ----------------------------------------------------------------

    def connect(self, display: Display | None) -> None:
        """Una barra si è collegata (o staccata, con None): mostra subito quello che c'è."""
        changed = display is not self.display
        self.display = display
        if changed:
            self._redo()
        if self._below and self._below.with_cursor:
            self._begin = self._window_with(self._below.cursor)
        else:
            self._begin = 0
        self._message_start = 0
        self._show()

    def change_translator(self, translate: Translator, empty_one=None) -> None:
        """Un'altra tabella: si ritraduce quello che c'è sulla barra."""
        self.translate = translate
        if empty_one is not None:
            self.empty_one = empty_one
        self._redo()
        self.connect(self.display)

    def _redo(self) -> None:
        """Si rifanno le regioni: un'altra tabella, o un'altra barra (con più righe l'a capo cambia)."""
        if self._below:
            s = self._below
            self._below = self._region(s.text, s.position, s.selection, s.formats)
        if self._message:
            self._message = self._region(self._message.text)

    def with_cursor(self) -> bool:
        """Sulla barra c'è una riga di testo con il cursore (non un elemento, non un messaggio)."""
        return not self._message and bool(self._below and self._below.with_cursor)

    def has_message(self) -> bool:
        return self._message is not None

    # --- quello che arriva dal lettore -----------------------------------------------------------

    def element(self, parts: list[tuple[str, str]], app: str = "", kind: str = "") -> None:
        """Un elemento col focus o raggiunto con la navigazione: si mostra dall'inizio, come vuole la
        presentazione (braille_presentation.py)."""
        text = self.presentation.text(parts, app, kind)
        self._below, self._begin = self._region(text), 0
        self.version += 1
        self._show()

    def text(self, line: str, position: int, selection: tuple[int, int] | None = None,
              formats: list[tuple[int, int]] | None = None) -> None:
        """La riga del cursore in un campo o in un documento, e quanti caratteri ci sono prima. selezione:
        da quale a quale carattere della riga è selezionato; formati: i tratti in grassetto, corsivo o
        sottolineato. Le une e gli altri hanno i punti 7 e 8."""
        self._below = self._region(line, position, selection, formats)
        self._begin = self._window_with(self._below.cursor)
        self.version += 1
        self._show()

    def reading(self, text: str, resume: bool = False) -> None:
        """Un testo da leggere scorrendo, senza cursore: la frase della lettura continua, quello che dice un
        comando, la risposta dell'assistente. Dall'inizio; con continua, se il testo nuovo prosegue quello
        di prima (una risposta che arriva a pezzi), la finestra resta dove l'utente l'ha portata."""
        stays = (resume and self._below is not None and not self._below.with_cursor
                 and text.startswith(self._below.text))
        begin = self._begin if stays else 0
        self._below, self._begin = self._region(text), begin
        self.version += 1
        self._show()

    def message(self, text: str, now: float, duration: float | None = None) -> None:
        """Un avviso sopra il resto. durata: secondi (None: quella delle impostazioni; 0: finché non lo si
        chiude con chiudi_messaggio o con un tasto di instradamento)."""
        if self._fixed and duration != 0:
            return   # c'è una domanda che aspetta risposta: un avviso non la copre (resta nel diario)
        self._message, self._message_start = self._region(text), 0
        d = self.message_duration if duration is None else duration
        self._message_end = now + d if d else None
        self._fixed = d == 0
        self._show()

    def close_message(self) -> None:
        self._fixed = False
        if self._message is not None:
            self._close_message()

    def char_at_cell(self, cell: int) -> str | None:
        """Il carattere mostrato sotto una cella della finestra (la modalità studio lo dice)."""
        region, begin = (self._message, self._message_start) if self._message else (self._below, self._begin)
        if not region or not 0 <= cell < self.cells:
            return None
        i = region.character(begin + cell)
        return region.text[i] if i is not None and i < len(region.text) else None

    # --- tempo ------------------------------------------------------------------------------------

    def deadline(self) -> float | None:
        """Quando c'è da chiamare `tempo` (None: niente in attesa)."""
        return self._message_end

    def timestamp(self, now: float) -> None:
        if self._message_end is not None and now >= self._message_end:
            self._close_message()

    # --- tasti della barra ------------------------------------------------------------------------

    def forward(self) -> bool:
        """La finestra successiva. False se si è già in fondo: la barra non cambia."""
        return self._scroll(+1)

    def back(self) -> bool:
        return self._scroll(-1)

    def route(self, cell: int) -> int | None:
        """Un tasto di instradamento sopra una cella della finestra. Su un messaggio lo chiude; su una
        riga di testo restituisce il carattere dove portare il cursore; altrimenti None."""
        if not self.display:
            return None
        if self._message:
            if not self._fixed:
                self._close_message()   # un avviso si chiude; una domanda resta finché non si risponde
            return None
        if not self._below or not self._below.with_cursor or not 0 <= cell < self.cells:
            return None
        return self._below.character(self._begin + cell)

    # --- dentro -----------------------------------------------------------------------------------

    def _window_with(self, cell: int | None) -> int:
        return 0 if not cell else cell - cell % self.cells

    def _scroll(self, toward: int) -> bool:
        if not self.display:
            return False
        region = self._message or self._below
        if not region:
            return False
        begin = self._message_start if self._message else self._begin
        new = begin + toward * self.cells
        if new < 0 or new >= region.length():
            return False
        if self._message:
            self._message_start = new
            if self._message_end is not None:   # chi sta leggendo un avviso lungo ha il tempo di finirlo
                self._message_end = max(self._message_end, time.perf_counter() + self.message_duration)
        else:
            self._begin = new
        self._show()
        return True

    def _close_message(self) -> None:
        self._message = self._message_end = None
        self._show()

    def _show(self) -> None:
        if not self.display:
            return
        region, begin = (self._message, self._message_start) if self._message else (self._below, self._begin)
        n = self.cells
        cells = list(region.cells[begin:begin + n]) if region else []
        if region and region.marked:
            cells = [self.highlight(c) if begin + j in region.marked else c for j, c in enumerate(cells)]
        cells += [self.empty_one] * (n - len(cells))
        cursor = None
        if region and region.cursor is not None and begin <= region.cursor < begin + n:
            cursor = region.cursor - begin
        self.display.write(cells, cursor)
