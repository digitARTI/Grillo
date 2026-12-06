# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il modulo di LibreOffice (Writer e Calc), letto con IAccessible2 (grillo/ia2.py).

- Writer: il testo al cursore (carattere, parola, riga), la selezione e la riga per la barra vengono dal
  paragrafo che ha il cursore; un paragrafo vuoto si dice «vuoto». Con freccia su o giù il cursore passa a
  un altro paragrafo e il focus lo annuncerebbe intero: qui si dice solo la riga, come per le altre frecce.
- Calc: la cella dice anche il suo contenuto («A1, 42»; «A3, vuota»).

L'oggetto IA2 è quello dell'ultimo evento classico di focus (eventi.ultimo_focus_classico), e vale solo se
è nella finestra in primo piano: così un dialogo o la barra laterale non si confondono con il documento.
Senza la libreria di LibreOffice il modulo fa quello che fa il predefinito.
Progetto: docs/superpowers/specs/2026-12-05-libreoffice-design.md.
"""

import ctypes
import time

from ..i18n import _
from . import Module

PARAGRAPH, CELL = 1054, 29  # ruoli IA2 (IA2_ROLE_PARAGRAPH; ROLE_SYSTEM_CELL)
AFTER_THE_ARROW = 0.5  # secondi in cui il paragrafo nuovo è quello dove la freccia ha portato il cursore


class LibreOfficeModule(Module):
    name = "libreoffice"
    programs = frozenset({"soffice.bin"})

    def __init__(self, reader):
        super().__init__(reader)
        self._key: tuple[int, int | None, float] = (0, None, 0.0)  # l'ultimo tasto, cosa legge, quando
        self._rearmed = 0.0        # il tasto per cui la lettura è già stata richiesta (on_focus si chiama due volte)
        self._read_from: tuple | None = None  # (evento di focus, tasto) da cui si è letto al cursore l'ultima volta
        self._event_at_key = None  # l'evento di focus quando è stato premuto l'ultimo tasto
        self._cache: tuple | None = None  # (evento di focus, oggetto IA2)

    # --- l'oggetto IA2 del focus ----------------------------------------------------------------------

    def _object(self, window: int | None = None):
        """L'oggetto IA2 dell'ultimo focus classico, se è nella finestra in primo piano; altrimenti None."""
        from .. import events, ia2
        from . import programs

        event = events.last_classic_focus
        if not event:
            return None
        user32 = ctypes.windll.user32
        in_front = window or user32.GetForegroundWindow()
        root = user32.GetAncestor(event[0], 2)  # GA_ROOT; 0 per una finestra che non c'è più
        if not root or root != user32.GetAncestor(in_front, 2):
            return None
        if self._cache and self._cache[0] == event[:3]:
            return self._cache[1]
        if ia2.types(programs.folder_of_window(in_front)) is None:
            return None
        object = ia2.from_event(*event[:3])
        if object is not None:  # un fallimento può essere passeggero: non si ricorda
            self._cache = (event[:3], object)
        return object

    def _role(self, object) -> int | None:
        try:
            return object.role()
        except Exception:
            return None

    def _with_caret(self):
        """L'oggetto del focus se ha il cursore (un paragrafo, un campo), altrimenti None."""
        from .. import ia2

        o = self._object()
        return o if o is not None and ia2.has_caret(o) else None

    def _paragraph(self, d: dict) -> bool:
        """Un paragrafo di Writer che si può leggere con IA2 (senza IA2 vale il comportamento di prima)."""
        return bool(d.get("paragrafo")) and self._object() is not None

    # --- il focus ---------------------------------------------------------------------------------------

    def focus_now(self, d: dict, window: int) -> dict | None:
        o = self._object(window)
        if o is None:
            return d
        role = self._role(o)
        try:
            if role == CELL and str(o.accName(0) or "") == str(d.get("nome") or ""):
                value = " ".join(str(o.accValue(0) or "").split())
                d["cella"], d["ha_valore"], d["valore"] = True, True, value
            elif role == PARAGRAPH and not d.get("nome"):
                d["nome"], d["paragrafo"] = _("empty"), True
        except Exception:
            pass  # l'oggetto è sparito: resta quello che dice UI Automation
        return d

    def on_focus(self, d: dict, window: int) -> bool:
        """Un tasto che sposta il cursore lo ha portato in un altro paragrafo: invece del paragrafo intero si
        dice quello che il lettore leggeva per quel tasto (la riga, il carattere, la parola, la selezione).
        Una volta per tasto, e non se l'ha già letto dal paragrafo nuovo."""
        _vk, unit, when = self._key
        now = time.perf_counter()
        event = self._event()
        if (unit is None or now - when > AFTER_THE_ARROW or self._rearmed == when
                or event == self._event_at_key or not self._paragraph(d)):
            return False  # niente tasto che legge, o il focus è ancora sul paragrafo di prima
        self._rearmed = when
        if self._read_from != (event, when):
            self.l.read_again(unit, now)
        return True

    def key(self, vk: int, unit: int | None = None) -> None:
        self._key = (vk, unit, time.perf_counter())
        self._event_at_key = self._event()

    def _event(self):
        from .. import events

        e = events.last_classic_focus
        return e[:3] if e else None

    # --- il testo ---------------------------------------------------------------------------------------

    def reads_at_cursor(self, d: dict) -> bool:
        return self._paragraph(d) or super().reads_at_cursor(d)

    def follows_bar_cursor(self, d: dict) -> bool:
        return self._paragraph(d) or super().follows_bar_cursor(d)

    def text_at_cursor(self, d: dict, unit: int) -> str | None:
        from .. import ia2

        o = self._with_caret()
        if o is None:
            return super().text_at_cursor(d, unit)
        self._read_from = (self._event(), self._key[2])
        return ia2.text_at_cursor(o, unit)

    def line_and_position(self, d: dict) -> tuple[str, int] | None:
        from .. import ia2

        o = self._with_caret()
        return ia2.line_and_position(o) if o is not None else super().line_and_position(d)

    def line_with_selection(self, d: dict):
        from .. import ia2

        o = self._with_caret()
        r = ia2.line_and_position(o) if o is not None else None
        return (r[0], r[1], None) if r else super().line_with_selection(d)

    def selection(self, d: dict) -> str:
        from .. import ia2

        o = self._with_caret()
        return ia2.selection(o) if o is not None else super().selection(d)
