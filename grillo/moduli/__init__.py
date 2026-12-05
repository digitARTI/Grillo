# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""I moduli per programma del lettore: dove una famiglia di applicazioni dice come va letta.

Il lettore chiede al modulo dell'elemento che ha il focus nei punti in cui le applicazioni si comportano
in modo diverso (chi ha davvero il focus, il testo al cursore, la barra braille, la pagina web...). Il
modulo predefinito (`Modulo`) fa quello che il lettore fa per tutti; un modulo per una famiglia di
applicazioni eredita e sostituisce solo i punti che gli servono.

Chi sceglie il modulo è solo il `Registro`: prima l'elemento stesso (`vale_per`, di base la sua classe in
`classi`: per esempio Java, che gira dentro processi qualsiasi), poi il programma della finestra in primo
piano (`programmi`), altrimenti il predefinito. Per aggiungere una famiglia: un file qui accanto con la sua sottoclasse, e una riga in
`Registro.di_serie`.

Qui non si carica niente di Windows finché un punto non lo chiede: il registro si prova anche altrove.
Progetto: docs/superpowers/specs/2026-12-05-moduli-app-design.md.
"""

from typing import Callable

CAMPO, DOCUMENTO = 50004, 50030  # tipi di UI Automation dove si scrive
SCRIVIBILI = {CAMPO, DOCUMENTO}


class Modulo:
    """Il modulo predefinito: il comportamento del lettore per tutte le applicazioni."""

    nome = "predefinito"
    classi: tuple[str, ...] = ()            # prefissi della classe UI Automation dell'elemento
    classi_finestra: tuple[str, ...] = ()   # prefissi della classe della finestra in primo piano
    programmi: frozenset[str] = frozenset()  # eseguibili senza «.exe» (vedi programmi.nome)

    def __init__(self, lettore):
        self.l = lettore

    def vale_per(self, d: dict) -> bool:
        """Vero se l'elemento è di questo modulo per quello che è, prima del programma in primo piano: di
        base, se la sua classe comincia con uno dei prefissi di `classi`."""
        classe = str(d.get("classe") or "")
        return any(classe.startswith(c) for c in self.classi)

    # --- il focus ---------------------------------------------------------------------------------

    def focus_ora(self, d: dict, finestra: int) -> dict | None:
        """L'elemento che ha il focus, a partire da quello che dice UI Automation; finestra è quella in primo
        piano (i moduli non la chiedono a Windows da sé: la sa il lettore)."""
        return d

    def su_focus(self, d: dict, finestra: int) -> bool:
        """Il lettore sta per annunciare d. Vero se l'annuncio va saltato (l'ha già fatto il modulo)."""
        return False

    def lasciato(self) -> None:
        """Il focus è passato a un elemento di un altro modulo."""

    def avviso(self, testo: str, attivita: str, t: float) -> bool:
        """Una notifica di UI Automation dell'app che si sta usando (testo intatto, attività). Vero se il
        modulo la tiene per sé; altrimenti il lettore la dice come avviso."""
        return False

    def tasto(self, vk: int, unita: int | None = None) -> None:
        """L'utente ha premuto un tasto (nel thread del lettore, dopo che la voce è già stata zittita).
        unita: che cosa il lettore leggerà al cursore dopo questo tasto (carattere, parola, riga, la
        selezione), o None se niente."""

    def menu_aperto(self, ultimo: dict | None) -> bool:
        """Vero se l'ultimo elemento detto è la voce di un menu ancora aperto: allora vale lui, non quello
        che dice UI Automation (che resta sulla barra dei menu o sulla casella)."""
        if not (ultimo and ultimo.get("menu")):
            return False
        from .. import menu

        return menu.aperto(ultimo.get("classe_menu"))

    # --- il testo -----------------------------------------------------------------------------------

    def testo_al_cursore(self, d: dict, unita: int) -> str | None:
        """Il carattere, la parola o la riga al cursore dell'elemento d (None se non espone il testo)."""
        from .. import eventi

        return eventi.testo_al_cursore(unita)

    def riga_e_posizione(self, d: dict) -> tuple[str, int] | None:
        """La riga del cursore e quanti caratteri ci sono prima di lui (eco di Backspace, barra), o None."""
        from .. import eventi

        return eventi.riga_e_posizione()

    def riga_con_selezione(self, d: dict) -> tuple[str, int, tuple[int, int] | None] | None:
        """Come riga_e_posizione, più la parte selezionata della riga (punti 7 e 8 della barra)."""
        from .. import eventi

        return eventi.riga_con_selezione()

    def selezione(self, d: dict) -> str:
        """Il testo selezionato nell'elemento col focus."""
        from .. import eventi

        return eventi.selezione()

    def segue_cursore_barra(self, d: dict) -> bool:
        """Vero se la barra braille segue il cursore di d anche quando lo muove il mouse o l'applicazione."""
        return d.get("tipo") in SCRIVIBILI and not d.get("password")

    def si_scrive(self, d: dict) -> bool:
        """Vero se in d si scrive: l'eco dei tasti e il rotore del testo. Vale anche il paragrafo di Writer."""
        return d.get("tipo") in SCRIVIBILI or bool(d.get("paragrafo"))

    def legge_al_cursore(self, d: dict) -> bool:
        """Vero se dopo una freccia si legge al cursore. Di base nel paragrafo di Writer no (lo dice il focus,
        che passa al paragrafo nuovo): sì con il modulo LibreOffice, che lo legge con IAccessible2."""
        return d.get("tipo") in SCRIVIBILI

    # --- il rotore e la lettura continua ------------------------------------------------------------------

    def contesto_rotore(self, d: dict, finestra: int) -> str:
        """«testo» dove si scrive, altrimenti «altro» (vedi rotore.py). finestra: quella in primo piano."""
        return "testo" if self.si_scrive(d) else "altro"

    def leggi_da_qui(self) -> bool:
        """Vero se il modulo ha cominciato da sé la lettura continua (Grillo+A)."""
        return False


