# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Che cosa va sulla barra braille: regioni, finestra, cursore, messaggi, tasti di instradamento.

Logica pura, sul modello di NVDA (vedi reports/Barre braille negli screen reader.md): niente
Windows, niente driver, niente tempo letto da sé. Chi la usa passa l'istante dei messaggi
(`messaggio`) e chiama `tempo` perché scadano, come con gesti.py.

Tre cose possono andare sulla barra:
- un elemento (`elemento`), dalle parti che il lettore compone con lettore.parti, scritte come dice
  braille_presentazione.py: di base il nome intero, il ruolo e gli stati abbreviati;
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

from .braille_presentazione import Presentazione

DURATA_MESSAGGI = 4.0   # secondi che un messaggio resta sulla barra
CELLE_SENZA_DISPLAY = 40

Traduttore = Callable[[str], tuple[list, list[int], list[int]]]

class Display(Protocol):
    celle: int

    def scrivi(self, celle: list, cursore: int | None) -> None: ...


def un_carattere_una_cella(testo: str) -> tuple[list, list[int], list[int]]:
    """Il traduttore di prova: ogni carattere è una cella, così com'è."""
    posizioni = list(range(len(testo)))
    return list(testo), posizioni, posizioni[:]


class _Regione:
    """Un testo tradotto: le celle, le mappe tra caratteri e celle, la cella del cursore."""

    def __init__(self, testo: str, traduci: Traduttore, cursore: int | None = None,
                 selezione: tuple[int, int] | None = None, formati: list[tuple[int, int]] | None = None):
        self.testo, self.posizione, self.selezione, self.formati = testo, cursore, selezione, formati
        self.celle, self.da_testo, self.a_testo = traduci(testo)
        self.segnate: set[int] = set()   # le celle della selezione: punti 7 e 8 (vedi Braille.evidenzia)
        for inizio, fine in ([selezione] if selezione else []) + list(formati or []):
            inizio, fine = max(0, inizio), min(len(testo), fine)
            self.segnate |= {j for j, i in enumerate(self.a_testo) if inizio <= i < fine}
        self.cursore: int | None = None   # la cella del cursore
        if cursore is not None:
            cursore = max(0, min(cursore, len(testo)))
            # In fondo alla riga il cursore sta nella cella dopo l'ultima, che resta vuota.
            self.cursore = self.da_testo[cursore] if cursore < len(testo) else len(self.celle)
        self.con_cursore = cursore is not None

    def a_capo(self, colonne: int, vuota) -> None:
        """Su una barra a più righe: le parole non si spezzano fra una riga e l'altra. Dove una parola non ci
        sta, la riga finisce con celle vuote e la parola comincia sulla riga dopo. Le mappe tra caratteri e
        celle, il cursore e le celle segnate seguono le celle nuove."""
        n = len(self.celle)
        if colonne <= 0 or n <= colonne:
            return
        spazi = {j for j, i in enumerate(self.a_testo) if i < len(self.testo) and self.testo[i].isspace()}
        vecchie: list[int | None] = []   # per ogni cella nuova, quella di prima (None: riempitivo)
        saltate: list[int] = []          # spazi a inizio riga, che non si mostrano
        j = 0
        while j < n:
            if vecchie and j in spazi and len(vecchie) % colonne == 0:
                saltate.append(j)        # la riga di sopra era piena: lo spazio fra le due righe non serve
                j += 1
                continue
            fine = min(n, j + colonne)
            if fine < n and fine not in spazi and (fine - 1) not in spazi:
                k = max((x for x in range(j, fine) if x in spazi), default=None)
                if k is not None:
                    fine = k + 1          # la riga finisce con lo spazio: la parola va sotto
            vecchie += list(range(j, fine))
            if fine < n:
                vecchie += [None] * (colonne - (fine - j))
            j = fine
        nuova_di = {v: k for k, v in enumerate(vecchie) if v is not None}
        for v in saltate:   # uno spazio saltato porta alla prima cella della riga dopo
            nuova_di[v] = min((k for k, w in enumerate(vecchie) if w is not None and w > v), default=len(vecchie))
        celle = [self.celle[v] if v is not None else vuota for v in vecchie]
        a_testo, seguente = [0] * len(vecchie), len(self.testo)
        for k in range(len(vecchie) - 1, -1, -1):   # un riempitivo porta al carattere che viene dopo
            if vecchie[k] is not None:
                seguente = self.a_testo[vecchie[k]]
            a_testo[k] = seguente
        self.da_testo = [nuova_di[c] for c in self.da_testo]
        if self.cursore is not None:
            self.cursore = len(celle) if self.cursore >= n else nuova_di[self.cursore]
        self.segnate = {nuova_di[c] for c in self.segnate if c not in saltate}
        self.celle, self.a_testo = celle, a_testo

    def lunghezza(self) -> int:
        return len(self.celle) + (1 if self.cursore == len(self.celle) else 0)

    def carattere(self, cella: int) -> int | None:
        """Il carattere che corrisponde a una cella; dopo l'ultima, la fine del testo."""
        if 0 <= cella < len(self.a_testo):
            return self.a_testo[cella]
        if cella == len(self.celle):
            return len(self.testo)
        return None


