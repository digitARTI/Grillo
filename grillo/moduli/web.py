# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il modulo delle pagine web in Edge e Chrome: la modalità navigazione di grillo/web.py (`lettore.web`).

Vale quando la finestra in primo piano è di uno dei browser di `web.BROWSER`: non basta la classe, che è la
stessa di Teams e di VS Code. Quando il focus passa a un altro modulo la pagina esce dalla modalità
navigazione e i suoi tasti rapidi si spengono (`lasciato`)."""

from . import Modulo


def _browser() -> frozenset[str]:
    from .. import web

    return frozenset(b.removesuffix(".exe") for b in web.BROWSER)


class ModuloWeb(Modulo):
    nome = "web"

    def __init__(self, lettore):
        super().__init__(lettore)
        self.programmi = _browser()

    def su_focus(self, d: dict, finestra: int) -> bool:
        return self.l.web.su_focus(d, finestra)

    def lasciato(self) -> None:
        if self.l.web.dentro or self.l.tasti.rapidi:
            self.l.web.fuori()

    def contesto_rotore(self, d: dict, finestra: int) -> str:
        # Il focus dentro la pagina (non nella barra degli indirizzi) della finestra in primo piano.
        p = self.l.web
        pagina = p.dentro and p.indice is not None and p.indice.hwnd == finestra
        if pagina and not p.scrittura:
            return "web"
        if pagina and p.scrittura:
            return "testo"
        return super().contesto_rotore(d, finestra)

    def leggi_da_qui(self) -> bool:
        return self.l.web.leggi_da_qui()