class Registro:
    """Sceglie il modulo per un elemento. nome_finestra(hwnd) dà il programma di una finestra,
    classe_finestra(hwnd) la sua classe."""

    def __init__(self, moduli: list[Modulo], predefinito: Modulo, nome_finestra: Callable[[int], str],
                 classe_finestra: Callable[[int], str] = lambda hwnd: ""):
        self.moduli, self.predefinito = moduli, predefinito
        self._nome_finestra, self._classe_finestra = nome_finestra, classe_finestra

    def per(self, d: dict | None, finestra: int) -> Modulo:
        for m in self.moduli:
            if m.vale_per(d or {}):
                return m
        if any(m.classi_finestra for m in self.moduli):
            classe = self._classe_finestra(finestra)
            for m in self.moduli:
                if any(classe.startswith(c) for c in m.classi_finestra):
                    return m
        if any(m.programmi for m in self.moduli):
            programma = self._nome_finestra(finestra)
            for m in self.moduli:
                if programma in m.programmi:
                    return m
        return self.predefinito

    @classmethod
    def di_serie(cls, lettore, nome_finestra: Callable[[int], str] | None = None,
                 classe_finestra: Callable[[int], str] | None = None) -> "Registro":
        """I moduli di Grillo per questo lettore. Le prove passano nome_finestra per non dipendere da che
        cosa c'è in primo piano sul PC: allora anche la classe della finestra è vuota, se non la passano."""
        if nome_finestra is None:
            from . import programmi

            nome_finestra = programmi.della_finestra
            classe_finestra = classe_finestra or programmi.classe_della_finestra
        elif classe_finestra is None:
            classe_finestra = lambda hwnd: ""  # noqa: E731
        from .console import ModuloConsole
        from .java import ModuloJava
        from .libreoffice import ModuloLibreOffice
        from .web import ModuloWeb

        return cls([ModuloJava(lettore), ModuloConsole(lettore), ModuloLibreOffice(lettore), ModuloWeb(lettore)],
                   Modulo(lettore), nome_finestra, classe_finestra)