def punti_7_8(cella):
    """Come si segna una cella selezionata: i punti 7 e 8 in più (le celle di prova, che sono testo, restano)."""
    return cella | 0xC0 if isinstance(cella, int) else cella


class Braille:
    def __init__(self, display: Display | None, traduci: Traduttore = un_carattere_una_cella,
                 durata_messaggi: float = DURATA_MESSAGGI, vuota=" ", evidenzia=punti_7_8):
        self.display = display
        self.presentazione = Presentazione()       # come si scrive un elemento (braille_presentazione.py)
        self.evidenzia = evidenzia
        self.vuota = vuota                      # la cella senza punti: " " col traduttore di prova, 0 con liblouis
        self.traduci = traduci
        self.durata_messaggi = durata_messaggi
        self._sotto: _Regione | None = None     # l'elemento o la riga di testo
        self._inizio = 0                        # la prima cella della finestra su _sotto
        self._messaggio: _Regione | None = None
        self._inizio_messaggio = 0
        self._fine_messaggio: float | None = None
        self._fisso = False                     # il messaggio resta finché non lo si chiude (una domanda)
        self.versione = 0                       # sale a ogni elemento, riga o lettura nuova (vedi lettore._eco)

    @property
    def celle(self) -> int:
        return self.display.celle if self.display else CELLE_SENZA_DISPLAY

    def _regione(self, testo: str, cursore: int | None = None, selezione=None, formati=None) -> _Regione:
        r = _Regione(testo, self.traduci, cursore, selezione, formati)
        righe = getattr(self.display, "righe", 1) if self.display else 1
        if righe > 1:
            r.a_capo(self.celle // righe, self.vuota)
        return r

    # --- la barra e la traduzione ----------------------------------------------------------------

    def collega(self, display: Display | None) -> None:
        """Una barra si è collegata (o staccata, con None): mostra subito quello che c'è."""
        cambiata = display is not self.display
        self.display = display
        if cambiata:
            self._rifai()
        if self._sotto and self._sotto.con_cursore:
            self._inizio = self._finestra_con(self._sotto.cursore)
        else:
            self._inizio = 0
        self._inizio_messaggio = 0
        self._mostra()

    def cambia_traduttore(self, traduci: Traduttore, vuota=None) -> None:
        """Un'altra tabella: si ritraduce quello che c'è sulla barra."""
        self.traduci = traduci
        if vuota is not None:
            self.vuota = vuota
        self._rifai()
        self.collega(self.display)

    def _rifai(self) -> None:
        """Si rifanno le regioni: un'altra tabella, o un'altra barra (con più righe l'a capo cambia)."""
        if self._sotto:
            s = self._sotto
            self._sotto = self._regione(s.testo, s.posizione, s.selezione, s.formati)
        if self._messaggio:
            self._messaggio = self._regione(self._messaggio.testo)

    def con_cursore(self) -> bool:
        """Sulla barra c'è una riga di testo con il cursore (non un elemento, non un messaggio)."""
        return not self._messaggio and bool(self._sotto and self._sotto.con_cursore)

    def ha_messaggio(self) -> bool:
        return self._messaggio is not None

    # --- quello che arriva dal lettore -----------------------------------------------------------

    def elemento(self, parti: list[tuple[str, str]], app: str = "", tipo: str = "") -> None:
        """Un elemento col focus o raggiunto con la navigazione: si mostra dall'inizio, come vuole la
        presentazione (braille_presentazione.py)."""
        testo = self.presentazione.testo(parti, app, tipo)
        self._sotto, self._inizio = self._regione(testo), 0
        self.versione += 1
        self._mostra()

    def testo(self, riga: str, posizione: int, selezione: tuple[int, int] | None = None,
              formati: list[tuple[int, int]] | None = None) -> None:
        """La riga del cursore in un campo o in un documento, e quanti caratteri ci sono prima. selezione:
        da quale a quale carattere della riga è selezionato; formati: i tratti in grassetto, corsivo o
        sottolineato. Le une e gli altri hanno i punti 7 e 8."""
        self._sotto = self._regione(riga, posizione, selezione, formati)
        self._inizio = self._finestra_con(self._sotto.cursore)
        self.versione += 1
        self._mostra()

    def lettura(self, testo: str, continua: bool = False) -> None:
        """Un testo da leggere scorrendo, senza cursore: la frase della lettura continua, quello che dice un
        comando, la risposta dell'assistente. Dall'inizio; con continua, se il testo nuovo prosegue quello
        di prima (una risposta che arriva a pezzi), la finestra resta dove l'utente l'ha portata."""
        resta = (continua and self._sotto is not None and not self._sotto.con_cursore
                 and testo.startswith(self._sotto.testo))
        inizio = self._inizio if resta else 0
        self._sotto, self._inizio = self._regione(testo), inizio
        self.versione += 1
        self._mostra()

    def messaggio(self, testo: str, adesso: float, durata: float | None = None) -> None:
        """Un avviso sopra il resto. durata: secondi (None: quella delle impostazioni; 0: finché non lo si
        chiude con chiudi_messaggio o con un tasto di instradamento)."""
        if self._fisso and durata != 0:
            return   # c'è una domanda che aspetta risposta: un avviso non la copre (resta nel diario)
        self._messaggio, self._inizio_messaggio = self._regione(testo), 0
        d = self.durata_messaggi if durata is None else durata
        self._fine_messaggio = adesso + d if d else None
        self._fisso = d == 0
        self._mostra()

    def chiudi_messaggio(self) -> None:
        self._fisso = False
        if self._messaggio is not None:
            self._chiudi_messaggio()

    def carattere_alla_cella(self, cella: int) -> str | None:
        """Il carattere mostrato sotto una cella della finestra (la modalità studio lo dice)."""
        regione, inizio = (self._messaggio, self._inizio_messaggio) if self._messaggio else (self._sotto, self._inizio)
        if not regione or not 0 <= cella < self.celle:
            return None
        i = regione.carattere(inizio + cella)
        return regione.testo[i] if i is not None and i < len(regione.testo) else None

    # --- tempo ------------------------------------------------------------------------------------

    def scadenza(self) -> float | None:
        """Quando c'è da chiamare `tempo` (None: niente in attesa)."""
        return self._fine_messaggio

    def tempo(self, adesso: float) -> None:
        if self._fine_messaggio is not None and adesso >= self._fine_messaggio:
            self._chiudi_messaggio()

    # --- tasti della barra ------------------------------------------------------------------------

    def avanti(self) -> bool:
        """La finestra successiva. False se si è già in fondo: la barra non cambia."""
        return self._scorri(+1)

    def indietro(self) -> bool:
        return self._scorri(-1)

    def instrada(self, cella: int) -> int | None:
        """Un tasto di instradamento sopra una cella della finestra. Su un messaggio lo chiude; su una
        riga di testo restituisce il carattere dove portare il cursore; altrimenti None."""
        if not self.display:
            return None
        if self._messaggio:
            if not self._fisso:
                self._chiudi_messaggio()   # un avviso si chiude; una domanda resta finché non si risponde
            return None
        if not self._sotto or not self._sotto.con_cursore or not 0 <= cella < self.celle:
            return None
        return self._sotto.carattere(self._inizio + cella)

    # --- dentro -----------------------------------------------------------------------------------

    def _finestra_con(self, cella: int | None) -> int:
        return 0 if not cella else cella - cella % self.celle

    def _scorri(self, verso: int) -> bool:
        if not self.display:
            return False
        regione = self._messaggio or self._sotto
        if not regione:
            return False
        inizio = self._inizio_messaggio if self._messaggio else self._inizio
        nuovo = inizio + verso * self.celle
        if nuovo < 0 or nuovo >= regione.lunghezza():
            return False
        if self._messaggio:
            self._inizio_messaggio = nuovo
            if self._fine_messaggio is not None:   # chi sta leggendo un avviso lungo ha il tempo di finirlo
                self._fine_messaggio = max(self._fine_messaggio, time.perf_counter() + self.durata_messaggi)
        else:
            self._inizio = nuovo
        self._mostra()
        return True

    def _chiudi_messaggio(self) -> None:
        self._messaggio = self._fine_messaggio = None
        self._mostra()

    def _mostra(self) -> None:
        if not self.display:
            return
        regione, inizio = (self._messaggio, self._inizio_messaggio) if self._messaggio else (self._sotto, self._inizio)
        n = self.celle
        celle = list(regione.celle[inizio:inizio + n]) if regione else []
        if regione and regione.segnate:
            celle = [self.evidenzia(c) if inizio + j in regione.segnate else c for j, c in enumerate(celle)]
        celle += [self.vuota] * (n - len(celle))
        cursore = None
        if regione and regione.cursore is not None and inizio <= regione.cursore < inizio + n:
            cursore = regione.cursore - inizio
        self.display.scrivi(celle, cursore)
