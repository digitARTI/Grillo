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

from . import Modulo

PARAGRAFO, CELLA = 1054, 29  # ruoli IA2 (IA2_ROLE_PARAGRAPH; ROLE_SYSTEM_CELL)
DOPO_LA_FRECCIA = 0.5  # secondi in cui il paragrafo nuovo è quello dove la freccia ha portato il cursore


class ModuloLibreOffice(Modulo):
    nome = "libreoffice"
    programmi = frozenset({"soffice.bin"})

    def __init__(self, lettore):
        super().__init__(lettore)
        self._tasto: tuple[int, int | None, float] = (0, None, 0.0)  # l'ultimo tasto, cosa legge, quando
        self._riarmato = 0.0        # il tasto per cui la lettura è già stata richiesta (su_focus si chiama due volte)
        self._letto: tuple | None = None  # (evento di focus, tasto) da cui si è letto al cursore l'ultima volta
        self._evento_al_tasto = None  # l'evento di focus quando è stato premuto l'ultimo tasto
        self._cache: tuple | None = None  # (evento di focus, oggetto IA2)

    # --- l'oggetto IA2 del focus ----------------------------------------------------------------------

    def _oggetto(self, finestra: int | None = None):
        """L'oggetto IA2 dell'ultimo focus classico, se è nella finestra in primo piano; altrimenti None."""
        from .. import eventi, ia2
        from . import programmi

        evento = eventi.ultimo_focus_classico
        if not evento:
            return None
        user32 = ctypes.windll.user32
        davanti = finestra or user32.GetForegroundWindow()
        radice = user32.GetAncestor(evento[0], 2)  # GA_ROOT; 0 per una finestra che non c'è più
        if not radice or radice != user32.GetAncestor(davanti, 2):
            return None
        if self._cache and self._cache[0] == evento[:3]:
            return self._cache[1]
        if ia2.tipi(programmi.cartella_della_finestra(davanti)) is None:
            return None
        oggetto = ia2.da_evento(*evento[:3])
        if oggetto is not None:  # un fallimento può essere passeggero: non si ricorda
            self._cache = (evento[:3], oggetto)
        return oggetto

    def _ruolo(self, oggetto) -> int | None:
        try:
            return oggetto.role()
        except Exception:
            return None

    def _col_cursore(self):
        """L'oggetto del focus se ha il cursore (un paragrafo, un campo), altrimenti None."""
        from .. import ia2

        o = self._oggetto()
        return o if o is not None and ia2.ha_il_cursore(o) else None

    def _paragrafo(self, d: dict) -> bool:
        """Un paragrafo di Writer che si può leggere con IA2 (senza IA2 vale il comportamento di prima)."""
        return bool(d.get("paragrafo")) and self._oggetto() is not None

    # --- il focus ---------------------------------------------------------------------------------------

    def focus_ora(self, d: dict, finestra: int) -> dict | None:
        o = self._oggetto(finestra)
        if o is None:
            return d
        ruolo = self._ruolo(o)
        try:
            if ruolo == CELLA and str(o.accName(0) or "") == str(d.get("nome") or ""):
                valore = " ".join(str(o.accValue(0) or "").split())
                d.update(cella=True, ha_valore=True, valore=valore)
            elif ruolo == PARAGRAFO and not d.get("nome"):
                d.update(nome="vuoto", paragrafo=True)
        except Exception:
            pass  # l'oggetto è sparito: resta quello che dice UI Automation
        return d

    def su_focus(self, d: dict, finestra: int) -> bool:
        """Un tasto che sposta il cursore lo ha portato in un altro paragrafo: invece del paragrafo intero si
        dice quello che il lettore leggeva per quel tasto (la riga, il carattere, la parola, la selezione).
        Una volta per tasto, e non se l'ha già letto dal paragrafo nuovo."""
        _vk, unita, quando = self._tasto
        adesso = time.perf_counter()
        evento = self._evento()
        if (unita is None or adesso - quando > DOPO_LA_FRECCIA or self._riarmato == quando
                or evento == self._evento_al_tasto or not self._paragrafo(d)):
            return False  # niente tasto che legge, o il focus è ancora sul paragrafo di prima
        self._riarmato = quando
        if self._letto != (evento, quando):
            self.l.rileggi(unita, adesso)
        return True

    def tasto(self, vk: int, unita: int | None = None) -> None:
        self._tasto = (vk, unita, time.perf_counter())
        self._evento_al_tasto = self._evento()

    def _evento(self):
        from .. import eventi

        e = eventi.ultimo_focus_classico
        return e[:3] if e else None

    # --- il testo ---------------------------------------------------------------------------------------

    def legge_al_cursore(self, d: dict) -> bool:
        return self._paragrafo(d) or super().legge_al_cursore(d)

    def segue_cursore_barra(self, d: dict) -> bool:
        return self._paragrafo(d) or super().segue_cursore_barra(d)

    def testo_al_cursore(self, d: dict, unita: int) -> str | None:
        from .. import ia2

        o = self._col_cursore()
        if o is None:
            return super().testo_al_cursore(d, unita)
        self._letto = (self._evento(), self._tasto[2])
        return ia2.testo_al_cursore(o, unita)

    def riga_e_posizione(self, d: dict) -> tuple[str, int] | None:
        from .. import ia2

        o = self._col_cursore()
        return ia2.riga_e_posizione(o) if o is not None else super().riga_e_posizione(d)

    def riga_con_selezione(self, d: dict):
        from .. import ia2

        o = self._col_cursore()
        r = ia2.riga_e_posizione(o) if o is not None else None
        return (r[0], r[1], None) if r else super().riga_con_selezione(d)

    def selezione(self, d: dict) -> str:
        from .. import ia2

        o = self._col_cursore()
        return ia2.selezione(o) if o is not None else super().selezione(d)
