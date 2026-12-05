# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Che cosa va sulla barra braille: regioni, finestra, cursore, messaggi, tasti di instradamento.

Logica pura, sul modello di NVDA (vedi reports/Barre braille negli screen reader.md): niente
Windows, niente driver, niente tempo letto da sé. Chi la usa passa l'istante dei messaggi
(`messaggio`) e chiama `tempo` perché scadano, come con gesti.py.

Tre cose possono andare sulla barra:
- un elemento (`elemento`), dalle parti che il lettore compone con lettore.parti: il nome intero,
  il ruolo e gli stati abbreviati, perché le celle sono poche;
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

from typing import Callable, Protocol

DURATA_MESSAGGI = 4.0   # secondi che un messaggio resta sulla barra
CELLE_SENZA_DISPLAY = 40

Traduttore = Callable[[str], tuple[list, list[int], list[int]]]

# Come si scrivono in breve i ruoli e gli stati che il lettore dice per intero (lettore.RUOLI e
# lettore.STATI_DETTI). Provvisorie: vanno scelte con chi legge il braille ogni giorno.
RUOLI_BREVI = {
    "pulsante": "pls", "calendario": "cal", "casella di controllo": "csl", "casella combinata": "cmb",
    "campo di testo": "cmp", "collegamento": "lnk", "immagine": "img", "elenco": "lst", "menu": "mnu",
    "barra dei menu": "bmnu", "barra di avanzamento": "avz", "pulsante di opzione": "opz",
    "barra di scorrimento": "scr", "cursore": "crs", "casella numerica": "num", "barra di stato": "bst",
    "schede": "sch", "scheda": "sch", "barra degli strumenti": "bstr", "suggerimento": "sgg", "albero": "alb",
    "gruppo": "grp", "griglia": "grg", "documento": "doc", "pulsante con menu": "plsmnu", "finestra": "fin",
    "intestazione": "int", "tabella": "tab", "barra del titolo": "btit", "interruttore": "intr",
}
STATI_BREVI = {
    "selezionata": "(x)", "non selezionata": "( )", "selezionata in parte": "(-)",
    "selezionato": "sel", "non selezionato": "nsel",
    "spuntato": "(x)", "non spuntato": "( )", "spuntato in parte": "(-)",
    "premuto": "prm", "non premuto": "nprm", "attivato": "on", "disattivato": "off",
    "espanso": "+", "compresso": "-", "non disponibile": "ndisp", "sola lettura": "sl", "sottomenu": "smnu",
}


class Display(Protocol):
    celle: int

    def scrivi(self, celle: list, cursore: int | None) -> None: ...


def abbrevia(campo: str, testo: str) -> str:
    """Una parte di lettore.parti come va sulla barra."""
    if campo == "ruolo":
        return RUOLI_BREVI.get(testo, testo)
    if campo == "stato":
        return STATI_BREVI.get(testo, testo)
    if campo == "posizione":
        return testo.replace(" di ", "/")
    return testo


def un_carattere_una_cella(testo: str) -> tuple[list, list[int], list[int]]:
    """Il traduttore di prova: ogni carattere è una cella, così com'è."""
    posizioni = list(range(len(testo)))
    return list(testo), posizioni, posizioni[:]


class _Regione:
    """Un testo tradotto: le celle, le mappe tra caratteri e celle, la cella del cursore."""

    def __init__(self, testo: str, traduci: Traduttore, cursore: int | None = None):
        self.testo, self.posizione = testo, cursore
        self.celle, self.da_testo, self.a_testo = traduci(testo)
        self.cursore: int | None = None   # la cella del cursore
        if cursore is not None:
            cursore = max(0, min(cursore, len(testo)))
            # In fondo alla riga il cursore sta nella cella dopo l'ultima, che resta vuota.
            self.cursore = self.da_testo[cursore] if cursore < len(testo) else len(self.celle)
        self.con_cursore = cursore is not None

    def lunghezza(self) -> int:
        return len(self.celle) + (1 if self.cursore == len(self.celle) else 0)

    def carattere(self, cella: int) -> int | None:
        """Il carattere che corrisponde a una cella; dopo l'ultima, la fine del testo."""
        if 0 <= cella < len(self.a_testo):
            return self.a_testo[cella]
        if cella == len(self.celle):
            return len(self.testo)
        return None


class Braille:
    def __init__(self, display: Display | None, traduci: Traduttore = un_carattere_una_cella,
                 durata_messaggi: float = DURATA_MESSAGGI, vuota=" "):
        self.display = display
        self.vuota = vuota                      # la cella senza punti: " " col traduttore di prova, 0 con liblouis
        self.traduci = traduci
        self.durata_messaggi = durata_messaggi
        self._sotto: _Regione | None = None     # l'elemento o la riga di testo
        self._inizio = 0                        # la prima cella della finestra su _sotto
        self._messaggio: _Regione | None = None
        self._inizio_messaggio = 0
        self._fine_messaggio: float | None = None

    @property
    def celle(self) -> int:
        return self.display.celle if self.display else CELLE_SENZA_DISPLAY

    # --- la barra e la traduzione ----------------------------------------------------------------

    def collega(self, display: Display | None) -> None:
        """Una barra si è collegata (o staccata, con None): mostra subito quello che c'è."""
        self.display = display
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
        if self._sotto:
            self._sotto = _Regione(self._sotto.testo, traduci, self._sotto.posizione)
        if self._messaggio:
            self._messaggio = _Regione(self._messaggio.testo, traduci)
        self.collega(self.display)

    def con_cursore(self) -> bool:
        """Sulla barra c'è una riga di testo con il cursore (non un elemento, non un messaggio)."""
        return not self._messaggio and bool(self._sotto and self._sotto.con_cursore)

    def ha_messaggio(self) -> bool:
        return self._messaggio is not None

    # --- quello che arriva dal lettore -----------------------------------------------------------

    def elemento(self, parti: list[tuple[str, str]]) -> None:
        """Un elemento col focus o raggiunto con la navigazione: si mostra dall'inizio."""
        testo = " ".join(abbrevia(campo, t) for campo, t in parti if t)
        self._sotto, self._inizio = _Regione(testo, self.traduci), 0
        self._mostra()

    def testo(self, riga: str, posizione: int) -> None:
        """La riga del cursore in un campo o in un documento, e quanti caratteri ci sono prima."""
        self._sotto = _Regione(riga, self.traduci, posizione)
        self._inizio = self._finestra_con(self._sotto.cursore)
        self._mostra()

    def messaggio(self, testo: str, adesso: float) -> None:
        self._messaggio, self._inizio_messaggio = _Regione(testo, self.traduci), 0
        self._fine_messaggio = adesso + self.durata_messaggi
        self._mostra()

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
            self._chiudi_messaggio()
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
        celle += [self.vuota] * (n - len(celle))
        cursore = None
        if regione and regione.cursore is not None and inizio <= regione.cursore < inizio + n:
            cursore = regione.cursore - inizio
        self.display.scrivi(celle, cursore)
