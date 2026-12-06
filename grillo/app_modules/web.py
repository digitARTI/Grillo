# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il modulo delle pagine web in Edge e Chrome: la modalità navigazione di grillo/web.py (`lettore.web`).

Vale quando la finestra in primo piano è di uno dei browser di `web.BROWSER`: non basta la classe, che è la
stessa di Teams e di VS Code. Quando il focus passa a un altro modulo la pagina esce dalla modalità
navigazione e i suoi tasti rapidi si spengono (`lasciato`)."""

from . import Module


def _browser() -> frozenset[str]:
    from .. import web

    return frozenset(b.removesuffix(".exe") for b in web.BROWSER)


class WebModule(Module):
    name = "web"

    def __init__(self, reader):
        super().__init__(reader)
        self.programs = _browser()

    def on_focus(self, d: dict, window: int) -> bool:
        return self.l.web.on_focus(d, window)

    def released(self) -> None:
        if self.l.web.inside or self.l.keys.quick_ones:
            self.l.web.outside()

    def rotor_context(self, d: dict, window: int) -> str:
        # Il focus dentro la pagina (non nella barra degli indirizzi) della finestra in primo piano.
        p = self.l.web
        page = p.inside and p.index is not None and p.index.hwnd == window
        if page and not p.typing:
            return "web"
        if page and p.typing:
            return "testo"
        return super().rotor_context(d, window)

    def read_from_here(self) -> bool:
        return self.l.web.read_from_here()
