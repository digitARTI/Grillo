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

FIELD, DOCUMENT = 50004, 50030  # tipi di UI Automation dove si scrive
WRITABLE = {FIELD, DOCUMENT}


class Module:
    """Il modulo predefinito: il comportamento del lettore per tutte le applicazioni."""

    name = "predefinito"
    classes: tuple[str, ...] = ()            # prefissi della classe UI Automation dell'elemento
    window_classes: tuple[str, ...] = ()   # prefissi della classe della finestra in primo piano
    programs: frozenset[str] = frozenset()  # eseguibili senza «.exe» (vedi programmi.nome)

    def __init__(self, reader):
        self.l = reader

    def applies_to(self, d: dict) -> bool:
        """Vero se l'elemento è di questo modulo per quello che è, prima del programma in primo piano: di
        base, se la sua classe comincia con uno dei prefissi di `classi`."""
        class_name = str(d.get("classe") or "")
        return any(class_name.startswith(c) for c in self.classes)

    # --- il focus ---------------------------------------------------------------------------------

    def focus_now(self, d: dict, window: int) -> dict | None:
        """L'elemento che ha il focus, a partire da quello che dice UI Automation; finestra è quella in primo
        piano (i moduli non la chiedono a Windows da sé: la sa il lettore)."""
        return d

    def on_focus(self, d: dict, window: int) -> bool:
        """Il lettore sta per annunciare d. Vero se l'annuncio va saltato (l'ha già fatto il modulo)."""
        return False

    def released(self) -> None:
        """Il focus è passato a un elemento di un altro modulo."""

    def notice(self, text: str, activity: str, t: float) -> bool:
        """Una notifica di UI Automation dell'app che si sta usando (testo intatto, attività). Vero se il
        modulo la tiene per sé; altrimenti il lettore la dice come avviso."""
        return False

    def key(self, vk: int, unit: int | None = None) -> None:
        """L'utente ha premuto un tasto (nel thread del lettore, dopo che la voce è già stata zittita).
        unita: che cosa il lettore leggerà al cursore dopo questo tasto (carattere, parola, riga, la
        selezione), o None se niente."""

    def menu_open(self, last: dict | None) -> bool:
        """Vero se l'ultimo elemento detto è la voce di un menu ancora aperto: allora vale lui, non quello
        che dice UI Automation (che resta sulla barra dei menu o sulla casella)."""
        if not (last and last.get("menu")):
            return False
        from .. import menu

        return menu.opened(last.get("classe_menu"))

    # --- il testo -----------------------------------------------------------------------------------

    def text_at_cursor(self, d: dict, unit: int) -> str | None:
        """Il carattere, la parola o la riga al cursore dell'elemento d (None se non espone il testo)."""
        from .. import events

        return events.text_at_cursor(unit)

    def line_and_position(self, d: dict) -> tuple[str, int] | None:
        """La riga del cursore e quanti caratteri ci sono prima di lui (eco di Backspace, barra), o None."""
        from .. import events

        return events.line_and_position()

    def line_with_selection(self, d: dict) -> tuple[str, int, tuple[int, int] | None] | None:
        """Come riga_e_posizione, più la parte selezionata della riga (punti 7 e 8 della barra)."""
        from .. import events

        return events.line_with_selection()

    def selection(self, d: dict) -> str:
        """Il testo selezionato nell'elemento col focus."""
        from .. import events

        return events.selection()

    def follows_bar_cursor(self, d: dict) -> bool:
        """Vero se la barra braille segue il cursore di d anche quando lo muove il mouse o l'applicazione."""
        return d.get("tipo") in WRITABLE and not d.get("password")

    def can_write(self, d: dict) -> bool:
        """Vero se in d si scrive: l'eco dei tasti e il rotore del testo. Vale anche il paragrafo di Writer."""
        return d.get("tipo") in WRITABLE or bool(d.get("paragrafo"))

    def reads_at_cursor(self, d: dict) -> bool:
        """Vero se dopo una freccia si legge al cursore. Di base nel paragrafo di Writer no (lo dice il focus,
        che passa al paragrafo nuovo): sì con il modulo LibreOffice, che lo legge con IAccessible2."""
        return d.get("tipo") in WRITABLE

    # --- il rotore e la lettura continua ------------------------------------------------------------------

    def rotor_context(self, d: dict, window: int) -> str:
        """«testo» dove si scrive, altrimenti «altro» (vedi rotor.py). finestra: quella in primo piano."""
        return "testo" if self.can_write(d) else "altro"

    def read_from_here(self) -> bool:
        """Vero se il modulo ha cominciato da sé la lettura continua (Grillo+A)."""
        return False


class Registry:
    """Sceglie il modulo per un elemento. nome_finestra(hwnd) dà il programma di una finestra,
    classe_finestra(hwnd) la sua classe."""

    def __init__(self, app_modules: list[Module], default: Module, window_name: Callable[[int], str],
                 window_class: Callable[[int], str] = lambda hwnd: ""):
        self.app_modules, self.default = app_modules, default
        self._window_name, self._window_class = window_name, window_class

    def for_device(self, d: dict | None, window: int) -> Module:
        for m in self.app_modules:
            if m.applies_to(d or {}):
                return m
        if any(m.window_classes for m in self.app_modules):
            class_name = self._window_class(window)
            for m in self.app_modules:
                if any(class_name.startswith(c) for c in m.window_classes):
                    return m
        if any(m.programs for m in self.app_modules):
            program = self._window_name(window)
            for m in self.app_modules:
                if program in m.programs:
                    return m
        return self.default

    @classmethod
    def stock(cls, reader, window_name: Callable[[int], str] | None = None,
                 window_class: Callable[[int], str] | None = None) -> "Registry":
        """I moduli di Grillo per questo lettore. Le prove passano nome_finestra per non dipendere da che
        cosa c'è in primo piano sul PC: allora anche la classe della finestra è vuota, se non la passano."""
        if window_name is None:
            from . import programs

            window_name = programs.for_window
            window_class = window_class or programs.window_class_of
        elif window_class is None:
            window_class = lambda hwnd: ""  # noqa: E731
        from .console import ConsoleModule
        from .java import JavaModule
        from .libreoffice import LibreOfficeModule
        from .web import WebModule

        return cls([JavaModule(reader), ConsoleModule(reader), LibreOfficeModule(reader), WebModule(reader)],
                   Module(reader), window_name, window_class)
